"""Regression tests for Phase 3 semantic, temporal-alignment, and scientific audit."""

from __future__ import annotations

from pathlib import Path
import shutil

import duckdb
import pandas as pd

from data_platform.config import load_pipeline_config
from data_platform.reporting.semantic_audit import (
    audit_battery_semantics,
    audit_demand_transition,
    audit_diesel_semantics,
    audit_geographic_compatibility,
    audit_weather_semantics,
    run_semantic_audit,
)


def _init_cfg(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    return load_pipeline_config(project_root=tmp_path)


def test_battery_sign_soc_gap_and_duplicate_detection(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path)
    bat_p = cfg.silver_dir / "india" / "battery" / "battery_observations.parquet"
    bat_p.parent.mkdir(parents=True, exist_ok=True)

    # Synthetic 1-min data obeying PV - P_GRID - P_BAT - LOAD = 0, with one SOC>100 and one 120s gap + dup
    df = pd.DataFrame({
        "timestamp": ["2019-02-13 00:00:00", "2019-02-13 00:01:00", "2019-02-13 00:01:00", "2019-02-13 00:03:00"],
        "source_file": ["f1.csv"] * 4,
        "pv_power_kw": [5.0, 5.0, 5.0, 0.0],
        "load_power_kw": [2.0, 2.0, 2.0, 3.0],
        "battery_power_kw": [2.0, 2.0, 2.0, -3.0],   # +2 charging, -3 discharging
        "grid_power_kw": [1.0, 1.0, 1.0, 0.0],
        "battery_energy_kwh": [2.0 / 60.0, 2.0 / 60.0, 2.0 / 60.0, -3.0 / 60.0],
        "ess_max_kwh": [30.72] * 4,
        "ess_initial_kwh": [15.0] * 4,
        "state_of_charge_pct": [50.0, 51.0, 105.0, 49.0],
        "delta_ess_kwh": [0.50 * 30.72, 0.51 * 30.72, 1.05 * 30.72, 0.49 * 30.72],
        "depth_of_discharge_pct": [50.0, 49.0, 0.0, 51.0],
        "bdr_kwh": [10.0, None, None, None],
    })
    df.to_parquet(bat_p, index=False)

    con = duckdb.connect()
    try:
        checks, details = audit_battery_semantics(con, cfg)
    finally:
        con.close()

    by_id = {c["check_id"]: c for c in checks}
    assert by_id["BAT-01"]["verification_status"] == "passed"
    assert by_id["BAT-01"]["observed_results"]["best_combination"]["grid_sign"] == -1
    assert by_id["BAT-01"]["observed_results"]["best_combination"]["battery_sign"] == -1
    assert details["soc_out_of_range_rows"] == 1
    assert by_id["BAT-02"]["verification_status"] == "warning"
    assert by_id["BAT-03"]["verification_status"] == "failed"
    assert details["within_file_duplicate_timestamps"] == 1
    assert details["dt_non_60s_intervals"] >= 1


def test_demand_transition_and_gap_detection(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path)
    dem_p = cfg.gold_dir / "demand" / "india_demand_hourly.parquet"
    dem_p.parent.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame({
        "timestamp_hour": pd.to_datetime([
            "2023-12-31 22:00:00",
            "2023-12-31 23:00:00",
            "2024-01-01 00:00:00",
            "2024-01-01 02:00:00",  # 1-hour gap
        ]),
        "demand_mw": [160000.0, 165000.0, 180000.0, 185000.0],
        "solar_mw": [0.0, 0.0, 0.0, 0.0],
        "wind_mw": [4000.0, 4100.0, 4200.0, 4300.0],
    })
    df.to_parquet(dem_p, index=False)

    con = duckdb.connect()
    try:
        checks, analysis = audit_demand_transition(con, cfg)
    finally:
        con.close()

    assert analysis["pre_2024"]["hours"] == 2
    assert analysis["post_2024"]["hours"] == 2
    assert analysis["non_1h_gaps"] == 1
    assert checks[0]["verification_status"] == "failed"


def test_weather_timezone_and_unit_conversion_checks(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path)
    solar_csv = tmp_path / "data" / "raw" / "india" / "weather" / "solar" / "Solar_radiation.csv"
    solar_csv.parent.mkdir(parents=True, exist_ok=True)
    solar_csv.write_text("-BEGIN HEADER-\nDates (month/day/year): 01/01/2021 through 01/02/2021 in LST\n-END HEADER-\n", encoding="utf-8")

    wx_h = cfg.gold_dir / "weather" / "india_weather_hourly.parquet"
    wx_h.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"timestamp": pd.to_datetime(["2024-01-01 00:00:00"]), "temperature_2m_c": [20.0]}).to_parquet(wx_h, index=False)

    dem_h = cfg.gold_dir / "demand" / "india_demand_hourly.parquet"
    dem_h.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"timestamp_hour": pd.to_datetime(["2024-01-01 00:00:00"]), "demand_mw": [180000.0], "solar_mw": [0.0], "wind_mw": [4000.0]}).to_parquet(dem_h, index=False)

    wx_d = cfg.silver_dir / "india" / "weather" / "telangana_weather_daily.parquet"
    wx_d.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "2m_temperature_mean": [300.15],
        "2m_temperature_mean_c": [27.0],
        "ssrd_mean_wh_m2": [220.0],
        "total_cloud_cover_mean": [0.35],
        "wind_speed_10m_mean_ms": [2.5],
    }).to_parquet(wx_d, index=False)

    con = duckdb.connect()
    try:
        checks, details = audit_weather_semantics(con, cfg)
    finally:
        con.close()

    by_id = {c["check_id"]: c for c in checks}
    assert details["nasa_header_timezone"] == "LST"
    assert by_id["WX-01"]["verification_status"] == "warning"
    assert by_id["WX-02"]["verification_status"] == "warning"


def test_geographic_compatibility_and_diesel_classification(tmp_path: Path) -> None:
    cfg = _init_cfg(tmp_path)
    dem_f = cfg.features_dir / "demand_hourly_features.parquet"
    dem_f.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"timestamp_hour": ["2024-01-01 00:00:00"], "temperature_2m_c": [22.0]}).to_parquet(dem_f, index=False)

    sb = cfg.gold_dir / "grid" / "simbench_network_summary.parquet"
    sb.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"bus_id": ["B1"], "benchmark_origin": ["SimBench_German_Benchmark"]}).to_parquet(sb, index=False)

    dsl = cfg.gold_dir / "diesel" / "diesel_fleet_daily.parquet"
    dsl.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": ["2024-01-01", "2024-01-02"], "prediction_flag": ["", "S"], "actual_gwh": [0.1, 0.05]}).to_parquet(dsl, index=False)

    con = duckdb.connect()
    try:
        geo = {c["check_id"]: c for c in audit_geographic_compatibility(con, cfg)}
        dsl_checks, dsl_details = audit_diesel_semantics(con, cfg)
    finally:
        con.close()

    assert geo["GEO-01"]["verification_status"] == "warning"
    assert geo["GEO-02"]["verification_status"] == "passed"
    assert dsl_details["modeled_or_predicted_rows"] == 1
    assert dsl_checks[0]["verification_status"] == "warning"


def test_missing_metadata_marks_unverified(tmp_path: Path) -> None:
    _init_cfg(tmp_path)
    rep = run_semantic_audit(project_root=tmp_path)
    assert rep["overall_status"] == "unverified"
    assert (tmp_path / "data" / "quality_reports" / "semantic_audit.json").exists()
    assert (tmp_path / "data" / "quality_reports" / "semantic_audit.md").exists()
