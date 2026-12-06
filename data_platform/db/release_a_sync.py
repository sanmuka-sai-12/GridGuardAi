"""PostgreSQL upsert/sync helpers for Release A catalog, lineage, and missing-data tables."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert

from data_platform.db.postgres_sync import _pg_transaction
from data_platform.db.release_a_models import (
    ColumnLineageRecord,
    DatasetCatalogRecord,
    MissingDataEventRecord,
    PipelineRunLineageRecord,
    SourceLineageRecord,
    TransformationRegistryRecord,
)


def _upsert_batches(session: Any, model: Any, index_elements: list[str], rows: list[dict[str, Any]], batch_size: int = 250) -> int:
    if not rows:
        return 0
    for i in range(0, len(rows), batch_size):
        chunk = rows[i : i + batch_size]
        stmt = pg_insert(model).values(chunk)
        update_cols = {k: getattr(stmt.excluded, k) for k in chunk[0].keys() if k not in index_elements}
        session.execute(stmt.on_conflict_do_update(index_elements=index_elements, set_=update_cols))
    return len(rows)


def sync_release_a_catalog_pg(
    catalog_rows: list[dict[str, Any]],
    *,
    database_url: str | None = None,
    required: bool = False,
    logger: logging.Logger | None = None,
) -> dict[str, int] | None:
    """Upsert Release A dataset catalog entries into ``metadata.dataset_catalog``."""
    with _pg_transaction(database_url, required=required, logger=logger, operation="sync_release_a_catalog") as session:
        if session is None:
            return None
        n = _upsert_batches(session, DatasetCatalogRecord, ["catalog_key"], catalog_rows)
        return {"dataset_catalog": n}


def sync_release_a_lineage_pg(
    *,
    source_rows: list[dict[str, Any]],
    transform_rows: list[dict[str, Any]],
    column_rows: list[dict[str, Any]],
    run_rows: list[dict[str, Any]],
    database_url: str | None = None,
    required: bool = False,
    logger: logging.Logger | None = None,
) -> dict[str, int] | None:
    """Sync source, transformation, column, and run lineage records into PostgreSQL."""
    with _pg_transaction(database_url, required=required, logger=logger, operation="sync_release_a_lineage") as session:
        if session is None:
            return None
        s_count = _upsert_batches(session, SourceLineageRecord, ["lineage_id"], source_rows)
        t_count = _upsert_batches(session, TransformationRegistryRecord, ["transform_id"], transform_rows)
        r_count = _upsert_batches(session, PipelineRunLineageRecord, ["run_lineage_id"], run_rows)
        # Column lineage uses surrogate PK id; replace matching target_layer scopes idempotently via UPDATE/INSERT
        # Note runtime role does not have DELETE privilege, so only insert columns not yet recorded!
        existing = {
            (r[0], r[1], r[2], r[3], r[4], r[5])
            for r in session.query(
                ColumnLineageRecord.target_layer,
                ColumnLineageRecord.target_table,
                ColumnLineageRecord.target_column,
                ColumnLineageRecord.upstream_layer,
                ColumnLineageRecord.upstream_table,
                ColumnLineageRecord.upstream_column,
            ).all()
        }
        new_cols = [
            c
            for c in column_rows
            if (
                c["target_layer"],
                c["target_table"],
                c["target_column"],
                c["upstream_layer"],
                c["upstream_table"],
                c["upstream_column"],
            )
            not in existing
        ]
        if new_cols:
            for i in range(0, len(new_cols), 250):
                session.bulk_insert_mappings(ColumnLineageRecord, new_cols[i : i + 250])
        return {
            "source_lineage": s_count,
            "transformation_registry": t_count,
            "column_lineage_inserted": len(new_cols),
            "column_lineage_total_seen": len(column_rows),
            "pipeline_run_lineage": r_count,
        }


def sync_missing_data_events_pg(
    events: list[dict[str, Any]],
    *,
    database_url: str | None = None,
    required: bool = False,
    logger: logging.Logger | None = None,
) -> dict[str, int] | None:
    """Upsert classified missing-data events into ``quality.missing_data_events``."""
    with _pg_transaction(database_url, required=required, logger=logger, operation="sync_missing_data_events") as session:
        if session is None:
            return None
        n = _upsert_batches(session, MissingDataEventRecord, ["event_id"], events)
        return {"missing_data_events": n}
