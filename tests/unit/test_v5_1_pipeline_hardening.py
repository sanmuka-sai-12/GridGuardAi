"""Comprehensive regression, schema, leakage, timestamp, and reconciliation tests for GridGuardAI v5.1."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.cleaning.engine import _clean_single_table
from data_platform.config import dataset_version_tuple, ensure_platform_directories, is_version_at_least, load_pipeline_config
from data_platform.model_preparation.model_prep import run_milestone10
from data_platform.reconciliation.reconciler import run_milestone8
from data_platform.standardization.normalizer import load_standardization_context
from data_platform.transformations.gold_builder import run_milestone9
from data_platform.transformations.silver_v5_extensions import (
    _build_battery_external_silver,
    _build_grid_outage_silver,
    _build_grid_sentinel_silver,
    _build_smart_meter_silver,
    _build_substation_load_silver,
    _build_weather_external_silver,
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


def test_v5_1_config_and_provenance_complete_with_no_duplicate_keys() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert dataset_version_tuple("v5.1") == (5, 1)
    assert is_version_at_least("v5.1", 5, 1) is True
    assert is_version_at_least("v5", 5, 1) is False

    cfg = load_pipeline_config(
        project_root=repo_root,
        config_path=repo_root / "config_v5_1" / "pipeline.yaml",
        dataset_version="v5.1",
    )
    assert cfg.cleaning_rules_dir == repo_root / "config_v5_1" / "cleaning_rules"
    assert cfg.bronze_dir == repo_root / "data" / "versions" / "v5.1" / "bronze"

    prov = _strict_no_duplicate_keys_load(repo_root / "config_v5_1" / "sources" / "source_provenance.yaml")
    assert isinstance(prov, dict)
    sources = prov.get("sources", [])
    ids = {s["dataset_id"] for s in sources}
    assert len(sources) == 33  # 16 baseline + 14 new v5 + 3 NetCDF pending
    for expected in (
        "external_battery_nasa_rw",
        "external_battery_alt_aging",
        "india_ceew_smart_meters",
        "india_grid_sentinel",
        "india_daily_power_station_outages",
        "india_godishala_substation_load",
        "india_dist_752node_feeder",
        "india_weather_era5_cities_hourly",
        "india_weather_forecast_archive_hourly",
        "uningested_netcdf_renewable_historical",
    ):
        assert expected in ids


def test_cleaning_honors_drop_exact_duplicate_rows_false() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        bronze = tp / "bronze.parquet"
        cleaned = tp / "cleaned.parquet"
        quar = tp / "quar.parquet"
        # Same TIME and readings across different days while DATE is empty
        df = pd.DataFrame([
            {"DATE": "44197", "TIME": "01-00", "VOLTAGE": 11.5, "CURRENT": 100.0},
            {"DATE": "", "TIME": "02-00", "VOLTAGE": 11.5, "CURRENT": 100.0},
            {"DATE": "44198", "TIME": "01-00", "VOLTAGE": 11.5, "CURRENT": 100.0},
            {"DATE": "", "TIME": "02-00", "VOLTAGE": 11.5, "CURRENT": 100.0},
        ])
        pq.write_table(pa.Table.from_pandas(df, preserve_index=False), bronze)
        res = _clean_single_table(
            bronze_abs=bronze,
            cleaned_abs=cleaned,
            quarantine_abs=quar,
            family="substation_load",
            table_key="godishala.xlsx",
            rules_by_family={
                "substation_load": {
                    "drop_exact_duplicate_rows": False,
                    "essential_columns": ["TIME"],
                    "sentinel_values": [""],
                }
            },
        )
        assert res["rows_in"] == 4
        assert res["rows_accepted"] == 4
        assert res["rows_quarantined"] == 0
        assert res["stats"]["exact_duplicates_removed"] == 0


def test_v5_1_godishala_grid_sentinel_weather_ceew_cea_nasa_end_to_end(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config_v5_1", tmp_path / "config_v5_1")
    shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")
    cfg = load_pipeline_config(
        project_root=tmp_path,
        config_path=tmp_path / "config_v5_1" / "pipeline.yaml",
        dataset_version="v5.1",
    )
    ensure_platform_directories(cfg)
    ctx = load_standardization_context(cfg.unit_mappings_yaml, cfg.geography_dict_yaml)
    lineage: list[dict] = []

    # 1. Godishala with Excel serial date '44197' -> 2021-01-01 + repeated sensor tuple on day 2 + humidity 102%
    sub_cleaned = cfg.cleaned_dir / "substation_load" / "godishala.parquet"
    sub_cleaned.parent.mkdir(parents=True, exist_ok=True)
    god_rows = [
        {"DATE": "44197", "TIME": "01-00", "VOLTAGE": 11.5, "CURRENT": 100.0, "PF": 0.95, "POWER (KW)": np.sqrt(3)*11.5*100.0*0.95, "Temp (F)": 68.0, "Humidity (%)": 102.0, "F1": None},
        {"DATE": None, "TIME": "02-00", "VOLTAGE": 11.5, "CURRENT": 100.0, "PF": 0.95, "POWER (KW)": np.sqrt(3)*11.5*100.0*0.95, "Temp (F)": 68.0, "Humidity (%)": 70.0, "F1": None},
        {"DATE": "44198", "TIME": "01-00", "VOLTAGE": 11.5, "CURRENT": 100.0, "PF": 0.95, "POWER (KW)": np.sqrt(3)*11.5*100.0*0.95, "Temp (F)": 68.0, "Humidity (%)": 70.0, "F1": None},
        {"DATE": None, "TIME": "02-00", "VOLTAGE": 11.5, "CURRENT": 100.0, "PF": 0.95, "POWER (KW)": np.sqrt(3)*11.5*100.0*0.95, "Temp (F)": 68.0, "Humidity (%)": 70.0, "F1": None},
    ]
    pq.write_table(pa.Table.from_pandas(pd.DataFrame(god_rows), preserve_index=False), sub_cleaned)
    _build_substation_load_silver(
        cfg,
        [{"relative_path": "data/raw/godishala.xlsx", "bronze_output_path": "data/versions/v5.1/bronze/substation_load/godishala.parquet", "file_name": "godishala.xlsx"}],
        lineage,
    )
    gdf = pq.read_table(cfg.silver_dir / "india" / "substation_load" / "godishala_33_11kv_hourly.parquet").to_pandas()
    assert len(gdf) == 4
    assert gdf["timestamp"].notna().all()
    assert pd.Timestamp(gdf.loc[1, "timestamp"]) == pd.Timestamp("2021-01-01 02:00:00")
    assert pd.Timestamp(gdf.loc[3, "timestamp"]) == pd.Timestamp("2021-01-02 02:00:00")
    assert float(gdf.loc[0, "humidity_pct"]) == 100.0
    assert float(gdf.loc[0, "raw_humidity_pct"]) == 102.0
    assert gdf.loc[0, "quality_flag"] == "humidity_clamped_gt100"
    assert float(gdf["power_physics_residual_kw"].max()) < 1e-6

    # 2. Grid Sentinel clean hourly (daily leakage stripped) & SCADA clean (PSP gated post-2026-06-01)
    gs_h_clean = cfg.cleaned_dir / "grid_sentinel" / "study1_hourly.parquet"
    gs_sc_clean = cfg.cleaned_dir / "grid_sentinel" / "study2_scada.parquet"
    gs_h_clean.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame([{
        "date": "2024-01-01",
        "datetime": "2024-01-01 01:00:00",
        "national_hourly_demand": 180000.0,
        "northern_region_hourly_demand": 50000.0,
        "western_region_hourly_demand": 55000.0,
        "eastern_region_hourly_demand": 25000.0,
        "southern_region_hourly_demand": 45000.0,
        "north_eastern_region_hourly_demand": 5000.0,
        "evening_peak_demand_total_mw": 210000.0,
        "solar_hr_peak_mw": 200000.0,
    }]), preserve_index=False), gs_h_clean)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame([
        {
            "date": "2025-01-01", "time": "00:00:00", "freq_hz": 50.01, "demand_met_mw": 150000.0, "net_demand_met_mw": 140000.0,
            "total_gen_mw": 155000.0, "solar_mw": 0.0, "wind_mw": 5000.0, "hydro_mw": 10000.0, "nuclear_mw": 6000.0,
            "gas_mw": 3000.0, "thermal_mw": 120000.0, "others_mw": 1000.0, "net_trans_exchange_mw": 0.0,
            "storage_demand_mw": 999.0, "storage_gen_mw": 0.0, "time_max_demand_met_total": "18:30",
        },
        {
            "date": "2026-06-02", "time": "00:00:00", "freq_hz": 50.02, "demand_met_mw": 160000.0, "net_demand_met_mw": 150000.0,
            "total_gen_mw": 165000.0, "solar_mw": 0.0, "wind_mw": 6000.0, "hydro_mw": 11000.0, "nuclear_mw": 6000.0,
            "gas_mw": 3000.0, "thermal_mw": 130000.0, "others_mw": 1000.0, "net_trans_exchange_mw": 0.0,
            "storage_demand_mw": 250.0, "storage_gen_mw": 0.0, "time_max_demand_met_total": "19:00",
        },
    ]), preserve_index=False), gs_sc_clean)
    _build_grid_sentinel_silver(
        cfg, ctx,
        [
            {"relative_path": "data/raw/study1_hourly.csv", "bronze_output_path": "data/versions/v5.1/bronze/grid_sentinel/study1_hourly.parquet", "file_name": "study1_hourly.csv"},
            {"relative_path": "data/raw/study2_scada.csv", "bronze_output_path": "data/versions/v5.1/bronze/grid_sentinel/study2_scada.parquet", "file_name": "study2_scada.csv"},
        ],
        lineage,
    )
    gsh = pq.read_table(cfg.silver_dir / "india" / "grid_sentinel" / "grid_sentinel_hourly_clean.parquet").to_pandas()
    assert "evening_peak_demand_total_mw" not in gsh.columns
    assert "solar_hr_peak_mw" not in gsh.columns
    gsc = pq.read_table(cfg.silver_dir / "india" / "grid_sentinel" / "grid_sentinel_scada_clean.parquet").to_pandas()
    assert "time_max_demand_met_total" not in gsc.columns
    assert pd.isna(gsc.loc[0, "storage_demand_mw"])
    assert bool(gsc.loc[0, "psp_storage_available"]) is False
    assert float(gsc.loc[1, "storage_demand_mw"]) == 250.0
    assert bool(gsc.loc[1, "psp_storage_available"]) is True

    # 3. Open-Meteo GMT -> IST conversion
    raw_wx = tmp_path / "data" / "raw" / "india" / "weather" / "ERA5_HOURLY" / "DELHI.csv"
    raw_wx.parent.mkdir(parents=True, exist_ok=True)
    raw_wx.write_text("latitude,longitude,elevation,utc_offset_seconds,timezone\n28.5,77.25,214.0,0,GMT\n", encoding="utf-8")
    wx_clean = cfg.cleaned_dir / "weather_external" / "delhi.parquet"
    wx_clean.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame([
        {"time": "2024-01-01T07:00", "temperature_2m (°C)": 20.0, "relative_humidity_2m (%)": 50.0, "dew_point_2m (°C)": 10.0, "precipitation (mm)": 0.0, "pressure_msl (hPa)": 1012.0, "wind_speed_10m (km/h)": 10.8, "wind_direction_10m (°)": 180.0, "wind_speed_100m (km/h)": 18.0, "wind_direction_100m (°)": 185.0, "shortwave_radiation (W/m²)": 650.0, "cloud_cover (%)": 10.0}
    ]), preserve_index=False), wx_clean)
    _build_weather_external_silver(
        cfg,
        [{"relative_path": "data/raw/india/weather/ERA5_HOURLY/DELHI.csv", "bronze_output_path": "data/versions/v5.1/bronze/weather_external/delhi.parquet", "file_name": "DELHI.csv"}],
        lineage,
    )
    wdf = pq.read_table(cfg.silver_dir / "india" / "weather_external" / "open_meteo_era5_hourly.parquet").to_pandas()
    assert pd.Timestamp(wdf.loc[0, "timestamp_utc"]) == pd.Timestamp("2024-01-01 07:00:00")
    assert pd.Timestamp(wdf.loc[0, "timestamp_ist"]) == pd.Timestamp("2024-01-01 12:30:00")
    assert wdf.loc[0, "weather_source"] == "open_meteo_era5"
    assert bool(wdf.loc[0, "forecast_horizon_verified"]) is False

    # 4. CEA outages (1 Bhutan row + conflicting duplicate unit-day)
    out_clean = cfg.cleaned_dir / "grid_outage" / "outages.parquet"
    out_clean.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame([
        {"id": "1", "date": "2024-01-01", "region": "Southern", "state_name": "Karnataka", "state_code": "KA", "sector": "State", "station_type": "Thermal", "power_station": "BELLARY", "power_station_unit": "Unit 1", "outage_type": "Forced", "monitored_capacity": 500.0, "cap_under_outage": 250.0, "outage_date": "2024-01-01", "expected_sync_date": "2023-12-30", "remarks": None},
        {"id": "2", "date": "2024-01-01", "region": "Southern", "state_name": "Karnataka", "state_code": "KA", "sector": "State", "station_type": "Thermal", "power_station": "BELLARY", "power_station_unit": "Unit 1", "outage_type": "Forced", "monitored_capacity": 500.0, "cap_under_outage": 500.0, "outage_date": "2024-01-01", "expected_sync_date": None, "remarks": None},
        {"id": "3", "date": "2024-01-02", "region": "Southern", "state_name": "Karnataka", "state_code": "KA", "sector": "State", "station_type": "Thermal", "power_station": "BELLARY", "power_station_unit": "Unit 1", "outage_type": "Forced", "monitored_capacity": 500.0, "cap_under_outage": 300.0, "outage_date": "2024-01-02", "expected_sync_date": "2024-01-05", "remarks": None},
        {"id": "4", "date": "2024-01-01", "region": "Bhutan Imp.", "state_name": "Bhutan", "state_code": "BT", "sector": "Import", "station_type": "Hydro", "power_station": "CHUKHA", "power_station_unit": "1", "outage_type": "Planned", "monitored_capacity": 300.0, "cap_under_outage": 100.0, "outage_date": "2024-01-01", "expected_sync_date": None, "remarks": None},
    ]), preserve_index=False), out_clean)
    _build_grid_outage_silver(
        cfg, ctx,
        [{"relative_path": "data/raw/outages.csv", "bronze_output_path": "data/versions/v5.1/bronze/grid_outage/outages.parquet", "file_name": "outages.csv"}],
        lineage,
    )

    # 5. CEEW smart meter interval SUM vs power cuts
    sm_clean = cfg.cleaned_dir / "smart_meter" / "bareilly.parquet"
    sm_clean.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame([
        {"meter": "BR01", "x_Timestamp": "2020-01-01 00:00:00", "t_kWh": 0.1, "z_Avg Voltage (Volt)": 230.0, "z_Avg Current (Amp)": 1.0, "y_Freq (Hz)": 50.0},
        {"meter": "BR01", "x_Timestamp": "2020-01-01 00:03:00", "t_kWh": 0.0, "z_Avg Voltage (Volt)": 0.0, "z_Avg Current (Amp)": 0.0, "y_Freq (Hz)": 0.0},
        {"meter": "BR01", "x_Timestamp": "2020-01-01 00:06:00", "t_kWh": 0.2, "z_Avg Voltage (Volt)": 200.0, "z_Avg Current (Amp)": 2.0, "y_Freq (Hz)": 49.8},
    ]), preserve_index=False), sm_clean)
    _build_smart_meter_silver(
        cfg,
        [{"relative_path": "data/raw/Bareilly 2020.csv", "bronze_output_path": "data/versions/v5.1/bronze/smart_meter/bareilly.parquet", "file_name": "Bareilly 2020.csv"}],
        lineage,
    )

    # 6. NASA RW9-11 cell-grouped events (3 cells, 12 events)
    nasa_clean = cfg.cleaned_dir / "battery_external" / "event_features_rw9_rw11.parquet"
    nasa_clean.parent.mkdir(parents=True, exist_ok=True)
    nasa_rows = []
    t_sec = 1000.0
    for cell_idx, cell in enumerate(("RW9", "RW10", "RW11")):
        for ev in range(10):
            t_sec += 600.0
            nasa_rows.append({
                "battery": cell,
                "event_type": "discharge",
                "event_order_chronological": ev + 1,
                "date": f"{ev+1:02d}-Apr-2014 0{cell_idx}:00:00",
                "start_abs_time": str(t_sec),
                "end_abs_time": str(t_sec + 300.0),
                "assigned_checkpoint_cycle": ev + 1,
                "label_charge_count": ev + 1,
                "initial_capacity_ah": 2.1,
                "capacity_ah": 2.0 - 0.05 * ev,
                "soh_percent": 95.0 - 2.0 * ev,
                "v_mean": 3.7 - 0.02 * ev,
                "i_mean": 1.5 + 0.05 * ev,
                "temp_mean": 30.0 + 0.5 * ev,
            })
    pq.write_table(pa.Table.from_pandas(pd.DataFrame(nasa_rows), preserve_index=False), nasa_clean)
    _build_battery_external_silver(
        cfg,
        [{"relative_path": "data/raw/Zenodo_processed_dataset_RW9_RW11_20261006/event_features_rw9_rw11.csv", "bronze_output_path": "data/versions/v5.1/bronze/battery_external/event_features_rw9_rw11.parquet", "file_name": "event_features_rw9_rw11.csv"}],
        lineage,
    )

    # Run Gold + ModelReady on v5.1
    gold_res = run_milestone9(project_root=tmp_path, config_path=tmp_path / "config_v5_1" / "pipeline.yaml", sync_postgres=False, dataset_version="v5.1")
    out_strs = " ".join(gold_res["outputs"])
    assert "gold/grid/india_daily_outage_features.parquet" in out_strs
    assert "gold/smart_meter/ceew_hourly.parquet" in out_strs
    assert "gold/substation/godishala_substation_hourly.parquet" in out_strs
    assert "gold/battery/zenodo_nasa_rw_clean.parquet" in out_strs

    # Check CEA dedup + Bhutan exclusion + strict past lag
    cea_g = pq.read_table(cfg.gold_dir / "grid" / "india_daily_outage_features.parquet").to_pandas()
    assert len(cea_g) == 2  # Bhutan dropped, Bellary day 1 deduped from 2 -> 1
    assert float(cea_g.loc[0, "outage_capacity_mw"]) == 500.0
    assert cea_g.loc[0, "quality_flag"] == "conflict_max_outage_retained"
    assert pd.isna(cea_g.loc[0, "outage_mw_lag_1d"])
    assert float(cea_g.loc[1, "outage_mw_lag_1d"]) == 500.0

    # Check CEEW hourly SUM (0.1 + 0.0 + 0.2 = 0.3 kWh) & power cut / undervoltage / freq excursion flags
    sm_g = pq.read_table(cfg.gold_dir / "smart_meter" / "ceew_hourly.parquet").to_pandas()
    assert abs(float(sm_g.loc[0, "total_energy_kwh"]) - 0.3) < 1e-6
    assert int(sm_g.loc[0, "zero_voltage_count"]) == 1
    assert int(sm_g.loc[0, "under_voltage_count"]) == 1
    assert int(sm_g.loc[0, "frequency_excursion_count"]) == 1

    # Check NASA cell-grouped ModelReady splits (RW9 train, RW10 val, RW11 test) with zero leakage cols
    m10 = run_milestone10(project_root=tmp_path, config_path=tmp_path / "config_v5_1" / "pipeline.yaml", sync_postgres=False, dataset_version="v5.1")
    fdef = json.loads((cfg.model_ready_dir / "nasa_battery_soh_cell_grouped" / "feature_definitions.json").read_text(encoding="utf-8"))
    assert fdef["split_strategy"] == "cell_grouped_leave_one_cell_out"
    assert fdef["train_groups"] == ["RW9"]
    assert fdef["val_groups"] == ["RW10"]
    assert fdef["test_groups"] == ["RW11"]
    assert "assigned_checkpoint_cycle" not in fdef["feature_columns"]
    assert "label_charge_count" not in fdef["feature_columns"]
    assert "capacity_ah" not in fdef["feature_columns"]
    assert set(fdef["feature_columns"]) == {"v_mean", "i_mean", "temp_mean"} or {"v_mean", "i_mean", "temp_mean"}.issubset(set(fdef["feature_columns"]))

    # 7. Verify Godishala ModelReady skip on tiny fixture + reconciliation check invariants
    gfdef = json.loads((cfg.model_ready_dir / "godishala_feeder_substation_forecasting" / "feature_definitions.json").read_text(encoding="utf-8")) if (cfg.model_ready_dir / "godishala_feeder_substation_forecasting").exists() else None
    assert gfdef is None  # < 10 rows cleanly skipped without crashing
    rec_res = run_milestone8(project_root=tmp_path, config_path=tmp_path / "config_v5_1" / "pipeline.yaml", sync_postgres=False, dataset_version="v5.1")
    by_chk = {c["check_id"]: c for c in rec_res["checks"]}
    assert by_chk["v51_weather_external_utc_to_ist"]["status"] == "passed"
    assert by_chk["v51_nasa_rw_leakage_free_and_chronological"]["status"] == "passed"
    assert by_chk["v51_godishala_repair_and_physics"]["metrics"]["power_mae_kw"] < 1e-6
    assert by_chk["v51_godishala_repair_and_physics"]["metrics"]["distinct_timestamps"] == 4
