"""Controlled feature-group ablation studies across forecasting & SOH tasks (M9)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from ml.common.schemas import TaskContract
from ml.evaluation.metrics import compute_regression_metrics
from ml.features import FEATURE_GROUP_MAP, build_task_features
from ml.models.baselines import build_ridge_pipeline
from ml.models.boosting import build_lightgbm_pipeline
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS


def _filter_out_group(cols: list[str], tokens: tuple[str, ...]) -> list[str]:
    return [c for c in cols if not any(tok in c for tok in tokens)]


def run_feature_ablation(
    train_raw: pd.DataFrame,
    test_raw: pd.DataFrame,
    contract: TaskContract,
    *,
    random_state: int = 42,
    n_jobs: int = 4,
) -> dict[str, Any]:
    """Compare Full M3, Contract Base-Only, No-Weather, No-Rolling, and Temporal-Only variants."""
    train_df, m3_cols, _ = build_task_features(train_raw, contract, include_engineered=True)
    test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)
    base_cols = list(contract.approved_features)
    bounds = REGRESSION_TASK_BOUNDS[contract.task_id]

    y_tr = pd.to_numeric(train_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
    y_te = pd.to_numeric(test_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

    variants: dict[str, list[str]] = {
        "full_m3_features": m3_cols,
        "contract_base_only": base_cols,
        "without_weather_astronomy": _filter_out_group(m3_cols, FEATURE_GROUP_MAP["weather_astronomy"]),
        "without_rolling_stats": _filter_out_group(m3_cols, FEATURE_GROUP_MAP["rolling"]),
        "without_lag_features": _filter_out_group(m3_cols, FEATURE_GROUP_MAP["lags"]),
    }

    # Use Ridge on strongly trending national/solar series and LightGBM on stationary/nonlinear tasks
    use_ridge = contract.task_id in ("demand_daily_energy_mu", "demand_daily_peak_mw", "solar_generation_hourly")
    rows: list[dict[str, Any]] = []
    for name, cols in variants.items():
        if not cols:
            continue
        nf = bounds["night_zero_feature"] if bounds["night_zero_feature"] in cols else None
        if use_ridge:
            est = build_ridge_pipeline(
                cols,
                alpha=10.0,
                clip_lower=bounds["clip_lower"],
                clip_upper=bounds["clip_upper"],
                night_zero_feature=nf,
                random_state=random_state,
            )
        else:
            est = build_lightgbm_pipeline(
                cols,
                n_estimators=180,
                learning_rate=0.05,
                num_leaves=23,
                n_jobs=n_jobs,
                random_state=random_state,
                clip_lower=bounds["clip_lower"],
                clip_upper=bounds["clip_upper"],
                night_zero_feature=nf,
            )
        est.fit(train_df, y_tr)
        preds = est.predict(test_df)
        rows.append({
            "variant": name,
            "probe_model": "ridge" if use_ridge else "lightgbm",
            "n_features": len(cols),
            "test_metrics": compute_regression_metrics(y_te, preds),
        })

    return {"task_id": contract.task_id, "ablation_results": rows}
