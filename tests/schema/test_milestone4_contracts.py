"""Schema & contract tests for Milestone 4 Pandera data contracts."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from data_platform.ingestion.runner import run_milestone2
from data_platform.validation.validator import run_milestone4


def _copy_quality_rules(dst_dir: Path) -> None:
    src_dir = Path(__file__).resolve().parents[2] / "config" / "quality_rules"
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f in src_dir.glob("*.yaml"):
        (dst_dir / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")


def _setup_contract_workspace(tmp_path: Path, valid: bool) -> Path:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    _copy_quality_rules(tmp_path / "config" / "quality_rules")
    raw = tmp_path / "data" / "raw"
    (raw / "india" / "battery_reference" / "02.February").mkdir(parents=True)
    (raw / "india" / "weather" / "temperature").mkdir(parents=True)
    (raw / "grid_network" / "simbench").mkdir(parents=True)

    rules = {
        "rules": [
            {"pattern": "data/raw/india/battery_reference/**/*.csv", "dataset_id": "india_battery", "dataset_family": "battery"},
            {"pattern": "data/raw/india/weather/**/*.csv", "dataset_id": "india_weather", "dataset_family": "weather"},
            {"pattern": "data/raw/grid_network/simbench/*.csv", "dataset_id": "simbench_grid", "dataset_family": "simbench"},
        ]
    }
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")

    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "bronze_dir": "data/bronze",
            "source_manifest_csv": "metadata/manifests/source_manifest.csv",
            "source_manifest_json": "metadata/manifests/source_manifest.json",
            "discovery_report_json": "metadata/discovery_report.json",
            "ingestion_report_json": "metadata/ingestion_report.json",
            "registry_db": "metadata/dataset_registry.db",
            "discovery_log": "logs/source_discovery.log",
            "ingestion_log": "logs/ingestion.log",
            "quality_rules_dir": "config/quality_rules",
            "catalog_contracts_dir": "catalog/contracts",
            "validation_report_json": "data/quality_reports/validation_report.json",
            "validation_summary_md": "data/quality_reports/validation_summary.md",
            "validation_log": "logs/validation.log",
        },
        "platform_directories": ["data/bronze", "catalog/contracts", "data/quality_reports", "metadata/manifests", "logs"],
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

    # Weather NASA/POWER with -999.0 sentinel (valid in both cases)
    (raw / "india" / "weather" / "temperature" / "Temperature.csv").write_text(
        "-BEGIN HEADER-\nNASA\n-END HEADER-\nYEAR,MO,DY,HR,T2M\n2024,1,1,0,-999.0\n2024,1,1,1,24.5\n",
        encoding="utf-8",
    )

    if valid:
        (raw / "india" / "battery_reference" / "02.February" / "20190213.csv").write_text(
            "TIME,P_PV,LOAD,P_BAT,P_GRID,SOC_REAL,ESS_MAX,BDR_Min,BDR_Max,DOD(%)\n"
            "2019-02-13 00:00:00,0.0,1.0,-0.5,0.5,45.0,30.72,0.0,10.0,12.0\n",
            encoding="utf-8",
        )
        (raw / "grid_network" / "simbench" / "Node.csv").write_text(
            "id;type;vmR;vmMin;vmMax;subnet;voltLvl\nB1;busbar;380;0.9;1.1;EHV1;1\n",
            encoding="utf-8",
        )
        (raw / "grid_network" / "simbench" / "Load.csv").write_text(
            "id;node;profile;pLoad;qLoad;subnet;voltLvl\nL1;B1;H0-A;10.0;2.0;EHV1;1\n",
            encoding="utf-8",
        )
    else:
        # Battery SOC_REAL=150 (>100), bad timestamp, ESS_MAX=-1
        (raw / "india" / "battery_reference" / "02.February" / "20190213.csv").write_text(
            "TIME,P_PV,LOAD,P_BAT,P_GRID,SOC_REAL,ESS_MAX,BDR_Min,BDR_Max,DOD(%)\n"
            "not-a-date,0.0,1.0,-0.5,0.5,150.0,-1.0,20.0,10.0,12.0\n",
            encoding="utf-8",
        )
        # SimBench vmMin > vmMax and broken Load.node FK
        (raw / "grid_network" / "simbench" / "Node.csv").write_text(
            "id;type;vmR;vmMin;vmMax;subnet;voltLvl\nB1;busbar;380;1.2;0.9;EHV1;1\n",
            encoding="utf-8",
        )
        (raw / "grid_network" / "simbench" / "Load.csv").write_text(
            "id;node;profile;pLoad;qLoad;subnet;voltLvl\nL1;MISSING_BUS;H0-A;10.0;2.0;EHV1;1\n",
            encoding="utf-8",
        )

    return tmp_path


def test_pandera_contracts_pass_on_valid_data(tmp_path: Path) -> None:
    ws = _setup_contract_workspace(tmp_path, valid=True)
    run_milestone2(project_root=ws)
    summary = run_milestone4(project_root=ws)

    assert summary["tables_validated"] == 4
    assert summary["tables_passed"] == 4
    assert summary["tables_failed"] == 0
    assert summary["simbench_referential_failures"] == 0


def test_pandera_contracts_catch_violations_and_fk_errors(tmp_path: Path) -> None:
    ws = _setup_contract_workspace(tmp_path, valid=False)
    run_milestone2(project_root=ws)
    summary = run_milestone4(project_root=ws)

    assert summary["tables_validated"] == 4
    # Temperature.csv passes (-999.0 sentinel allowed); battery + Node fail Pandera
    assert summary["tables_failed"] == 2
    assert summary["simbench_referential_failures"] == 1

    report = json.loads((ws / "data" / "quality_reports" / "validation_report.json").read_text(encoding="utf-8"))
    failed_keys = {d["table_key"] for d in report["failed_table_details"]}
    assert "data/raw/india/battery_reference/02.February/20190213.csv" in failed_keys
    assert "data/raw/grid_network/simbench/Node.csv" in failed_keys
