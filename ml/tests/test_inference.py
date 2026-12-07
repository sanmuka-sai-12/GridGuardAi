"""M11 Tests — End-to-end EnergyPredictor inference, interval bounds, SHA-256 verification, and invalid-input rejection."""

from __future__ import annotations

import numpy as np
import pytest

from ml.common.exceptions import InvalidInputError, LeakageViolationError
from ml.data_access.modelready_reader import load_task_splits
from ml.inference import EnergyPredictor


def test_inference_roundtrip_and_serialization_parity(ml_cfg, task_contracts):
    for tid in ("demand_daily_energy_mu", "solar_generation_hourly", "battery_soh_rw", "feeder_ceew_bareilly"):
        c = task_contracts[tid]
        pred = EnergyPredictor(tid, cfg=ml_cfg).load_model()
        meta = pred.get_metadata()
        assert len(meta["artifact_sha256"]) == 64

        te_full = load_task_splits(ml_cfg, c)[2].iloc[:5].copy()
        keep_cols = [col for col in [*c.approved_features, c.timestamp_column] if col and col in te_full.columns]
        te_raw = te_full[keep_cols].copy()
        out = pred.predict_interval(te_raw)
        assert out["n_predictions"] == 5
        for row in out["predictions"]:
            assert np.isfinite(row["prediction"])
            assert row["p10"] <= row["p50"] <= row["p90"]

        # Single-dict payload test
        single_rec = te_raw.iloc[0].to_dict()
        single_out = pred.predict_interval(single_rec)
        assert single_out["n_predictions"] == 1
        assert np.isclose(single_out["predictions"][0]["prediction"], out["predictions"][0]["prediction"], atol=1e-4)

    # Anomaly inference smoke (excluding reference label column as required in production)
    anom_c = task_contracts["anomaly_battery_microgrid"]
    anom_pred = EnergyPredictor("anomaly_battery_microgrid", cfg=ml_cfg).load_model()
    anom_te = load_task_splits(ml_cfg, anom_c)[2].iloc[:4]
    anom_in = anom_te[[*anom_c.approved_features, anom_c.timestamp_column]]
    anom_out = anom_pred.predict(anom_in)
    assert anom_out["n_predictions"] == 4
    assert all(r["is_confirmed_fault"] is False for r in anom_out["predictions"])
    with pytest.raises(LeakageViolationError):
        anom_pred.predict(anom_te)  # Contains excluded 'is_anomalous' reference label


def test_inference_rejects_missing_columns_and_leakage_and_research_only(ml_cfg, task_contracts):
    with pytest.raises(InvalidInputError):
        EnergyPredictor("diesel_and_simbench_research_only", cfg=ml_cfg)

    bat_c = task_contracts["battery_soh_rw"]
    bat_pred = EnergyPredictor("battery_soh_rw", cfg=ml_cfg).load_model()
    te_raw = load_task_splits(ml_cfg, bat_c)[2].iloc[:2][[*bat_c.approved_features, bat_c.timestamp_column]].copy()
    te_raw["mat_step_index"] = 999
    with pytest.raises(LeakageViolationError):
        bat_pred.predict(te_raw)

    sol_pred = EnergyPredictor("solar_generation_hourly", cfg=ml_cfg).load_model()
    with pytest.raises(InvalidInputError):
        sol_pred.predict({"irradiance_lag_1h": 500.0})
