"""Error analysis & Solar Extreme P90 daylight extrapolation investigation (M9)."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from ml.common.schemas import MLConfig, TaskContract
from ml.evaluation.metrics import compute_regression_metrics
from ml.features import build_task_features


def investigate_solar_extreme_p90(
    cfg: MLConfig,
    train_raw: pd.DataFrame,
    test_raw: pd.DataFrame,
    contract: TaskContract,
) -> dict[str, Any]:
    """Quantify why un-detrended trees fail on Solar Extreme P90 daylight vs linear/residual ML.

    Verifies capacity-growth regime shift (train max MW vs test max MW) and compares every M5
    model's overall vs daylight vs extreme_p90_daylight R², RMSE, and MBE from M5 metrics.
    """
    train_df, _, _ = build_task_features(train_raw, contract, include_engineered=True)
    test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)

    y_tr = train_df[contract.target_column].to_numpy(dtype=float)
    y_te = test_df[contract.target_column].to_numpy(dtype=float)
    day_tr = train_df["is_astronomic_daylight"].to_numpy(dtype=float) > 0.5
    day_te = test_df["is_astronomic_daylight"].to_numpy(dtype=float) > 0.5

    p90_thr_tr = float(np.quantile(y_tr[day_tr & (y_tr > 1.0)], 0.90))
    ext_te_mask = day_te & (y_te >= p90_thr_tr)
    exceeds_train_max = int(np.sum(y_te > np.max(y_tr)))

    m5_solar = json.loads((cfg.metrics_dir / "advanced" / "solar_generation_hourly.json").read_text(encoding="utf-8"))
    model_p90_rows = []
    for rec in m5_solar["models"]:
        sub = rec["test_subgroups"]
        model_p90_rows.append({
            "model": rec["model"],
            "overall_rmse": sub["overall"]["rmse"],
            "overall_r2": sub["overall"]["r2"],
            "daylight_r2": sub["daylight_only"]["r2"],
            "extreme_p90_rmse": sub["extreme_p90_daylight"]["rmse"],
            "extreme_p90_r2": sub["extreme_p90_daylight"]["r2"],
            "extreme_p90_mbe": sub["extreme_p90_daylight"]["mbe"],
        })

    # Inspect worst residual hours of the selected solar champion
    pred_df = pd.read_parquet(cfg.predictions_dir / "advanced" / "solar_generation_hourly_best.parquet")
    pred_test = pred_df[pred_df["split"] == "test"].copy()
    pred_test["abs_res"] = pred_test["residual"].abs()
    worst_5 = pred_test.sort_values("abs_res", ascending=False).head(5)[
        ["timestamp", "y_true", "y_pred", "residual"]
    ].to_dict(orient="records")
    for r in worst_5:
        r["timestamp"] = str(r["timestamp"])

    return {
        "task_id": "solar_generation_hourly",
        "selected_champion": m5_solar["selected_model"],
        "train_max_mw": round(float(np.max(y_tr)), 2),
        "test_max_mw": round(float(np.max(y_te)), 2),
        "test_hours_exceeding_entire_train_max": exceeds_train_max,
        "train_daylight_p90_threshold_mw": round(p90_thr_tr, 2),
        "test_extreme_p90_count": int(np.sum(ext_te_mask)),
        "test_extreme_p90_mean_mw": round(float(np.mean(y_te[ext_te_mask])), 2),
        "model_p90_comparison": model_p90_rows,
        "worst_5_test_episodes": worst_5,
    }
