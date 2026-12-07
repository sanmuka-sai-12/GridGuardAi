"""Expanding-window backtesting and cross-cell Battery SOH sensitivity analysis (M8)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ml.common.schemas import TaskContract
from ml.evaluation.metrics import compute_regression_metrics
from ml.evaluation.time_split import generate_expanding_windows
from ml.features import build_task_features
from ml.models.baselines import build_ridge_pipeline
from ml.models.boosting import (
    build_catboost_pipeline,
    build_hist_gbm_pipeline,
    build_lightgbm_pipeline,
    build_residual_linear_lgbm_pipeline,
    build_xgboost_pipeline,
)
from ml.models.tree import build_random_forest_pipeline
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS


def _instantiate_from_spec(
    model_family: str,
    best_params: dict[str, Any],
    feature_columns: list[str],
    bounds: dict[str, Any],
    n_jobs: int,
    random_state: int,
):
    common = {
        "clip_lower": bounds["clip_lower"],
        "clip_upper": bounds["clip_upper"],
        "night_zero_feature": bounds["night_zero_feature"],
    }
    if model_family == "ridge_m3":
        return build_ridge_pipeline(feature_columns, random_state=random_state, **best_params, **common)
    if model_family == "random_forest":
        return build_random_forest_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **best_params, **common)
    if model_family == "hist_gbm":
        return build_hist_gbm_pipeline(feature_columns, random_state=random_state, **best_params, **common)
    if model_family == "xgboost":
        return build_xgboost_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **best_params, **common)
    if model_family == "lightgbm":
        return build_lightgbm_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **best_params, **common)
    if model_family == "catboost":
        return build_catboost_pipeline(feature_columns, thread_count=n_jobs, random_state=random_state, **best_params, **common)
    if model_family == "residual_linear_lgbm":
        return build_residual_linear_lgbm_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **best_params, **common)
    raise ValueError(f"Unsupported model family in backtesting: {model_family!r}")


def backtest_timeseries_task(
    full_df: pd.DataFrame,
    contract: TaskContract,
    model_family: str,
    best_params: dict[str, Any],
    *,
    n_folds: int = 3,
    n_jobs: int = 4,
    random_state: int = 42,
) -> dict[str, Any]:
    """Run expanding-window chronological backtesting across train+val+test sequence."""
    ts_col = contract.timestamp_column
    assert ts_col is not None
    aug_df, feature_cols, _ = build_task_features(full_df, contract, include_engineered=True)
    folds = generate_expanding_windows(aug_df, ts_col, n_folds=n_folds, min_train_ratio=0.50)
    bounds = REGRESSION_TASK_BOUNDS[contract.task_id]

    fold_records: list[dict[str, Any]] = []
    for fold_id, tr_df, ev_df in folds:
        est = _instantiate_from_spec(model_family, best_params, feature_cols, bounds, n_jobs, random_state)
        y_tr = pd.to_numeric(tr_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_ev = pd.to_numeric(ev_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        est.fit(tr_df, y_tr)
        preds = est.predict(ev_df)
        metrics = compute_regression_metrics(y_ev, preds)
        fold_records.append({
            "fold": fold_id,
            "train_rows": int(len(tr_df)),
            "eval_rows": int(len(ev_df)),
            "eval_start": str(pd.to_datetime(ev_df[ts_col]).min()),
            "eval_end": str(pd.to_datetime(ev_df[ts_col]).max()),
            "metrics": metrics,
        })

    rmses = [r["metrics"]["rmse"] for r in fold_records if r["metrics"]["rmse"] is not None]
    r2s = [r["metrics"]["r2"] for r in fold_records if r["metrics"]["r2"] is not None]
    return {
        "task_id": contract.task_id,
        "model": model_family,
        "n_folds": len(fold_records),
        "mean_rmse": round(float(np.mean(rmses)), 4) if rmses else None,
        "std_rmse": round(float(np.std(rmses)), 4) if rmses else None,
        "mean_r2": round(float(np.mean(r2s)), 6) if r2s else None,
        "folds": fold_records,
    }


def cross_cell_battery_sensitivity(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    contract: TaskContract,
    model_family: str,
    best_params: dict[str, Any],
    *,
    n_jobs: int = 4,
    random_state: int = 42,
) -> dict[str, Any]:
    """Evaluate single-cell vs multi-cell (RW9+RW10 -> RW11) SOH transfer stability."""
    tr_f, feature_cols, _ = build_task_features(train_df, contract, include_engineered=True)
    va_f, _, _ = build_task_features(val_df, contract, include_engineered=True)
    te_f, _, _ = build_task_features(test_df, contract, include_engineered=True)
    bounds = REGRESSION_TASK_BOUNDS[contract.task_id]

    scenarios = [
        ("RW9_to_RW10", tr_f, va_f),
        ("RW9_to_RW11", tr_f, te_f),
        ("RW10_to_RW11", va_f, te_f),
        ("RW9_plus_RW10_to_RW11", pd.concat([tr_f, va_f], ignore_index=True), te_f),
    ]
    out_rows: list[dict[str, Any]] = []
    for name, src, dst in scenarios:
        est = _instantiate_from_spec(model_family, best_params, feature_cols, bounds, n_jobs, random_state)
        y_src = pd.to_numeric(src[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_dst = pd.to_numeric(dst[contract.target_column], errors="coerce").to_numpy(dtype=float)
        est.fit(src, y_src)
        preds = est.predict(dst)
        out_rows.append({
            "scenario": name,
            "train_rows": int(len(src)),
            "eval_rows": int(len(dst)),
            "metrics": compute_regression_metrics(y_dst, preds),
        })
    return {
        "task_id": contract.task_id,
        "model": model_family,
        "scenarios": out_rows,
    }
