"""End-to-end lineage validation and artifact materialization."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data_platform.config import PipelineConfig
from data_platform.db.release_a_sync import sync_release_a_lineage_pg
from data_platform.lineage.column_lineage import build_column_lineage
from data_platform.lineage.source_lineage import build_source_lineage
from data_platform.lineage.table_lineage import build_table_lineage_dag
from data_platform.lineage.transformation_registry import build_transformation_registry


def build_and_validate_lineage(
    cfg: PipelineConfig,
    *,
    reference_version: str = "v5.1",
    output_dir: Path | None = None,
    sync_postgres: bool = False,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Generate all lineage artifacts under ``metadata/lineage/`` and verify zero orphans."""
    project_root = cfg.project_root
    lineage_dir = output_dir or (project_root / "metadata" / "lineage")
    lineage_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    src_lin = build_source_lineage(project_root, reference_version=reference_version)
    dag = build_table_lineage_dag(project_root, reference_version=reference_version)
    col_lin = build_column_lineage(project_root, reference_version=reference_version)
    tx_reg = build_transformation_registry(project_root, config_version="v5.2")

    orphans = dag["orphans"]
    orphan_count = len(orphans["gold"]) + len(orphans["feature_store"]) + len(orphans["model_ready"])
    status = (
        "PASS"
        if orphan_count == 0
        and src_lin["missing_sha256_count"] == 0
        and dag["node_counts"]["gold"] == 24
        and dag["node_counts"]["feature_store"] == 10
        and dag["node_counts"]["model_ready"] == 8
        else "FAIL"
    )

    validation_report = {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "status": status,
        "node_counts": dag["node_counts"],
        "edge_count": dag["edge_count"],
        "source_records_tracked": src_lin["total_source_records"],
        "unique_source_files_tracked": src_lin["unique_source_files"],
        "missing_sha256_count": src_lin["missing_sha256_count"],
        "column_mappings_count": col_lin["total_column_mappings"],
        "transformations_registered": tx_reg["transformations_count"],
        "orphans": orphans,
    }

    # Write clean JSON files (omitting pg_rows scratch copy from source_lineage.json)
    src_out = {k: v for k, v in src_lin.items() if k != "pg_rows"}
    (lineage_dir / "source_lineage.json").write_text(json.dumps(src_out, indent=2), encoding="utf-8")
    (lineage_dir / "table_lineage_dag.json").write_text(json.dumps(dag, indent=2), encoding="utf-8")
    (lineage_dir / "column_lineage.json").write_text(json.dumps(col_lin, indent=2), encoding="utf-8")
    (lineage_dir / "transformation_registry.json").write_text(json.dumps(tx_reg, indent=2), encoding="utf-8")
    (lineage_dir / "lineage_validation_report.json").write_text(json.dumps(validation_report, indent=2), encoding="utf-8")

    pg_sync_res = None
    if sync_postgres:
        run_id = hashlib.sha256(f"release_a|{reference_version}|{tx_reg['config_sha256']}".encode("utf-8")).hexdigest()[:32]
        pg_sync_res = sync_release_a_lineage_pg(
            source_rows=src_lin["pg_rows"],
            transform_rows=tx_reg["transformations"],
            column_rows=col_lin["records"],
            run_rows=[
                {
                    "run_lineage_id": run_id,
                    "release_tag": "release_a",
                    "dataset_version": reference_version,
                    "config_sha256": tx_reg["config_sha256"],
                    "manifest_status": status,
                    "summary_json": validation_report,
                    "recorded_at": now_iso,
                }
            ],
            database_url=database_url,
            required=False,
        )

    validation_report["postgres_sync"] = pg_sync_res
    validation_report["lineage_dir"] = str(lineage_dir)
    return validation_report
