"""Release A physics validation tests (Improvement 3): synthetic violation checks + live v5.1 validation."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from data_platform.config import load_pipeline_config
from data_platform.validation.energy_physics import run_energy_physics_validation
from data_platform.validation.energy_physics.battery_rules import run_battery_rules
from data_platform.validation.energy_physics.solar_rules import run_solar_rules


def test_physics_engine_catches_synthetic_invalid_solar_and_battery(tmp_path: Path) -> None:
    (tmp_path / "gold" / "renewable").mkdir(parents=True)
    (tmp_path / "gold" / "battery").mkdir(parents=True)

    # Inject negative irradiance and over-1.0 CF
    pd.DataFrame(
        {
            "timestamp": ["2024-01-01 12:00:00"],
            "solar_irradiance_wh_m2": [-50.0],
            "pv_capacity_factor_modeled": [1.25],
            "pv_100kw_modeled_kw": [120.0],
        }
    ).to_parquet(tmp_path / "gold" / "renewable" / "india_renewable_modeled_hourly.parquet", index=False)

    # Inject SOC > 100% and broken SOC+inst_DoD identity
    pd.DataFrame(
        {
            "timestamp": ["2024-01-01 00:00:00"],
            "state_of_charge_pct": [108.0],
            "depth_of_discharge_pct": [10.0],
            "instantaneous_dod_pct": [5.0],
            "ess_max_kwh": [30.72],
            "ess_stored_energy_kwh": [10.0],
            "gap_flag": [False],
        }
    ).to_parquet(tmp_path / "gold" / "battery" / "battery_operations.parquet", index=False)

    con = duckdb.connect()
    try:
        sol = run_solar_rules(con, tmp_path)
        bat = run_battery_rules(con, tmp_path)
    finally:
        con.close()

    assert sol[0]["rule_id"] == "SOL-003-MOD"
    assert sol[0]["classification"] == "INVALID"
    assert sol[0]["invalid_count"] == 3

    assert bat[0]["rule_id"] == "BAT-001"
    assert bat[0]["classification"] == "INVALID"
    assert bat[0]["invalid_count"] >= 2


def test_physics_engine_v51_findings_verified(tmp_path: Path) -> None:
    cfg = load_pipeline_config(dataset_version="v5.2")
    res = run_energy_physics_validation(cfg, reference_version="v5.1", report_dir=tmp_path)

    assert res["total_rules_executed"] == 27
    by_id = {r["rule_id"]: r for r in res["rules"]}
    assert by_id["BAT-001"]["invalid_count"] == 0
    assert by_id["BAT-001"]["classification"] == "VALID_EVENT"
    assert by_id["DEM-003"]["classification"] == "PASS"
    assert by_id["GRD-001"]["classification"] == "VALID_EVENT"
    assert by_id["SOL-001"]["classification"] == "INVALID"
    assert by_id["SOL-001"]["invalid_count"] == 11744
