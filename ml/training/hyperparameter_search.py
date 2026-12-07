"""Validation-only bounded hyperparameter search across classical ML families."""

from __future__ import annotations

from typing import Any

import pandas as pd

from ml.evaluation.metrics import compute_regression_metrics
from ml.models.baselines import select_best_ridge
from ml.models.boosting import (
    build_catboost_pipeline,
    build_hist_gbm_pipeline,
    build_lightgbm_pipeline,
    build_residual_linear_lgbm_pipeline,
    build_xgboost_pipeline,
)
from ml.models.tree import build_random_forest_pipeline

CATBOOST_TASKS = frozenset({"feeder_ceew_bareilly", "battery_soh_rw", "feeder_godishala_hourly"})


def _eval_candidates(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    target_column: str,
    candidates: list[tuple[dict[str, Any], object]],
) -> tuple[object, dict[str, Any], dict[str, float | int | None]]:
    y_train = pd.to_numeric(train_df[target_column], errors="coerce").to_numpy(dtype=float)
    y_val = pd.to_numeric(val_df[target_column], errors="coerce").to_numpy(dtype=float)

    best_model = None
    best_params: dict[str, Any] = {}
    best_metrics: dict[str, float | int | None] = {}
    best_rmse = float("inf")

    for params, model in candidates:
        model.fit(train_df, y_train)
        pred = model.predict(val_df)
        metrics = compute_regression_metrics(y_val, pred)
        rmse = float(metrics["rmse"]) if metrics["rmse"] is not None else float("inf")
        if rmse < best_rmse:
            best_rmse = rmse
            best_model = model
            best_params = params
            best_metrics = metrics

    assert best_model is not None
    return best_model, best_params, best_metrics


def tune_family_on_validation(
    family: str,
    task_id: str,
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    feature_columns: list[str],
    target_column: str,
    *,
    bounds: dict[str, Any],
    n_jobs: int = 4,
    random_state: int = 42,
) -> tuple[object, dict[str, Any], dict[str, float | int | None]]:
    """Run bounded grid candidates (3–4 configs) strictly against validation RMSE."""
    common_bounds = {
        "clip_lower": bounds["clip_lower"],
        "clip_upper": bounds["clip_upper"],
        "night_zero_feature": bounds["night_zero_feature"],
    }

    if family == "ridge_m3":
        model, alpha, val_m = select_best_ridge(
            train_df,
            val_df,
            feature_columns,
            target_column,
            alphas=(0.1, 1.0, 10.0, 100.0, 500.0),
            random_state=random_state,
            **common_bounds,
        )
        return model, {"alpha": alpha}, val_m

    if family == "random_forest":
        rf_grid = [
            {"n_estimators": 120, "max_depth": 10, "min_samples_leaf": 8},
            {"n_estimators": 120, "max_depth": 14, "min_samples_leaf": 4},
            {"n_estimators": 120, "max_depth": 18, "min_samples_leaf": 2},
        ]
        cands = [
            (p, build_random_forest_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **p, **common_bounds))
            for p in rf_grid
        ]
        return _eval_candidates(train_df, val_df, target_column, cands)

    if family == "hist_gbm":
        hgb_grid = [
            {"max_iter": 200, "learning_rate": 0.04, "max_leaf_nodes": 31, "min_samples_leaf": 30, "l2_regularization": 5.0},
            {"max_iter": 250, "learning_rate": 0.05, "max_leaf_nodes": 31, "min_samples_leaf": 20, "l2_regularization": 1.0},
            {"max_iter": 250, "learning_rate": 0.08, "max_leaf_nodes": 45, "min_samples_leaf": 15, "l2_regularization": 2.0},
        ]
        cands = [
            (p, build_hist_gbm_pipeline(feature_columns, random_state=random_state, **p, **common_bounds))
            for p in hgb_grid
        ]
        return _eval_candidates(train_df, val_df, target_column, cands)

    if family == "xgboost":
        xgb_grid = [
            {"n_estimators": 220, "learning_rate": 0.04, "max_depth": 4, "reg_lambda": 5.0},
            {"n_estimators": 250, "learning_rate": 0.05, "max_depth": 6, "reg_lambda": 2.0},
            {"n_estimators": 250, "learning_rate": 0.07, "max_depth": 7, "reg_lambda": 5.0},
        ]
        cands = [
            (p, build_xgboost_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **p, **common_bounds))
            for p in xgb_grid
        ]
        return _eval_candidates(train_df, val_df, target_column, cands)

    if family == "lightgbm":
        lgb_grid = [
            {"n_estimators": 220, "learning_rate": 0.04, "num_leaves": 23, "min_child_samples": 30, "reg_lambda": 5.0},
            {"n_estimators": 250, "learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 20, "reg_lambda": 2.0},
            {"n_estimators": 250, "learning_rate": 0.07, "num_leaves": 45, "min_child_samples": 15, "reg_lambda": 2.0},
        ]
        cands = [
            (p, build_lightgbm_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **p, **common_bounds))
            for p in lgb_grid
        ]
        return _eval_candidates(train_df, val_df, target_column, cands)

    if family == "catboost":
        cb_grid = [
            {"iterations": 300, "learning_rate": 0.04, "depth": 5, "l2_leaf_reg": 6.0},
            {"iterations": 350, "learning_rate": 0.06, "depth": 6, "l2_leaf_reg": 4.0},
        ]
        cands = [
            (p, build_catboost_pipeline(feature_columns, thread_count=n_jobs, random_state=random_state, **p, **common_bounds))
            for p in cb_grid
        ]
        return _eval_candidates(train_df, val_df, target_column, cands)

    if family == "residual_linear_lgbm":
        res_grid = [
            {"ridge_alpha": 10.0, "n_estimators": 150, "learning_rate": 0.03, "num_leaves": 15, "min_child_samples": 30, "reg_lambda": 10.0},
            {"ridge_alpha": 50.0, "n_estimators": 200, "learning_rate": 0.04, "num_leaves": 23, "min_child_samples": 20, "reg_lambda": 5.0},
            {"ridge_alpha": 100.0, "n_estimators": 220, "learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 20, "reg_lambda": 5.0},
        ]
        cands = [
            (p, build_residual_linear_lgbm_pipeline(feature_columns, n_jobs=n_jobs, random_state=random_state, **p, **common_bounds))
            for p in res_grid
        ]
        return _eval_candidates(train_df, val_df, target_column, cands)

    raise ValueError(f"Unknown model family: {family!r}")
