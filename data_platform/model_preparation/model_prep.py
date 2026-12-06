"""Stage 15: Model-ready chronological splits, leakage removal, and baselines."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import (
    PipelineConfig,
    dataset_version_major,
    ensure_platform_directories,
    is_version_at_least,
    load_pipeline_config,
)
from data_platform.db.postgres_sync import register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.feature_engineering.feature_builder import add_gap_aware_lags, build_all_features
from data_platform.logging_utils import get_logger


@dataclass(frozen=True)
class ModelTaskSpec:
    task_name: str
    feature_file: str
    timestamp_col: str
    target_col: str
    task_type: str  # "regression" | "classification"
    prediction_horizon: str
    leakage_cols: tuple[str, ...]
    persistence_col: str | None = None
    seasonal_col: str | None = None
    group_split_col: str | None = None


TASK_SPECS: tuple[ModelTaskSpec, ...] = (
    ModelTaskSpec(
        task_name="demand_forecasting",
        feature_file="demand_hourly_features.parquet",
        timestamp_col="timestamp_hour",
        target_col="demand_mw",
        task_type="regression",
        prediction_horizon="1h_ahead",
        leakage_cols=("total_generation_mw", "solar_mw", "wind_mw", "interval_samples", "source"),
        persistence_col="lag_1h",
        seasonal_col="lag_24h",
    ),
    ModelTaskSpec(
        task_name="solar_forecasting",
        feature_file="solar_features.parquet",
        timestamp_col="timestamp_hour",
        target_col="solar_mw",
        task_type="regression",
        prediction_horizon="1h_ahead",
        leakage_cols=("renewable_total_mw", "renewable_share_pct", "wind_mw", "wind_3400kw_modeled_kw", "wind_85kw_modeled_kw", "data_origin"),
        persistence_col="solar_lag_1h",
        seasonal_col="solar_lag_24h",
    ),
    ModelTaskSpec(
        task_name="wind_forecasting",
        feature_file="wind_features.parquet",
        timestamp_col="timestamp_hour",
        target_col="wind_mw",
        task_type="regression",
        prediction_horizon="1h_ahead",
        leakage_cols=("renewable_total_mw", "renewable_share_pct", "solar_mw", "pv_capacity_factor_modeled", "pv_100kw_modeled_kw", "data_origin", "wind_operating_region"),
        persistence_col="wind_lag_1h",
        seasonal_col="wind_lag_24h",
    ),
    ModelTaskSpec(
        task_name="renewable_forecasting",
        feature_file="solar_features.parquet",
        timestamp_col="timestamp_hour",
        target_col="renewable_total_mw",
        task_type="regression",
        prediction_horizon="1h_ahead",
        leakage_cols=("solar_mw", "wind_mw", "renewable_share_pct", "data_origin", "solar_lag_1h", "solar_lag_24h", "solar_rolling_24h_mean_24", "solar_rolling_24h_std_24"),
        persistence_col="ren_lag_1h",
        seasonal_col="ren_lag_24h",
    ),
    ModelTaskSpec(
        task_name="anomaly_detection",
        feature_file="battery_features.parquet",
        timestamp_col="timestamp",
        target_col="is_anomalous",
        task_type="classification",
        prediction_horizon="current_step",
        leakage_cols=("quality_flag", "outlier_flag", "season", "is_statistical_anomaly", "is_confirmed_fault", "anomaly_label_source"),
    ),
)

V5_1_TASK_SPECS: tuple[ModelTaskSpec, ...] = (
    ModelTaskSpec(
        task_name="grid_sentinel_demand_forecasting",
        feature_file="grid_sentinel_demand_features.parquet",
        timestamp_col="timestamp_hour",
        target_col="national_hourly_demand_mw",
        task_type="regression",
        prediction_horizon="1h_ahead",
        leakage_cols=(
            "northern_region_hourly_demand_mw",
            "western_region_hourly_demand_mw",
            "eastern_region_hourly_demand_mw",
            "southern_region_hourly_demand_mw",
            "north_eastern_region_hourly_demand_mw",
            "source",
            "source_tz",
            "quality_flag",
        ),
        persistence_col="demand_lag_1h",
        seasonal_col="demand_lag_24h",
    ),
    ModelTaskSpec(
        task_name="godishala_feeder_substation_forecasting",
        feature_file="godishala_substation_features.parquet",
        timestamp_col="timestamp",
        target_col="power_kw",
        task_type="regression",
        prediction_horizon="1h_ahead",
        leakage_cols=(
            "voltage_kv",
            "current_a",
            "power_factor",
            "power_kw_expected",
            "power_physics_residual_kw",
            "temp_c",
            "temp_f",
            "humidity_pct",
            "raw_humidity_pct",
            "f1_load_kw",
            "f2_load_kw",
            "f3_load_kw",
            "f4_load_kw",
            "source_file",
            "quality_flag",
        ),
        persistence_col="power_lag_1h",
        seasonal_col="power_lag_24h",
    ),
    ModelTaskSpec(
        task_name="nasa_battery_soh_cell_grouped",
        feature_file="battery_nasa_rw_features.parquet",
        timestamp_col="event_timestamp",
        target_col="soh_percent",
        task_type="regression",
        prediction_horizon="current_step",
        leakage_cols=(
            "capacity_ah",
            "assigned_checkpoint_cycle",
            "label_charge_count",
            "initial_capacity_ah",
            "event_order_chronological",
            "start_abs_time_s",
            "end_abs_time_s",
            "battery",
            "event_type",
            "source_file",
            "is_initial_capacity_available_at_prediction_time",
        ),
        group_split_col="cell_group_id",
    ),
)


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    diff = y_true - y_pred
    rmse = float(np.sqrt(np.mean(diff ** 2)))
    mae = float(np.mean(np.abs(diff)))
    denom = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = float(1.0 - (np.sum(diff ** 2) / denom)) if denom > 1e-12 else 0.0
    return {"rmse": round(rmse, 4), "mae": round(mae, 4), "r2": round(r2, 4)}


def _fit_ridge_regression(X_train: np.ndarray, y_train: np.ndarray, alpha: float = 1.0) -> tuple[np.ndarray, float]:
    """Fit closed-form Ridge regression via SVD/solve on standardized train matrix."""
    y_mean = float(np.mean(y_train))
    y_centered = y_train - y_mean
    n_features = X_train.shape[1]
    if n_features == 0 or len(y_train) == 0:
        return np.zeros(n_features), y_mean
    gram = X_train.T @ X_train + alpha * np.eye(n_features)
    weights = np.linalg.solve(gram, X_train.T @ y_centered)
    return weights, y_mean


def _classification_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray | None = None) -> dict[str, Any]:
    acc = float(np.mean(y_true == y_pred))
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    far = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    out: dict[str, Any] = {
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "false_alarm_rate": round(far, 4),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }
    if y_score is not None and len(np.unique(y_true)) >= 2:
        from sklearn.metrics import average_precision_score, roc_auc_score
        out["roc_auc"] = round(float(roc_auc_score(y_true, y_score)), 4)
        out["pr_auc"] = round(float(average_precision_score(y_true, y_score)), 4)
    return out


def _select_val_threshold(y_val: np.ndarray, y_score_val: np.ndarray) -> float:
    """Select decision threshold maximizing validation F1 (never inspects test data)."""
    if len(y_val) == 0 or len(np.unique(y_val)) < 2:
        return 0.5
    best_th = 0.5
    best_f1 = -1.0
    for th in np.linspace(0.10, 0.90, 17):
        yp = (y_score_val >= th).astype(int)
        f1 = _classification_metrics(y_val, yp)["f1"]
        if f1 > best_f1:
            best_f1 = f1
            best_th = float(round(th, 2))
    return best_th


_METADATA_EXCLUDE_COLS: frozenset[str] = frozenset({
    "dataset_version", "pipeline_run_id", "source_tz", "interval_convention",
    "value_origin", "data_granularity", "capacity_granularity",
    "weather_spatial_scope", "is_proxy_weather", "segment_id", "gap_flag",
    "nighttime_solar_flag", "nighttime_solar_anomaly_flag", "solar_quality_flag",
    "astronomic_night_flag", "solar_night_corrupt_flag", "demand_scada_outage_flag",
    "solar_twilight_corruption_flag", "solar_physical_consistency_flag", "solar_irradiance_missing_flag",
    "generation_freeze_flag", "demand_freeze_flag", "solar_freeze_flag", "wind_freeze_flag",
    "is_statistical_anomaly", "is_confirmed_fault", "anomaly_label_source",
})
_COMMON_CALENDAR_FEATURES: frozenset[str] = frozenset({
    "day_of_week", "is_weekend", "is_holiday", "month", "quarter", "sin_doy", "cos_doy",
    "hour", "sin_hour", "cos_hour", "is_monsoon_season", "is_monsoon", "is_summer_season",
    "is_evening_peak_hour", "is_morning_peak_hour", "is_daylight",
})
APPROVED_FORECAST_FEATURES_BY_TASK: dict[str, frozenset[str]] = {
    "demand_forecasting": _COMMON_CALENDAR_FEATURES | frozenset({
        "lag_1h", "lag_24h", "lag_168h",
        "rolling_24h_mean_24", "rolling_24h_std_24",
        "rolling_168h_mean_168", "rolling_168h_std_168",
        "temperature_2m_lag_1h", "solar_irradiance_lag_1h", "wind_speed_10m_lag_1h",
    }),
    "solar_forecasting": _COMMON_CALENDAR_FEATURES | frozenset({
        "solar_lag_1h", "solar_lag_24h",
        "solar_rolling_24h_mean_24", "solar_rolling_24h_std_24",
        "irradiance_lag_1h", "irradiance_rolling_3h", "temperature_2m_lag_1h",
    }),
    "wind_forecasting": _COMMON_CALENDAR_FEATURES | frozenset({
        "wind_lag_1h", "wind_lag_24h",
        "wind_rolling_24h_mean_24", "wind_rolling_24h_std_24",
        "wind_speed_lag_1h", "wind_speed_rolling_6h",
    }),
    "renewable_forecasting": _COMMON_CALENDAR_FEATURES | frozenset({
        "solar_lag_1h", "solar_lag_24h",
        "solar_rolling_24h_mean_24", "solar_rolling_24h_std_24",
        "irradiance_lag_1h", "irradiance_rolling_3h", "temperature_2m_lag_1h",
        "wind_speed_lag_1h", "wind_speed_rolling_6h",
        "ren_lag_1h", "ren_lag_24h", "ren_rolling_24h_mean",
    }),
    "grid_sentinel_demand_forecasting": _COMMON_CALENDAR_FEATURES | frozenset({
        "demand_lag_1h", "demand_lag_3h", "demand_lag_6h", "demand_lag_24h", "demand_lag_48h", "demand_lag_168h",
        "demand_rolling_mean_6h", "demand_rolling_mean_24h", "demand_rolling_mean_168h", "demand_rolling_std_24h",
        "era5_4city_mean_temp_lag_1h", "era5_4city_mean_ghi_lag_1h", "era5_4city_mean_wind100m_lag_1h",
        "era5_4city_mean_precip_lag_1h", "era5_4city_mean_pressure_lag_1h",
        "delhi_temp_lag_1h", "mumbai_temp_lag_1h", "chennai_temp_lag_1h", "kolkata_temp_lag_1h",
        "outage_mw_lag_1d", "outage_mw_rolling_7d", "thermal_outage_rate_lag_1d",
    }),
    "godishala_feeder_substation_forecasting": _COMMON_CALENDAR_FEATURES | frozenset({
        "power_lag_1h", "power_lag_24h", "power_lag_168h",
        "power_rolling_mean_24h", "power_rolling_std_24h",
        "voltage_kv_lag_1h", "current_a_lag_1h", "power_factor_lag_1h",
        "temp_c_lag_1h", "humidity_pct_lag_1h",
    }),
}
_ALL_APPROVED_FORECAST_FEATURES: frozenset[str] = frozenset().union(*APPROVED_FORECAST_FEATURES_BY_TASK.values())


def _is_forecast_issue_time_safe_col(col: str, task_name: str | None = None) -> bool:
    """Explicit task-specific feature-availability allowlist for v2 1h_ahead forecasting tasks."""
    if task_name is not None and task_name in APPROVED_FORECAST_FEATURES_BY_TASK:
        return col in APPROVED_FORECAST_FEATURES_BY_TASK[task_name]
    return col in _ALL_APPROVED_FORECAST_FEATURES


def _bool_flag(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(False, index=df.index, dtype=bool)
    return df[col].fillna(False).astype(bool)


def _apply_v4_target_quality_policy(
    spec: ModelTaskSpec, df: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Enforce B-04 physical/telemetry target quality policies on v4 model-ready splits."""
    policy: dict[str, Any] = {
        "policy_version": "v4_b04_ml_solar_01_target_hygiene",
        "rows_before": int(len(df)),
        "rows_after": int(len(df)),
        "dropped_counts": {},
        "masked_counts": {},
        "quality_flag_counts": {},
    }
    if df.empty or spec.task_name == "anomaly_detection":
        return df, policy

    out = df.copy()
    hr = pd.to_datetime(out[spec.timestamp_col], errors="coerce").dt.hour
    astro_night = _bool_flag(out, "astronomic_night_flag") | hr.isin([20, 21, 22, 23, 0, 1, 2, 3, 4])
    outage = _bool_flag(out, "demand_scada_outage_flag")
    if "demand_mw" in out.columns:
        outage = outage | (pd.to_numeric(out["demand_mw"], errors="coerce") <= 0.0)

    drop_mask = pd.Series(False, index=out.index, dtype=bool)
    if spec.task_name == "demand_forecasting":
        dem_freeze = _bool_flag(out, "demand_freeze_flag")
        drop_mask = outage | dem_freeze
        policy["dropped_counts"] = {
            "scada_outage_or_zero_demand": int(outage.sum()),
            "demand_freeze": int(dem_freeze.sum()),
            "total_dropped": int(drop_mask.sum()),
        }
    elif spec.task_name == "solar_forecasting":
        sol_val = pd.to_numeric(out["solar_mw"], errors="coerce")
        sol_corrupt = _bool_flag(out, "solar_night_corrupt_flag") | (astro_night & (sol_val > 500.0))
        sol_twilight = _bool_flag(out, "solar_twilight_corruption_flag")
        sol_freeze = _bool_flag(out, "solar_freeze_flag")
        sol_irr_miss = _bool_flag(out, "solar_irradiance_missing_flag")
        drop_mask = outage | sol_corrupt | sol_twilight | sol_freeze
        mask_zero = astro_night & (~drop_mask) & (sol_val > 0.0)
        if mask_zero.any():
            out.loc[mask_zero, "solar_mw"] = 0.0
        policy["dropped_counts"] = {
            "scada_outage": int(outage.sum()),
            "solar_night_corrupt_gt500mw": int(sol_corrupt.sum()),
            "solar_twilight_corruption_gt500mw": int(sol_twilight.sum()),
            "solar_freeze": int(sol_freeze.sum()),
            "total_dropped": int(drop_mask.sum()),
        }
        policy["masked_counts"] = {"astronomic_night_zero_masked": int(mask_zero.sum())}
        policy["quality_flag_counts"] = {
            "astronomic_night_flag": int(astro_night.sum()),
            "solar_night_corrupt_flag": int(sol_corrupt.sum()),
            "solar_twilight_corruption_flag": int(sol_twilight.sum()),
            "solar_freeze_flag": int(sol_freeze.sum()),
            "solar_irradiance_missing_flag": int(sol_irr_miss.sum()),
        }
    elif spec.task_name == "wind_forecasting":
        wind_freeze = _bool_flag(out, "wind_freeze_flag")
        drop_mask = outage | wind_freeze
        policy["dropped_counts"] = {
            "scada_outage": int(outage.sum()),
            "wind_freeze": int(wind_freeze.sum()),
            "total_dropped": int(drop_mask.sum()),
        }
    elif spec.task_name == "renewable_forecasting":
        sol_val = pd.to_numeric(out["solar_mw"], errors="coerce") if "solar_mw" in out.columns else pd.Series(0.0, index=out.index)
        sol_corrupt = _bool_flag(out, "solar_night_corrupt_flag") | (astro_night & (sol_val > 500.0))
        sol_twilight = _bool_flag(out, "solar_twilight_corruption_flag")
        sol_freeze = _bool_flag(out, "solar_freeze_flag")
        wind_freeze = _bool_flag(out, "wind_freeze_flag")
        sol_irr_miss = _bool_flag(out, "solar_irradiance_missing_flag")
        drop_mask = outage | sol_corrupt | sol_twilight | sol_freeze | wind_freeze
        mask_zero = astro_night & (~drop_mask) & (sol_val > 0.0)
        if mask_zero.any() and "wind_mw" in out.columns:
            out.loc[mask_zero, "solar_mw"] = 0.0
            out.loc[mask_zero, "renewable_total_mw"] = pd.to_numeric(out.loc[mask_zero, "wind_mw"], errors="coerce")
        policy["dropped_counts"] = {
            "scada_outage": int(outage.sum()),
            "solar_night_corrupt_gt500mw": int(sol_corrupt.sum()),
            "solar_twilight_corruption_gt500mw": int(sol_twilight.sum()),
            "solar_freeze": int(sol_freeze.sum()),
            "wind_freeze": int(wind_freeze.sum()),
            "total_dropped": int(drop_mask.sum()),
        }
        policy["masked_counts"] = {"astronomic_night_zero_masked": int(mask_zero.sum())}
        policy["quality_flag_counts"] = {
            "astronomic_night_flag": int(astro_night.sum()),
            "solar_night_corrupt_flag": int(sol_corrupt.sum()),
            "solar_twilight_corruption_flag": int(sol_twilight.sum()),
            "solar_freeze_flag": int(sol_freeze.sum()),
            "wind_freeze_flag": int(wind_freeze.sum()),
            "solar_irradiance_missing_flag": int(sol_irr_miss.sum()),
        }

    if drop_mask.any():
        reasons = np.select(
            [
                outage,
                _bool_flag(out, "solar_twilight_corruption_flag"),
                _bool_flag(out, "solar_night_corrupt_flag") | (astro_night & (pd.to_numeric(out.get("solar_mw", np.nan), errors="coerce") > 500.0)),
                _bool_flag(out, "solar_freeze_flag"),
                _bool_flag(out, "wind_freeze_flag"),
                _bool_flag(out, "demand_freeze_flag"),
            ],
            [
                "scada_outage_or_zero_demand",
                "winter_twilight_zero_irradiance_gt500mw",
                "nighttime_corrupt_gt500mw",
                "solar_freeze",
                "wind_freeze",
                "demand_freeze",
            ],
            default="quality_exclusion",
        )
        excl_rows = []
        for idx in out.index[drop_mask]:
            rec: dict[str, Any] = {
                "timestamp": str(out.loc[idx, spec.timestamp_col]),
                "original_target_value": float(out.loc[idx, spec.target_col]) if pd.notna(out.loc[idx, spec.target_col]) else None,
                "exclusion_reason": str(reasons[idx]),
                "rule_version": policy["policy_version"],
            }
            if "solar_mw" in out.columns and spec.target_col != "solar_mw":
                rec["original_solar_mw"] = float(out.loc[idx, "solar_mw"]) if pd.notna(out.loc[idx, "solar_mw"]) else None
            if "solar_irradiance_wh_m2" in out.columns:
                val = out.loc[idx, "solar_irradiance_wh_m2"]
                rec["aligned_irradiance_wh_m2"] = float(val) if pd.notna(val) else None
            excl_rows.append(rec)
        policy["_excluded_dispositions"] = excl_rows

    out["_b04_drop_row"] = drop_mask
    return out, policy


def _compute_solar_eval_block(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    mask: np.ndarray,
    *,
    excluded_rows: int,
    quality_flag_counts: dict[str, int],
) -> dict[str, Any]:
    """Compute ML-SOLAR-01 stratified test metrics with r2=None when target variance is zero."""
    cnt = int(mask.sum())
    if cnt == 0:
        return {
            "sample_count": 0,
            "mae": None,
            "rmse": None,
            "r2": None,
            "actual_mean": None,
            "actual_max": None,
            "prediction_min": None,
            "prediction_max": None,
            "excluded_rows": excluded_rows,
            "quality_flag_counts": quality_flag_counts,
        }
    yt = y_true[mask]
    yp = y_pred[mask]
    diff = yt - yp
    mae = float(np.mean(np.abs(diff)))
    rmse = float(np.sqrt(np.mean(diff ** 2)))
    denom = float(np.sum((yt - np.mean(yt)) ** 2))
    r2: float | None = round(float(1.0 - (np.sum(diff ** 2) / denom)), 4) if denom > 1e-12 else None
    return {
        "sample_count": cnt,
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": r2,
        "actual_mean": round(float(np.mean(yt)), 4),
        "actual_max": round(float(np.max(yt)), 4),
        "prediction_min": round(float(np.min(yp)), 4),
        "prediction_max": round(float(np.max(yp)), 4),
        "excluded_rows": excluded_rows,
        "quality_flag_counts": quality_flag_counts,
    }


def _compute_rolling_origin_cv(
    df_pre_test: pd.DataFrame,
    feature_cols: list[str],
    target_col: str,
    ts_col: str,
    cutoffs: tuple[float, ...] = (0.45, 0.65, 0.80),
) -> list[dict[str, Any]]:
    """Evaluate expanding-window rolling-origin Ridge backtests strictly before held-out test."""
    n = len(df_pre_test)
    if n < 30 or not feature_cols:
        return []
    folds: list[dict[str, Any]] = []
    for idx, frac in enumerate(cutoffs):
        tr_end = int(n * frac)
        va_end = int(n * min(frac + 0.15, 0.99))
        if tr_end < 10 or (va_end - tr_end) < 5:
            continue
        tr_sub = df_pre_test.iloc[:tr_end].copy()
        va_sub = df_pre_test.iloc[tr_end:va_end].copy()
        tr_mats = []
        va_mats = []
        for col in feature_cols:
            med = float(tr_sub[col].median()) if not tr_sub[col].dropna().empty else 0.0
            tr_c = tr_sub[col].fillna(med).to_numpy(dtype=float)
            va_c = va_sub[col].fillna(med).to_numpy(dtype=float)
            m, s = float(tr_c.mean()), float(tr_c.std(ddof=0))
            if s < 1e-12:
                s = 1.0
            tr_mats.append((tr_c - m) / s)
            va_mats.append((va_c - m) / s)
        X_f_tr = np.column_stack(tr_mats)
        X_f_va = np.column_stack(va_mats)
        y_f_tr = tr_sub[target_col].to_numpy(dtype=float)
        y_f_va = va_sub[target_col].to_numpy(dtype=float)
        w_f, b_f = _fit_ridge_regression(X_f_tr, y_f_tr, alpha=1.0)
        m_dict = _regression_metrics(y_f_va, (X_f_va @ w_f) + b_f)
        folds.append({
            "fold": idx + 1,
            "train_rows": int(len(tr_sub)),
            "eval_rows": int(len(va_sub)),
            "eval_range": [str(va_sub[ts_col].min()), str(va_sub[ts_col].max())],
            **m_dict,
        })
    return folds


def _build_solar_seasonal_breakdown(
    test_df: pd.DataFrame,
    ts_col: str,
    y_te: np.ndarray,
    y_pred: np.ndarray,
    quality_policy: dict[str, Any] | None,
) -> dict[str, Any]:
    ts_parsed = pd.to_datetime(test_df[ts_col], errors="coerce")
    hrs = ts_parsed.dt.hour.to_numpy()
    months = ts_parsed.dt.month.to_numpy()
    day_mask = (hrs >= 6) & (hrs <= 18)
    excluded_rows = int((quality_policy or {}).get("dropped_counts", {}).get("total_dropped", 0))
    flag_counts = dict((quality_policy or {}).get("quality_flag_counts", {}))
    seasonal: dict[str, Any] = {}
    for s_name, s_months in (
        ("Winter", [12, 1, 2]),
        ("Summer", [3, 4, 5]),
        ("Monsoon", [6, 7, 8, 9]),
        ("PostMonsoon", [10, 11]),
    ):
        smask = day_mask & np.isin(months, s_months)
        if smask.any():
            seasonal[s_name] = _compute_solar_eval_block(
                y_te, y_pred, smask, excluded_rows=excluded_rows, quality_flag_counts=flag_counts
            )
    return seasonal


def _build_solar_evaluation_blocks(
    test_df: pd.DataFrame,
    ts_col: str,
    y_te: np.ndarray,
    y_pred: np.ndarray,
    quality_policy: dict[str, Any] | None,
) -> dict[str, Any]:
    ts_parsed = pd.to_datetime(test_df[ts_col], errors="coerce")
    hrs = ts_parsed.dt.hour.to_numpy()
    day_mask = (hrs >= 6) & (hrs <= 18)
    night_mask = np.isin(hrs, [20, 21, 22, 23, 0, 1, 2, 3, 4])
    if day_mask.any():
        p90 = float(np.quantile(y_te[day_mask], 0.90))
        extreme_mask = day_mask & (y_te >= p90)
    else:
        extreme_mask = np.zeros(len(y_te), dtype=bool)

    excluded_rows = int((quality_policy or {}).get("dropped_counts", {}).get("total_dropped", 0))
    flag_counts = dict((quality_policy or {}).get("quality_flag_counts", {}))
    return {
        "all_hours_test": _compute_solar_eval_block(
            y_te, y_pred, np.ones(len(y_te), dtype=bool), excluded_rows=excluded_rows, quality_flag_counts=flag_counts
        ),
        "daylight_only_test": _compute_solar_eval_block(
            y_te, y_pred, day_mask, excluded_rows=excluded_rows, quality_flag_counts=flag_counts
        ),
        "nighttime_only_test": _compute_solar_eval_block(
            y_te, y_pred, night_mask, excluded_rows=excluded_rows, quality_flag_counts=flag_counts
        ),
        "extreme_p90_daylight_test": _compute_solar_eval_block(
            y_te, y_pred, extreme_mask, excluded_rows=excluded_rows, quality_flag_counts=flag_counts
        ),
    }


def _prepare_single_task(
    spec: ModelTaskSpec,
    config: PipelineConfig,
    generated_at: str,
    pipeline_run_id: str | None = None,
) -> dict[str, Any] | None:
    feat_path = config.features_dir / spec.feature_file
    if not feat_path.exists():
        return None
    df = pq.read_table(feat_path).to_pandas()
    if df.empty or spec.target_col not in df.columns:
        return None

    # Sort strictly chronologically before any lag/split operation
    df[spec.timestamp_col] = pd.to_datetime(df[spec.timestamp_col], errors="coerce")
    df = df.dropna(subset=[spec.timestamp_col, spec.target_col]).sort_values(spec.timestamp_col).reset_index(drop=True)

    is_v4 = dataset_version_major(config.dataset_version) >= 4
    quality_policy: dict[str, Any] | None = None
    if is_v4:
        df, quality_policy = _apply_v4_target_quality_policy(spec, df)

    # For renewable_forecasting, enrich safely with wind + causal renewable total lags without leaking components
    if spec.task_name == "renewable_forecasting":
        if is_v4 and "_b04_drop_row" in df.columns:
            df["_ren_lag_src"] = pd.to_numeric(df[spec.target_col], errors="coerce").where(~df["_b04_drop_row"])
            df = add_gap_aware_lags(
                df,
                timestamp_col=spec.timestamp_col,
                expected_freq_seconds=3600,
                lags=(("ren_lag_1h", "_ren_lag_src", 1), ("ren_lag_24h", "_ren_lag_src", 24)),
                rolling_means=(("ren_rolling_24h_mean", "_ren_lag_src", 24),),
                complete_windows=True,
            )
            df = df.drop(columns=["_ren_lag_src"])
        else:
            ren_s = pd.to_numeric(df[spec.target_col], errors="coerce")
            df["ren_lag_1h"] = ren_s.shift(1)
            df["ren_lag_24h"] = ren_s.shift(24)
            df["ren_rolling_24h_mean"] = ren_s.shift(1).rolling(24, min_periods=1).mean()
        wind_p = config.features_dir / "wind_features.parquet"
        if wind_p.exists():
            wdf = pq.read_table(wind_p, columns=["timestamp_hour", "wind_speed_sq", "wind_speed_cube", "wind_speed_lag_1h", "wind_speed_rolling_6h"]).to_pandas()
            wdf["timestamp_hour"] = pd.to_datetime(wdf["timestamp_hour"], errors="coerce")
            df = df.merge(wdf.drop_duplicates(subset=["timestamp_hour"]), on="timestamp_hour", how="left")

    if is_v4 and "_b04_drop_row" in df.columns:
        keep_mask = ~df["_b04_drop_row"].astype(bool)
        if int(keep_mask.sum()) >= 6:
            df = df.loc[keep_mask].drop(columns=["_b04_drop_row"]).reset_index(drop=True)
        else:
            df = df.drop(columns=["_b04_drop_row"]).reset_index(drop=True)
        if quality_policy is not None:
            quality_policy["rows_after"] = int(len(df))

    # Remove explicit leakage and non-numeric string helper columns (e.g. season kept only as one-hot or dropped)
    removed_leakage: list[str] = []
    extra_leak: tuple[str, ...] = ()
    if is_version_at_least(config.dataset_version, 5, 2) and spec.task_name == "nasa_battery_soh_cell_grouped":
        from data_platform.ml_readiness.nasa_feature_policy import NASA_EXCLUDED_FEATURES
        extra_leak = tuple(sorted(NASA_EXCLUDED_FEATURES))
    for col in (*spec.leakage_cols, *extra_leak):
        if col in df.columns and col not in removed_leakage:
            removed_leakage.append(col)
            df = df.drop(columns=[col])

    # Convert low-cardinality season string if present into deterministic indicator ints (no data leakage)
    if "season" in df.columns:
        df["is_monsoon_season"] = (df["season"] == "Monsoon").astype("int8")
        df["is_summer_season"] = (df["season"] == "Summer").astype("int8")
        df = df.drop(columns=["season"])

    # Drop any row lacking persistence lag when dataset has >= 10 rows so lag baselines are valid
    if spec.persistence_col and spec.persistence_col in df.columns and len(df) >= 10:
        df = df.dropna(subset=[spec.persistence_col]).reset_index(drop=True)

    n = len(df)
    if n < 6:
        return None

    # Chronological split: 70% train / 15% val / 15% test
    train_end = max(1, int(n * 0.70))
    val_end = max(train_end + 1, int(n * 0.85))
    if val_end >= n:
        val_end = n - 1
        train_end = max(1, val_end - 1)

    numeric_cols = [
        c for c in df.columns
        if c not in (spec.timestamp_col, spec.target_col, spec.group_split_col)
        and c not in _METADATA_EXCLUDE_COLS
        and c not in {"quality_flag", "outlier_flag", "is_business_key_duplicate", "missing_fields_count"}
        and (
            config.dataset_version == "v1"
            or spec.prediction_horizon == "current_step"
            or _is_forecast_issue_time_safe_col(c, spec.task_name)
        )
        and pd.api.types.is_numeric_dtype(df[c])
    ]
    if is_version_at_least(config.dataset_version, 5, 2) and spec.task_name == "nasa_battery_soh_cell_grouped":
        from data_platform.ml_readiness.nasa_feature_policy import validate_nasa_predictors
        if "dq_dv_max_ahpv" in numeric_cols or "voltage_pdf_max" in numeric_cols:
            validate_nasa_predictors(numeric_cols)
    split_groups_summary: dict[str, Any] = {}
    if spec.group_split_col and spec.group_split_col in df.columns:
        import re as _re

        def _nat_key(val: str) -> tuple[Any, ...]:
            return tuple(int(p) if p.isdigit() else p for p in _re.split(r"(\d+)", val))

        groups = sorted(df[spec.group_split_col].dropna().astype(str).unique(), key=_nat_key)
        if len(groups) >= 3:
            tr_g, va_g, te_g = [groups[0]], [groups[1]], groups[2:]
        elif len(groups) == 2:
            tr_g, va_g, te_g = [groups[0]], [groups[0]], [groups[1]]
        else:
            return None
        g_series = df[spec.group_split_col].astype(str)
        keep_cols = [spec.timestamp_col, spec.group_split_col, *numeric_cols, spec.target_col]
        df_clean = df[keep_cols].copy()
        train_df = df_clean.loc[g_series.isin(tr_g)].copy()
        val_df = df_clean.loc[g_series.isin(va_g)].copy()
        test_df = df_clean.loc[g_series.isin(te_g)].copy()
        df = df_clean
        split_groups_summary = {"split_strategy": "cell_grouped_leave_one_cell_out", "train_groups": tr_g, "val_groups": va_g, "test_groups": te_g}
    else:
        keep_cols = [spec.timestamp_col, *numeric_cols, spec.target_col]
        df = df[keep_cols].copy()
        train_df = df.iloc[:train_end].copy()
        val_df = df.iloc[train_end:val_end].copy()
        test_df = df.iloc[val_end:].copy()

    # Verify strict chronological ordering or group-disjoint split boundaries
    if spec.group_split_col and spec.group_split_col in train_df.columns:
        tr_u = set(train_df[spec.group_split_col].astype(str).unique())
        va_u = set(val_df[spec.group_split_col].astype(str).unique())
        te_u = set(test_df[spec.group_split_col].astype(str).unique())
        if len(groups) >= 3 and (tr_u & va_u or tr_u & te_u or va_u & te_u):
            raise ValueError(f"Group split cell leakage detected in {spec.task_name}: {tr_u}, {va_u}, {te_u}")
    elif config.dataset_version != "v1":
        if train_df[spec.timestamp_col].max() >= val_df[spec.timestamp_col].min():
            raise ValueError(
                f"Chronological split boundary violation in {spec.task_name}: "
                f"train_max={train_df[spec.timestamp_col].max()} >= val_min={val_df[spec.timestamp_col].min()}"
            )
        if val_df[spec.timestamp_col].max() >= test_df[spec.timestamp_col].min():
            raise ValueError(
                f"Chronological split boundary violation in {spec.task_name}: "
                f"val_max={val_df[spec.timestamp_col].max()} >= test_min={test_df[spec.timestamp_col].min()}"
            )
        if spec.prediction_horizon == "1h_ahead":
            if (val_df[spec.timestamp_col].min() - train_df[spec.timestamp_col].max()) < pd.Timedelta(hours=1):
                raise ValueError(f"1h_ahead horizon overlap between train and val in {spec.task_name}")
            if (test_df[spec.timestamp_col].min() - val_df[spec.timestamp_col].max()) < pd.Timedelta(hours=1):
                raise ValueError(f"1h_ahead horizon overlap between val and test in {spec.task_name}")
    else:
        assert train_df[spec.timestamp_col].max() <= val_df[spec.timestamp_col].min()
        assert val_df[spec.timestamp_col].max() <= test_df[spec.timestamp_col].min()

    # Fit imputer (median) and scaler (mean/std) on TRAINING DATA ONLY
    train_medians: dict[str, float] = {}
    scaler_stats: dict[str, dict[str, float]] = {}
    usable_features: list[str] = []
    dropped_low_utility: list[dict[str, str]] = []
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    for col in numeric_cols:
        if is_v4:
            missing_frac = float(train_df[col].isna().mean())
            if missing_frac > 0.50:
                dropped_low_utility.append({"column": col, "reason": f"missing_pct_gt_50 ({missing_frac:.3f})"})
                continue
        med = float(train_df[col].median()) if not train_df[col].dropna().empty else 0.0
        tr_vals = train_df[col].fillna(med).astype(float)
        mean_v = float(tr_vals.mean())
        std_v = float(tr_vals.std(ddof=0))
        if is_v4 and (std_v < 1e-12 or train_df[col].nunique(dropna=True) <= 1):
            dropped_low_utility.append({"column": col, "reason": "zero_variance_in_train"})
            continue
        train_medians[col] = med
        if std_v < 1e-12:
            std_v = 1.0
        scaler_stats[col] = {"median": round(med, 6), "mean": round(mean_v, 6), "std": round(std_v, 6)}
        usable_features.append(col)

    drop_names = [d["column"] for d in dropped_low_utility]
    if drop_names:
        train_df = train_df.drop(columns=[c for c in drop_names if c in train_df.columns])
        val_df = val_df.drop(columns=[c for c in drop_names if c in val_df.columns])
        test_df = test_df.drop(columns=[c for c in drop_names if c in test_df.columns])

    for split_df in (train_df, val_df, test_df):
        for col in usable_features:
            split_df[col] = split_df[col].fillna(train_medians[col]).astype(float)

    # Write unscaled clean chronological splits (with standardized baseline check computed in memory or saved scaler)
    task_dir = config.model_ready_dir / spec.task_name
    task_dir.mkdir(parents=True, exist_ok=True)
    for split_name, split_df in (("train", train_df), ("val", val_df), ("test", test_df)):
        pq.write_table(pa.Table.from_pandas(split_df, preserve_index=False), task_dir / f"{split_name}.parquet", compression="snappy")

    # Baseline evaluations (on test split using train-only fitted transforms!)
    baselines: dict[str, Any] = {}
    X_tr = np.column_stack([
        (train_df[c].to_numpy(dtype=float) - scaler_stats[c]["mean"]) / scaler_stats[c]["std"]
        for c in usable_features
    ]) if usable_features else np.zeros((len(train_df), 0))
    X_te = np.column_stack([
        (test_df[c].to_numpy(dtype=float) - scaler_stats[c]["mean"]) / scaler_stats[c]["std"]
        for c in usable_features
    ]) if usable_features else np.zeros((len(test_df), 0))
    y_tr = train_df[spec.target_col].to_numpy(dtype=float)
    y_te = test_df[spec.target_col].to_numpy(dtype=float)

    if spec.task_type == "regression":
        if spec.persistence_col and spec.persistence_col in test_df.columns:
            baselines["persistence_test"] = _regression_metrics(y_te, test_df[spec.persistence_col].to_numpy(dtype=float))
        if spec.seasonal_col and spec.seasonal_col in test_df.columns:
            baselines["seasonal_naive_test"] = _regression_metrics(y_te, test_df[spec.seasonal_col].to_numpy(dtype=float))
        w, intercept = _fit_ridge_regression(X_tr, y_tr, alpha=1.0)
        y_pred_ridge = (X_te @ w) + intercept
        baselines["ridge_linear_test"] = _regression_metrics(y_te, y_pred_ridge)
        if is_version_at_least(config.dataset_version, 5, 1) and spec.group_split_col is None:
            ro_cv = _compute_rolling_origin_cv(
                pd.concat([train_df, val_df], ignore_index=True),
                usable_features,
                spec.target_col,
                spec.timestamp_col,
            )
            if ro_cv:
                baselines["rolling_origin_cv"] = ro_cv
        if is_v4 and spec.task_name in {"solar_forecasting", "renewable_forecasting"}:
            baselines["solar_evaluation_blocks"] = _build_solar_evaluation_blocks(
                test_df, spec.timestamp_col, y_te, y_pred_ridge, quality_policy
            )
            if is_version_at_least(config.dataset_version, 5, 1):
                baselines["solar_seasonal_breakdown"] = _build_solar_seasonal_breakdown(
                    test_df, spec.timestamp_col, y_te, y_pred_ridge, quality_policy
                )
    else:
        majority_class = int(pd.Series(y_tr).mode().iloc[0]) if len(y_tr) else 0
        baselines["majority_test"] = _classification_metrics(y_te, np.full_like(y_te, majority_class))
        w, intercept = _fit_ridge_regression(X_tr, y_tr, alpha=5.0)
        y_score = (X_te @ w) + intercept
        baselines["linear_threshold_test"] = _classification_metrics(y_te, (y_score >= 0.5).astype(int), y_score)

        # Binary classification comparison (thresholds tuned strictly on val_df, evaluated once on test_df)
        if config.dataset_version != "v1" and len(np.unique(y_tr)) >= 2 and usable_features and len(val_df) > 0:
            X_va = np.column_stack([
                (val_df[c].to_numpy(dtype=float) - scaler_stats[c]["mean"]) / scaler_stats[c]["std"]
                for c in usable_features
            ])
            y_va = val_df[spec.target_col].to_numpy(dtype=int)
            y_tr_i = y_tr.astype(int)
            y_te_i = y_te.astype(int)

            from sklearn.ensemble import RandomForestClassifier
            from sklearn.linear_model import LogisticRegression

            candidates: list[tuple[str, Any]] = [
                ("logistic_regression_test", LogisticRegression(class_weight="balanced", max_iter=200, random_state=42)),
                ("random_forest_test", RandomForestClassifier(n_estimators=40, max_depth=8, class_weight="balanced_subsample", n_jobs=-1, random_state=42)),
            ]
            try:
                from xgboost import XGBClassifier
                pos_w = float((y_tr_i == 0).sum()) / max(float((y_tr_i == 1).sum()), 1.0)
                candidates.append(("xgboost_test", XGBClassifier(n_estimators=50, max_depth=6, learning_rate=0.1, scale_pos_weight=pos_w, n_jobs=-1, eval_metric="logloss", random_state=42)))
            except ImportError:
                pass
            try:
                from lightgbm import LGBMClassifier
                candidates.append(("lightgbm_test", LGBMClassifier(n_estimators=50, max_depth=6, learning_rate=0.1, class_weight="balanced", n_jobs=-1, verbosity=-1, random_state=42)))
            except ImportError:
                pass

            for m_name, clf in candidates:
                clf.fit(X_tr, y_tr_i)
                p_va = clf.predict_proba(X_va)[:, 1]
                th = _select_val_threshold(y_va, p_va)
                p_te = clf.predict_proba(X_te)[:, 1]
                metrics = _classification_metrics(y_te_i, (p_te >= th).astype(int), p_te)
                metrics["selected_val_threshold"] = th
                baselines[m_name] = metrics

    # Save scaler params & feature/version metadata
    (task_dir / "scaler_params.json").write_text(json.dumps(scaler_stats, indent=2), encoding="utf-8")
    zero_var_cols = [c for c in usable_features if train_df[c].nunique(dropna=True) <= 1]
    feature_defs: dict[str, Any] = {
        "task_name": spec.task_name,
        "task_type": spec.task_type,
        "prediction_horizon": spec.prediction_horizon,
        "prediction_issue_time": "T_minus_1h (observation interval end <= T)" if spec.prediction_horizon == "1h_ahead" else "T (current_step)",
        "target_time": "T",
        "readiness_status": (
            "validated_with_documented_proxy"
            if (is_v4 and spec.prediction_horizon == "1h_ahead")
            else ("provisional" if spec.prediction_horizon == "1h_ahead" else "validated_candidate")
        ),
        "source_feature_file": spec.feature_file,
        "train_file": "train.parquet",
        "validation_file": "val.parquet",
        "test_file": "test.parquet",
        "dataset_version": config.dataset_version if config.dataset_version != "v1" else "v1.0.0",
        "pipeline_run_id": pipeline_run_id,
        "preprocessing_version": "v1.0.0",
        "timestamp_column": spec.timestamp_col,
        "target_column": spec.target_col,
        "feature_columns": usable_features,
        "zero_variance_features_in_train": zero_var_cols,
        "dropped_low_utility_features": dropped_low_utility,
        "removed_leakage_columns": removed_leakage,
        "train_only_fit": True,
    }
    if is_v4 and quality_policy is not None:
        excl_list = quality_policy.pop("_excluded_dispositions", None)
        if excl_list is not None:
            (task_dir / "excluded_row_dispositions.json").write_text(
                json.dumps({"count": len(excl_list), "dispositions": excl_list}, indent=2),
                encoding="utf-8",
            )
            quality_policy["excluded_dispositions_file"] = "excluded_row_dispositions.json"
        feature_defs["data_quality_policy"] = quality_policy
    if is_v4 and spec.prediction_horizon == "1h_ahead":
        if spec.task_name == "grid_sentinel_demand_forecasting":
            feature_defs["weather_proxy_metadata"] = {
                "weather_spatial_scope": "India_4Metro_ERA5_IST",
                "is_proxy_weather": False,
                "cities": ["Delhi", "Mumbai", "Chennai", "Kolkata"],
                "limitation_note": "4-metro ERA5 IST-aligned weather composite paired with Grid Sentinel national demand and lagged t-1d CEA domestic outages.",
            }
        elif spec.task_name == "godishala_feeder_substation_forecasting":
            feature_defs["weather_proxy_metadata"] = {
                "weather_spatial_scope": "Godishala_33_11kV_Substation_Local",
                "is_proxy_weather": False,
                "limitation_note": "Local substation ambient sensors (lagged 1h) paired with repaired 8,760h Godishala 2021 active power load.",
            }
        else:
            feature_defs["weather_proxy_metadata"] = {
                "weather_spatial_scope": "Hyderabad_Point_0.5x0.625deg",
                "is_proxy_weather": True,
                "coordinates": {"latitude": 17.3617, "longitude": 78.4752, "elevation_m": 494.59},
                "limitation_note": "MERRA-2 weather inputs represent a single Hyderabad/Telangana grid cell proxy for All-India targets.",
            }
    if split_groups_summary:
        feature_defs.update(split_groups_summary)
    if spec.task_name == "anomaly_detection":
        if is_version_at_least(config.dataset_version, 5, 1):
            feature_defs.update({
                "display_task_name": "statistical_telemetry_anomaly_detection",
                "public_task_alias": "statistical_telemetry_anomaly_detection",
                "warning": "Contains 0 verified hardware faults; must not be presented as confirmed battery failure diagnosis.",
            })
        feature_defs.update({
            "statistical_anomaly_column": "is_statistical_anomaly",
            "confirmed_fault_column": "is_confirmed_fault",
            "has_confirmed_fault_labels": False,
            "target_semantics": "statistical_outlier_only_no_verified_fault_labels",
        })
    (task_dir / "feature_definitions.json").write_text(json.dumps(feature_defs, indent=2), encoding="utf-8")

    version_meta = {
        "dataset_version": config.dataset_version if config.dataset_version != "v1" else "v1.0.0",
        "pipeline_run_id": pipeline_run_id,
        "generated_at": generated_at,
        "row_counts": {"total": n, "train": len(train_df), "val": len(val_df), "test": len(test_df)},
        "time_ranges": {
            "train": [str(train_df[spec.timestamp_col].min()), str(train_df[spec.timestamp_col].max())],
            "val": [str(val_df[spec.timestamp_col].min()), str(val_df[spec.timestamp_col].max())],
            "test": [str(test_df[spec.timestamp_col].min()), str(test_df[spec.timestamp_col].max())],
        },
        "baselines": baselines,
    }
    (task_dir / "dataset_version.json").write_text(json.dumps(version_meta, indent=2), encoding="utf-8")
    return {**feature_defs, **version_meta}


def run_milestone10(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
    pipeline_run_id: str | None = None,
) -> dict[str, object]:
    """Run Stages 14 & 15: feature engineering + chronological model-ready prep."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone10", log_file=config.model_ready_log)

    started_at = _utc_now()
    if config.dataset_version != "v1" and not pipeline_run_id:
        import uuid
        pipeline_run_id = f"m10_{uuid.uuid4().hex[:8]}"
    feature_lineage = build_all_features(config, pipeline_run_id=pipeline_run_id)
    config.features_lineage_json.write_text(
        json.dumps({"generated_at": started_at, "dataset_version": config.dataset_version, "pipeline_run_id": pipeline_run_id, "feature_datasets": feature_lineage}, indent=2),
        encoding="utf-8",
    )
    config.features_report_json.write_text(
        json.dumps({
            "generated_at": started_at,
            "dataset_version": config.dataset_version,
            "pipeline_run_id": pipeline_run_id,
            "feature_datasets_count": len(feature_lineage),
            "total_feature_rows": sum(item["row_count"] for item in feature_lineage),
            "feature_datasets": feature_lineage,
        }, indent=2),
        encoding="utf-8",
    )

    tasks_summary: list[dict[str, Any]] = []
    specs_to_run = list(TASK_SPECS) + (list(V5_1_TASK_SPECS) if is_version_at_least(config.dataset_version, 5, 1) else [])
    for spec in specs_to_run:
        res = _prepare_single_task(spec, config, started_at, pipeline_run_id=pipeline_run_id)
        if res is not None:
            tasks_summary.append(res)

    completed_at = _utc_now()
    report = {
        "generated_at": completed_at,
        "dataset_version": config.dataset_version,
        "pipeline_run_id": pipeline_run_id,
        "feature_datasets_count": len(feature_lineage),
        "model_ready_tasks_count": len(tasks_summary),
        "tasks": tasks_summary,
    }
    config.model_ready_report_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    do_pg, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if do_pg:
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone10_features_and_models",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={"feature_datasets": len(feature_lineage), "model_ready_tasks": len(tasks_summary)},
            required=pg_required,
        )

    logger.info("milestone10_completed pg_run_id=%s features=%d model_tasks=%d", pg_run_id, len(feature_lineage), len(tasks_summary))
    return {
        "dataset_version": config.dataset_version,
        "pipeline_run_id": pipeline_run_id,
        "feature_datasets": len(feature_lineage),
        "model_ready_tasks": len(tasks_summary),
        "task_names": [t["task_name"] for t in tasks_summary],
        "pg_run_id": pg_run_id,
    }
