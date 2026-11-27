"""Incremental, idempotent ingestion runner dispatching to format-specific connectors."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from data_platform.config import PipelineConfig, ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import register_pipeline_run_pg, sync_sqlite_registry_to_postgres
from data_platform.discovery.scanner import SourceFileRecord, discover_sources, write_discovery_outputs
from data_platform.ingestion.base import BaseConnector, utc_now_iso
from data_platform.ingestion.csv_connector import CSVConnector
from data_platform.ingestion.excel_connector import ExcelConnector
from data_platform.ingestion.models import IngestionResult
from data_platform.ingestion.pdf_connector import PDFConnector
from data_platform.ingestion.simbench_connector import SimBenchConnector
from data_platform.logging_utils import get_logger
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry


def select_connector(
    record: SourceFileRecord,
    connectors: dict[str, BaseConnector],
) -> BaseConnector:
    """Route a discovered source file to its dedicated connector."""
    if record.dataset_family == "simbench" or record.source_format == "SimBench":
        return connectors["simbench"]
    ext = record.extension.lower()
    if ext == ".csv":
        return connectors["csv"]
    if ext in {".xlsx", ".xls"}:
        return connectors["excel"]
    if ext == ".pdf":
        return connectors["pdf"]
    raise ValueError(f"No ingestion connector configured for extension {ext!r} ({record.relative_path})")


def _load_records_from_registry_or_discover(
    config: PipelineConfig,
    registry: SQLiteDatasetRegistry,
    logger: logging.Logger,
) -> list[SourceFileRecord]:
    rows = registry.fetch_all_source_files()
    if not rows:
        records, report = discover_sources(config, logger=logger)
        write_discovery_outputs(config, records, report)
        registry.register_discovery_results(
            records=records,
            report=report,
            rules=config.classification_rules,
            logger=logger,
        )
        return records

    return [
        SourceFileRecord(
            source_file_id=str(r["source_file_id"]),
            dataset_id=str(r["dataset_id"]),
            relative_path=str(r["relative_path"]),
            file_name=str(r["file_name"]),
            extension=str(r["extension"]),
            file_size_bytes=int(r["file_size_bytes"]),
            modified_time=str(r["modified_time"]),
            sha256=str(r["sha256"]),
            source_format=str(r["source_format"]),
            discovery_time=str(r["last_seen_at"]),
            classification_status=str(r["classification_status"]),
            ingestion_status=str(r["ingestion_status"]),
            dataset_family=str(r["dataset_family"]),
            is_duplicate_content=bool(r["is_duplicate_content"]),
            duplicate_group_id=str(r["duplicate_group_id"]),
        )
        for r in rows
    ]


def run_milestone2(
    project_root: Path | None = None,
    config_path: Path | None = None,
    force: bool = False,
    limit: int | None = None,
    dataset_family: str | None = None,
    sync_postgres: bool | None = None,
) -> dict[str, object]:
    """Run Bronze ingestion across discovered files with incremental hash-based skipping."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone2", log_file=config.ingestion_log)
    registry = SQLiteDatasetRegistry(config.registry_db)

    started_at = utc_now_iso()
    records = _load_records_from_registry_or_discover(config, registry, logger)
    if dataset_family:
        records = [r for r in records if r.dataset_family == dataset_family]
    if limit is not None:
        records = records[:limit]

    connectors: dict[str, BaseConnector] = {
        "csv": CSVConnector(config, logger=logger),
        "simbench": SimBenchConnector(config, logger=logger),
        "excel": ExcelConnector(config, logger=logger),
        "pdf": PDFConnector(config, logger=logger),
    }

    all_results: list[IngestionResult] = []
    files_processed = 0
    files_skipped = 0
    files_failed = 0

    for rec in records:
        if not force:
            existing_outputs = registry.is_file_ingested(rec.source_file_id, rec.sha256)
            if existing_outputs and all((config.project_root / p).exists() for p in existing_outputs):
                files_skipped += 1
                continue

        connector = select_connector(rec, connectors)
        file_results = connector.ingest(rec)
        all_results.extend(file_results)
        if any(res.ingestion_status == "failed" for res in file_results):
            files_failed += 1
        else:
            files_processed += 1

    completed_at = utc_now_iso()
    run_id = registry.record_ingestion_run(
        results=all_results,
        started_at=started_at,
        completed_at=completed_at,
        files_processed=files_processed,
        files_skipped=files_skipped,
        files_failed=files_failed,
        logger=logger,
    )

    report_payload = {
        "run_id": run_id,
        "started_at": started_at,
        "completed_at": completed_at,
        "files_considered": len(records),
        "files_processed": files_processed,
        "files_skipped_incremental": files_skipped,
        "files_failed": files_failed,
        "total_bronze_artifacts": len(all_results),
        "total_rows_ingested": sum(r.row_count for r in all_results if r.ingestion_status == "ingested"),
        "failed_files": [r.to_dict() for r in all_results if r.ingestion_status == "failed"],
        "results": [r.to_dict() for r in all_results],
    }
    config.ingestion_report_json.parent.mkdir(parents=True, exist_ok=True)
    config.ingestion_report_json.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    should_sync = (project_root is None) if sync_postgres is None else sync_postgres
    pg_run_id = None
    if should_sync:
        sync_sqlite_registry_to_postgres(config.registry_db, logger=logger)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone2_ingestion",
            started_at=started_at,
            completed_at=completed_at,
            status="completed_with_errors" if files_failed > 0 else "success",
            summary={
                "files_considered": len(records),
                "files_processed": files_processed,
                "files_skipped": files_skipped,
                "files_failed": files_failed,
                "total_rows_ingested": report_payload["total_rows_ingested"],
            },
            tasks=[
                {
                    "source_file_id": r.source_file_id,
                    "task_name": f"ingest:{r.source_format}:{r.sheet_name or 'main'}",
                    "status": r.ingestion_status,
                    "row_count": r.row_count,
                    "duration_seconds": r.duration_seconds,
                    "details": {"bronze_output_path": r.bronze_output_path},
                }
                for r in all_results
            ],
        )

    return {
        "run_id": run_id,
        "pg_run_id": pg_run_id,
        "files_considered": len(records),
        "files_processed": files_processed,
        "files_skipped": files_skipped,
        "files_failed": files_failed,
        "total_rows_ingested": report_payload["total_rows_ingested"],
        "registry_ingestion_records": registry.count_ingestion_records(),
        "report_path": config.ingestion_report_json.relative_to(config.project_root).as_posix(),
    }
