"""Incremental, idempotent ingestion runner dispatching to format-specific connectors."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import tempfile

from data_platform.config import PipelineConfig, ensure_platform_directories, is_unsafe_source_path, load_pipeline_config
from data_platform.db.postgres_sync import register_pipeline_run_pg, resolve_pg_sync_mode, sync_sqlite_registry_to_postgres
from data_platform.discovery.scanner import (
    SourceFileRecord,
    _matches_exclude_pattern,
    compute_sha256_streaming,
    discover_sources,
    write_discovery_outputs,
)
from data_platform.ingestion.base import BaseConnector, ensure_within_directory, utc_now_iso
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
    if ext in {".csv", ".tab"}:
        return connectors["csv"]
    if ext in {".xlsx", ".xls"}:
        return connectors["excel"]
    if ext == ".pdf":
        return connectors["pdf"]
    raise ValueError(f"No ingestion connector configured for extension {ext!r} ({record.relative_path})")


def _row_to_source_record(r: dict[str, object]) -> SourceFileRecord:
    return SourceFileRecord(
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

    existing_paths = {str(r["relative_path"]) for r in rows}
    supported = {ext.lower() for ext in config.supported_extensions}
    has_new_files = False
    for root in config.source_roots:
        if not root.exists():
            continue
        for fp in root.rglob("*"):
            if fp.is_file() and fp.suffix.lower() in supported:
                unsafe, _ = is_unsafe_source_path(fp, root)
                if unsafe:
                    continue
                rel = fp.relative_to(config.project_root).as_posix()
                if config.exclude_patterns and _matches_exclude_pattern(rel, config.exclude_patterns):
                    continue
                if rel not in existing_paths:
                    has_new_files = True
                    break
        if has_new_files:
            break

    if has_new_files:
        records, report = discover_sources(config, logger=logger)
        write_discovery_outputs(config, records, report)
        registry.register_discovery_results(
            records=records,
            report=report,
            rules=config.classification_rules,
            logger=logger,
        )
        rows = registry.fetch_all_source_files()

    return [_row_to_source_record(r) for r in rows]


def _matching_source_root_exists(config: PipelineConfig, rel_path: str) -> bool:
    for root in config.source_roots:
        rel_root = root.relative_to(config.project_root).as_posix() if root.is_relative_to(config.project_root) else str(root)
        if rel_path == rel_root or rel_path.startswith(rel_root + "/"):
            return root.exists()
    return True


def run_milestone2(
    project_root: Path | None = None,
    config_path: Path | None = None,
    force: bool = False,
    limit: int | None = None,
    dataset_family: str | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Run Bronze ingestion across discovered files with live-hash incremental checking."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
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
    inactive_sources: list[str] = []
    unavailable_root_sources: list[str] = []
    stale_derived_outputs: list[str] = []
    claimed_output_paths: dict[str, str] = registry.fetch_active_output_owners()

    for rec in records:
        try:
            src_path = ensure_within_directory(config.project_root / rec.relative_path, config.project_root)
        except ValueError as exc:
            logger.error("invalid_source_path path=%s error=%s", rec.relative_path, exc)
            files_failed += 1
            all_results.append(
                IngestionResult(
                    dataset_id=rec.dataset_id,
                    source_file_id=rec.source_file_id,
                    source_path=rec.relative_path,
                    file_hash=rec.sha256,
                    ingestion_timestamp=utc_now_iso(),
                    source_format=rec.source_format,
                    detected_encoding="",
                    detected_delimiter="",
                    sheet_name="",
                    row_count=0,
                    column_count=0,
                    ingestion_status="failed",
                    duration_seconds=0.0,
                    error_message=str(exc),
                )
            )
            continue

        if not src_path.exists():
            if not _matching_source_root_exists(config, rec.relative_path):
                unavailable_root_sources.append(rec.relative_path)
                logger.warning("source_root_unavailable path=%s", rec.relative_path)
            else:
                registry.mark_source_inactive(rec.source_file_id, status="inactive_missing")
                inactive_sources.append(rec.relative_path)
                existing_outputs = registry.is_file_ingested(rec.source_file_id, rec.sha256)
                stale_derived_outputs.extend(
                    p for p in existing_outputs if (config.project_root / p).exists()
                )
                logger.warning("source_marked_inactive path=%s stale_outputs=%d", rec.relative_path, len(existing_outputs))
            continue

        live_sha256 = compute_sha256_streaming(src_path, chunk_size=config.checksum_chunk_size_bytes)
        if live_sha256 != rec.sha256 or rec.ingestion_status == "inactive_missing":
            stat = src_path.stat()
            mtime_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            now_iso = utc_now_iso()
            registry.update_source_file_metadata(
                rec.source_file_id,
                sha256=live_sha256,
                file_size_bytes=int(stat.st_size),
                modified_time=mtime_iso,
                last_seen_at=now_iso,
            )
            rec = replace(
                rec,
                sha256=live_sha256,
                file_size_bytes=int(stat.st_size),
                modified_time=mtime_iso,
                discovery_time=now_iso,
            )

        if not force:
            existing_outputs = registry.is_file_ingested(rec.source_file_id, rec.sha256)
            if existing_outputs and all((config.project_root / p).exists() for p in existing_outputs):
                files_skipped += 1
                continue

        connector = select_connector(rec, connectors)
        with tempfile.TemporaryDirectory(dir=config.bronze_dir) as stage_root_str:
            stage_bronze = Path(stage_root_str)
            staged_config = replace(config, bronze_dir=stage_bronze)
            staged_connector = type(connector)(staged_config, logger=logger)
            file_results = staged_connector.ingest(rec)
            post_sha256 = compute_sha256_streaming(src_path, chunk_size=config.checksum_chunk_size_bytes)

            if post_sha256 != rec.sha256:
                logger.error("source_modified_during_ingestion path=%s", rec.relative_path)
                file_results = [
                    replace(r, ingestion_status="failed", error_message="Source file changed during ingestion")
                    for r in file_results
                ]
            elif all(r.ingestion_status == "ingested" for r in file_results):
                # Check for output path collisions before publishing atomically
                publish_pairs: list[tuple[Path, Path]] = []
                remapped_results: list[IngestionResult] = []
                collision_err: str | None = None
                for r in file_results:
                    staged_pq = config.project_root / r.bronze_output_path
                    rel_to_bronze = staged_pq.relative_to(stage_bronze)
                    final_pq = ensure_within_directory(config.bronze_dir / rel_to_bronze, config.bronze_dir)
                    final_pq_rel = final_pq.relative_to(config.project_root).as_posix()
                    prev_owner = claimed_output_paths.get(final_pq_rel)
                    if prev_owner is not None and prev_owner != rec.source_file_id:
                        collision_err = f"Bronze output collision on {final_pq_rel} between {prev_owner} and {rec.source_file_id}"
                        break
                    claimed_output_paths[final_pq_rel] = rec.source_file_id
                    publish_pairs.append((staged_pq, final_pq))
                    final_meta_rel = r.metadata_output_path
                    if r.metadata_output_path:
                        staged_meta = config.project_root / r.metadata_output_path
                        final_meta = ensure_within_directory(
                            config.bronze_dir / staged_meta.relative_to(stage_bronze), config.bronze_dir
                        )
                        publish_pairs.append((staged_meta, final_meta))
                        final_meta_rel = final_meta.relative_to(config.project_root).as_posix()
                    remapped_results.append(
                        replace(r, bronze_output_path=final_pq_rel, metadata_output_path=final_meta_rel)
                    )

                if collision_err:
                    logger.error("bronze_output_collision error=%s", collision_err)
                    file_results = [
                        replace(r, ingestion_status="failed", error_message=collision_err)
                        for r in file_results
                    ]
                else:
                    backups: list[tuple[Path, Path | None]] = []
                    try:
                        for idx, (src_staged, dst_final) in enumerate(publish_pairs):
                            dst_final.parent.mkdir(parents=True, exist_ok=True)
                            backup_path: Path | None = None
                            if dst_final.exists():
                                backup_path = stage_bronze / f"_rollback_{idx}_{dst_final.name}"
                                os.replace(dst_final, backup_path)
                            backups.append((dst_final, backup_path))
                            os.replace(src_staged, dst_final)
                        file_results = remapped_results
                    except OSError as exc:
                        logger.error("atomic_publish_rollback path=%s error=%s", rec.relative_path, exc)
                        for dst_final, backup_path in reversed(backups):
                            if dst_final.exists():
                                dst_final.unlink(missing_ok=True)
                            if backup_path is not None and backup_path.exists():
                                os.replace(backup_path, dst_final)
                        file_results = [
                            replace(r, ingestion_status="failed", error_message=f"Publish rollback after error: {exc}")
                            for r in file_results
                        ]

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

    cumulative_records = registry.fetch_ingested_records(active_only=True)
    report_payload = {
        "dataset_version": config.dataset_version,
        "run_id": run_id,
        "started_at": started_at,
        "completed_at": completed_at,
        "files_considered": len(records),
        "files_processed": files_processed,
        "files_skipped_incremental": files_skipped,
        "files_failed": files_failed,
        "inactive_sources": inactive_sources,
        "unavailable_root_sources": unavailable_root_sources,
        "stale_derived_outputs": sorted(set(stale_derived_outputs)),
        "total_bronze_artifacts": len(all_results),
        "total_rows_ingested": sum(r.row_count for r in all_results if r.ingestion_status == "ingested"),
        "cumulative_active_bronze_artifacts": len(cumulative_records),
        "cumulative_active_rows_ingested": sum(int(r.get("row_count") or 0) for r in cumulative_records),
        "failed_files": [r.to_dict() for r in all_results if r.ingestion_status == "failed"],
        "results": [r.to_dict() for r in all_results],
    }
    config.ingestion_report_json.parent.mkdir(parents=True, exist_ok=True)
    payload_text = json.dumps(report_payload, indent=2)
    config.ingestion_report_json.write_text(payload_text, encoding="utf-8")
    run_archive_path = config.ingestion_report_json.parent / f"ingestion_report_run_{run_id}.json"
    run_archive_path.write_text(payload_text, encoding="utf-8")

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        sync_sqlite_registry_to_postgres(config.registry_db, logger=logger, required=pg_required)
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
                "inactive_sources": len(inactive_sources),
                "stale_derived_outputs": len(set(stale_derived_outputs)),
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
            required=pg_required,
        )

    return {
        "run_id": run_id,
        "pg_run_id": pg_run_id,
        "files_considered": len(records),
        "files_processed": files_processed,
        "files_skipped": files_skipped,
        "files_failed": files_failed,
        "inactive_sources_count": len(inactive_sources),
        "unavailable_root_sources_count": len(unavailable_root_sources),
        "stale_derived_outputs": sorted(set(stale_derived_outputs)),
        "total_rows_ingested": report_payload["total_rows_ingested"],
    }
