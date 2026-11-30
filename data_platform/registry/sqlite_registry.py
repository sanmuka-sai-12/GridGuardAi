"""Lightweight SQLite dataset & source-file registry with idempotent upserts."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

from data_platform.config import ClassificationRule
from data_platform.discovery.scanner import SourceFileRecord

if TYPE_CHECKING:
    from data_platform.ingestion.models import IngestionResult

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS logical_datasets (
    dataset_id TEXT PRIMARY KEY,
    dataset_family TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_files (
    source_file_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    relative_path TEXT NOT NULL UNIQUE,
    file_name TEXT NOT NULL,
    extension TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    modified_time TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    source_format TEXT NOT NULL,
    dataset_family TEXT NOT NULL,
    classification_status TEXT NOT NULL,
    ingestion_status TEXT NOT NULL,
    is_duplicate_content INTEGER NOT NULL DEFAULT 0,
    duplicate_group_id TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    first_discovered_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    FOREIGN KEY (dataset_id) REFERENCES logical_datasets(dataset_id)
);

CREATE TABLE IF NOT EXISTS discovery_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    files_discovered INTEGER NOT NULL,
    unique_checksums INTEGER NOT NULL,
    duplicate_groups_found INTEGER NOT NULL,
    unclassified_count INTEGER NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingestion_records (
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file_id TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    sheet_name TEXT NOT NULL DEFAULT '',
    source_format TEXT NOT NULL,
    detected_encoding TEXT NOT NULL DEFAULT '',
    detected_delimiter TEXT NOT NULL DEFAULT '',
    row_count INTEGER NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    ingestion_status TEXT NOT NULL,
    bronze_output_path TEXT NOT NULL DEFAULT '',
    metadata_output_path TEXT NOT NULL DEFAULT '',
    chunked INTEGER NOT NULL DEFAULT 0,
    duration_seconds REAL NOT NULL DEFAULT 0.0,
    error_message TEXT NOT NULL DEFAULT '',
    ingestion_timestamp TEXT NOT NULL,
    UNIQUE(source_file_id, file_hash, sheet_name),
    FOREIGN KEY (source_file_id) REFERENCES source_files(source_file_id)
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    files_processed INTEGER NOT NULL,
    files_skipped INTEGER NOT NULL,
    files_failed INTEGER NOT NULL,
    total_rows_ingested INTEGER NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id TEXT NOT NULL,
    dataset_family TEXT NOT NULL,
    table_key TEXT NOT NULL,
    schema_fingerprint TEXT NOT NULL,
    column_count INTEGER NOT NULL,
    columns_json TEXT NOT NULL,
    evolution_status TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    UNIQUE(table_key, schema_fingerprint)
);

CREATE TABLE IF NOT EXISTS profiling_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    tables_profiled INTEGER NOT NULL,
    schema_changes_detected INTEGER NOT NULL,
    consolidated_report_path TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_source_files_sha256 ON source_files(sha256);
CREATE INDEX IF NOT EXISTS idx_source_files_dataset_id ON source_files(dataset_id);
CREATE INDEX IF NOT EXISTS idx_source_files_family ON source_files(dataset_family);
CREATE INDEX IF NOT EXISTS idx_source_files_status ON source_files(classification_status);
CREATE INDEX IF NOT EXISTS idx_ingestion_source_id ON ingestion_records(source_file_id);
CREATE INDEX IF NOT EXISTS idx_schema_snapshots_key ON schema_snapshots(table_key);
"""


class SQLiteDatasetRegistry:
    """Manages persistent source discovery metadata in SQLite."""

    def __init__(self, db_path: Path, *, read_only: bool = False) -> None:
        self.db_path = db_path
        self.read_only = read_only
        if not read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize_schema()

    def _connect(self) -> sqlite3.Connection:
        if self.read_only:
            uri = f"file:{self.db_path.resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
        else:
            conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        if not self.read_only:
            conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _initialize_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(source_files)").fetchall()}
            if "is_active" not in cols:
                conn.execute("ALTER TABLE source_files ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")

    def register_discovery_results(
        self,
        records: Iterable[SourceFileRecord],
        report: dict[str, object],
        rules: Iterable[ClassificationRule] = (),
        started_at: str | None = None,
        completed_at: str | None = None,
        logger: logging.Logger | None = None,
    ) -> int:
        """Idempotently upsert logical datasets and source files, and log the run."""
        rec_list = list(records)
        rule_descriptions = {rule.dataset_id: rule.description for rule in rules}
        run_ts = str(report.get("discovery_time", ""))
        start_ts = started_at or run_ts
        end_ts = completed_at or run_ts

        with self._connect() as conn:
            seen_datasets: dict[str, tuple[str, str]] = {}
            for rec in rec_list:
                if rec.dataset_id not in seen_datasets:
                    seen_datasets[rec.dataset_id] = (
                        rec.dataset_family,
                        rule_descriptions.get(rec.dataset_id, ""),
                    )

            for dataset_id, (family, desc) in seen_datasets.items():
                conn.execute(
                    """
                    INSERT INTO logical_datasets (dataset_id, dataset_family, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(dataset_id) DO UPDATE SET
                        dataset_family = excluded.dataset_family,
                        description = CASE
                            WHEN excluded.description != '' THEN excluded.description
                            ELSE logical_datasets.description
                        END,
                        updated_at = excluded.updated_at
                    """,
                    (dataset_id, family, desc, run_ts, run_ts),
                )

            for rec in rec_list:
                conn.execute(
                    """
                    INSERT INTO source_files (
                        source_file_id, dataset_id, relative_path, file_name, extension,
                        file_size_bytes, modified_time, sha256, source_format, dataset_family,
                        classification_status, ingestion_status, is_duplicate_content,
                        duplicate_group_id, first_discovered_at, last_seen_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_file_id) DO UPDATE SET
                        dataset_id = excluded.dataset_id,
                        relative_path = excluded.relative_path,
                        file_name = excluded.file_name,
                        extension = excluded.extension,
                        file_size_bytes = excluded.file_size_bytes,
                        modified_time = excluded.modified_time,
                        sha256 = excluded.sha256,
                        source_format = excluded.source_format,
                        dataset_family = excluded.dataset_family,
                        classification_status = excluded.classification_status,
                        is_duplicate_content = excluded.is_duplicate_content,
                        duplicate_group_id = excluded.duplicate_group_id,
                        is_active = 1,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (
                        rec.source_file_id,
                        rec.dataset_id,
                        rec.relative_path,
                        rec.file_name,
                        rec.extension,
                        rec.file_size_bytes,
                        rec.modified_time,
                        rec.sha256,
                        rec.source_format,
                        rec.dataset_family,
                        rec.classification_status,
                        rec.ingestion_status,
                        1 if rec.is_duplicate_content else 0,
                        rec.duplicate_group_id,
                        rec.discovery_time,
                        rec.discovery_time,
                    ),
                )

            cursor = conn.execute(
                """
                INSERT INTO discovery_runs (
                    started_at, completed_at, files_discovered, unique_checksums,
                    duplicate_groups_found, unclassified_count, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    start_ts,
                    end_ts,
                    int(report.get("total_files_discovered", len(rec_list))),
                    int(report.get("unique_checksums", 0)),
                    int(report.get("duplicate_content_groups_count", 0)),
                    int(report.get("unclassified_count", 0)),
                    "success",
                ),
            )
            run_id = int(cursor.lastrowid)

        if logger:
            logger.info(
                "registry_updated db=%s datasets=%d files=%d run_id=%d",
                self.db_path,
                len(seen_datasets),
                len(rec_list),
                run_id,
            )
        return run_id

    def count_source_files(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM source_files").fetchone()
            return int(row["cnt"])

    def count_logical_datasets(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM logical_datasets").fetchone()
            return int(row["cnt"])

    def fetch_all_source_files(self) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM source_files ORDER BY relative_path"
            ).fetchall()
            return [dict(r) for r in rows]

    def fetch_duplicate_groups(self) -> dict[str, list[str]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT sha256, relative_path
                FROM source_files
                WHERE sha256 IN (
                    SELECT sha256 FROM source_files GROUP BY sha256 HAVING COUNT(*) > 1
                )
                ORDER BY sha256, relative_path
                """
            ).fetchall()
            grouped: dict[str, list[str]] = {}
            for row in rows:
                grouped.setdefault(str(row["sha256"]), []).append(str(row["relative_path"]))
            return grouped

    def mark_source_inactive(self, source_file_id: str, status: str = "inactive_missing") -> None:
        """Mark a missing/deleted source file inactive without deleting historical provenance."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE source_files SET is_active = 0, ingestion_status = ? WHERE source_file_id = ?",
                (status, source_file_id),
            )

    def update_source_file_metadata(
        self,
        source_file_id: str,
        *,
        sha256: str,
        file_size_bytes: int,
        modified_time: str,
        last_seen_at: str,
    ) -> None:
        """Update live checksum/size/mtime and reactivate a source file."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE source_files
                SET sha256 = ?, file_size_bytes = ?, modified_time = ?, last_seen_at = ?, is_active = 1
                WHERE source_file_id = ?
                """,
                (sha256, file_size_bytes, modified_time, last_seen_at, source_file_id),
            )

    def is_file_ingested(self, source_file_id: str, file_hash: str) -> list[str]:
        """Return active Bronze output paths only if the latest ingested generation matches ``file_hash``."""
        with self._connect() as conn:
            latest = conn.execute(
                """
                SELECT file_hash
                FROM ingestion_records
                WHERE source_file_id = ? AND ingestion_status = 'ingested'
                ORDER BY ingestion_timestamp DESC, rowid DESC
                LIMIT 1
                """,
                (source_file_id,),
            ).fetchone()
            if latest is None or str(latest["file_hash"]) != file_hash:
                return []
            rows = conn.execute(
                """
                SELECT bronze_output_path
                FROM ingestion_records
                WHERE source_file_id = ? AND file_hash = ? AND ingestion_status = 'ingested'
                """,
                (source_file_id, file_hash),
            ).fetchall()
            return [str(r["bronze_output_path"]) for r in rows]

    def fetch_active_output_owners(self) -> dict[str, str]:
        """Return ``{bronze_output_path: source_file_id}`` for the latest ingested generation of each active source."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT ir.bronze_output_path, ir.source_file_id
                FROM ingestion_records ir
                INNER JOIN (
                    SELECT source_file_id, MAX(rowid) AS max_rowid
                    FROM ingestion_records
                    WHERE ingestion_status = 'ingested'
                    GROUP BY source_file_id
                ) latest ON ir.source_file_id = latest.source_file_id
                WHERE ir.ingestion_status = 'ingested'
                  AND ir.file_hash = (SELECT file_hash FROM ingestion_records WHERE rowid = latest.max_rowid)
                  AND ir.bronze_output_path != ''
                """
            ).fetchall()
            return {str(r["bronze_output_path"]): str(r["source_file_id"]) for r in rows}

    def record_ingestion_run(
        self,
        results: Iterable[IngestionResult],
        started_at: str,
        completed_at: str,
        files_processed: int,
        files_skipped: int,
        files_failed: int,
        logger: logging.Logger | None = None,
    ) -> int:
        """Persist ingestion results and update ``source_files.ingestion_status``."""
        res_list = list(results)
        total_rows = sum(r.row_count for r in res_list if r.ingestion_status == "ingested")
        file_statuses: dict[str, str] = {}

        with self._connect() as conn:
            for res in res_list:
                conn.execute(
                    """
                    INSERT INTO ingestion_records (
                        source_file_id, dataset_id, file_hash, sheet_name, source_format,
                        detected_encoding, detected_delimiter, row_count, column_count,
                        ingestion_status, bronze_output_path, metadata_output_path,
                        chunked, duration_seconds, error_message, ingestion_timestamp
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_file_id, file_hash, sheet_name) DO UPDATE SET
                        detected_encoding = excluded.detected_encoding,
                        detected_delimiter = excluded.detected_delimiter,
                        row_count = excluded.row_count,
                        column_count = excluded.column_count,
                        ingestion_status = excluded.ingestion_status,
                        bronze_output_path = excluded.bronze_output_path,
                        metadata_output_path = excluded.metadata_output_path,
                        chunked = excluded.chunked,
                        duration_seconds = excluded.duration_seconds,
                        error_message = excluded.error_message,
                        ingestion_timestamp = excluded.ingestion_timestamp
                    """,
                    (
                        res.source_file_id,
                        res.dataset_id,
                        res.file_hash,
                        res.sheet_name,
                        res.source_format,
                        res.detected_encoding,
                        res.detected_delimiter,
                        res.row_count,
                        res.column_count,
                        res.ingestion_status,
                        res.bronze_output_path,
                        res.metadata_output_path,
                        1 if res.chunked else 0,
                        res.duration_seconds,
                        res.error_message,
                        res.ingestion_timestamp,
                    ),
                )
                prev = file_statuses.get(res.source_file_id)
                if prev != "failed":
                    file_statuses[res.source_file_id] = res.ingestion_status

            for sf_id, status in file_statuses.items():
                conn.execute(
                    "UPDATE source_files SET ingestion_status = ? WHERE source_file_id = ?",
                    (status, sf_id),
                )

            run_status = "completed_with_errors" if files_failed > 0 else "success"
            cursor = conn.execute(
                """
                INSERT INTO ingestion_runs (
                    started_at, completed_at, files_processed, files_skipped,
                    files_failed, total_rows_ingested, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    started_at,
                    completed_at,
                    files_processed,
                    files_skipped,
                    files_failed,
                    total_rows,
                    run_status,
                ),
            )
            run_id = int(cursor.lastrowid)

        if logger:
            logger.info(
                "ingestion_registry_updated run_id=%d processed=%d skipped=%d failed=%d rows=%d",
                run_id,
                files_processed,
                files_skipped,
                files_failed,
                total_rows,
            )
        return run_id

    def count_ingestion_records(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM ingestion_records").fetchone()
            return int(row["cnt"])

    def fetch_ingested_records(
        self,
        dataset_family: str | None = None,
        *,
        active_only: bool = True,
    ) -> list[dict[str, object]]:
        """Return successfully ingested Bronze records joined with active source metadata."""
        sql = """
            SELECT
                ir.source_file_id,
                ir.dataset_id,
                ir.file_hash,
                ir.sheet_name,
                ir.source_format,
                ir.row_count,
                ir.column_count,
                ir.bronze_output_path,
                ir.metadata_output_path,
                sf.relative_path,
                sf.file_name,
                sf.dataset_family
            FROM ingestion_records ir
            JOIN source_files sf ON sf.source_file_id = ir.source_file_id
            WHERE ir.ingestion_status = 'ingested'
              AND ir.file_hash = sf.sha256
        """
        with self._connect() as conn:
            sf_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(source_files)").fetchall()}
            if active_only and "is_active" in sf_cols:
                sql += " AND sf.is_active = 1"
            params: tuple[object, ...] = ()
            if dataset_family:
                sql += " AND sf.dataset_family = ?"
                params = (dataset_family,)
            sql += " ORDER BY sf.relative_path, ir.sheet_name"
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def record_schema_snapshot(
        self,
        dataset_id: str,
        dataset_family: str,
        table_key: str,
        schema_fingerprint: str,
        column_count: int,
        columns_json: str,
        captured_at: str,
    ) -> str:
        """Record a schema fingerprint and return evolution status (initial, unchanged, evolved)."""
        with self._connect() as conn:
            prev = conn.execute(
                """
                SELECT schema_fingerprint
                FROM schema_snapshots
                WHERE table_key = ?
                ORDER BY snapshot_id DESC
                LIMIT 1
                """,
                (table_key,),
            ).fetchone()

            if prev is None:
                evo = "initial"
            elif str(prev["schema_fingerprint"]) == schema_fingerprint:
                evo = "unchanged"
            else:
                evo = "evolved"

            conn.execute(
                """
                INSERT INTO schema_snapshots (
                    dataset_id, dataset_family, table_key, schema_fingerprint,
                    column_count, columns_json, evolution_status, captured_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(table_key, schema_fingerprint) DO UPDATE SET
                    captured_at = excluded.captured_at
                """,
                (
                    dataset_id,
                    dataset_family,
                    table_key,
                    schema_fingerprint,
                    column_count,
                    columns_json,
                    evo,
                    captured_at,
                ),
            )
            return evo

    def record_profiling_run(
        self,
        started_at: str,
        completed_at: str,
        tables_profiled: int,
        schema_changes_detected: int,
        consolidated_report_path: str,
        status: str = "success",
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO profiling_runs (
                    started_at, completed_at, tables_profiled,
                    schema_changes_detected, consolidated_report_path, status
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    started_at,
                    completed_at,
                    tables_profiled,
                    schema_changes_detected,
                    consolidated_report_path,
                    status,
                ),
            )
            return int(cursor.lastrowid)
