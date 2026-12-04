"""Comprehensive regression tests for GridGuardAI v4 fixes (Phases 1-4)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from data_platform.config import dataset_version_major, load_pipeline_config
from data_platform.ingestion.pdf_connector import MAX_PDF_SIZE_BYTES, PDFConnector
from data_platform.model_preparation.model_prep import run_milestone10
from data_platform.orchestration.pipeline_runner import run_full_pipeline
from data_platform.reconciliation.reconciler import run_milestone8
from data_platform.simulation_preparation.sim_prep import run_milestone11
from data_platform.transformations.gold_builder import is_suspicious_winter_twilight, run_milestone9
from data_platform.standardization.normalizer import load_standardization_context
from data_platform.transformations.silver_builder import (
    _build_diesel_and_generation_silver,
    _parse_cea_hierarchy,
    run_milestone6_7,
)


def _strict_no_duplicate_keys_load(path: Path) -> object:
    class StrictLoader(yaml.SafeLoader):
        pass

    def _no_dups(loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
        mapping: dict = {}
        for key_node, val_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            if key in mapping:
                raise ValueError(f"Duplicate YAML key detected: {key!r}")
            mapping[key] = loader.construct_object(val_node, deep=deep)
        return mapping

    StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dups)
    return yaml.load(path.read_text(encoding="utf-8"), Loader=StrictLoader)


def test_pipeline_yaml_has_no_duplicate_keys_and_provenance_exists() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    data = _strict_no_duplicate_keys_load(repo_root / "config" / "pipeline.yaml")
    assert isinstance(data, dict)
    prov = _strict_no_duplicate_keys_load(repo_root / "config" / "sources" / "source_provenance.yaml")
    assert isinstance(prov, dict)
    sources = prov.get("sources", [])
    assert len(sources) == 16
    assert all(s.get("official_url") == "UNVERIFIED" for s in sources)


def test_v4_version_paths_isolate_bronze_and_cleaned(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    cfg_v3 = load_pipeline_config(project_root=tmp_path, dataset_version="v3.1")
    cfg_v4 = load_pipeline_config(project_root=tmp_path, dataset_version="v4")

    assert dataset_version_major("v4") == 4
    assert cfg_v3.bronze_dir == tmp_path / "data" / "bronze"
    assert cfg_v3.cleaned_dir == tmp_path / "data" / "cleaned"
    assert cfg_v4.bronze_dir == tmp_path / "data" / "versions" / "v4" / "bronze"
    assert cfg_v4.cleaned_dir == tmp_path / "data" / "versions" / "v4" / "cleaned"
    assert cfg_v4.simulation_report_json == tmp_path / "data" / "versions" / "v4" / "quality_reports" / "simulation_prep_report.json"


def test_cea_hierarchy_parser_separates_totals_and_stations() -> None:
    df = pd.DataFrame([
        {"power_station": "NORTHERN", "col_2": None, "col_3": None, "col_5": None, "col_6": None, "monitored_cap_mw": np.nan, "today_actual_mu": np.nan},
        {"power_station": "REGION TOTAL", "col_2": None, "col_3": None, "col_5": None, "col_6": None, "monitored_cap_mw": 81743.72, "today_actual_mu": 917.40},
        {"power_station": "HARYANA", "col_2": None, "col_3": None, "col_5": None, "col_6": None, "monitored_cap_mw": np.nan, "today_actual_mu": np.nan},
        {"power_station": "STATE TOTAL", "col_2": None, "col_3": None, "col_5": None, "col_6": None, "monitored_cap_mw": 5761.59, "today_actual_mu": 68.39},
        {"power_station": "SECTOR:", "col_2": None, "col_3": None, "col_5": "STATE SECTOR", "col_6": None, "monitored_cap_mw": 2510.0, "today_actual_mu": 19.89},
        {"power_station": "TYPE:", "col_2": None, "col_3": None, "col_5": "THERMAL", "col_6": None, "monitored_cap_mw": 2510.0, "today_actual_mu": 19.89},
        {"power_station": "PANIPAT TPS", "col_2": None, "col_3": None, "col_5": None, "col_6": None, "monitored_cap_mw": 710.0, "today_actual_mu": 0.11},
        {"power_station": "Unit", "col_2": None, "col_3": "6", "col_5": None, "col_6": "S", "monitored_cap_mw": 210.0, "today_actual_mu": 0.0},
        {"power_station": "Note: excludes RES.", "col_2": None, "col_3": None, "col_5": None, "col_6": None, "monitored_cap_mw": np.nan, "today_actual_mu": np.nan},
    ])
    detail, subtotals = _parse_cea_hierarchy(df)
    assert list(detail["row_kind"]) == ["station", "unit"]
    assert detail.loc[1, "station_name"] == "PANIPAT TPS"
    assert detail.loc[1, "unit_number"] == "6"
    assert detail.loc[1, "region"] == "NORTHERN"
    assert detail.loc[1, "state"] == "HARYANA"
    assert detail.loc[1, "sector"] == "STATE SECTOR"
    assert detail.loc[1, "fuel_type"] == "THERMAL"
    assert set(subtotals["row_kind"]) == {"region_total", "state_total", "sector_total", "type_total"}


def test_v4_end_to_end_fixes_battery_diesel_weather_simbench_and_reports(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")

    raw = tmp_path / "data" / "raw"
    (raw / "demand" / "Electricity Demand, Solar and Wind Generation Data").mkdir(parents=True)
    (raw / "grid_network" / "simbench").mkdir(parents=True)
    (raw / "india" / "battery_reference" / "sub").mkdir(parents=True)
    (raw / "india" / "weather" / "humidity").mkdir(parents=True)
    (raw / "india" / "weather" / "solar").mkdir(parents=True)
    (raw / "india" / "weather" / "temperature").mkdir(parents=True)
    (raw / "india" / "weather" / "wind" / "turbine_specs").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)
    (tmp_path / "data" / "reference" / "equipment_specs" / "diesel").mkdir(parents=True)

    # Demand CSVs
    dates = pd.date_range("2024-01-01", periods=35, freq="D").strftime("%Y-%m-%d")
    pd.DataFrame({"Date": dates, "Telangana": np.linspace(150, 180, 35), "Total": np.linspace(4000, 4500, 35)}).to_csv(
        raw / "demand" / "corrected_daily_energy_met_MU.csv", index=False
    )
    pd.DataFrame({"Date": dates, "Telangana": np.linspace(8000, 9000, 35), "Total": np.linspace(180000, 200000, 35)}).to_csv(
        raw / "demand" / "corrected_peak_met_MW.csv", index=False
    )

    # NLDC Report Excel with a 3-hour Wind + Total Generation freeze block
    wb_rows = pd.DataFrame({
        "Timestamp": pd.date_range("2024-01-29 04:00", periods=6, freq="h"),
        "Demand (MW)": [140000.0, 141000.0, 142000.0, 143000.0, 144000.0, 145000.0],
        "Wind (MW)": [4000.0, 4196.54, 4196.54, 4196.54, 4196.54, 4300.0],
        "Solar (MW)": [12.0, 0.0, 0.0, 100.0, 5000.0, 15000.0],
        "Total Generation (MW)": [150000.0, 154645.48, 154645.48, 154645.48, 154645.48, 160000.0],
    })
    wb_rows.to_excel(
        raw / "demand" / "Electricity Demand, Solar and Wind Generation Data" / "January 2024- June 2025.xlsx",
        sheet_name="Report",
        index=False,
    )

    # Battery daily CSV with Row-0 ESS_MAX & DOD(%), plus exact PV - P_GRID - P_BAT - LOAD = 0 balance
    ts_b = pd.date_range("2019-02-13", periods=40, freq="1min")
    pd.DataFrame({
        "TIME": ts_b.strftime("%Y-%m-%d %H:%M:%S"),
        "P_PV": [2.0] * 40,
        "LOAD": [1.5] * 40,
        "P_BAT": [0.3] * 40,
        "P_GRID": [0.2] * 40,
        "SOC_REAL": np.linspace(45.0, 75.0, 40),
        "ESS_MAX": [30.72] + [np.nan] * 39,
        "DOD(%)": [65.53] + [np.nan] * 39,
    }).to_csv(raw / "india" / "battery_reference" / "sub" / "20190213.csv", index=False)

    # CHETNA inventory + daily with unit "0.0", "THERMAL " trailing space, and Oct 29-31 MAHARASHTRA bug
    pd.DataFrame({
        "plant_name": ["AND NICOBAR DG", "BUDGE BUDGE TPS"],
        "state_id": ["Andaman and Nicobar Islands", "West Bengal"],
        "unit": ["0", "0"],
        "type": ["THER (DG)", "THERMAL "],
        "fiscal_year": ["2019-20", "2019-20"],
        "installed_capacity_mw": [20.0, 750.0],
        "net_generation_mu": [10.0, 400.0],
        "emission_factor_ton_mwh": [0.75, 0.92],
        "total_co2ton": [7500.0, 368000.0],
    }).to_csv(raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_inventory.csv", index=False)

    pd.DataFrame({
        "state": ["Andaman and Nicobar Islands", "MAHARASHTRA", "West Bengal", "MAHARASHTRA"],
        "date": ["2019-10-28", "2019-10-29", "2019-10-28", "2019-10-30"],
        "plant_name": ["AND NICOBAR DG", "AND NICOBAR DG", "BUDGE BUDGE TPS", "BUDGE BUDGE TPS"],
        "unit": ["0.0", "0.0", "0.0", "0.0"],
        "type": ["THER (DG)", "THER (DG)", "THERMAL ", "THERMAL "],
        "fiscal_year": ["2019-20", "2019-20", "2019-20", "2019-20"],
        "actual_GWh": [0.05, 0.0, 12.0, 11.5],
        "net_generation": [0.045, 0.0, 11.0, 10.5],
        "outage_flag": ["0", "1", "0", "0"],
        "prediction_flag": ["", "", "", ""],
        "emissions_tons": [37.5, np.nan, 11000.0, 10500.0],
    }).to_csv(raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.csv", index=False)

    # Weather NASA hourly with a -999 sentinel -> NULL -> modeled RE should stay NaN
    pd.DataFrame({
        "YEAR": [2024, 2024], "MO": [1, 1], "DY": [29, 29], "HR": [4, 5], "ALLSKY_SFC_SW_DWN": [0.0, -999.0]
    }).to_csv(raw / "india" / "weather" / "solar" / "Solar_radiation.csv", index=False)
    pd.DataFrame({
        "YEAR": [2024, 2024], "MO": [1, 1], "DY": [29, 29], "HR": [4, 5], "T2M": [25.0, -999.0]
    }).to_csv(raw / "india" / "weather" / "temperature" / "Temperature.csv", index=False)
    pd.DataFrame({
        "YEAR": [2024, 2024], "MO": [1, 1], "DY": [29, 29], "HR": [4, 5], "WS10M": [6.0, -999.0]
    }).to_csv(raw / "india" / "weather" / "wind" / "wind.csv", index=False)
    pd.DataFrame({
        "Wind Speed [m/s]": [3.0, 6.0, 12.0, 25.0],
        "Power [kW]": [0.0, 600.0, 3400.0, 3400.0],
    }).to_csv(raw / "india" / "weather" / "wind" / "turbine_specs" / "IEA_Reference_3.4MW_130.csv", index=False)

    # SimBench minimal + autumn DST duplicate local timestamps 30.10.2016 02:00..02:45
    sb = raw / "grid_network" / "simbench"
    pd.DataFrame({"id": ["B1"], "type": ["busbar"], "vmSetp": [1.0], "vaSetp": [0.0], "vmR": [20.0], "vmMin": [0.9], "vmMax": [1.1], "subnet": ["MV1"], "voltLvl": ["5"]}).to_csv(sb / "Node.csv", sep=";", index=False)
    pd.DataFrame({"id": ["LD1"], "node": ["B1"], "profile": ["H0-A"], "pLoad": [1.5], "qLoad": [0.2], "sR": [2.0], "subnet": ["MV1"], "voltLvl": ["5"]}).to_csv(sb / "Load.csv", sep=";", index=False)
    dst_times = [
        "30.10.2016 01:45",
        "30.10.2016 02:00", "30.10.2016 02:15", "30.10.2016 02:30", "30.10.2016 02:45",
        "30.10.2016 02:00", "30.10.2016 02:15", "30.10.2016 02:30", "30.10.2016 02:45",
        "30.10.2016 03:00",
    ]
    pd.DataFrame({"time": dst_times, "H0-A_pload": np.linspace(0.4, 0.9, len(dst_times))}).to_csv(sb / "LoadProfile.csv", sep=";", index=False)

    res = run_full_pipeline(project_root=tmp_path, sync_postgres=False, dataset_version="v4")
    assert res["status"] == "success"
    assert res["execution_mode"] == "full"
    assert res["data_pipeline_validated"] is True

    v4_gold = tmp_path / "data" / "versions" / "v4" / "gold"
    v4_silver = tmp_path / "data" / "versions" / "v4" / "silver"
    v4_mr = tmp_path / "data" / "versions" / "v4" / "model_ready"

    # Check NLDC report source, freeze flag, and removed duplicate solar_clean_mw
    dem_h = pq.read_table(v4_gold / "demand" / "india_demand_hourly.parquet").to_pandas()
    assert "solar_clean_mw" not in dem_h.columns
    assert set(dem_h["source"]) == {"nldc_report_hourly"}
    assert dem_h["generation_freeze_flag"].sum() == 4

    # Check Battery daily summary & zero-variance feature pruning in model_ready
    bat_daily = pq.read_table(v4_gold / "battery" / "battery_daily_summary.parquet").to_pandas()
    assert abs(float(bat_daily.loc[0, "daily_dod_pct"]) - 65.53) < 1e-4
    bat_s = pq.read_table(v4_silver / "india" / "battery" / "battery_observations.parquet").to_pandas()
    assert np.allclose(bat_s["instantaneous_dod_pct"], 100.0 - bat_s["state_of_charge_pct"])

    anom_defs = json.loads((v4_mr / "anomaly_detection" / "feature_definitions.json").read_text(encoding="utf-8"))
    assert anom_defs["zero_variance_features_in_train"] == []
    assert "depth_of_discharge_pct" not in anom_defs["feature_columns"]

    # Check CHETNA Oct 29-31 repair, unit canonicalization, and emission_status
    dsl_gold = pq.read_table(v4_gold / "diesel" / "diesel_fleet_daily.parquet").to_pandas()
    assert set(dsl_gold["state_name"]) == {"Andaman and Nicobar Islands"}
    assert set(dsl_gold["unit"]) == {"0"}
    assert dsl_gold["installed_capacity_mw"].notna().all()
    assert "zero_generation_no_emissions" in set(dsl_gold["emission_status"])

    # Check modeled RE preserves NaN when NASA -999 sentinel became NULL
    mod = pq.read_table(v4_gold / "renewable" / "india_renewable_modeled_hourly.parquet").to_pandas()
    assert mod["pv_100kw_modeled_kw"].isna().sum() == 1
    assert bool(mod.loc[1, "weather_input_complete"]) is False

    # Check SimBench DST timestamps preserved distinctly in ts_utc
    sb_prof = pq.read_table(v4_silver / "simbench" / "profiles" / "LoadProfile.parquet").to_pandas()
    assert len(sb_prof) == len(dst_times)
    assert sb_prof["ts_utc"].nunique() == len(dst_times)

    # Check simulation report landed cleanly inside versions/v4/quality_reports
    assert (tmp_path / "data" / "versions" / "v4" / "quality_reports" / "simulation_prep_report.json").exists()


def test_b05_cea_hierarchy_subtotals_tracked_in_silver_lineage(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")
    cfg = load_pipeline_config(project_root=tmp_path, dataset_version="v4")
    ctx = load_standardization_context(cfg.unit_mappings_yaml, cfg.geography_dict_yaml)

    cols = [
        "power_station", "col_2", "col_3", "col_4", "col_5", "col_6", "col_7",
        "monitored_cap_mw", "today_prog_mu", "today_actual_mu", "fy_prog_mu", "fy_actual_mu",
        "coal_stock_days", "cap_under_outage_mw", "outage_date", "col_16", "expected_sync_date", "remarks",
    ]
    rows = [
        {c: None for c in cols} | {"power_station": "NORTHERN"},
        {c: None for c in cols} | {"power_station": "REGION TOTAL", "monitored_cap_mw": 81743.72, "today_actual_mu": 917.4},
        {c: None for c in cols} | {"power_station": "HARYANA"},
        {c: None for c in cols} | {"power_station": "PANIPAT TPS", "monitored_cap_mw": 710.0, "today_actual_mu": 0.11},
    ]
    cleaned_gen = cfg.cleaned_dir / "india" / "generation" / "cea_gen.parquet"
    cleaned_gen.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame(rows)), cleaned_gen)

    bronze_path = cfg.bronze_dir / "india" / "generation" / "cea_gen.parquet"
    rec = {
        "relative_path": "data/raw/india/generation/cea_gen.pdf",
        "bronze_output_path": bronze_path.relative_to(cfg.project_root).as_posix(),
    }
    lineage: list[dict[str, object]] = []
    _build_diesel_and_generation_silver(cfg, ctx, [], [rec], lineage)

    paths = {item["silver_path"]: item for item in lineage}
    assert "data/versions/v4/silver/india/generation/regional_generation_reference.parquet" in paths
    assert "data/versions/v4/silver/india/generation/regional_generation_subtotals.parquet" in paths
    assert paths["data/versions/v4/silver/india/generation/regional_generation_reference.parquet"]["row_count"] == 1
    assert paths["data/versions/v4/silver/india/generation/regional_generation_subtotals.parquet"]["row_count"] == 1
    assert len(list(cfg.silver_dir.rglob("*.parquet"))) == len(lineage)

    # Verify deterministic META_FLAGS column order (unaffected by PYTHONHASHSEED)
    d_chk, _ = _parse_cea_hierarchy(
        pd.DataFrame([{
            "power_station": "PANIPAT TPS", "monitored_cap_mw": 710.0,
            "missing_fields_count": 0, "quality_flag": "ok",
            "is_business_key_duplicate": False, "outlier_flag": "",
        }])
    )
    assert list(d_chk.columns[-4:]) == ["missing_fields_count", "quality_flag", "is_business_key_duplicate", "outlier_flag"]


def test_b05_requirements_lock_matches_active_environment() -> None:
    import importlib.metadata as importlib_md

    repo_root = Path(__file__).resolve().parents[2]
    lock_lines = (repo_root / "requirements-lock.txt").read_text(encoding="utf-8").splitlines()
    pinned: dict[str, str] = {}
    for line in lock_lines:
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("--"):
            continue
        assert "==" in s, f"Unpinned line in requirements-lock.txt: {s}"
        pkg, ver = s.split("==", 1)
        pinned[pkg] = ver

    drifted: list[str] = []
    for pkg, expected_ver in pinned.items():
        actual_ver = importlib_md.version(pkg)
        if actual_ver != expected_ver:
            drifted.append(f"{pkg}: lock={expected_ver}, env={actual_ver}")
    assert not drifted, f"Environment drift detected: {drifted}"
    assert "torch" in pinned and "+cu" in pinned["torch"]
    assert "scikit-learn" in pinned and "xgboost" in pinned and "lightgbm" in pinned


def test_b04_target_quality_policies_mask_night_drop_outages_and_freeze(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")
    cfg = load_pipeline_config(project_root=tmp_path, dataset_version="v4")

    # Build synthetic silver nldc_generation_hourly + weather covering 60 hours with:
    # - 1 zero-demand SCADA outage (row 10)
    # - 3-hour solar freeze (rows 15..17)
    # - mild night solar offset <= 500 MW at 22:00 & 01:00 (should be 0-masked in model_ready, intact in Gold)
    # - severe night solar corruption > 500 MW at 02:00 & 23:00 (should be dropped in model_ready, intact in Gold)
    ts = pd.date_range("2025-03-01 00:00:00", periods=60, freq="h")
    hrs = ts.hour
    demand = np.full(60, 175000.0) + np.arange(60) * 150.0
    demand[10] = 0.0  # SCADA dropout
    wind = np.full(60, 4200.0) + (np.arange(60) % 7) * 80.0
    solar = np.where((hrs >= 6) & (hrs <= 18), 35000.0 + (np.arange(60) % 12) * 120.0, 120.0)
    solar[15:18] = 64300.61  # 3-hour stuck solar value (spans day/night or any hrs)
    solar[2] = 28000.0  # 02:00 IST severe night spike > 500 MW
    solar[23] = 32000.0  # 23:00 IST severe night spike > 500 MW

    silver_gen = cfg.silver_dir / "india" / "generation" / "nldc_generation_hourly.parquet"
    silver_gen.parent.mkdir(parents=True, exist_ok=True)
    nldc_df = pd.DataFrame({
        "timestamp": ts,
        "demand_mw": demand,
        "wind_mw": wind,
        "solar_mw": solar,
        "total_generation_mw": demand + 2000.0,
        "source_dataset": "nldc_report_hourly",
        "generation_freeze_flag": False,
    })
    pq.write_table(pa.Table.from_pandas(nldc_df, preserve_index=False), silver_gen)

    silver_wx = cfg.silver_dir / "india" / "weather" / "nasa_weather_hourly.parquet"
    silver_wx.parent.mkdir(parents=True, exist_ok=True)
    wx_df = pd.DataFrame({
        "timestamp": ts,
        "temperature_2m_c": 24.0 + np.sin(np.arange(60) / 4.0) * 5.0,
        "specific_humidity_g_kg": 11.0,
        "solar_irradiance_wh_m2": np.where((hrs >= 6) & (hrs <= 18), 650.0, 0.0),
        "wind_speed_10m_ms": 4.5,
    })
    pq.write_table(pa.Table.from_pandas(wx_df, preserve_index=False), silver_wx)

    wt_p = cfg.silver_dir / "equipment" / "wind_turbine_power_curves.parquet"
    wt_p.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({
                "wind_speed_m_s": [0.0, 3.0, 12.0, 25.0],
                "power_kw": [0.0, 50.0, 3400.0, 0.0],
                "turbine_model": ["IEA_Reference_3.4MW_130"] * 4,
            }),
            preserve_index=False,
        ),
        wt_p,
    )

    run_milestone9(project_root=tmp_path, sync_postgres=False, dataset_version="v4")
    dem_h = pq.read_table(cfg.gold_dir / "demand" / "india_demand_hourly.parquet").to_pandas()
    # Gold preserves original standardized values while attaching diagnostic flags
    assert float(dem_h.loc[10, "demand_mw"]) == 0.0
    assert bool(dem_h.loc[10, "demand_scada_outage_flag"]) is True
    assert dem_h["solar_freeze_flag"].iloc[15:18].all()
    assert bool(dem_h.loc[2, "solar_night_corrupt_flag"]) is True
    assert bool(dem_h.loc[23, "solar_night_corrupt_flag"]) is True
    assert float(dem_h.loc[0, "solar_mw"]) == 120.0

    run_milestone10(project_root=tmp_path, sync_postgres=False, dataset_version="v4")
    dem_all = pd.concat([
        pq.read_table(cfg.model_ready_dir / "demand_forecasting" / f"{sp}.parquet").to_pandas()
        for sp in ("train", "val", "test")
    ], ignore_index=True)
    assert (dem_all["demand_mw"] > 0.0).all()

    sol_all = pd.concat([
        pq.read_table(cfg.model_ready_dir / "solar_forecasting" / f"{sp}.parquet").to_pandas()
        for sp in ("train", "val", "test")
    ], ignore_index=True)
    sol_hrs = pd.to_datetime(sol_all["timestamp_hour"]).dt.hour
    assert (sol_all.loc[sol_hrs.isin([20, 21, 22, 23, 0, 1, 2, 3, 4]), "solar_mw"] == 0.0).all()
    assert not (sol_all["solar_mw"] > 64000.0).any()

    sol_defs = json.loads((cfg.model_ready_dir / "solar_forecasting" / "feature_definitions.json").read_text(encoding="utf-8"))
    assert sol_defs["readiness_status"] == "validated_with_documented_proxy"
    assert sol_defs["weather_proxy_metadata"]["weather_spatial_scope"] == "Hyderabad_Point_0.5x0.625deg"
    assert sol_defs["data_quality_policy"]["dropped_counts"]["solar_night_corrupt_gt500mw"] >= 2
    assert sol_defs["data_quality_policy"]["masked_counts"]["astronomic_night_zero_masked"] >= 1


def test_ml_solar_01_winter_twilight_detection_preservation_and_eval_blocks(tmp_path: Path) -> None:
    # 1. Direct unit checks on is_suspicious_winter_twilight helper
    assert is_suspicious_winter_twilight(pd.Timestamp("2024-12-15 19:00:00"), 6061.35, 0.0, 0.0) is True
    # Summer evening June 19:00 preserved
    assert is_suspicious_winter_twilight(pd.Timestamp("2024-06-15 19:00:00"), 950.0, 0.0, 0.0) is False
    # Missing irradiance NEVER treated as zero
    assert is_suspicious_winter_twilight(pd.Timestamp("2024-12-15 19:00:00"), 6061.35, np.nan, 0.0) is False
    assert is_suspicious_winter_twilight(pd.Timestamp("2024-12-15 19:00:00"), 6061.35, 0.0, None) is False
    # Valid dusk irradiance > 0 at 18:00 preserved
    assert is_suspicious_winter_twilight(pd.Timestamp("2025-02-23 19:00:00"), 810.64, 34.67, 0.0) is False

    # 2. End-to-end Gold + Features + ModelReady propagation & evaluation blocks
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")
    cfg = load_pipeline_config(project_root=tmp_path, dataset_version="v4")

    # 72 hours across Dec 14-16 winter + synthetic half-hour LST->IST weather timestamps (:30 IST)
    ts = pd.date_range("2024-12-14 00:00:00", periods=72, freq="h")
    hrs = ts.hour
    solar = np.where((hrs >= 7) & (hrs <= 17), 38000.0 + (np.arange(72) % 10) * 150.0, 40.0)
    # Two winter 19:00 anomalies with zero aligned irradiance -> MUST be flagged & dropped
    solar[19] = 5427.29   # 2024-12-14 19:00
    solar[43] = 6061.35   # 2024-12-15 19:00
    # One winter 19:00 anomaly where weather is missing (NaN) -> MUST NOT treat missing as zero
    solar[67] = 1200.00   # 2024-12-16 19:00

    silver_gen = cfg.silver_dir / "india" / "generation" / "nldc_generation_hourly.parquet"
    silver_gen.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({
                "timestamp": ts,
                "demand_mw": 180000.0 + np.arange(72) * 100.0,
                "wind_mw": 4500.0 + (np.arange(72) % 5) * 90.0,
                "solar_mw": solar,
                "total_generation_mw": 185000.0 + np.arange(72) * 100.0,
                "source_dataset": "nldc_report_hourly",
                "generation_freeze_flag": False,
            }),
            preserve_index=False,
        ),
        silver_gen,
    )

    # Weather timestamps at :30 IST matching real NASA_LST_78E -> ts_ist conversion; leave Dec 16 18:30 as NaN
    w_ts = pd.date_range("2024-12-13 23:30:00", periods=74, freq="h")
    w_hrs = w_ts.hour
    irr = np.where((w_hrs >= 7) & (w_hrs <= 16), 550.0, 0.0).astype(float)
    irr[w_ts == pd.Timestamp("2024-12-16 18:30:00")] = np.nan
    silver_wx = cfg.silver_dir / "india" / "weather" / "nasa_weather_hourly.parquet"
    silver_wx.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({
                "timestamp": w_ts - pd.Timedelta(minutes=30),
                "ts_ist": w_ts,
                "temperature_2m_c": 22.0 + np.sin(np.arange(74) / 4.0) * 4.0,
                "specific_humidity_g_kg": 10.0,
                "solar_irradiance_wh_m2": irr,
                "wind_speed_10m_ms": 3.5,
            }),
            preserve_index=False,
        ),
        silver_wx,
    )
    wt_p = cfg.silver_dir / "equipment" / "wind_turbine_power_curves.parquet"
    wt_p.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"wind_speed_m_s": [0.0, 3.0, 12.0, 25.0], "power_kw": [0.0, 50.0, 3400.0, 0.0], "turbine_model": ["IEA"] * 4}),
            preserve_index=False,
        ),
        wt_p,
    )

    run_milestone9(project_root=tmp_path, sync_postgres=False, dataset_version="v4")
    dem_h = pq.read_table(cfg.gold_dir / "demand" / "india_demand_hourly.parquet").to_pandas()
    # Gold preserves original solar_mw while setting flags accurately
    assert float(dem_h.loc[19, "solar_mw"]) == 5427.29
    assert float(dem_h.loc[43, "solar_mw"]) == 6061.35
    assert bool(dem_h.loc[19, "solar_twilight_corruption_flag"]) is True
    assert bool(dem_h.loc[43, "solar_twilight_corruption_flag"]) is True
    assert dem_h.loc[19, "solar_physical_consistency_flag"] == "winter_twilight_zero_irradiance_gt500mw"
    # Dec 16 19:00 has missing irradiance -> must NOT be flagged as twilight corruption
    assert bool(dem_h.loc[67, "solar_irradiance_missing_flag"]) is True
    assert bool(dem_h.loc[67, "solar_twilight_corruption_flag"]) is False

    run_milestone10(project_root=tmp_path, sync_postgres=False, dataset_version="v4")
    for task in ("solar_forecasting", "renewable_forecasting"):
        tdir = cfg.model_ready_dir / task
        fdef = json.loads((tdir / "feature_definitions.json").read_text(encoding="utf-8"))
        dver = json.loads((tdir / "dataset_version.json").read_text(encoding="utf-8"))
        disp = json.loads((tdir / "excluded_row_dispositions.json").read_text(encoding="utf-8"))
        assert fdef["data_quality_policy"]["dropped_counts"]["solar_twilight_corruption_gt500mw"] == 2
        assert disp["count"] == 2
        assert all(d["exclusion_reason"] == "winter_twilight_zero_irradiance_gt500mw" for d in disp["dispositions"])

        blocks = dver["baselines"]["solar_evaluation_blocks"]
        assert set(blocks.keys()) == {
            "all_hours_test", "daylight_only_test", "nighttime_only_test", "extreme_p90_daylight_test"
        }
        if task == "solar_forecasting" and blocks["nighttime_only_test"]["sample_count"] > 0:
            # Zero-variance nighttime solar target must emit r2=None (null in JSON)
            assert blocks["nighttime_only_test"]["r2"] is None



