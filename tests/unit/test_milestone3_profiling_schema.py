"""Unit tests for Milestone 3 schema discovery, DuckDB profiling, and domain insights."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from data_platform.ingestion.runner import run_milestone2
from data_platform.profiling.profiler import run_milestone3


def _create_profiling_workspace(tmp_path: Path) -> Path:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    raw = tmp_path / "data" / "raw"
    (raw / "grid_network" / "simbench").mkdir(parents=True)
    (raw / "india" / "battery_reference" / "02.February").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)

    rules = {
        "rules": [
            {"pattern": "data/raw/grid_network/simbench/*.csv", "dataset_id": "simbench_grid", "dataset_family": "simbench"},
            {"pattern": "data/raw/india/battery_reference/**/*.csv", "dataset_id": "india_battery", "dataset_family": "battery"},
            {"pattern": "data/raw/india/diesel_reference/*.csv", "dataset_id": "india_diesel", "dataset_family": "diesel"},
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
            "catalog_schemas_dir": "catalog/schemas",
            "quality_reports_dir": "data/quality_reports",
            "profiles_dir": "data/quality_reports/profiles",
            "consolidated_profile_json": "data/quality_reports/consolidated_profiling_report.json",
            "consolidated_profile_md": "data/quality_reports/consolidated_profiling_summary.md",
            "profiling_log": "logs/profiling.log",
        },
        "platform_directories": [
            "data/bronze",
            "catalog/schemas",
            "data/quality_reports/profiles",
            "metadata/manifests",
            "logs",
        ],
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

    # SimBench tables with one unmatched Load.node reference and numeric-looking string IDs
    (raw / "grid_network" / "simbench" / "Node.csv").write_text(
        "id;type;vmR\n001;busbar;380\n002;busbar;110\n", encoding="utf-8"
    )
    (raw / "grid_network" / "simbench" / "Load.csv").write_text(
        "id;node;pLoad\nL1;001;10.5\nL2;999;5.0\n", encoding="utf-8"
    )

    # Battery file with 1 invalid SOC (>100) and 1 valid row
    (raw / "india" / "battery_reference" / "02.February" / "20190213.csv").write_text(
        "TIME,P_PV,LOAD,P_BAT,SOC_REAL\n2019-02-13 00:00:00,0.0,1.0,-0.5,55.0\n2019-02-13 00:01:00,0.0,1.0,-0.5,120.0\n",
        encoding="utf-8",
    )

    # Diesel file with duplicate row and THER (DG)
    (raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.csv").write_text(
        "state,date,plant_name,type,actual_GWh,outage_flag,prediction_flag\n"
        "AP,2024-01-01,DG1,THER (DG),0.25,1,\n"
        "AP,2024-01-01,DG1,THER (DG),0.25,1,\n",
        encoding="utf-8",
    )
    return tmp_path


def test_schema_discovery_duckdb_profiling_and_evolution(tmp_path: Path) -> None:
    ws = _create_profiling_workspace(tmp_path)
    run_milestone2(project_root=ws)
    summary = run_milestone3(project_root=ws)

    assert summary["tables_profiled"] == 4
    assert summary["total_duplicate_rows"] == 1
    assert summary["schema_changes_detected"] == 0

    # SimBench IDs remain string and unmatched Load.node -> Node.id is caught
    sb_schema = json.loads((ws / "catalog" / "schemas" / "simbench_schema.json").read_text(encoding="utf-8"))
    node_cols = {c["name"]: c for c in sb_schema["tables"]["data/raw/grid_network/simbench/Node.csv"]["columns"]}
    assert node_cols["id"]["inferred_type"] == "string"
    assert node_cols["id"]["is_pk_candidate"] is True

    load_cols = {c["name"]: c for c in sb_schema["tables"]["data/raw/grid_network/simbench/Load.csv"]["columns"]}
    assert load_cols["node"]["fk_target"] == "Node.id"

    insights = summary["domain_insights"]
    assert insights["simbench"]["total_unmatched_references"] == 1
    assert insights["battery"]["invalid_soc_rows"] == 1
    assert insights["diesel"]["by_plant_type"][0]["type"] == "THER (DG)"

    # Re-run unchanged -> unchanged evolution
    second = run_milestone3(project_root=ws)
    assert second["schema_changes_detected"] == 0
