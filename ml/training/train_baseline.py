"""M4 Baseline Machine Learning training & evaluation runner across all active regression tasks."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.common.config_loader import ensure_ml_artifact_dirs, load_all_task_contracts, load_ml_config
from ml.common.logging import get_ml_logger
from ml.common.reproducibility import collect_runtime_provenance, set_global_seed
from ml.common.schemas import MLConfig, TaskContract
from ml.data_access.modelready_reader import load_task_splits
from ml.evaluation.metrics import compute_regression_metrics
from ml.evaluation.subgroup_metrics import compute_task_subgroups
from ml.features import build_task_features
from ml.models.baselines import (
    LagNaiveRegressor,
    TASK_BASELINE_LAG_MAP,
    TargetMedianBaseline,
    select_best_ridge,
)

LOGGER = get_ml_logger("ml.training.train_baseline")

REGRESSION_TASK_BOUNDS: dict[str, dict[str, Any]] = {
    "demand_daily_energy_mu": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
    "demand_daily_peak_mw": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
    "demand_grid_sentinel_hourly": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
    "demand_nldc_hourly": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
    "solar_generation_hourly": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": "solar_elevation_deg"},
    "wind_generation_hourly": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
    "battery_soh_rw": {"clip_lower": 0.0, "clip_upper": 105.0, "night_zero_feature": None},
    "feeder_godishala_hourly": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
    "feeder_ceew_bareilly": {"clip_lower": 0.0, "clip_upper": None, "night_zero_feature": None},
}


def _evaluate_model_on_splits(
    model_name: str,
    model,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    contract: TaskContract,
    *,
    daylight_p90_thr: float | None,
    fit_seconds: float,
    extra: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame]:
    y_val = pd.to_numeric(val_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
    y_test = pd.to_numeric(test_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

    t0 = time.perf_counter()
    val_pred = np.asarray(model.predict(val_df), dtype=float)
    test_pred = np.asarray(model.predict(test_df), dtype=float)
    infer_ms_per_1k = (time.perf_counter() - t0) * 1000.0 / max((len(val_df) + len(test_df)) / 1000.0, 1e-6)

    val_metrics = compute_regression_metrics(y_val, val_pred)
    test_subgroups = compute_task_subgroups(
        test_df, y_test, test_pred, contract, daylight_p90_threshold=daylight_p90_thr
    )
    record: dict[str, Any] = {
        "model": model_name,
        "fit_seconds": round(fit_seconds, 4),
        "infer_ms_per_1k": round(infer_ms_per_1k, 4),
        "val_metrics": val_metrics,
        "test_metrics": test_subgroups["overall"],
        "test_subgroups": test_subgroups,
    }
    if extra:
        record.update(extra)

    ts_col = contract.timestamp_column
    val_out = pd.DataFrame({
        "split": "val",
        "timestamp": val_df[ts_col].to_numpy() if ts_col and ts_col in val_df.columns else np.arange(len(val_df)),
        "y_true": y_val,
        "y_pred": val_pred,
        "residual": y_pred_minus_true(val_pred, y_val),
    })
    test_out = pd.DataFrame({
        "split": "test",
        "timestamp": test_df[ts_col].to_numpy() if ts_col and ts_col in test_df.columns else np.arange(len(test_df)),
        "y_true": y_test,
        "y_pred": test_pred,
        "residual": y_pred_minus_true(test_pred, y_test),
    })
    return record, val_out, test_out


def y_pred_minus_true(y_pred: np.ndarray, y_true: np.ndarray) -> np.ndarray:
    return y_pred - y_true


def _derive_renewable_baseline(
    cfg: MLConfig,
    contracts: dict[str, TaskContract],
    solar_preds: dict[str, pd.DataFrame],
    wind_preds: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    """Compute derived ``renewable_total_mw = pred_solar + pred_wind`` for baselines."""
    ren_contract = contracts["renewable_derived_hourly"]
    _, ren_val_df, ren_test_df = load_task_splits(cfg, ren_contract)

    # Actual reference comes from renewable_total_mw in ModelReady derived split
    models_out: list[dict[str, Any]] = []
    for model_key in ("persistence", "seasonal_naive", "ridge_base", "ridge_m3"):
        if model_key not in solar_preds or model_key not in wind_preds:
            continue
        s_test = solar_preds[model_key][["timestamp", "y_pred"]].rename(columns={"y_pred": "solar_pred"})
        w_test = wind_preds[model_key][["timestamp", "y_pred"]].rename(columns={"y_pred": "wind_pred"})
        s_val = solar_preds[f"{model_key}_val"][["timestamp", "y_pred"]].rename(columns={"y_pred": "solar_pred"})
        w_val = wind_preds[f"{model_key}_val"][["timestamp", "y_pred"]].rename(columns={"y_pred": "wind_pred"})

        s_test["timestamp"] = pd.to_datetime(s_test["timestamp"])
        w_test["timestamp"] = pd.to_datetime(w_test["timestamp"])
        s_val["timestamp"] = pd.to_datetime(s_val["timestamp"])
        w_val["timestamp"] = pd.to_datetime(w_val["timestamp"])

        merged_val = ren_val_df.merge(s_val, left_on="timestamp_hour", right_on="timestamp", how="inner").merge(
            w_val, on="timestamp", how="inner"
        )
        merged_test = ren_test_df.merge(s_test, left_on="timestamp_hour", right_on="timestamp", how="inner").merge(
            w_test, on="timestamp", how="inner"
        )
        val_pred = merged_val["solar_pred"].to_numpy(dtype=float) + merged_val["wind_pred"].to_numpy(dtype=float)
        test_pred = merged_test["solar_pred"].to_numpy(dtype=float) + merged_test["wind_pred"].to_numpy(dtype=float)

        val_m = compute_regression_metrics(merged_val["renewable_total_mw"], val_pred)
        test_sub = compute_task_subgroups(
            merged_test, merged_test["renewable_total_mw"], test_pred, ren_contract
        )
        models_out.append({
            "model": model_key,
            "val_metrics": val_m,
            "test_metrics": test_sub["overall"],
            "test_subgroups": test_sub,
            "aligned_val_rows": int(len(merged_val)),
            "aligned_test_rows": int(len(merged_test)),
        })

    out_payload = {
        "task_id": ren_contract.task_id,
        "task_name": ren_contract.task_name,
        "derivation": "predicted_solar_mw + predicted_wind_mw",
        "models": models_out,
    }
    out_path = cfg.metrics_dir / "baseline" / f"{ren_contract.task_id}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_payload, indent=2), encoding="utf-8")
    return out_payload


def run_m4_baselines(cfg: MLConfig | None = None) -> dict[str, Any]:
    """Execute M4 baselines across all 9 base regression tasks + derived renewable sum."""
    cfg = cfg or load_ml_config()
    set_global_seed(cfg.random_seed)
    ensure_ml_artifact_dirs(cfg)
    (cfg.metrics_dir / "baseline").mkdir(parents=True, exist_ok=True)
    (cfg.predictions_dir / "baseline").mkdir(parents=True, exist_ok=True)

    contracts = load_all_task_contracts(cfg)
    summary: dict[str, Any] = {
        "stage": "M4_BASELINES",
        "provenance": collect_runtime_provenance(cfg.project_root),
        "tasks": {},
    }

    solar_preds_cache: dict[str, pd.DataFrame] = {}
    wind_preds_cache: dict[str, pd.DataFrame] = {}

    for tid in REGRESSION_TASK_BOUNDS:
        contract = contracts[tid]
        LOGGER.info("Running M4 baselines for task=%s", tid)
        train_raw, val_raw, test_raw = load_task_splits(cfg, contract)

        # Build M3 engineered frames (also preserves all contract.approved_features)
        train_df, m3_cols, _ = build_task_features(train_raw, contract, include_engineered=True)
        val_df, _, _ = build_task_features(val_raw, contract, include_engineered=True)
        test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)
        base_cols = list(contract.approved_features)

        y_train = pd.to_numeric(train_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

        daylight_p90_thr = None
        if tid == "solar_generation_hourly":
            day_mask_tr = train_df["is_astronomic_daylight"].to_numpy(dtype=float) > 0.5
            day_pos_tr = y_train[day_mask_tr & (y_train > 1.0)]
            if len(day_pos_tr) >= 20:
                daylight_p90_thr = float(np.quantile(day_pos_tr, 0.90))

        bounds = REGRESSION_TASK_BOUNDS[tid]
        task_records: list[dict[str, Any]] = []
        lag_spec = TASK_BASELINE_LAG_MAP[tid]

        # 1. Persistence / TargetMean
        if lag_spec["persistence"] is not None:
            t0 = time.perf_counter()
            pers = LagNaiveRegressor(lag_spec["persistence"], clip_lower=bounds["clip_lower"]).fit(train_df, y_train)
            rec, v_df, t_df = _evaluate_model_on_splits(
                "persistence", pers, val_df, test_df, contract,
                daylight_p90_thr=daylight_p90_thr, fit_seconds=time.perf_counter() - t0,
                extra={"lag_column": lag_spec["persistence"]},
            )
            task_records.append(rec)
            if tid == "solar_generation_hourly":
                solar_preds_cache["persistence"] = t_df
                solar_preds_cache["persistence_val"] = v_df
            elif tid == "wind_generation_hourly":
                wind_preds_cache["persistence"] = t_df
                wind_preds_cache["persistence_val"] = v_df
        else:
            t0 = time.perf_counter()
            mean_base = TargetMedianBaseline(strategy="mean").fit(train_df, y_train)
            rec, _, _ = _evaluate_model_on_splits(
                "train_mean_dummy", mean_base, val_df, test_df, contract,
                daylight_p90_thr=daylight_p90_thr, fit_seconds=time.perf_counter() - t0,
            )
            task_records.append(rec)

        # 2. Seasonal Naive
        if lag_spec["seasonal_naive"] is not None:
            t0 = time.perf_counter()
            snaive = LagNaiveRegressor(lag_spec["seasonal_naive"], clip_lower=bounds["clip_lower"]).fit(train_df, y_train)
            rec, v_df, t_df = _evaluate_model_on_splits(
                "seasonal_naive", snaive, val_df, test_df, contract,
                daylight_p90_thr=daylight_p90_thr, fit_seconds=time.perf_counter() - t0,
                extra={"lag_column": lag_spec["seasonal_naive"]},
            )
            task_records.append(rec)
            if tid == "solar_generation_hourly":
                solar_preds_cache["seasonal_naive"] = t_df
                solar_preds_cache["seasonal_naive_val"] = v_df
            elif tid == "wind_generation_hourly":
                wind_preds_cache["seasonal_naive"] = t_df
                wind_preds_cache["seasonal_naive_val"] = v_df

        # 3. Ridge on base contract features
        t0 = time.perf_counter()
        ridge_base, alpha_base, _ = select_best_ridge(
            train_df, val_df, base_cols, contract.target_column,
            clip_lower=bounds["clip_lower"],
            clip_upper=bounds["clip_upper"],
            night_zero_feature="is_daylight" if tid == "solar_generation_hourly" else None,
            random_state=cfg.random_seed,
        )
        fit_s_base = time.perf_counter() - t0
        rec_rb, v_rb, t_rb = _evaluate_model_on_splits(
            "ridge_base", ridge_base, val_df, test_df, contract,
            daylight_p90_thr=daylight_p90_thr, fit_seconds=fit_s_base,
            extra={"alpha": alpha_base, "n_features": len(base_cols)},
        )
        task_records.append(rec_rb)

        # 4. Ridge on M3 engineered features
        t0 = time.perf_counter()
        ridge_m3, alpha_m3, _ = select_best_ridge(
            train_df, val_df, m3_cols, contract.target_column,
            clip_lower=bounds["clip_lower"],
            clip_upper=bounds["clip_upper"],
            night_zero_feature=bounds["night_zero_feature"],
            random_state=cfg.random_seed,
        )
        fit_s_m3 = time.perf_counter() - t0
        rec_rm3, v_rm3, t_rm3 = _evaluate_model_on_splits(
            "ridge_m3", ridge_m3, val_df, test_df, contract,
            daylight_p90_thr=daylight_p90_thr, fit_seconds=fit_s_m3,
            extra={"alpha": alpha_m3, "n_features": len(m3_cols)},
        )
        task_records.append(rec_rm3)

        if tid == "solar_generation_hourly":
            solar_preds_cache["ridge_base"] = t_rb
            solar_preds_cache["ridge_base_val"] = v_rb
            solar_preds_cache["ridge_m3"] = t_rm3
            solar_preds_cache["ridge_m3_val"] = v_rm3
        elif tid == "wind_generation_hourly":
            wind_preds_cache["ridge_base"] = t_rb
            wind_preds_cache["ridge_base_val"] = v_rb
            wind_preds_cache["ridge_m3"] = t_rm3
            wind_preds_cache["ridge_m3_val"] = v_rm3

        # Save test predictions for Ridge M3 & base
        pred_out = pd.concat([v_rm3.assign(model="ridge_m3"), t_rm3.assign(model="ridge_m3")], ignore_index=True)
        pred_out.to_parquet(cfg.predictions_dir / "baseline" / f"{tid}_ridge_m3.parquet", index=False)

        best_val_rec = min(task_records, key=lambda r: r["val_metrics"]["rmse"] or float("inf"))
        task_payload = {
            "task_id": tid,
            "target": contract.target_column,
            "units": contract.units,
            "daylight_p90_train_threshold": daylight_p90_thr,
            "best_val_baseline_model": best_val_rec["model"],
            "models": task_records,
        }
        (cfg.metrics_dir / "baseline" / f"{tid}.json").write_text(
            json.dumps(task_payload, indent=2), encoding="utf-8"
        )
        summary["tasks"][tid] = task_payload

    # Derived renewable sum baseline
    summary["tasks"]["renewable_derived_hourly"] = _derive_renewable_baseline(
        cfg, contracts, solar_preds_cache, wind_preds_cache
    )
    (cfg.reports_dir / "m4_baseline_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    LOGGER.info("M4 baseline suite complete.")
    return summary


if __name__ == "__main__":
    out = run_m4_baselines()
    for tid, payload in out["tasks"].items():
        print(f"\n=== {tid} ===")
        for m in payload["models"]:
            tm = m["test_metrics"]
            vm = m["val_metrics"]
            print(f"  {m['model']:18s} | VAL RMSE={vm['rmse']} R2={vm['r2']} | TEST MAE={tm['mae']} RMSE={tm['rmse']} R2={tm['r2']}")
