"""Cross-period generalization and leakage-free NASA Battery SOH research (M9)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from ml.common.schemas import TaskContract
from ml.evaluation.metrics import compute_regression_metrics
from ml.features import build_task_features
from ml.models.baselines import build_ridge_pipeline
from ml.models.boosting import (
    build_catboost_pipeline,
    build_hist_gbm_pipeline,
    build_lightgbm_pipeline,
    build_xgboost_pipeline,
)
from ml.models.tree import build_random_forest_pipeline
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS


def run_battery_soh_research(
    train_raw: pd.DataFrame,
    val_raw: pd.DataFrame,
    test_raw: pd.DataFrame,
    contract: TaskContract,
    *,
    random_state: int = 42,
    n_jobs: int = 4,
) -> dict[str, Any]:
    """Deep research into leakage-free NASA SOH R² (~0.53), algorithm sweep, and M9 physics ratios.

    Compares:
    1. Strict 21-feature production allowlist (RW9 train -> RW10 val -> RW11 test)
    2. Augmented M9 pulse-physics ratios (resistance, voltage span, coulombic rate, STILL excluding
       mat_step_index and event_order_type!)
    3. Multi-cell training (RW9 + RW10 -> RW11 test) to test whether cell-diversity helps transfer.
    """
    bounds = REGRESSION_TASK_BOUNDS["battery_soh_rw"]
    tr_21, cols_21, _ = build_task_features(train_raw, contract, include_engineered=True, experimental_battery_physics=False)
    va_21, _, _ = build_task_features(val_raw, contract, include_engineered=True, experimental_battery_physics=False)
    te_21, _, _ = build_task_features(test_raw, contract, include_engineered=True, experimental_battery_physics=False)

    tr_27, cols_27, man_27 = build_task_features(train_raw, contract, include_engineered=True, experimental_battery_physics=True)
    va_27, _, _ = build_task_features(val_raw, contract, include_engineered=True, experimental_battery_physics=True)
    te_27, _, _ = build_task_features(test_raw, contract, include_engineered=True, experimental_battery_physics=True)

    y_tr = pd.to_numeric(tr_21[contract.target_column], errors="coerce").to_numpy(dtype=float)
    y_va = pd.to_numeric(va_21[contract.target_column], errors="coerce").to_numpy(dtype=float)
    y_te = pd.to_numeric(te_21[contract.target_column], errors="coerce").to_numpy(dtype=float)

    def _run_suite(tr_df, va_df, te_df, cols, label: str) -> list[dict[str, Any]]:
        y_t = pd.to_numeric(tr_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_v = pd.to_numeric(va_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        y_e = pd.to_numeric(te_df[contract.target_column], errors="coerce").to_numpy(dtype=float)
        models = [
            ("ridge_a10", build_ridge_pipeline(cols, alpha=10.0, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"], random_state=random_state)),
            ("random_forest", build_random_forest_pipeline(cols, n_estimators=120, max_depth=12, min_samples_leaf=8, n_jobs=n_jobs, random_state=random_state, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"])),
            ("hist_gbm", build_hist_gbm_pipeline(cols, max_iter=200, learning_rate=0.04, random_state=random_state, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"])),
            ("xgboost", build_xgboost_pipeline(cols, n_estimators=220, learning_rate=0.04, max_depth=5, n_jobs=n_jobs, random_state=random_state, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"])),
            ("lightgbm", build_lightgbm_pipeline(cols, n_estimators=220, learning_rate=0.04, num_leaves=23, n_jobs=n_jobs, random_state=random_state, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"])),
            ("catboost", build_catboost_pipeline(cols, iterations=300, learning_rate=0.04, depth=5, thread_count=n_jobs, random_state=random_state, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"])),
        ]
        out = []
        for mname, est in models:
            est.fit(tr_df, y_t)
            out.append({
                "experiment": label,
                "model": mname,
                "n_features": len(cols),
                "val_rw10": compute_regression_metrics(y_v, est.predict(va_df)),
                "test_rw11": compute_regression_metrics(y_e, est.predict(te_df)),
            })
        return out

    # Compare single-cell strict-21 vs single-cell + experimental-6 vs multi-cell (RW9+RW10 -> RW11)
    suite_21 = _run_suite(tr_21, va_21, te_21, cols_21, "rw9_only_strict_21_allowlist")
    suite_27 = _run_suite(tr_27, va_27, te_27, cols_27, "rw9_only_plus_6_experimental_physics")

    comb_21 = pd.concat([tr_21, va_21], ignore_index=True)
    y_comb = pd.to_numeric(comb_21[contract.target_column], errors="coerce").to_numpy(dtype=float)
    multi_ridge = build_ridge_pipeline(cols_21, alpha=10.0, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"], random_state=random_state).fit(comb_21, y_comb)
    multi_lgb = build_lightgbm_pipeline(cols_21, n_estimators=220, learning_rate=0.04, num_leaves=23, n_jobs=n_jobs, random_state=random_state, clip_lower=bounds["clip_lower"], clip_upper=bounds["clip_upper"]).fit(comb_21, y_comb)

    return {
        "task_id": "battery_soh_rw",
        "experimental_physics_features": man_27["engineered_features"],
        "strict_21_results": suite_21,
        "experimental_27_results": suite_27,
        "multi_cell_rw9_rw10_to_rw11": {
            "ridge_a10": compute_regression_metrics(y_te, multi_ridge.predict(te_21)),
            "lightgbm": compute_regression_metrics(y_te, multi_lgb.predict(te_21)),
        },
        "target_distribution_by_cell": {
            "rw9_train_mean_std_min_max": [round(float(y_tr.mean()), 2), round(float(y_tr.std()), 2), round(float(y_tr.min()), 2), round(float(y_tr.max()), 2)],
            "rw10_val_mean_std_min_max": [round(float(y_va.mean()), 2), round(float(y_va.std()), 2), round(float(y_va.min()), 2), round(float(y_va.max()), 2)],
            "rw11_test_mean_std_min_max": [round(float(y_te.mean()), 2), round(float(y_te.std()), 2), round(float(y_te.min()), 2), round(float(y_te.max()), 2)],
        },
    }
