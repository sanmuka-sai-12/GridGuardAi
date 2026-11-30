"""PostgreSQL metadata synchronization and automatic pipeline-run registration."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from data_platform.db.models import (
    ColumnDictionary,
    DatasetSchema,
    DuplicateGroup,
    EquipmentReference,
    LogicalDataset,
    PipelineRun,
    ProfilingSummary,
    PublishedOperationalSummary,
    QuarantineSummary,
    ScenarioRecord,
    SourceFile,
    TaskRun,
    ValidationResult,
)
from data_platform.db.session import get_session_factory, is_postgres_available
from data_platform.logging_utils import format_sanitized_exception, get_logger

_logger = get_logger("gridguard.db.postgres_sync")


class PostgresSyncError(RuntimeError):
    """Raised when a PostgreSQL synchronization operation fails."""


def resolve_pg_sync_mode(sync_postgres: bool | None, project_root: Path | None) -> tuple[bool, bool]:
    """Return ``(should_sync, required)`` from ``sync_postgres`` and ``project_root``."""
    should_sync = (project_root is None) if sync_postgres is None else sync_postgres
    required = sync_postgres is True
    return should_sync, required


@contextmanager
def _pg_transaction(
    database_url: str | None,
    *,
    required: bool = False,
    logger: logging.Logger | None = None,
    operation: str = "postgres_sync",
) -> Iterator[Session | None]:
    """Open a managed PostgreSQL transaction with rollback and sanitized error handling."""
    if not is_postgres_available(database_url):
        if required:
            raise PostgresSyncError(
                f"PostgreSQL synchronization was explicitly requested for '{operation}', but PostgreSQL is unavailable."
            )
        (logger or _logger).warning("postgres_sync_unavailable operation=%s", operation)
        yield None
        return

    SessionFactory = get_session_factory(database_url)
    session = SessionFactory()
    try:
        yield session
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        sanitized = format_sanitized_exception(exc)
        (logger or _logger).error("postgres_sync_failed operation=%s error=%s", operation, sanitized)
        raise PostgresSyncError(f"PostgreSQL synchronization failed during '{operation}': {sanitized}") from None
    finally:
        session.close()


def sync_sqlite_registry_to_postgres(
    sqlite_db_path: Path,
    database_url: str | None = None,
    logger: logging.Logger | None = None,
    required: bool = False,
) -> dict[str, int] | None:
    """Sync logical_datasets, source_files, runs, and duplicates from SQLite to PostgreSQL."""
    if not sqlite_db_path.exists():
        return None

    with sqlite3.connect(sqlite_db_path) as sq:
        sq.row_factory = sqlite3.Row
        datasets = [dict(r) for r in sq.execute("SELECT * FROM logical_datasets").fetchall()]
        files = [dict(r) for r in sq.execute("SELECT * FROM source_files").fetchall()]
        disc_runs = [dict(r) for r in sq.execute("SELECT * FROM discovery_runs").fetchall()]
        ing_runs = [dict(r) for r in sq.execute("SELECT * FROM ingestion_runs").fetchall()]
        ing_records = [dict(r) for r in sq.execute("SELECT * FROM ingestion_records").fetchall()]

    dup_map: dict[str, tuple[str, list[str]]] = {}
    with _pg_transaction(database_url, required=required, logger=logger, operation="sync_sqlite_registry") as session:
        if session is None:
            return None
        # 1. Upsert logical_datasets
        for ds in datasets:
            stmt = pg_insert(LogicalDataset).values(
                dataset_id=ds["dataset_id"],
                dataset_family=ds["dataset_family"],
                description=ds["description"],
                created_at=ds["created_at"],
                updated_at=ds["updated_at"],
            ).on_conflict_do_update(
                index_elements=["dataset_id"],
                set_={
                    "dataset_family": ds["dataset_family"],
                    "description": ds["description"],
                    "updated_at": ds["updated_at"],
                },
            )
            session.execute(stmt)

        # 2. Upsert source_files
        for sf in files:
            stmt = pg_insert(SourceFile).values(
                source_file_id=sf["source_file_id"],
                dataset_id=sf["dataset_id"],
                relative_path=sf["relative_path"],
                file_name=sf["file_name"],
                extension=sf["extension"],
                file_size_bytes=sf["file_size_bytes"],
                modified_time=sf["modified_time"],
                sha256=sf["sha256"],
                source_format=sf["source_format"],
                dataset_family=sf["dataset_family"],
                classification_status=sf["classification_status"],
                ingestion_status=sf["ingestion_status"],
                is_duplicate_content=bool(sf["is_duplicate_content"]),
                duplicate_group_id=sf["duplicate_group_id"],
                first_discovered_at=sf["first_discovered_at"],
                last_seen_at=sf["last_seen_at"],
            ).on_conflict_do_update(
                index_elements=["source_file_id"],
                set_={
                    "dataset_id": sf["dataset_id"],
                    "sha256": sf["sha256"],
                    "file_size_bytes": sf["file_size_bytes"],
                    "modified_time": sf["modified_time"],
                    "classification_status": sf["classification_status"],
                    "ingestion_status": sf["ingestion_status"],
                    "is_duplicate_content": bool(sf["is_duplicate_content"]),
                    "duplicate_group_id": sf["duplicate_group_id"],
                    "last_seen_at": sf["last_seen_at"],
                },
            )
            session.execute(stmt)

        # 3. Record duplicate groups if any
        for sf in files:
            if sf["is_duplicate_content"] and sf["duplicate_group_id"]:
                gid = str(sf["duplicate_group_id"])
                dup_map.setdefault(gid, (str(sf["sha256"]), []))[1].append(str(sf["relative_path"]))
        now_iso = datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        for gid, (sha, paths) in dup_map.items():
            stmt = pg_insert(DuplicateGroup).values(
                duplicate_group_id=gid,
                sha256=sha,
                file_count=len(paths),
                relative_paths_json=sorted(paths),
                detected_at=now_iso,
            ).on_conflict_do_update(
                index_elements=["duplicate_group_id"],
                set_={
                    "file_count": len(paths),
                    "relative_paths_json": sorted(paths),
                    "detected_at": now_iso,
                },
            )
            session.execute(stmt)

    if logger:
        logger.info(
            "postgres_registry_synced datasets=%d files=%d disc_runs=%d ing_runs=%d ing_records=%d",
            len(datasets),
            len(files),
            len(disc_runs),
            len(ing_runs),
            len(ing_records),
        )
    return {
        "logical_datasets": len(datasets),
        "source_files": len(files),
        "duplicate_groups": len(dup_map),
    }


def register_pipeline_run_pg(
    stage_name: str,
    started_at: str,
    completed_at: str,
    status: str,
    summary: dict[str, Any],
    tasks: list[dict[str, Any]] | None = None,
    database_url: str | None = None,
    required: bool = False,
) -> int | None:
    """Register a pipeline run and its task runs in ``pipeline.pipeline_runs`` / ``task_runs``."""
    with _pg_transaction(database_url, required=required, operation=f"register_pipeline_run:{stage_name}") as session:
        if session is None:
            return None
        run = PipelineRun(
            stage_name=stage_name,
            started_at=started_at,
            completed_at=completed_at,
            status=status,
            summary_json=summary,
        )
        session.add(run)
        session.flush()
        for t in tasks or []:
            session.add(
                TaskRun(
                    run_id=run.run_id,
                    source_file_id=str(t.get("source_file_id", "")),
                    task_name=str(t.get("task_name", stage_name)),
                    status=str(t.get("status", "success")),
                    row_count=int(t.get("row_count", 0)),
                    duration_seconds=float(t.get("duration_seconds", 0.0)),
                    details_json=dict(t.get("details", {})),
                )
            )
        run_id = int(run.run_id)
    return run_id


def record_catalog_and_quality_pg(
    schema_entries: list[dict[str, Any]],
    profile_entries: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
) -> None:
    """Persist discovered schemas, column dictionaries, and profiling summaries into PostgreSQL."""
    with _pg_transaction(database_url, required=required, operation="record_catalog_and_quality") as session:
        if session is None:
            return
        for se in schema_entries:
            stmt = pg_insert(DatasetSchema).values(
                dataset_id=se["dataset_id"],
                dataset_family=se["dataset_family"],
                table_key=se["table_key"],
                schema_fingerprint=se["schema_fingerprint"],
                column_count=se["column_count"],
                evolution_status=se["evolution_status"],
                columns_json=se["columns"],
                captured_at=se["captured_at"],
            ).on_conflict_do_update(
                constraint="uq_catalog_table_fingerprint",
                set_={
                    "evolution_status": se["evolution_status"],
                    "columns_json": se["columns"],
                    "captured_at": se["captured_at"],
                },
            )
            session.execute(stmt)

            for col in se["columns"]:
                c_stmt = pg_insert(ColumnDictionary).values(
                    dataset_id=se["dataset_id"],
                    table_key=se["table_key"],
                    column_name=col["name"],
                    inferred_type=col["inferred_type"],
                    semantic_role=col["semantic_role"],
                    unit=col.get("unit", ""),
                    nullable=bool(col.get("nullable", True)),
                    is_pk_candidate=bool(col.get("is_pk_candidate", False)),
                    fk_target=str(col.get("fk_target", "")),
                ).on_conflict_do_update(
                    constraint="uq_catalog_col_dict",
                    set_={
                        "inferred_type": col["inferred_type"],
                        "semantic_role": col["semantic_role"],
                        "unit": col.get("unit", ""),
                        "nullable": bool(col.get("nullable", True)),
                        "is_pk_candidate": bool(col.get("is_pk_candidate", False)),
                        "fk_target": str(col.get("fk_target", "")),
                    },
                )
                session.execute(c_stmt)

        for pe in profile_entries:
            p_stmt = pg_insert(ProfilingSummary).values(
                dataset_id=pe["dataset_id"],
                dataset_family=pe["dataset_family"],
                table_key=pe["table_key"],
                file_hash=pe["file_hash"],
                row_count=pe["row_count"],
                column_count=pe["column_count"],
                duplicate_row_count=pe["duplicate_row_count"],
                null_cells_total=pe["null_cells_total"],
                report_path=pe["report_path"],
                profiled_at=pe["profiled_at"],
            ).on_conflict_do_update(
                constraint="uq_profiling_table_hash",
                set_={
                    "row_count": pe["row_count"],
                    "column_count": pe["column_count"],
                    "duplicate_row_count": pe["duplicate_row_count"],
                    "null_cells_total": pe["null_cells_total"],
                    "report_path": pe["report_path"],
                    "profiled_at": pe["profiled_at"],
                },
            )
            session.execute(p_stmt)


def record_validation_results_pg(
    validation_entries: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
) -> None:
    """Persist Pandera & integrity validation results into ``quality.validation_results``."""
    with _pg_transaction(database_url, required=required, operation="record_validation_results") as session:
        if session is None:
            return
        for ve in validation_entries:
            session.add(
                ValidationResult(
                    dataset_id=str(ve["dataset_id"]),
                    table_key=str(ve["table_key"]),
                    contract_name=str(ve["contract_name"]),
                    status=str(ve["status"]),
                    passed_checks=int(ve["passed_checks"]),
                    failed_checks=int(ve["failed_checks"]),
                    details_json=dict(ve.get("details", {})),
                    checked_at=str(ve["checked_at"]),
                )
            )


def record_quarantine_summaries_pg(
    quarantine_entries: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
) -> None:
    """Persist quarantine summaries into ``quality.quarantine_summaries``."""
    if not quarantine_entries:
        return
    with _pg_transaction(database_url, required=required, operation="record_quarantine_summaries") as session:
        if session is None:
            return
        for qe in quarantine_entries:
            session.add(
                QuarantineSummary(
                    dataset_id=str(qe["dataset_id"]),
                    table_key=str(qe["table_key"]),
                    reason=str(qe["reason"]),
                    quarantined_rows=int(qe["quarantined_rows"]),
                    quarantine_path=str(qe.get("quarantine_path", "")),
                    recorded_at=str(qe["recorded_at"]),
                )
            )


def record_gold_products_pg(
    summaries: list[dict[str, Any]],
    equipment_refs: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
) -> None:
    """Publish Gold operational summaries and equipment references into ``energy`` schema."""
    with _pg_transaction(database_url, required=required, operation="record_gold_products") as session:
        if session is None:
            return
        for s in summaries:
            session.add(
                PublishedOperationalSummary(
                    domain=str(s["domain"]),
                    dataset_id=str(s["dataset_id"]),
                    gold_parquet_path=str(s["gold_parquet_path"]),
                    metrics_json=dict(s.get("metrics", {})),
                    published_at=str(s["published_at"]),
                )
            )
        for eq in equipment_refs:
            stmt = pg_insert(EquipmentReference).values(
                reference_id=str(eq["reference_id"]),
                equipment_type=str(eq["equipment_type"]),
                model_name=str(eq["model_name"]),
                rated_capacity_kw=eq.get("rated_capacity_kw"),
                specs_json=dict(eq.get("specs", {})),
            ).on_conflict_do_update(
                index_elements=["reference_id"],
                set_={
                    "equipment_type": str(eq["equipment_type"]),
                    "model_name": str(eq["model_name"]),
                    "rated_capacity_kw": eq.get("rated_capacity_kw"),
                    "specs_json": dict(eq.get("specs", {})),
                },
            )
            session.execute(stmt)


def record_scenarios_pg(
    scenarios: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
) -> None:
    """Upsert reusable resilience scenarios into ``gridguard.scenarios``."""
    if not scenarios:
        return
    with _pg_transaction(database_url, required=required, operation="record_scenarios") as session:
        if session is None:
            return
        for sc in scenarios:
            stmt = pg_insert(ScenarioRecord).values(
                scenario_id=str(sc["scenario_id"]),
                scenario_type=str(sc["scenario_type"]),
                network_name=str(sc["network_name"]),
                parameters_json=dict(sc.get("parameters", {})),
                created_at=str(sc["created_at"]),
            ).on_conflict_do_update(
                index_elements=["scenario_id"],
                set_={
                    "scenario_type": str(sc["scenario_type"]),
                    "network_name": str(sc["network_name"]),
                    "parameters_json": dict(sc.get("parameters", {})),
                    "created_at": str(sc["created_at"]),
                },
            )
            session.execute(stmt)
