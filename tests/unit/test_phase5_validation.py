"""Phase 5 regression tests for reconciler isolation, scenario contracts, and manifests."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pandas as pd
from pydantic import ValidationError
import pytest

from data_platform.config import load_pipeline_config
from data_platform.contracts.scenario_contract import (
    validate_battery_optimization,
    validate_scenario_bundle,
)
from data_platform.reconciliation.reconciler import run_milestone8


def test_reconciler_v2_writes_only_to_v2_paths(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    cfg_v1 = load_pipeline_config(project_root=tmp_path, dataset_version="v1")
    cfg_v2 = load_pipeline_config(project_root=tmp_path, dataset_version="v2")

    # Seed minimal v1 report that must remain untouched
    cfg_v1.reconciliation_report_json.parent.mkdir(parents=True, exist_ok=True)
    cfg_v1.reconciliation_report_json.write_text('{"sentinel": "v1_untouched"}', encoding="utf-8")

    # Seed minimal v2 Silver daily_demand with dataset_version column
    dem_p = cfg_v2.silver_dir / "india" / "demand" / "daily_demand.parquet"
    dem_p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "date": ["2024-01-01"],
        "telangana": [150.0],
        "total": [150.0],
        "total_mwh": [150000.0],
        "dataset_version": ["v2"],
    }).to_parquet(dem_p, index=False)

    import logging
    logging.getLogger("gridguard.milestone8").handlers.clear()
    res = run_milestone8(project_root=tmp_path, sync_postgres=False, dataset_version="v2")
    assert res["failed"] == 0
    assert cfg_v2.reconciliation_report_json.exists()
    assert cfg_v2.reconciliation_log.exists()
    assert json.loads(cfg_v1.reconciliation_report_json.read_text(encoding="utf-8")) == {"sentinel": "v1_untouched"}


def test_scenario_and_battery_contracts_validate_and_reject_invalid() -> None:
    valid_bundle = {
        "default_scenario_id": "baseline_normal",
        "scenarios": [
            {
                "scenario_id": "baseline_normal",
                "scenario_type": "baseline",
                "network_name": "SimBench_Hybrid_Twin",
                "parameters": {
                    "demand_multiplier": 1.0,
                    "solar_multiplier": 1.0,
                    "wind_multiplier": 1.0,
                    "battery_available": True,
                    "diesel_cap_ratio": 1.0,
                    "outage_lines": [],
                },
                "created_at": "2026-11-29T00:00:00Z",
            }
        ],
    }
    parsed = validate_scenario_bundle(valid_bundle)
    assert parsed.default_scenario_id == "baseline_normal"

    bad_bundle = {**valid_bundle, "default_scenario_id": "missing_id"}
    with pytest.raises(ValidationError):
        validate_scenario_bundle(bad_bundle)

    bad_params = json.loads(json.dumps(valid_bundle))
    bad_params["scenarios"][0]["parameters"]["diesel_cap_ratio"] = 1.5
    with pytest.raises(ValidationError):
        validate_scenario_bundle(bad_params)

    valid_bat = {
        "origin": "India_BESS_Telemetry",
        "ess_max_kwh": 30.72,
        "max_charge_kw": 15.0,
        "max_discharge_kw": 15.0,
        "charge_efficiency": 0.95,
        "discharge_efficiency": 0.95,
        "roundtrip_efficiency": 0.9025,
        "soc_min_pct": 15.0,
        "soc_max_pct": 95.0,
        "soc_initial_pct": 41.88,
    }
    assert validate_battery_optimization(valid_bat).ess_max_kwh == 30.72

    bad_bat = {**valid_bat, "soc_initial_pct": 99.0}
    with pytest.raises(ValidationError):
        validate_battery_optimization(bad_bat)
