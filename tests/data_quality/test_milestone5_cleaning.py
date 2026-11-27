"""Data quality & cleaning tests for Milestone 5 (Stages 6-9)."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq
import yaml

from data_platform.cleaning.engine import run_milestone5
from data_platform.ingestion.runner import run_milestone2
from data_platform.validation.validator import run_milestone4


def _copy_rule_dirs(dst_cfg: Path) -> None:
    src_cfg = Path(__file__).resolve().parents[2] / "config"
    for sub in ("quality_rules", "cleaning_rules"):
        (dst_cfg / sub).mkdir(parents=True, exist_ok=True)
        for f in (src_cfg / sub).glob("*.yaml"):
            (dst_cfg / sub / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")


def _create_cleaning_workspace(tmp_path: Path) -> Path:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    _copy_rule_dirs(tmp_path / "config")
    raw = tmp_path / "data" / "raw"
    (raw / "india" / "battery_reference" / "03.March").mkdir(parents=True)
    (raw / "india" / "weather").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)
    (raw / "demand" / "Electricity Demand, Solar and Wind Generation Data" / "Electricity Demand, Solar and Wind Generation Data").mkdir(parents=True)

    rules = {
        "rules": [
            {"pattern": "data/raw/india/battery_reference/**/*.csv", "dataset_id": "india_battery", "dataset_family": "battery"},
            {"pattern": "data/raw/india/weather/*.csv", "dataset_id": "india_weather", "dataset_family": "weather"},
            {"pattern": "data/raw/india/diesel_reference/*.csv", "dataset_id": "india_diesel", "dataset_family": "diesel"},
        ]
    }
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")

    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "bronze_dir": "data/bronze",
            "cleaned_dir": "data/cleaned",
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
        },
        "platform_directories": ["data/bronze", "data/cleaned", "data/quarantine", "data/quality_reports", "metadata/manifests", "logs"],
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

    # 1. Battery file with header '9' -> 'TIME', 100% empty Unnamed: 10, 1 invalid SOC=150 (quarantined), 1 exact dup, 1 extreme spike (preserved & flagged)
    batt_rows = [
        "9,P_PV,LOAD,P_BAT,P_GRID,SOC_REAL,ESS_MAX,Unnamed: 10,BDR_Min,BDR_Max,DOD(%)",
        "2019-03-13 00:00:00,0.0,1.0,-0.5,0.5,40.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:00:00,0.0,1.0,-0.5,0.5,40.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:01:00,0.0,1.1,-0.5,0.5,41.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:02:00,0.0,0.9,-0.5,0.5,42.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:03:00,0.0,1.2,-0.5,0.5,43.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:04:00,0.0,1.0,-0.5,0.5,44.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:05:00,0.0,1.1,-0.5,0.5,45.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:06:00,0.0,0.9,-0.5,0.5,46.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:07:00,0.0,25.0,-0.5,24.5,47.0,30.72,,0.0,10.0,10.0",
        "2019-03-13 00:08:00,0.0,1.0,-0.5,0.5,150.0,30.72,,0.0,10.0,10.0",
    ]
    (raw / "india" / "battery_reference" / "03.March" / "20190313.csv").write_text("\n".join(batt_rows) + "\n", encoding="utf-8")

    # 2. Weather telangana.csv with -1.5 SSRD_min (clamped to 0.0) and trailing blank row (quarantined)
    (raw / "india" / "weather" / "telangana.csv").write_text(
        "date,2m_temperature_mean,10m_u_component_of_wind_mean,10m_v_component_of_wind_mean,surface_solar_radiation_downwards_min,surface_solar_radiation_downwards_mean,total_cloud_cover_mean\n"
        "2024-04-26,300.0,1.0,1.0,-1.5,500000.0,0.2\n"
        "2024-04-27,,,,,,\n",
        encoding="utf-8",
    )

    # 3. Diesel with trailing space 'THERMAL ' -> 'THERMAL' and missing essential plant_name
    (raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.csv").write_text(
        "state,date,plant_name,unit,type,fiscal_year,actual_GWh,net_generation,outage_flag\n"
        "AP,2024-01-01,P1,0.0,THERMAL ,2023-24,5.0,4.8,0\n"
        "AP,2024-01-02,,0.0,THER (DG),2023-24,0.2,0.19,1\n",
        encoding="utf-8",
    )
    return tmp_path


def test_cleaning_engine_structural_missing_dedup_anomalies(tmp_path: Path) -> None:
    ws = _create_cleaning_workspace(tmp_path)
    run_milestone2(project_root=ws)
    summary = run_milestone5(project_root=ws)

    assert summary["tables_cleaned"] == 3
    assert summary["exact_duplicates_removed"] == 1
    assert summary["rows_quarantined"] == 2  # SOC=150 and missing plant_name in diesel
    assert summary["values_clamped"] == 1
    assert summary["statistical_outliers_flagged"] >= 1

    # Check cleaned battery table: '9' renamed to 'TIME', 'Unnamed: 10' dropped, spike row LOAD=25.0 preserved & flagged
    batt_clean = pq.read_table(ws / "data" / "cleaned" / "india" / "battery_reference" / "03.March" / "20190313.parquet").to_pandas()
    assert "TIME" in batt_clean.columns
    assert "9" not in batt_clean.columns
    assert "Unnamed: 10" not in batt_clean.columns
    assert len(batt_clean) == 8  # 10 data rows - 1 dup - 1 quarantined SOC=150
    spike_row = batt_clean.loc[batt_clean["LOAD"] == "25.0"]
    assert len(spike_row) == 1
    assert "LOAD" in spike_row["outlier_flag"].iloc[0]

    # Check cleaned diesel table: 'THERMAL ' trimmed to 'THERMAL'
    diesel_clean = pq.read_table(ws / "data" / "cleaned" / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.parquet").to_pandas()
    assert diesel_clean["type"].tolist() == ["THERMAL"]

    # Check cleaned telangana SSRD_min clamped to 0.0 and trailing empty-measurement row flagged
    tel_clean = pq.read_table(ws / "data" / "cleaned" / "india" / "weather" / "telangana.parquet").to_pandas()
    assert float(tel_clean["surface_solar_radiation_downwards_min"].iloc[0]) == 0.0
    assert tel_clean["quality_flag"].tolist() == ["clean", "has_optional_nulls"]
