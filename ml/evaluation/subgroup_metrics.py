"""Domain-specific subgroup evaluation across solar, wind, demand, feeder, and SOH tasks."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.common.schemas import TaskContract
from ml.evaluation.metrics import compute_regression_metrics


def _eval_mask(
    mask: np.ndarray | pd.Series,
    yt: np.ndarray,
    yp: np.ndarray,
) -> dict[str, float | int | None]:
    m = np.asarray(mask, dtype=bool)
    return compute_regression_metrics(yt[m], yp[m])


def compute_task_subgroups(
    df: pd.DataFrame,
    y_true,
    y_pred,
    contract: TaskContract,
    *,
    daylight_p90_threshold: float | None = None,
) -> dict[str, dict[str, float | int | None]]:
    """Evaluate regime, seasonal, and extreme subgroups tailored to ``contract.task_id``."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    results: dict[str, dict[str, float | int | None]] = {
        "overall": compute_regression_metrics(yt, yp),
    }
    tid = contract.task_id

    if tid == "solar_generation_hourly":
        if "is_astronomic_daylight" in df.columns:
            day_mask = df["is_astronomic_daylight"].to_numpy(dtype=float) > 0.5
        elif "is_daylight" in df.columns:
            day_mask = df["is_daylight"].to_numpy(dtype=float) > 0.5
        else:
            day_mask = yt > 0.0
        night_mask = ~day_mask
        results["daylight_only"] = _eval_mask(day_mask, yt, yp)
        night_metrics = _eval_mask(night_mask, yt, yp)
        if np.any(night_mask):
            night_metrics["night_positive_pred_pct"] = round(
                float(np.mean(yp[night_mask] > 1.0) * 100.0), 4
            )
            night_metrics["night_mean_actual"] = round(float(np.mean(yt[night_mask])), 4)
        results["nighttime"] = night_metrics

        day_pos = yt[day_mask & (yt > 1.0)]
        if len(day_pos) >= 20:
            med_day = float(np.median(day_pos))
            p90_thr = float(daylight_p90_threshold) if daylight_p90_threshold is not None else float(np.quantile(day_pos, 0.90))
            results["low_gen_daylight"] = _eval_mask(day_mask & (yt > 0.0) & (yt <= med_day), yt, yp)
            results["high_gen_daylight"] = _eval_mask(day_mask & (yt > med_day), yt, yp)
            results["extreme_p90_daylight"] = _eval_mask(day_mask & (yt >= p90_thr), yt, yp)

    elif tid == "wind_generation_hourly" and "wind_speed_lag_1h" in df.columns:
        ws = pd.to_numeric(df["wind_speed_lag_1h"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        results["wind_low_lt_4ms"] = _eval_mask(ws < 4.0, yt, yp)
        results["wind_mid_4_to_8ms"] = _eval_mask((ws >= 4.0) & (ws < 8.0), yt, yp)
        results["wind_high_ge_8ms"] = _eval_mask(ws >= 8.0, yt, yp)
        if np.any(yt > 0):
            p90 = float(np.quantile(yt, 0.90))
            results["extreme_p90"] = _eval_mask(yt >= p90, yt, yp)

    elif tid == "battery_soh_rw":
        results["soh_healthy_ge_90"] = _eval_mask(yt >= 90.0, yt, yp)
        results["soh_moderate_80_90"] = _eval_mask((yt >= 80.0) & (yt < 90.0), yt, yp)
        results["soh_degraded_lt_80"] = _eval_mask(yt < 80.0, yt, yp)
        if "event_type_discharge" in df.columns:
            dis = df["event_type_discharge"].to_numpy(dtype=float) > 0.5
            results["discharge_events"] = _eval_mask(dis, yt, yp)
            results["charge_events"] = _eval_mask(~dis, yt, yp)

    elif tid.startswith("demand_") or tid.startswith("feeder_") or tid == "renewable_derived_hourly":
        if "hour" in df.columns:
            hr = pd.to_numeric(df["hour"], errors="coerce").fillna(-1).to_numpy(dtype=float)
            peak = ((hr >= 18) & (hr <= 22)) | ((hr >= 8) & (hr <= 11))
            results["peak_hours"] = _eval_mask(peak, yt, yp)
            results["offpeak_hours"] = _eval_mask(~peak, yt, yp)
        if "is_weekend" in df.columns:
            wknd = df["is_weekend"].to_numpy(dtype=float) > 0.5
            results["weekend"] = _eval_mask(wknd, yt, yp)
            results["weekday"] = _eval_mask(~wknd, yt, yp)
        if len(yt) >= 20:
            p90 = float(np.quantile(yt, 0.90))
            results["extreme_p90"] = _eval_mask(yt >= p90, yt, yp)

    # Seasonal breakdown where season flags exist
    if {"is_monsoon_season", "is_summer_season"} <= set(df.columns):
        monsoon = df["is_monsoon_season"].to_numpy(dtype=float) > 0.5
        summer = (df["is_summer_season"].to_numpy(dtype=float) > 0.5) & (~monsoon)
        other = (~monsoon) & (~summer)
        if np.any(monsoon):
            results["season_monsoon"] = _eval_mask(monsoon, yt, yp)
        if np.any(summer):
            results["season_summer"] = _eval_mask(summer, yt, yp)
        if np.any(other):
            results["season_other"] = _eval_mask(other, yt, yp)

    return results
