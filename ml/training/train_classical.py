"""M5 Advanced Classical ML training, validation selection, and evaluation runner."""

from __future__ import annotations

import json
import time
from typing import Any

import joblib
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
from ml.training.hyperparameter_search import CATBOOST_TASKS, tune_family_on_validation
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS

LOGGER = get_ml_logger("ml.training.train_classical")


def _derive_renewable_advanced(
    cfg: MLConfig,
    contracts: dict[str, TaskContract],
    solar_best_val: pd.DataFrame,
    solar_best_test: pd.DataFrame,
    solar_model_name: str,
    wind_best_val: pd.DataFrame,
    wind_best_test: pd.DataFrame,
    wind_model_name: str,
) -> dict[str, Any]:
    """Derive ``renewable_total_mw = pred_solar_best + pred_wind_best`` on aligned hours."""
    ren_contract = contracts["renewable_derived_hourly"]
    _, ren_val_df, ren_test_df = load_task_splits(cfg, ren_contract)

    def _align_and_sum(ref_df: pd.DataFrame, s_df: pd.DataFrame, w_df: pd.DataFrame):
        s_clean = s_df[["timestamp", "y_pred"]].rename(columns={"y_pred": "solar_pred"}).copy()
        w_clean = w_df[["timestamp", "y_pred"]].rename(columns={"y_pred": "wind_pred"}).copy()
        s_clean["timestamp"] = pd.to_datetime(s_clean["timestamp"])
        w_clean["timestamp"] = pd.to_datetime(w_clean["timestamp"])
        merged = (
            ref_df.merge(s_clean, left_on="timestamp_hour", right_on="timestamp", how="inner")
            .merge(w_clean, on="timestamp", how="inner")
        )
        y_pred = merged["solar_pred"].to_numpy(dtype=float) + merged["wind_pred"].to_numpy(dtype=float)
        return merged, y_pred

    m_val, val_pred = _align_and_sum(ren_val_df, solar_best_val, wind_best_val)
    m_test, test_pred = _align_and_sum(ren_test_df, solar_best_test, wind_best_test)

    val_metrics = compute_regression_metrics(m_val["renewable_total_mw"], val_pred)
    test_subgroups = compute_task_subgroups(m_test, m_test["renewable_total_mw"], test_pred, ren_contract)

    pred_out = pd.DataFrame({
        "timestamp_hour": m_test["timestamp_hour"],
        "y_true": m_test["renewable_total_mw"],
        "y_pred": test_pred,
        "solar_pred": m_test["solar_pred"],
        "wind_pred": m_test["wind_pred"],
        "residual": test_pred - m_test["renewable_total_mw"].to_numpy(dtype=float),
    })
    pred_out.to_parquet(cfg.predictions_dir / "advanced" / f"{ren_contract.task_id}_best.parquet", index=False)

    payload = {
        "task_id": ren_contract.task_id,
        "target": ren_contract.target_column,
        "units": ren_contract.units,
        "selected_model": f"derived({solar_model_name} + {wind_model_name})",
        "aligned_val_rows": int(len(m_val)),
        "aligned_test_rows": int(len(m_test)),
        "val_metrics": val_metrics,
        "test_metrics": test_subgroups["overall"],
        "test_subgroups": test_subgroups,
    }
    (cfg.metrics_dir / "advanced" / f"{ren_contract.task_id}.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    return payload


def run_m5_advanced(cfg: MLConfig | None = None) -> dict[str, Any]:
    """Train, tune (Val-only), compare, and package M5 classical ML models across all tasks."""
    cfg = cfg or load_ml_config()
    set_global_seed(cfg.random_seed)
    ensure_ml_artifact_dirs(cfg)
    (cfg.metrics_dir / "advanced").mkdir(parents=True, exist_ok=True)
    (cfg.predictions_dir / "advanced").mkdir(parents=True, exist_ok=True)

    contracts = load_all_task_contracts(cfg)
    summary: dict[str, Any] = {
        "stage": "M5_ADVANCED_CLASSICAL_ML",
        "provenance": collect_runtime_provenance(cfg.project_root),
        "tasks": {},
    }

    solar_best: tuple[str, pd.DataFrame, pd.DataFrame] | None = None
    wind_best: tuple[str, pd.DataFrame, pd.DataFrame] | None = None

    for tid in REGRESSION_TASK_BOUNDS:
        contract = contracts[tid]
        LOGGER.info("Running M5 advanced ML comparison for task=%s", tid)
        train_raw, val_raw, test_raw = load_task_splits(cfg, contract)
        train_df, feature_cols, _ = build_task_features(train_raw, contract, include_engineered=True)
        val_df, _, _ = build_task_features(val_raw, contract, include_engineered=True)
        test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)

        y_train = pd.to_numeric(train_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_val = pd.to_numeric(val_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_test = pd.to_numeric(test_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

        daylight_p90_thr = None
        if tid == "solar_generation_hourly":
            day_mask_tr = train_df["is_astronomic_daylight"].to_numpy(dtype=float) > 0.5
            day_pos_tr = y_train[day_mask_tr & (y_train > 1.0)]
            if len(day_pos_tr) >= 20:
                daylight_p90_thr = float(np.quantile(day_pos_tr, 0.90))

        families = ["ridge_m3", "random_forest", "hist_gbm", "xgboost", "lightgbm"]
        if tid in CATBOOST_TASKS:
            families.append("catboost")
        # Include hybrid residual-boosted linear learner on forecasting tasks (not stationary SOH)
        if tid != "battery_soh_rw":
            families.append("residual_linear_lgbm")

        bounds = REGRESSION_TASK_BOUNDS[tid]
        records: list[dict[str, Any]] = []
        fitted_models: dict[str, tuple[Any, pd.DataFrame, pd.DataFrame, float]] = {}

        for fam in families:
            t0 = time.perf_counter()
            model, best_params, val_m = tune_family_on_validation(
                fam,
                tid,
                train_df,
                val_df,
                feature_cols,
                contract.target_column,
                bounds=bounds,
                n_jobs=cfg.n_jobs,
                random_state=cfg.random_seed,
            )
            tune_fit_s = time.perf_counter() - t0

            t1 = time.perf_counter()
            val_pred = np.asarray(model.predict(val_df), dtype=float)
            test_pred = np.asarray(model.predict(test_df), dtype=float)
            infer_ms_1k = (time.perf_counter() - t1) * 1000.0 / max((len(val_df) + len(test_df)) / 1000.0, 1e-6)

            test_subgroups = compute_task_subgroups(
                test_df, y_test, test_pred, contract, daylight_p90_threshold=daylight_p90_thr
            )
            records.append({
                "model": fam,
                "best_params": best_params,
                "n_features": len(feature_cols),
                "tune_fit_seconds": round(tune_fit_s, 4),
                "infer_ms_per_1k": round(infer_ms_1k, 4),
                "val_metrics": val_m,
                "test_metrics": test_subgroups["overall"],
                "test_subgroups": test_subgroups,
            })

            ts_col = contract.timestamp_column
            v_out = pd.DataFrame({
                "split": "val",
                "timestamp": val_df[ts_col].to_numpy() if ts_col and ts_col in val_df.columns else np.arange(len(val_df)),
                "y_true": y_val,
                "y_pred": val_pred,
                "residual": val_pred - y_val,
            })
            t_out = pd.DataFrame({
                "split": "test",
                "timestamp": test_df[ts_col].to_numpy() if ts_col and ts_col in test_df.columns else np.arange(len(test_df)),
                "y_true": y_test,
                "y_pred": test_pred,
                "residual": test_pred - y_test,
            })
            val_rmse = float(val_m["rmse"]) if val_m["rmse"] is not None else float("inf")
            fitted_models[fam] = (model, v_out, t_out, val_rmse)

        # Select champion strictly by minimum Validation RMSE!
        best_fam = min(fitted_models.keys(), key=lambda f: fitted_models[f][3])
        best_model, best_v_out, best_t_out, _ = fitted_models[best_fam]

        model_path = cfg.models_dir / f"{tid}_best.joblib"
        joblib.dump(best_model, model_path, compress=3)
        model_size_mb = round(model_path.stat().st_size / (1024 * 1024), 4)

        pred_path = cfg.predictions_dir / "advanced" / f"{tid}_best.parquet"
        pd.concat([best_v_out.assign(model=best_fam), best_t_out.assign(model=best_fam)], ignore_index=True).to_parquet(
            pred_path, index=False
        )

        if tid == "solar_generation_hourly":
            solar_best = (best_fam, best_v_out, best_t_out)
        elif tid == "wind_generation_hourly":
            wind_best = (best_fam, best_v_out, best_t_out)

        task_payload = {
            "task_id": tid,
            "target": contract.target_column,
            "units": contract.units,
            "selected_model": best_fam,
            "model_artifact": str(model_path),
            "model_size_mb": model_size_mb,
            "daylight_p90_train_threshold": daylight_p90_thr,
            "models": records,
        }
        (cfg.metrics_dir / "advanced" / f"{tid}.json").write_text(
            json.dumps(task_payload, indent=2), encoding="utf-8"
        )
        summary["tasks"][tid] = task_payload

    assert solar_best is not None and wind_best is not None
    summary["tasks"]["renewable_derived_hourly"] = _derive_renewable_advanced(
        cfg,
        contracts,
        solar_best[1],
        solar_best[2],
        solar_best[0],
        wind_best[1],
        wind_best[2],
        wind_best[0],
    )
    (cfg.reports_dir / "m5_advanced_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    LOGGER.info("M5 advanced classical ML suite complete.")
    return summary


if __name__ == "__main__":
    out = run_m5_advanced()
    for tid, payload in out["tasks"].items():
        sel = payload["selected_model"]
        if "models" in payload:
            print(f"\n=== {tid} (SELECTED: {sel}, size={payload.get('model_size_mb')} MB) ===")
            for m in payload["models"]:
                vm, tm = m["val_metrics"], m["test_metrics"]
                print(f"  {m['model']:22s} | VAL RMSE={vm['rmse']} R2={vm['r2']} | TEST MAE={tm['mae']} RMSE={tm['rmse']} R2={tm['r2']}")
        else:
            vm, tm = payload["val_metrics"], payload["test_metrics"]
            print(f"\n=== {tid} ({sel}) ===")
            print(f"  derived_sum            | VAL RMSE={vm['rmse']} R2={vm['r2']} | TEST MAE={tm['mae']} RMSE={tm['rmse']} R2={tm['r2']}")
