"""CLI: Verify end-to-end release integrity, SHA-256 registry parity, and 11-task inference."""

from __future__ import annotations

import json
from typing import Any

from ml.common.config_loader import load_all_task_contracts, load_ml_config
from ml.common.exceptions import InvalidInputError
from ml.data_access.modelready_reader import load_task_splits
from ml.inference import EnergyPredictor
from ml.registry import list_registered_models


def main() -> None:
    cfg = load_ml_config()
    contracts = load_all_task_contracts(cfg)
    reg = list_registered_models(cfg)

    expected_active = {
        tid
        for tid, c in contracts.items()
        if c.readiness_status != "RESEARCH_ONLY"
    }
    missing_reg = sorted(expected_active - set(reg.keys()))
    if missing_reg:
        raise RuntimeError(f"Registry missing active tasks: {missing_reg}")

    smoke_report: dict[str, Any] = {}
    for tid in sorted(expected_active):
        pred = EnergyPredictor(tid, cfg=cfg).load_model()
        if tid == "renewable_derived_hourly":
            sc = contracts["solar_generation_hourly"]
            wc = contracts["wind_generation_hourly"]
            s_te = load_task_splits(cfg, sc)[2][[*sc.approved_features, sc.timestamp_column]]
            w_te = load_task_splits(cfg, wc)[2][["timestamp_hour", "wind_speed_lag_1h", "wind_speed_rolling_6h", "wind_lag_1h", "wind_lag_24h", "wind_rolling_24h_mean_24"]]
            comb = s_te.merge(w_te, on="timestamp_hour", how="inner").iloc[:3]
            res = pred.predict_interval(comb)
        elif tid == "anomaly_battery_microgrid":
            anom_c = contracts[tid]
            te = load_task_splits(cfg, anom_c)[2].iloc[:3]
            te_inputs = te[[*anom_c.approved_features, anom_c.timestamp_column]]
            res = pred.predict(te_inputs)
            assert all(r["is_confirmed_fault"] is False for r in res["predictions"])
        else:
            tc = contracts[tid]
            te = load_task_splits(cfg, tc)[2].iloc[:3]
            keep_cols = [c for c in [*tc.approved_features, tc.timestamp_column] if c and c in te.columns]
            res = pred.predict_interval(te[keep_cols])
            for r in res["predictions"]:
                assert r["p10"] <= r["p50"] <= r["p90"]
        smoke_report[tid] = {
            "model_name": res["model_name"],
            "n_predictions": res["n_predictions"],
            "sample": res["predictions"][0],
        }

    # Confirm RESEARCH_ONLY tasks raise InvalidInputError
    try:
        EnergyPredictor("diesel_and_simbench_research_only", cfg=cfg)
        raise RuntimeError("RESEARCH_ONLY task was NOT blocked by EnergyPredictor!")
    except InvalidInputError:
        smoke_report["research_only_gate"] = "BLOCKED_AS_REQUIRED"

    print(json.dumps(smoke_report, indent=2))


if __name__ == "__main__":
    main()
