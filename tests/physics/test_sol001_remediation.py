"""Tests for SOL-001 root-cause analyzer, NOAA solar elevation, and v5.2 solar physics rules."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from data_platform.config import load_pipeline_config
from data_platform.validation.energy_physics import run_energy_physics_validation
from data_platform.validation.energy_physics.solar_root_cause_analyzer import (
    compute_india_max_solar_elevation_deg,
    correct_confirmed_solar_errors,
    investigate_solar_records,
)


def test_india_solar_elevation_day_vs_night() -> None:
    ts = pd.Series(
        [
            datetime(2024, 6, 21, 0, 0),   # midnight IST -> night everywhere
            datetime(2024, 6, 21, 12, 0),  # noon IST -> high daytime elevation
            datetime(2024, 12, 21, 19, 0), # winter 19:00 IST -> true night across all India
            datetime(2024, 6, 21, 19, 0),  # summer 19:00 IST -> still daylight in western/northern India
        ]
    )
    elev = compute_india_max_solar_elevation_deg(ts)
    assert elev[0] < -20.0
    assert elev[1] > 75.0
    assert elev[2] < 0.0
    assert elev[3] > 0.0


def test_selective_solar_correction_preserves_raw() -> None:
    df = pd.DataFrame(
        {
            "timestamp_hour": [datetime(2024, 6, 21, 2, 0), datetime(2024, 6, 21, 12, 0)],
            "solar_mw": [1234.5, 45000.0],
            "wind_mw": [1000.0, 2000.0],
            "renewable_total_mw": [2234.5, 47000.0],
            "astronomic_night_flag": [True, False],
        }
    )
    analyzed = investigate_solar_records(df)
    assert bool(analyzed.loc[0, "solar_night_positive"]) is True
    assert bool(analyzed.loc[1, "solar_night_positive"]) is False

    fixed = correct_confirmed_solar_errors(analyzed, analyzed["solar_night_positive"])
    assert float(fixed.loc[0, "solar_mw_raw"]) == 1234.5
    assert float(fixed.loc[0, "solar_mw_corrected"]) == 0.0
    assert bool(fixed.loc[0, "solar_correction_flag"]) is True
    assert float(fixed.loc[1, "solar_mw_corrected"]) == 45000.0
    assert bool(fixed.loc[1, "solar_correction_flag"]) is False


def test_v5_2_solar_rules_all_pass(tmp_path: Path) -> None:
    cfg = load_pipeline_config(config_path=Path(__file__).resolve().parents[2] / "config_v5_1" / "pipeline.yaml", dataset_version="v5.2")
    res = run_energy_physics_validation(cfg, reference_version="v5.2", report_dir=tmp_path)
    by_id = {r["rule_id"]: r for r in res["rules"]}
    for rid in ("SOL-001", "SOL-002", "SOL-003", "SOL-004", "SOL-005", "SOL-006"):
        assert by_id[rid]["classification"] == "PASS"
        assert by_id[rid]["invalid_count"] == 0
