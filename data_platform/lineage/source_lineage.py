"""Source file to Bronze to Silver lineage extraction."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def build_source_lineage(
    project_root: Path,
    reference_version: str = "v5.1",
) -> dict[str, Any]:
    """Trace every source file in the reference registry through Bronze to Silver."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_dir = project_root / "metadata" / "versions" / reference_version
    sqlite_path = meta_dir / "dataset_registry.db"
    silver_lin_path = meta_dir / "silver_lineage.json"

    silver_by_src: dict[str, list[str]] = {}
    if silver_lin_path.exists():
        s_data = json.loads(silver_lin_path.read_text(encoding="utf-8"))
        for out in s_data.get("outputs", []):
            sp = str(out.get("silver_path", "")).replace("\\", "/")
            for src in out.get("source_files", []):
                norm_src = str(src).replace("\\", "/")
                silver_by_src.setdefault(norm_src, []).append(Path(sp).name)

    records: list[dict[str, Any]] = []
    pg_rows: list[dict[str, Any]] = []
    with sqlite3.connect(sqlite_path) as cx:
        cx.row_factory = sqlite3.Row
        rows = cx.execute(
            """
            SELECT sf.source_file_id, sf.dataset_id, sf.relative_path, sf.sha256,
                   ir.sheet_name, ir.row_count, ir.bronze_output_path, ir.ingestion_status
            FROM source_files sf
            LEFT JOIN ingestion_records ir ON sf.source_file_id = ir.source_file_id
            ORDER BY sf.relative_path, ir.sheet_name
            """
        ).fetchall()

    for r in rows:
        rel_path = str(r["relative_path"] or "").replace("\\", "/")
        silver_tables = silver_by_src.get(rel_path, [])
        bronze_path = str(r["bronze_output_path"] or "").replace("\\", "/")
        sheet = str(r["sheet_name"] or "")
        key_raw = f"{r['source_file_id']}|{sheet}|{bronze_path}"
        lineage_id = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:32]
        entry = {
            "lineage_id": lineage_id,
            "source_file_id": str(r["source_file_id"]),
            "dataset_id": str(r["dataset_id"]),
            "relative_path": rel_path,
            "sha256": str(r["sha256"] or ""),
            "sheet_name": sheet,
            "bronze_table": Path(bronze_path).name if bronze_path else "",
            "bronze_output_path": bronze_path,
            "silver_tables": sorted(set(silver_tables)),
            "silver_table": (sorted(set(silver_tables))[0] if silver_tables else "")[:160],
            "record_count": int(r["row_count"] or 0),
            "ingestion_status": str(r["ingestion_status"] or ""),
            "recorded_at": now_iso,
        }
        records.append(entry)
        pg_rows.append(
            {
                "lineage_id": lineage_id,
                "source_file_id": entry["source_file_id"][:128],
                "dataset_id": entry["dataset_id"][:128],
                "relative_path": entry["relative_path"],
                "sha256": entry["sha256"][:128],
                "bronze_table": entry["bronze_table"][:160],
                "silver_table": entry["silver_table"][:160],
                "record_count": entry["record_count"],
                "recorded_at": now_iso,
            }
        )

    missing_sha = sum(1 for x in records if not x["sha256"])
    return {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "total_source_records": len(records),
        "unique_source_files": len({x["source_file_id"] for x in records}),
        "missing_sha256_count": missing_sha,
        "records": records,
        "pg_rows": pg_rows,
    }
