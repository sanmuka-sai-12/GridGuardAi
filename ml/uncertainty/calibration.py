"""Prediction interval coverage, sharpness, and pinball calibration metrics (M7)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.common.schemas import TaskContract


def _pinball_loss(y: np.ndarray, q_pred: np.ndarray, alpha: float) -> float:
    diff = y - q_pred
    return float(np.mean(np.maximum(alpha * diff, (alpha - 1.0) * diff)))


def compute_interval_metrics(
    y_true,
    p10,
    p50,
    p90,
) -> dict[str, float | int | None]:
    """Compute empirical 80% coverage [P10, P90], mean/median width, and pinball losses."""
    yt = np.asarray(y_true, dtype=float)
    lo = np.asarray(p10, dtype=float)
    mid = np.asarray(p50, dtype=float)
    hi = np.asarray(p90, dtype=float)
    mask = np.isfinite(yt) & np.isfinite(lo) & np.isfinite(mid) & np.isfinite(hi)
    yt, lo, mid, hi = yt[mask], lo[mask], mid[mask], hi[mask]
    n = int(len(yt))
    if n == 0:
        return {
            "n_samples": 0,
            "coverage_80_pct": None,
            "mean_width": None,
            "median_width": None,
            "relative_width_pct": None,
            "pinball_p10": None,
            "pinball_p50": None,
            "pinball_p90": None,
        }

    inside = (yt >= lo) & (yt <= hi)
    width = hi - lo
    mean_y = float(np.mean(np.abs(yt)))
    return {
        "n_samples": n,
        "coverage_80_pct": round(float(np.mean(inside) * 100.0), 4),
        "mean_width": round(float(np.mean(width)), 4),
        "median_width": round(float(np.median(width)), 4),
        "relative_width_pct": round(float(np.mean(width) * 100.0 / max(mean_y, 1e-6)), 4),
        "pinball_p10": round(_pinball_loss(yt, lo, 0.10), 4),
        "pinball_p50": round(_pinball_loss(yt, mid, 0.50), 4),
        "pinball_p90": round(_pinball_loss(yt, hi, 0.90), 4),
    }


def compute_interval_subgroups(
    df: pd.DataFrame,
    y_true,
    p10,
    p50,
    p90,
    contract: TaskContract,
) -> dict[str, dict[str, float | int | None]]:
    """Evaluate interval calibration across key domain regimes and seasons."""
    yt = np.asarray(y_true, dtype=float)
    lo = np.asarray(p10, dtype=float)
    mid = np.asarray(p50, dtype=float)
    hi = np.asarray(p90, dtype=float)
    res: dict[str, dict[str, float | int | None]] = {
        "overall": compute_interval_metrics(yt, lo, mid, hi),
    }
    tid = contract.task_id

    if tid == "solar_generation_hourly":
        if "is_astronomic_daylight" in df.columns:
            day = df["is_astronomic_daylight"].to_numpy(dtype=float) > 0.5
        elif "is_daylight" in df.columns:
            day = df["is_daylight"].to_numpy(dtype=float) > 0.5
        else:
            day = yt > 0.0
        res["daylight_only"] = compute_interval_metrics(yt[day], lo[day], mid[day], hi[day])
        res["nighttime"] = compute_interval_metrics(yt[~day], lo[~day], mid[~day], hi[~day])
        day_pos = yt[day & (yt > 1.0)]
        if len(day_pos) >= 20:
            p90_thr = float(np.quantile(day_pos, 0.90))
            ext = day & (yt >= p90_thr)
            res["extreme_p90_daylight"] = compute_interval_metrics(yt[ext], lo[ext], mid[ext], hi[ext])
    elif tid == "battery_soh_rw":
        res["soh_healthy_ge_90"] = compute_interval_metrics(yt[yt >= 90], lo[yt >= 90], mid[yt >= 90], hi[yt >= 90])
        res["soh_degraded_lt_80"] = compute_interval_metrics(yt[yt < 80], lo[yt < 80], mid[yt < 80], hi[yt < 80])
    elif len(yt) >= 20:
        p90_thr = float(np.quantile(yt, 0.90))
        ext = yt >= p90_thr
        res["extreme_p90"] = compute_interval_metrics(yt[ext], lo[ext], mid[ext], hi[ext])

    if {"is_monsoon_season", "is_summer_season"} <= set(df.columns):
        monsoon = df["is_monsoon_season"].to_numpy(dtype=float) > 0.5
        summer = (df["is_summer_season"].to_numpy(dtype=float) > 0.5) & (~monsoon)
        if np.any(monsoon):
            res["season_monsoon"] = compute_interval_metrics(yt[monsoon], lo[monsoon], mid[monsoon], hi[monsoon])
        if np.any(summer):
            res["season_summer"] = compute_interval_metrics(yt[summer], lo[summer], mid[summer], hi[summer])

    return res
