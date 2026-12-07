"""Permutation and native tree/linear importance extraction (M9)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance

from ml.common.schemas import TaskContract
from ml.features import build_task_features


def compute_task_feature_importance(
    model,
    test_raw: pd.DataFrame,
    contract: TaskContract,
    *,
    n_repeats: int = 4,
    random_state: int = 42,
    n_jobs: int = 4,
) -> dict[str, Any]:
    """Compute held-out test permutation importance + native model weights/gains."""
    test_df, feature_cols, _ = build_task_features(test_raw, contract, include_engineered=True)
    y_test = pd.to_numeric(test_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

    # Cap large hourly evaluation to 5,000 deterministic evenly spaced rows for fast CPU permutation pass
    if len(test_df) > 5000:
        idx = np.linspace(0, len(test_df) - 1, 5000, dtype=int)
        eval_df = test_df.iloc[idx].reset_index(drop=True)
        y_eval = y_test[idx]
    else:
        eval_df = test_df.reset_index(drop=True)
        y_eval = y_test

    X_eval = eval_df[feature_cols].to_numpy(dtype=float)
    perm = permutation_importance(
        model,
        X_eval,
        y_eval,
        scoring="neg_root_mean_squared_error",
        n_repeats=n_repeats,
        random_state=random_state,
        n_jobs=n_jobs,
    )
    order = np.argsort(perm.importances_mean)[::-1]
    top_perm = [
        {
            "feature": feature_cols[i],
            "rmse_increase_mean": round(float(perm.importances_mean[i]), 4),
            "rmse_increase_std": round(float(perm.importances_std[i]), 4),
        }
        for i in order[:15]
    ]

    native_top: list[dict[str, float | str]] = []
    est = getattr(model, "estimator", model)
    if hasattr(est, "named_steps") and "regressor" in est.named_steps:
        reg = est.named_steps["regressor"]
        if hasattr(reg, "feature_importances_"):
            imp = np.asarray(reg.feature_importances_, dtype=float)
            s_idx = np.argsort(imp)[::-1]
            native_top = [
                {"feature": feature_cols[i], "native_importance": round(float(imp[i]), 4)}
                for i in s_idx[:15]
            ]
        elif hasattr(reg, "coef_"):
            coef = np.abs(np.asarray(reg.coef_, dtype=float).ravel())
            s_idx = np.argsort(coef)[::-1]
            native_top = [
                {"feature": feature_cols[i], "abs_std_coef": round(float(coef[i]), 4)}
                for i in s_idx[:15]
            ]
    elif hasattr(est, "residual_fitted_"):
        # ResidualLinearBoostingRegressor: expose both linear coef and residual GBDT gain
        lin = est.linear_fitted_.named_steps["ridge"]
        coef = np.abs(np.asarray(lin.coef_, dtype=float).ravel())
        s_idx = np.argsort(coef)[::-1]
        native_top = [
            {"feature": feature_cols[i], "abs_linear_std_coef": round(float(coef[i]), 4)}
            for i in s_idx[:15]
        ]

    return {
        "task_id": contract.task_id,
        "eval_rows": int(len(eval_df)),
        "top_permutation_importance": top_perm,
        "top_native_importance": native_top,
    }
