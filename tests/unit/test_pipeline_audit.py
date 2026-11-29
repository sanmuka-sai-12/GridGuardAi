"""Regression tests for Phase 2 independent pipeline audit and integrity checks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

import pandas as pd

from data_platform.ingestion.runner import run_milestone2
from data_platform.reporting.pipeline_audit import run_pipeline_audit
from data_platform.run_discovery import run_milestone1


def _write_parquet(path: Path, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame({"ts": list(range(rows)), "val": [float(i) for i in range(rows)]})
    df.to_parquet(path, index=False)


def _seed_audit_workspace(tmp_path: Path, *, bronze_rows: int = 10, cleaned_rows: int = 7) -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")

    raw_file = tmp_path / "data" / "raw" / "demand" / "sample.csv"
    raw_file.parent.mkdir(parents=True, exist_ok=True)
    raw_file.write_text("Date,Val\n2024-01-01,10\n", encoding="utf-8")

    bronze_p = tmp_path / "data" / "bronze" / "india" / "demand" / "sample.parquet"
    cleaned_p = tmp_path / "data" / "cleaned" / "india" / "demand" / "sample.parquet"
    quarantine_p = tmp_path / "data" / "quarantine" / "demand" / "sample.parquet"
    silver_p = tmp_path / "data" / "silver" / "india" / "demand" / "daily_demand.parquet"
    gold_p = tmp_path / "data" / "gold" / "demand" / "india_demand_daily.parquet"
    feat_p = tmp_path / "data" / "features" / "demand_daily_features.parquet"

    _write_parquet(bronze_p, bronze_rows)
    _write_parquet(cleaned_p, cleaned_rows)
    _write_parquet(quarantine_p, 1)
    _write_parquet(silver_p, cleaned_rows)
    _write_parquet(gold_p, cleaned_rows)
    _write_parquet(feat_p, cleaned_rows - 1)

    qr = tmp_path / "data" / "quality_reports"
    qr.mkdir(parents=True, exist_ok=True)
    md = tmp_path / "metadata"
    md.mkdir(parents=True, exist_ok=True)

    # Cleaning equation: 10 = 7 + 1 (quarantine) + 1 (dup) + 1 (header) + 0 (blank); sentinels/outliers non-removing
    (qr / "cleaning_report.json").write_text(
        json.dumps({
            "totals": {
                "rows_in": bronze_rows,
                "rows_accepted": cleaned_rows,
                "rows_quarantined": 1,
                "exact_duplicates_removed": 1,
                "removed_repeated_header_rows": 1,
                "removed_blank_rows": 0,
                "sentinels_normalized": 5,
                "statistical_outliers_flagged": 2,
            },
            "tables": [
                {
                    "table_key": "data/raw/demand/sample.csv",
                    "cleaned_output_path": "data/cleaned/india/demand/sample.parquet",
                    "rows_in": bronze_rows,
                    "rows_accepted": cleaned_rows,
                    "rows_quarantined": 1,
                    "stats": {
                        "exact_duplicates_removed": 1,
                        "removed_repeated_header_rows": 1,
                        "removed_blank_rows": 0,
                    },
                }
            ],
        }),
        encoding="utf-8",
    )
    (md / "silver_lineage.json").write_text(
        json.dumps({"outputs": [{"silver_path": "data/silver/india/demand/daily_demand.parquet", "row_count": cleaned_rows, "sources": ["data/raw/demand/sample.csv"]}]}),
        encoding="utf-8",
    )
    (qr / "silver_report.json").write_text((md / "silver_lineage.json").read_text(encoding="utf-8"), encoding="utf-8")
    (md / "gold_lineage.json").write_text(
        json.dumps({"outputs": [{"gold_path": "data/gold/demand/india_demand_daily.parquet", "row_count": cleaned_rows, "sources": ["daily_demand.parquet"]}]}),
        encoding="utf-8",
    )
    (qr / "gold_report.json").write_text((md / "gold_lineage.json").read_text(encoding="utf-8"), encoding="utf-8")
    (md / "features_lineage.json").write_text(
        json.dumps({"feature_datasets": [{"feature_path": "data/features/demand_daily_features.parquet", "row_count": cleaned_rows - 1, "sources": ["india_demand_daily.parquet"]}]}),
        encoding="utf-8",
    )
    (qr / "features_report.json").write_text((md / "features_lineage.json").read_text(encoding="utf-8"), encoding="utf-8")
    return raw_file


def test_audit_counts_reconciliation_and_immutability(tmp_path: Path) -> None:
    raw_file = _seed_audit_workspace(tmp_path)
    before_sha = hashlib.sha256(raw_file.read_bytes()).hexdigest()

    run_milestone1(project_root=tmp_path, sync_postgres=False)
    # Seed ingestion record matching the bronze file so registry integrity passes
    from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
    from data_platform.ingestion.models import IngestionResult
    reg = SQLiteDatasetRegistry(tmp_path / "metadata" / "dataset_registry.db")
    rec = reg.fetch_all_source_files()[0]
    reg.record_ingestion_run(
        results=[
            IngestionResult(
                source_file_id=str(rec["source_file_id"]),
                dataset_id=str(rec["dataset_id"]),
                source_path="data/raw/demand/sample.csv",
                file_hash=str(rec["sha256"]),
                sheet_name="main",
                source_format="CSV",
                detected_encoding="utf-8",
                detected_delimiter=",",
                row_count=10,
                column_count=2,
                ingestion_status="ingested",
                bronze_output_path="data/bronze/india/demand/sample.parquet",
                metadata_output_path="",
                chunked=False,
                duration_seconds=0.01,
                ingestion_timestamp="2026-01-01T00:00:01Z",
            )
        ],
        started_at="2026-01-01T00:00:00Z",
        completed_at="2026-01-01T00:00:01Z",
        files_processed=1,
        files_skipped=0,
        files_failed=0,
    )

    rep = run_pipeline_audit(project_root=tmp_path, verify_source_checksums=True)
    assert rep["audit_status"] == "unverified"
    assert "data_pipeline_validated" not in rep
    assert rep["layer_summaries"]["bronze"]["file_count"] == 1
    assert rep["layer_summaries"]["bronze"]["total_rows"] == 10
    assert rep["layer_summaries"]["cleaned"]["total_rows"] == 7
    assert rep["reconciliation"]["bronze_to_cleaned"]["status"] == "passed"
    assert rep["reconciliation"]["silver"]["metadata_count_status"] == "passed"
    assert rep["reconciliation"]["silver"]["status"] == "unverified"
    assert rep["reconciliation"]["bronze_to_cleaned"]["observed"]["discrepancy_rows"] == 0
    assert (tmp_path / "data" / "quality_reports" / "pipeline_audit.json").exists()
    assert (tmp_path / "data" / "quality_reports" / "pipeline_audit.md").exists()
    assert hashlib.sha256(raw_file.read_bytes()).hexdigest() == before_sha


def test_audit_empty_dataset_and_missing_directories(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    _write_parquet(tmp_path / "data" / "bronze" / "india" / "demand" / "empty.parquet", 0)

    rep = run_pipeline_audit(project_root=tmp_path)
    assert rep["layer_summaries"]["bronze"]["empty_dataset_count"] == 1
    assert rep["layer_summaries"]["bronze"]["total_rows"] == 0
    assert rep["layer_summaries"]["silver"]["directory_exists"] is False
    assert rep["audit_status"] == "unverified"


def test_audit_detects_corrupted_parquet_and_lfs_pointer(tmp_path: Path) -> None:
    _seed_audit_workspace(tmp_path)
    bad_pq = tmp_path / "data" / "bronze" / "india" / "demand" / "corrupt.parquet"
    bad_pq.write_bytes(b"NOT_A_PARQUET_FILE")
    lfs_pq = tmp_path / "data" / "silver" / "india" / "demand" / "lfs.parquet"
    lfs_pq.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 123\n", encoding="utf-8")

    rep = run_pipeline_audit(project_root=tmp_path)
    assert rep["audit_status"] == "failed"
    statuses = {a["relative_path"]: a["readability_status"] for a in rep["unreadable_artifacts"]}
    assert statuses["data/bronze/india/demand/corrupt.parquet"] == "unreadable"
    assert statuses["data/silver/india/demand/lfs.parquet"] == "lfs_pointer"


def test_audit_detects_unexplained_row_discrepancy(tmp_path: Path) -> None:
    _seed_audit_workspace(tmp_path, bronze_rows=15, cleaned_rows=7)
    rep = run_pipeline_audit(project_root=tmp_path)
    assert rep["audit_status"] == "failed"
    b2c = rep["reconciliation"]["bronze_to_cleaned"]
    assert b2c["status"] == "failed"
    assert b2c["observed"]["discrepancy_rows"] == 5


def test_audit_missing_or_malformed_reports_and_historical_inconsistencies(tmp_path: Path) -> None:
    _seed_audit_workspace(tmp_path)
    qr = tmp_path / "data" / "quality_reports"
    (qr / "cleaning_report.json").write_text("{bad json", encoding="utf-8")
    (tmp_path / "metadata" / "ingestion_report.json").write_text(
        json.dumps({"files_skipped_incremental": 5, "total_rows_ingested": 0}),
        encoding="utf-8",
    )
    (qr / "pipeline_quality_report.json").write_text(
        json.dumps({"production_ready": True, "stage_timings": [{"stage": "features_and_models"}]}),
        encoding="utf-8",
    )

    rep = run_pipeline_audit(project_root=tmp_path)
    assert rep["audit_status"] == "failed"
    assert rep["reconciliation"]["bronze_to_cleaned"]["status"] == "failed"
    assert any("ingestion_report.json" in msg for msg in rep["report_inconsistencies"])
    assert any("production_ready=True" in msg for msg in rep["report_inconsistencies"])


def test_audit_incomplete_lineage_marks_unverified(tmp_path: Path) -> None:
    _seed_audit_workspace(tmp_path)
    (tmp_path / "metadata" / "silver_lineage.json").write_text(
        json.dumps({"outputs": [{"silver_path": "data/silver/india/demand/daily_demand.parquet", "row_count": 7, "sources": []}]}),
        encoding="utf-8",
    )
    rep = run_pipeline_audit(project_root=tmp_path)
    assert rep["reconciliation"]["silver"]["status"] == "unverified"
    assert rep["audit_status"] == "unverified"


def test_incremental_ingestion_and_checksum_verification(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    raw_file = tmp_path / "data" / "raw" / "demand" / "inc.csv"
    raw_file.parent.mkdir(parents=True, exist_ok=True)
    raw_file.write_text("Date,Val\n2024-01-01,10\n", encoding="utf-8")

    run_milestone1(project_root=tmp_path, sync_postgres=False)
    r1 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r1["files_processed"] == 1
    assert r1["files_skipped"] == 0

    # Unchanged -> skipped
    r2 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r2["files_skipped"] == 1

    # Modified raw file without re-running discovery -> optional checksum audit catches mismatch
    raw_file.write_text("Date,Val\n2024-01-01,99\n", encoding="utf-8")
    audit_rep = run_pipeline_audit(project_root=tmp_path, verify_source_checksums=True)
    assert audit_rep["registry_integrity"]["status"] == "failed"
    assert "data/raw/demand/inc.csv" in audit_rep["registry_integrity"]["checksum_mismatches"]
