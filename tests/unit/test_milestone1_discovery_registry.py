"""Unit tests for GridGuard Milestone 1 source discovery, checksums, and registry."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

import yaml

from data_platform.config import load_pipeline_config
from data_platform.discovery.scanner import (
    MANIFEST_FIELDS,
    compute_sha256_streaming,
    discover_sources,
)
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
from data_platform.run_discovery import run_milestone1


def _create_test_workspace(tmp_path: Path) -> Path:
    """Create an isolated temporary project tree with sample files and config."""
    (tmp_path / "config" / "sources").mkdir(parents=True)
    raw_dir = tmp_path / "data" / "raw"
    (raw_dir / "india" / "weather").mkdir(parents=True)
    (raw_dir / "india" / "battery_reference" / "02.February").mkdir(parents=True)
    (raw_dir / "india" / "battery_reference" / "03.March").mkdir(parents=True)
    (raw_dir / "grid_network" / "simbench").mkdir(parents=True)
    (raw_dir / "misc").mkdir(parents=True)

    rules = {
        "rules": [
            {
                "pattern": "data/raw/india/weather/telangana.csv",
                "dataset_id": "india_weather_telangana_daily",
                "dataset_family": "weather",
                "description": "Telangana weather",
            },
            {
                "pattern": "data/raw/india/battery_reference/**/*.csv",
                "dataset_id": "india_battery_reference",
                "dataset_family": "battery",
                "description": "Battery reference CSVs",
            },
            {
                "pattern": "data/raw/grid_network/simbench/*.csv",
                "dataset_id": "simbench_grid_and_profiles",
                "dataset_family": "simbench",
                "description": "SimBench grid files",
            },
        ]
    }
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text(
        yaml.safe_dump(rules), encoding="utf-8"
    )

    pipeline_cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "source_manifest_csv": "metadata/manifests/source_manifest.csv",
            "source_manifest_json": "metadata/manifests/source_manifest.json",
            "discovery_report_json": "metadata/discovery_report.json",
            "registry_db": "metadata/dataset_registry.db",
            "discovery_log": "logs/source_discovery.log",
        },
        "platform_directories": [
            "data/bronze",
            "data/silver",
            "data/gold",
            "metadata/manifests",
            "logs",
        ],
        "discovery": {
            "supported_extensions": [".csv", ".xlsx", ".xls", ".pdf"],
            "extension_to_format": {
                ".csv": "CSV",
                ".xlsx": "Excel",
                ".xls": "Excel",
                ".pdf": "PDF",
            },
            "checksum_chunk_size_bytes": 64,
            "classification_config": "config/sources/dataset_classification.yaml",
        },
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(
        yaml.safe_dump(pipeline_cfg), encoding="utf-8"
    )

    # Same headers, DIFFERENT contents -> must NOT be flagged as duplicate
    (raw_dir / "india" / "battery_reference" / "02.February" / "20190213.csv").write_text(
        "TIME,P_PV,LOAD\n2019-02-13 00:00:00,0.0,1.2\n", encoding="utf-8"
    )
    (raw_dir / "india" / "battery_reference" / "03.March" / "20190301.csv").write_text(
        "TIME,P_PV,LOAD\n2019-03-01 00:00:00,0.5,2.4\n", encoding="utf-8"
    )

    # Exact duplicate content in two different locations -> MUST be flagged as duplicate
    identical_bytes = b"date,temp\n2024-01-01,25.5\n" * 10
    (raw_dir / "india" / "weather" / "telangana.csv").write_bytes(identical_bytes)
    (raw_dir / "misc" / "telangana_copy.csv").write_bytes(identical_bytes)

    # Unsupported file should be skipped
    (raw_dir / "misc" / "notes.tmp").write_text("ignore me", encoding="utf-8")

    # SimBench file & unclassified PDF
    (raw_dir / "grid_network" / "simbench" / "Node.csv").write_text(
        "id;type;subnet\nBus1;busbar;HV1\n", encoding="utf-8"
    )
    (raw_dir / "misc" / "unknown_manual.pdf").write_bytes(b"%PDF-1.4 sample")

    return tmp_path


def test_streaming_sha256_matches_standard_digest(tmp_path: Path) -> None:
    sample = tmp_path / "chunked.bin"
    payload = b"GridGuard-SHA256-Test-" * 50
    sample.write_bytes(payload)

    expected = hashlib.sha256(payload).hexdigest()
    assert compute_sha256_streaming(sample, chunk_size=17) == expected


def test_discovery_classification_and_checksum_duplicate_logic(tmp_path: Path) -> None:
    ws = _create_test_workspace(tmp_path)
    config = load_pipeline_config(project_root=ws)
    records, report = discover_sources(config)

    assert len(records) == 6
    assert report["skipped_unsupported_files"] == 1
    assert report["duplicate_content_groups_count"] == 1

    by_path = {r.relative_path: r for r in records}

    # Identical headers with different contents are NOT duplicates
    b1 = by_path["data/raw/india/battery_reference/02.February/20190213.csv"]
    b2 = by_path["data/raw/india/battery_reference/03.March/20190301.csv"]
    assert b1.sha256 != b2.sha256
    assert not b1.is_duplicate_content
    assert not b2.is_duplicate_content
    assert b1.dataset_id == "india_battery_reference"
    assert b2.dataset_id == "india_battery_reference"

    # Identical bytes ARE flagged as duplicates
    w1 = by_path["data/raw/india/weather/telangana.csv"]
    w2 = by_path["data/raw/misc/telangana_copy.csv"]
    assert w1.sha256 == w2.sha256
    assert w1.is_duplicate_content
    assert w2.is_duplicate_content
    assert w1.duplicate_group_id == w2.duplicate_group_id != ""

    # Unclassified file is explicitly marked for manual classification
    unknown = by_path["data/raw/misc/unknown_manual.pdf"]
    assert unknown.classification_status == "manual_classification_required"
    assert unknown.dataset_family == "unknown"
    assert unknown.source_format == "PDF"


def test_repeated_execution_is_idempotent_and_preserves_sources(tmp_path: Path) -> None:
    ws = _create_test_workspace(tmp_path)
    source_file = ws / "data" / "raw" / "india" / "weather" / "telangana.csv"
    orig_bytes = source_file.read_bytes()
    orig_mtime = source_file.stat().st_mtime

    first = run_milestone1(project_root=ws)
    second = run_milestone1(project_root=ws)

    assert first["total_files"] == 6
    assert second["total_files"] == 6
    assert first["registry_source_files"] == 6
    assert second["registry_source_files"] == 6
    assert second["registry_logical_datasets"] == first["registry_logical_datasets"]

    # Source file completely untouched
    assert source_file.read_bytes() == orig_bytes
    assert source_file.stat().st_mtime == orig_mtime

    # Manifest CSV contains all required fields and exactly 6 data rows
    manifest_csv = ws / "metadata" / "manifests" / "source_manifest.csv"
    with manifest_csv.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == MANIFEST_FIELDS
        rows = list(reader)
        assert len(rows) == 6

    # Manifest JSON matches
    manifest_json = json.loads((ws / "metadata" / "manifests" / "source_manifest.json").read_text(encoding="utf-8"))
    assert manifest_json["total_files"] == 6

    # SQLite registry enforces unique paths and tracks 2 discovery runs
    registry = SQLiteDatasetRegistry(ws / "metadata" / "dataset_registry.db")
    assert len(registry.fetch_duplicate_groups()) == 1
    with sqlite3.connect(ws / "metadata" / "dataset_registry.db") as conn:
        run_cnt = conn.execute("SELECT COUNT(*) FROM discovery_runs").fetchone()[0]
        assert run_cnt == 2
