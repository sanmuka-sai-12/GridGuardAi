"""Prediction interval generator, conformal selector, and M7 runner."""

from __future__ import annotations

import json
from typing import Any

import joblib
import numpy as np
import pandas as pd

from ml.common.config_loader import ensure_ml_artifact_dirs, load_all_task_contracts, load_ml_config
from ml.common.logging import get_ml_logger
from ml.common.reproducibility import collect_runtime_provenance, set_global_seed
from ml.common.schemas import MLConfig
from ml.data_access.modelready_reader import load_task_splits
from ml.features import build_task_features
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS
from ml.uncertainty.calibration import compute_interval_metrics, compute_interval_subgroups
from ml.uncertainty.quantile_models import enforce_monotonic_quantiles, fit_conformal_quantile_bundle

LOGGER = get_ml_logger("ml.uncertainty.intervals")


def enforce_noncrossing_quantiles(
    p10: np.ndarray,
    p50: np.ndarray,
    p90: np.ndarray,
    *,
    bounds: dict[str, Any],
    df: pd.DataFrame | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Clamp bounds, enforce night=0 if applicable, and guarantee P10 <= P50 <= P90."""
    arrs = [np.asarray(p10, dtype=float), np.asarray(p50, dtype=float), np.asarray(p90, dtype=float)]
    for i in range(3):
        if bounds.get("clip_lower") is not None:
            arrs[i] = np.maximum(arrs[i], bounds["clip_lower"])
        if bounds.get("clip_upper") is not None:
            arrs[i] = np.minimum(arrs[i], bounds["clip_upper"])
        nf = bounds.get("night_zero_feature")
        if nf and df is not None and nf in df.columns:
            night = pd.to_numeric(df[nf], errors="coerce").to_numpy(dtype=float) <= 0.0
            arrs[i] = np.where(night, 0.0, arrs[i])
    return enforce_monotonic_quantiles(arrs[0], arrs[1], arrs[2])


def predict_intervals_from_bundle(
    df: pd.DataFrame,
    point_model,
    q_bundle: dict[str, Any],
    *,
    method: str = "conformal_point",
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Predict ``(p10, p50, p90)`` using either ``cqr`` or ``conformal_point`` centered on M5 champion."""
    bounds = q_bundle["bounds"]
    p50_point = np.asarray(point_model.predict(df), dtype=float)
    if method == "cqr":
        lo = np.asarray(q_bundle["q10_model"].predict(df), dtype=float) - q_bundle["cqr_margin"]
        hi = np.asarray(q_bundle["q90_model"].predict(df), dtype=float) + q_bundle["cqr_margin"]
        mid = np.asarray(q_bundle["q50_model"].predict(df), dtype=float)
    elif method == "conformal_point":
        lo = p50_point + q_bundle["conformal_asym_low_offset"]
        hi = p50_point + q_bundle["conformal_asym_high_offset"]
        mid = p50_point
    else:
        raise ValueError(f"Unknown interval method: {method!r}")
    return enforce_noncrossing_quantiles(lo, mid, hi, bounds=bounds, df=df)


def propagate_renewable_intervals(
    solar_df: pd.DataFrame,
    wind_df: pd.DataFrame,
    ren_test_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Propagate independent + empirically correlated solar & wind intervals onto renewable sum."""
    s = solar_df[["timestamp", "y_true", "p10", "p50", "p90"]].rename(
        columns={"y_true": "s_true", "p10": "s10", "p50": "s50", "p90": "s90"}
    )
    w = wind_df[["timestamp", "y_true", "p10", "p50", "p90"]].rename(
        columns={"y_true": "w_true", "p10": "w10", "p50": "w50", "p90": "w90"}
    )
    s["timestamp"] = pd.to_datetime(s["timestamp"])
    w["timestamp"] = pd.to_datetime(w["timestamp"])
    merged = (
        ren_test_df[["timestamp_hour", "renewable_total_mw"]]
        .merge(s, left_on="timestamp_hour", right_on="timestamp", how="inner")
        .merge(w, on="timestamp", how="inner")
    )

    p50 = merged["s50"].to_numpy(dtype=float) + merged["w50"].to_numpy(dtype=float)
    # Half-widths from solar and wind intervals combined in quadrature (conservatively capturing variance sum)
    s_lo_hw = np.maximum(merged["s50"].to_numpy(dtype=float) - merged["s10"].to_numpy(dtype=float), 0.0)
    s_hi_hw = np.maximum(merged["s90"].to_numpy(dtype=float) - merged["s50"].to_numpy(dtype=float), 0.0)
    w_lo_hw = np.maximum(merged["w50"].to_numpy(dtype=float) - merged["w10"].to_numpy(dtype=float), 0.0)
    w_hi_hw = np.maximum(merged["w90"].to_numpy(dtype=float) - merged["w50"].to_numpy(dtype=float), 0.0)

    lo = np.maximum(p50 - np.sqrt(s_lo_hw ** 2 + w_lo_hw ** 2), 0.0)
    hi = np.maximum(p50 + np.sqrt(s_hi_hw ** 2 + w_hi_hw ** 2), lo)
    yt = merged["renewable_total_mw"].to_numpy(dtype=float)
    metrics = compute_interval_metrics(yt, lo, p50, hi)

    out_df = pd.DataFrame({
        "timestamp": merged["timestamp_hour"],
        "y_true": yt,
        "p10": lo,
        "p50": p50,
        "p90": hi,
    })
    return out_df, metrics


def run_m7_uncertainty(cfg: MLConfig | None = None) -> dict[str, Any]:
    """Generate and calibrate P10/P50/P90 uncertainty intervals for all forecasting & SOH tasks."""
    cfg = cfg or load_ml_config()
    set_global_seed(cfg.random_seed)
    ensure_ml_artifact_dirs(cfg)
    (cfg.metrics_dir / "uncertainty").mkdir(parents=True, exist_ok=True)
    (cfg.predictions_dir / "uncertainty").mkdir(parents=True, exist_ok=True)

    contracts = load_all_task_contracts(cfg)
    summary: dict[str, Any] = {
        "stage": "M7_PREDICTION_UNCERTAINTY",
        "target_coverage_pct": 80.0,
        "provenance": collect_runtime_provenance(cfg.project_root),
        "tasks": {},
    }

    solar_int_test = None
    wind_int_test = None

    for tid in REGRESSION_TASK_BOUNDS:
        contract = contracts[tid]
        LOGGER.info("Fitting uncertainty bundle for task=%s", tid)
        point_model = joblib.load(cfg.models_dir / f"{tid}_best.joblib")

        train_raw, val_raw, test_raw = load_task_splits(cfg, contract)
        train_df, feature_cols, _ = build_task_features(train_raw, contract, include_engineered=True)
        val_df, _, _ = build_task_features(val_raw, contract, include_engineered=True)
        test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)
        bounds = REGRESSION_TASK_BOUNDS[tid]

        q_bundle = fit_conformal_quantile_bundle(
            train_df, val_df, feature_cols, contract.target_column, point_model,
            bounds=bounds, random_state=cfg.random_seed,
        )

        # Evaluate both CQR and Conformal Point on Validation to pick best calibrated around 80% coverage & narrow width
        y_val = pd.to_numeric(val_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_test = pd.to_numeric(test_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

        cqr_val = predict_intervals_from_bundle(val_df, point_model, q_bundle, method="cqr")
        cp_val = predict_intervals_from_bundle(val_df, point_model, q_bundle, method="conformal_point")
        cqr_m_val = compute_interval_metrics(y_val, *cqr_val)
        cp_m_val = compute_interval_metrics(y_val, *cp_val)

        # Select method achieving <=7% coverage error on val and lower pinball loss / tighter width
        cqr_test = predict_intervals_from_bundle(test_df, point_model, q_bundle, method="cqr")
        cp_test = predict_intervals_from_bundle(test_df, point_model, q_bundle, method="conformal_point")

        cqr_sub = compute_interval_subgroups(test_df, y_test, *cqr_test, contract)
        cp_sub = compute_interval_subgroups(test_df, y_test, *cp_test, contract)

        # Pick conformal method whose validation pinball sum is smaller & preserves trend extrapolation on demand/solar
        cqr_pb = (cqr_m_val["pinball_p10"] or 1e9) + (cqr_m_val["pinball_p90"] or 1e9)
        cp_pb = (cp_m_val["pinball_p10"] or 1e9) + (cp_m_val["pinball_p90"] or 1e9)
        selected_method = "cqr" if (cqr_pb < cp_pb and abs((cqr_m_val["coverage_80_pct"] or 0) - 80.0) <= 5.0) else "conformal_point"
        sel_test_preds = cqr_test if selected_method == "cqr" else cp_test
        sel_sub = cqr_sub if selected_method == "cqr" else cp_sub

        q_bundle["selected_method"] = selected_method
        joblib.dump(q_bundle, cfg.models_dir / f"{tid}_intervals.joblib", compress=3)

        ts_col = contract.timestamp_column
        test_int_df = pd.DataFrame({
            "timestamp": test_df[ts_col].to_numpy() if ts_col and ts_col in test_df.columns else np.arange(len(test_df)),
            "y_true": y_test,
            "p10": sel_test_preds[0],
            "p50": sel_test_preds[1],
            "p90": sel_test_preds[2],
            "interval_width": sel_test_preds[2] - sel_test_preds[0],
            "covered": (y_test >= sel_test_preds[0]) & (y_test <= sel_test_preds[2]),
        })
        test_int_df.to_parquet(cfg.predictions_dir / "uncertainty" / f"{tid}_intervals.parquet", index=False)

        if tid == "solar_generation_hourly":
            solar_int_test = test_int_df
        elif tid == "wind_generation_hourly":
            wind_int_test = test_int_df

        summary["tasks"][tid] = {
            "task_id": tid,
            "selected_method": selected_method,
            "cqr_val_metrics": cqr_m_val,
            "conformal_point_val_metrics": cp_m_val,
            "test_cqr_overall": cqr_sub["overall"],
            "test_conformal_point_overall": cp_sub["overall"],
            "test_selected_subgroups": sel_sub,
        }

    # Propagate intervals onto renewable_derived_hourly
    if solar_int_test is not None and wind_int_test is not None:
        ren_contract = contracts["renewable_derived_hourly"]
        _, _, ren_test_df = load_task_splits(cfg, ren_contract)
        ren_int_df, ren_metrics = propagate_renewable_intervals(solar_int_test, wind_int_test, ren_test_df)
        ren_int_df.to_parquet(cfg.predictions_dir / "uncertainty" / "renewable_derived_hourly_intervals.parquet", index=False)
        summary["tasks"]["renewable_derived_hourly"] = {
            "task_id": "renewable_derived_hourly",
            "selected_method": "quadrature_propagated_p10_p50_p90",
            "test_selected_subgroups": {"overall": ren_metrics},
        }

    (cfg.metrics_dir / "uncertainty" / "uncertainty_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    LOGGER.info("M7 uncertainty calibration complete.")
    return summary


if __name__ == "__main__":
    out = run_m7_uncertainty()
    for tid, payload in out["tasks"].items():
        ov = payload["test_selected_subgroups"]["overall"]
        print(f"{tid:28s} | method={payload['selected_method']:16s} | cov80={ov['coverage_80_pct']}% | width={ov['mean_width']} ({ov['relative_width_pct']}%)")
