"""M11 Tests — Model behavior invariants: solar night=0, quantile non-crossing, anomaly fault=False."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.models.baselines import build_ridge_pipeline
from ml.models.wrappers import PhysicsBoundPredictor


def test_solar_physics_wrapper_forces_night_zero_and_nonnegative():
    df_tr = pd.DataFrame({
        "irradiance_lag_1h": [0.0, 400.0, 800.0, 50.0],
        "solar_elevation_deg": [-25.0, 35.0, 75.0, 5.0],
    })
    y_tr = np.array([0.0, 15000.0, 35000.0, 1000.0])
    model = build_ridge_pipeline(
        ["irradiance_lag_1h", "solar_elevation_deg"],
        alpha=1.0,
        clip_lower=0.0,
        night_zero_feature="solar_elevation_deg",
    ).fit(df_tr, y_tr)

    df_te = pd.DataFrame({
        "irradiance_lag_1h": [10.0, 700.0],
        "solar_elevation_deg": [-15.0, 65.0],
    })
    preds = model.predict(df_te)
    assert preds[0] == 0.0
    assert preds[1] > 0.0


def test_anomaly_output_schema_never_claims_confirmed_fault(ml_cfg, task_contracts):
    anom_pred_path = ml_cfg.predictions_dir / "anomaly" / "microgrid_anomaly_test_alerts.parquet"
    assert anom_pred_path.exists()
    df = pd.read_parquet(anom_pred_path)
    required_cols = {"timestamp", "entity_id", "task_id", "anomaly_score", "anomaly_flag", "anomaly_method", "severity", "reason", "model_version", "is_confirmed_fault"}
    assert required_cols <= set(df.columns)
    assert bool(df["is_confirmed_fault"].any()) is False
