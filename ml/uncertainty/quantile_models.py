"""Quantile regressors and split-conformal calibration around M5 point predictions."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import Pipeline

from ml.models.wrappers import PhysicsBoundPredictor
from ml.preprocessing.pipelines import build_preprocessing_pipeline


def enforce_monotonic_quantiles(p10: np.ndarray, p50: np.ndarray, p90: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ensure ``p10 <= p50 <= p90`` pointwise without altering ordering validity."""
    stacked = np.vstack([p10, p50, p90])
    stacked.sort(axis=0)
    return stacked[0], stacked[1], stacked[2]


def fit_conformal_quantile_bundle(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    feature_columns: list[str],
    target_column: str,
    point_model,
    *,
    bounds: dict[str, Any],
    random_state: int = 42,
) -> dict[str, Any]:
    """Fit P10/P50/P90 quantile models on ``train`` and calibrate conformal correction on ``val``.

    Also records signed validation residual conformal intervals around ``point_model`` so
    trending targets (where direct quantile trees cannot extrapolate) maintain calibrated
    empirical coverage centered directly on the extrapolating point forecast.
    """
    y_train = pd.to_numeric(train_df[target_column], errors="coerce").to_numpy(dtype=float)
    y_val = pd.to_numeric(val_df[target_column], errors="coerce").to_numpy(dtype=float)
    X_train = train_df[feature_columns].to_numpy(dtype=float)

    q_models: dict[float, PhysicsBoundPredictor] = {}
    for q in (0.10, 0.50, 0.90):
        prep = build_preprocessing_pipeline(scale_method=None, clip_outliers=False)
        hgb = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=q,
            max_iter=200,
            learning_rate=0.05,
            max_leaf_nodes=31,
            min_samples_leaf=25,
            l2_regularization=2.0,
            random_state=random_state,
        )
        wrapper = PhysicsBoundPredictor(
            estimator=Pipeline([("prep", prep), ("qreg", hgb)]),
            feature_columns=feature_columns,
            clip_lower=bounds["clip_lower"],
            clip_upper=bounds["clip_upper"],
            night_zero_feature=bounds["night_zero_feature"],
        )
        wrapper.fit(train_df, y_train)
        q_models[q] = wrapper

    # Conformalize quantile models using CQR nonconformity score max(q10 - y, y - q90) on val
    q10_val = q_models[0.10].predict(val_df)
    q90_val = q_models[0.90].predict(val_df)
    cqr_scores = np.maximum(q10_val - y_val, y_val - q90_val)
    n_val = len(y_val)
    cqr_level = min(np.ceil((n_val + 1) * 0.80) / n_val, 1.0)
    cqr_margin = float(np.quantile(cqr_scores, cqr_level))

    # Split conformal around point forecast using empirical asymmetric validation residuals (y - y_hat).
    # For solar (where nighttime is physically forced to 0.0), calibrate exclusively on active daylight hours.
    point_val = np.asarray(point_model.predict(val_df), dtype=float)
    res_val = y_val - point_val
    nf = bounds.get("night_zero_feature")
    if nf and nf in val_df.columns:
        active_mask = pd.to_numeric(val_df[nf], errors="coerce").to_numpy(dtype=float) > 0.0
        res_active = res_val[active_mask] if np.sum(active_mask) >= 50 else res_val
    else:
        res_active = res_val
    q_low_res = float(np.quantile(res_active, 0.10))
    q_high_res = float(np.quantile(res_active, 0.90))
    abs_res = np.abs(res_active)
    n_act = len(res_active)
    act_level = min(np.ceil((n_act + 1) * 0.80) / max(n_act, 1), 1.0)
    sym_margin = float(np.quantile(abs_res, act_level))

    return {
        "feature_columns": list(feature_columns),
        "bounds": dict(bounds),
        "q10_model": q_models[0.10],
        "q50_model": q_models[0.50],
        "q90_model": q_models[0.90],
        "cqr_margin": cqr_margin,
        "conformal_asym_low_offset": q_low_res,
        "conformal_asym_high_offset": q_high_res,
        "conformal_sym_margin": sym_margin,
    }
