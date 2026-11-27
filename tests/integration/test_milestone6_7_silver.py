"""Integration tests for Milestone 6 standardization & Milestone 7 Silver generation."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq
import yaml

from data_platform.cleaning.engine import run_milestone5
from data_platform.ingestion.runner import run_milestone2
from data_platform.transformations.silver_builder import run_milestone6_7


def _copy_configs(dst_root: Path) -> None:
    src_root = Path(__file__).resolve().parents[2]
    for rel in (
        "config/quality_rules",
        "config/cleaning_rules",
        "config/unit_mappings",
        "catalog/dictionaries",
    ):
        src = src_root / rel
        dst = dst_root / rel
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.iterdir():
            if f.is_file():
                (dst / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")


def test_standardization_and_silver_generation(tmp_path: Path) -> None:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    _copy_configs(tmp_path)
    raw = tmp_path / "data" / "raw"
    (raw / "india" / "weather" / "temperature").mkdir(parents=True)
    (raw / "india" / "weather" / "wind").mkdir(parents=True)
    (raw / "india" / "battery_reference" / "02.February").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)
    (raw / "grid_network" / "simbench").mkdir(parents=True)

    rules = {
        "rules": [
            {"pattern": "data/raw/india/weather/telangana.csv", "dataset_id": "india_weather_telangana", "dataset_family": "weather"},
            {"pattern": "data/raw/india/weather/**/*.csv", "dataset_id": "india_weather_nasa", "dataset_family": "weather"},
            {"pattern": "data/raw/india/battery_reference/**/*.csv", "dataset_id": "india_battery", "dataset_family": "battery"},
            {"pattern": "data/raw/india/diesel_reference/*.csv", "dataset_id": "india_diesel", "dataset_family": "diesel"},
            {"pattern": "data/raw/grid_network/simbench/*.csv", "dataset_id": "simbench_grid", "dataset_family": "simbench"},
        ]
    }
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")

    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "bronze_dir": "data/bronze",
            "cleaned_dir": "data/cleaned",
            "silver_dir": "data/silver",
            "quarantine_dir": "data/quarantine",
            "source_manifest_csv": "metadata/manifests/source_manifest.csv",
            "source_manifest_json": "metadata/manifests/source_manifest.json",
            "discovery_report_json": "metadata/discovery_report.json",
            "ingestion_report_json": "metadata/ingestion_report.json",
            "registry_db": "metadata/dataset_registry.db",
            "discovery_log": "logs/source_discovery.log",
            "ingestion_log": "logs/ingestion.log",
            "quality_rules_dir": "config/quality_rules",
            "cleaning_rules_dir": "config/cleaning_rules",
            "catalog_contracts_dir": "catalog/contracts",
            "validation_report_json": "data/quality_reports/validation_report.json",
            "validation_summary_md": "data/quality_reports/validation_summary.md",
            "validation_log": "logs/validation.log",
            "cleaning_report_json": "data/quality_reports/cleaning_report.json",
            "cleaning_summary_md": "data/quality_reports/cleaning_summary.md",
            "cleaning_log": "logs/cleaning.log",
            "unit_mappings_yaml": "config/unit_mappings/units.yaml",
            "geography_dict_yaml": "catalog/dictionaries/geography_and_assets.yaml",
            "silver_lineage_json": "metadata/silver_lineage.json",
            "silver_report_json": "data/quality_reports/silver_report.json",
            "silver_log": "logs/silver.log",
        },
        "platform_directories": ["data/bronze", "data/cleaned", "data/silver", "data/quarantine", "data/quality_reports", "metadata/manifests", "logs"],
        "discovery": {
            "supported_extensions": [".csv"],
            "extension_to_format": {".csv": "CSV"},
            "checksum_chunk_size_bytes": 1024,
            "classification_config": "config/sources/dataset_classification.yaml",
        },
        "ingestion": {
            "chunk_size_rows": 1000,
            "large_file_threshold_bytes": 1000000,
            "max_retries": 1,
            "encoding_fallbacks": ["utf-8-sig", "utf-8"],
            "candidate_delimiters": [",", ";"],
        },
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    # Telangana weather in Kelvin (300.15 K == 27.0 C) + wind u=3, v=4 -> speed=5.0
    (raw / "india" / "weather" / "telangana.csv").write_text(
        "date,2m_temperature_mean,10m_u_component_of_wind_mean,10m_v_component_of_wind_mean,surface_solar_radiation_downwards_min,surface_solar_radiation_downwards_mean,total_cloud_cover_mean\n"
        "2024-01-01,300.15,3.0,4.0,0.0,3600000.0,0.1\n",
        encoding="utf-8",
    )
    (raw / "india" / "weather" / "temperature" / "Temperature.csv").write_text(
        "-BEGIN HEADER-\nNASA\n-END HEADER-\nYEAR,MO,DY,HR,T2M\n2024,1,1,0,22.5\n", encoding="utf-8"
    )
    (raw / "india" / "weather" / "wind" / "wind.csv").write_text(
        "-BEGIN HEADER-\nNASA\n-END HEADER-\nYEAR,MO,DY,HR,WS10M\n2024,1,1,0,4.2\n", encoding="utf-8"
    )
    (raw / "india" / "battery_reference" / "02.February" / "20190213.csv").write_text(
        "TIME,P_PV,LOAD,P_BAT,P_GRID,SOC_REAL,ESS_MAX,DOD(%)\n2019-02-13 00:00:00,0.0,1.0,-0.5,0.5,55.0,30.72,10.0\n",
        encoding="utf-8",
    )
    (raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.csv").write_text(
        "state,date,plant_name,unit,type,fiscal_year,actual_GWh,net_generation,outage_flag,emissions_tons,prediction_flag\n"
        "ANDAMAN & NICOBAR ISLANDS,2024-01-01,AND NICOBAR DG,0.0,THER (DG),2023-24,0.25,0.23,1,180,\n",
        encoding="utf-8",
    )
    (raw / "grid_network" / "simbench" / "Node.csv").write_text(
        "id;type;vmR;vmMin;vmMax;subnet;voltLvl\n001;busbar;380;0.9;1.1;EHV1;1\n", encoding="utf-8"
    )
    (raw / "grid_network" / "simbench" / "LoadProfile.csv").write_text(
        "time;H0-A_pload\n01.01.2016 00:00;0.125\n", encoding="utf-8"
    )

    run_milestone2(project_root=tmp_path)
    run_milestone5(project_root=tmp_path)
    summary = run_milestone6_7(project_root=tmp_path)

    assert summary["silver_outputs_count"] == 6  # Temperature.csv + wind.csv merge into nasa_weather_hourly.parquet

    tel = pq.read_table(tmp_path / "data" / "silver" / "india" / "weather" / "telangana_weather_daily.parquet").to_pandas()
    assert abs(float(tel["2m_temperature_mean_c"].iloc[0]) - 27.0) < 1e-6
    assert abs(float(tel["wind_speed_10m_mean_ms"].iloc[0]) - 5.0) < 1e-6
    assert abs(float(tel["ssrd_mean_wh_m2"].iloc[0]) - 1000.0) < 1e-6

    nasa = pq.read_table(tmp_path / "data" / "silver" / "india" / "weather" / "nasa_weather_hourly.parquet").to_pandas()
    assert float(nasa["temperature_2m_c"].iloc[0]) == 22.5
    assert float(nasa["wind_speed_10m_ms"].iloc[0]) == 4.2

    diesel = pq.read_table(tmp_path / "data" / "silver" / "india" / "diesel" / "diesel_daily_generation.parquet").to_pandas()
    assert diesel["state_name"].iloc[0] == "Andaman and Nicobar Islands"
    assert bool(diesel["is_diesel_unit"].iloc[0]) is True
    assert abs(float(diesel["actual_mwh"].iloc[0]) - 250.0) < 1e-6

    node = pq.read_table(tmp_path / "data" / "silver" / "simbench" / "Node.parquet").to_pandas()
    assert node["id"].iloc[0] == "001"
    assert float(node["vmR"].iloc[0]) == 380.0

    lp = pq.read_table(tmp_path / "data" / "silver" / "simbench" / "profiles" / "LoadProfile.parquet").to_pandas()
    assert str(lp["timestamp"].iloc[0]).startswith("2016-01-01")
    assert float(lp["H0-A_pload"].iloc[0]) == 0.125

    lineage = json.loads((tmp_path / "metadata" / "silver_lineage.json").read_text(encoding="utf-8"))
    assert lineage["silver_outputs_count"] == 6
