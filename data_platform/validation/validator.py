"""Chunk-safe Pandera validation engine and SimBench referential-integrity validator."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pandera.errors as pa_errors
import pyarrow.parquet as pq

from data_platform.config import ensure_platform_directories, load_pipeline_config
from data_platform.contracts.pandera_contracts import (
    build_contract_for_table,
    export_contract_catalog,
    load_quality_rules,
)
from data_platform.db.postgres_sync import record_validation_results_pg, register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.logging_utils import get_logger
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_parquet_in_chunks(
    parquet_path: Path,
    schema,
    batch_size: int = 100_000,
) -> tuple[int, list[dict[str, Any]]]:
    """Validate a Bronze Parquet table in batches using Pandera ``lazy=True``."""
    pf = pq.ParquetFile(parquet_path)
    total_rows = int(pf.metadata.num_rows)
    failure_agg: dict[tuple[str, str], int] = defaultdict(int)
    schema_level_errors: list[str] = []

    if total_rows == 0:
        empty_df = pf.read().to_pandas()
        try:
            schema.validate(empty_df, lazy=True)
        except pa_errors.SchemaErrors as err:
            for _, row in err.failure_cases.iterrows():
                failure_agg[(str(row.get("column", "")), str(row.get("check", "")))] += 1
        except pa_errors.SchemaError as err:
            schema_level_errors.append(str(err))
    else:
        for batch in pf.iter_batches(batch_size=batch_size):
            df = batch.to_pandas()
            try:
                schema.validate(df, lazy=True)
            except pa_errors.SchemaErrors as err:
                fc = err.failure_cases
                for _, row in fc.iterrows():
                    col = str(row.get("column", ""))
                    chk = str(row.get("check", ""))
                    failure_agg[(col, chk)] += 1
            except pa_errors.SchemaError as err:
                schema_level_errors.append(str(err))
                break

    failures = [
        {"column": col, "check": chk, "failure_count": cnt}
        for (col, chk), cnt in sorted(failure_agg.items())
    ]
    for msg in schema_level_errors:
        failures.append({"column": "<schema>", "check": msg, "failure_count": 1})
    return total_rows, failures


def _run_simbench_referential_checks(
    project_root: Path,
    records: list[dict[str, object]],
    rules_by_family: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Validate SimBench foreign keys configured in ``config/quality_rules/simbench.yaml``."""
    sb_rules = rules_by_family.get("simbench", {})
    ref_specs = sb_rules.get("referential_integrity", [])
    sb_paths = {
        Path(str(r["relative_path"])).stem: (project_root / str(r["bronze_output_path"])).as_posix().replace("'", "''")
        for r in records
        if str(r["dataset_family"]) == "simbench"
    }
    if not sb_paths or not ref_specs:
        return []

    con = duckdb.connect(database=":memory:")
    results: list[dict[str, Any]] = []
    try:
        for spec in ref_specs:
            src_tbl = str(spec["source_table"])
            src_col = str(spec["source_col"])
            tgt_tbls = [str(t) for t in spec["target_tables"]]
            tgt_col = str(spec["target_col"])

            if src_tbl not in sb_paths or not all(t in sb_paths for t in tgt_tbls):
                continue

            src_p = sb_paths[src_tbl]
            unions = " UNION ".join(
                f"SELECT {tgt_col} AS tgt_id FROM read_parquet('{sb_paths[t]}')"
                for t in tgt_tbls
            )
            unmatched = int(
                con.execute(
                    f"WITH targets AS ({unions}) "
                    f"SELECT COUNT(*) FROM read_parquet('{src_p}') s "
                    f"LEFT JOIN targets t ON s.{src_col} = t.tgt_id "
                    f"WHERE s.{src_col} IS NOT NULL AND s.{src_col} != 'NULL' AND t.tgt_id IS NULL"
                ).fetchone()[0]
            )
            results.append(
                {
                    "source": f"{src_tbl}.{src_col}",
                    "targets": [f"{t}.{tgt_col}" for t in tgt_tbls],
                    "unmatched_count": unmatched,
                    "status": "passed" if unmatched == 0 else "failed",
                }
            )
    finally:
        con.close()
    return results


def run_milestone4(
    project_root: Path | None = None,
    config_path: Path | None = None,
    dataset_family: str | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Run Pandera data contracts and referential-integrity validation on Bronze tables."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone4", log_file=config.validation_log)
    registry = SQLiteDatasetRegistry(config.registry_db)

    started_at = _utc_now()
    exported_contracts = export_contract_catalog(config.quality_rules_dir, config.catalog_contracts_dir)
    rules_by_family = load_quality_rules(config.quality_rules_dir)

    records = registry.fetch_ingested_records(dataset_family=dataset_family)
    if not records:
        raise RuntimeError("No ingested Bronze records found. Run Milestone 2 first.")

    table_results: list[dict[str, Any]] = []
    pg_entries: list[dict[str, Any]] = []
    passed_tables = 0
    failed_tables = 0

    for rec in records:
        family = str(rec["dataset_family"])
        dataset_id = str(rec["dataset_id"])
        sheet = str(rec["sheet_name"] or "")
        table_key = f"{rec['relative_path']}::{sheet}" if sheet else str(rec["relative_path"])
        bronze_abs = config.project_root / str(rec["bronze_output_path"])

        spec = build_contract_for_table(family, table_key, rules_by_family)
        rows_checked, failures = _validate_parquet_in_chunks(bronze_abs, spec.schema)
        status = "passed" if not failures else "failed"
        if status == "passed":
            passed_tables += 1
        else:
            failed_tables += 1

        checks_total = max(1, len(spec.schema.columns) + len(spec.schema.checks))
        failed_chk_count = len(failures)
        passed_chk_count = max(0, checks_total - failed_chk_count)

        entry = {
            "dataset_id": dataset_id,
            "dataset_family": family,
            "table_key": table_key,
            "contract_name": f"{spec.contract_name}@v{spec.version}",
            "rows_checked": rows_checked,
            "status": status,
            "passed_checks": passed_chk_count,
            "failed_checks": failed_chk_count,
            "failures": failures,
            "checked_at": started_at,
        }
        table_results.append(entry)
        pg_entries.append(
            {
                "dataset_id": dataset_id,
                "table_key": table_key,
                "contract_name": entry["contract_name"],
                "status": status,
                "passed_checks": passed_chk_count,
                "failed_checks": failed_chk_count,
                "details": {"rows_checked": rows_checked, "failures": failures[:25]},
                "checked_at": started_at,
            }
        )

    ref_checks = _run_simbench_referential_checks(config.project_root, records, rules_by_family)
    ref_failed = sum(1 for c in ref_checks if c["status"] != "passed")

    completed_at = _utc_now()
    report_payload = {
        "dataset_version": config.dataset_version,
        "generated_at": completed_at,
        "exported_contracts": exported_contracts,
        "tables_validated": len(table_results),
        "tables_passed": passed_tables,
        "tables_failed": failed_tables,
        "simbench_referential_checks": ref_checks,
        "simbench_referential_failures": ref_failed,
        "failed_table_details": [t for t in table_results if t["status"] == "failed"],
        "all_results": table_results,
    }
    config.validation_report_json.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Pandera Data Contract Validation Report",
        "",
        f"- **Generated At**: `{completed_at}`",
        f"- **Tables Validated**: `{len(table_results)}`",
        f"- **Contracts Passed**: `{passed_tables}`",
        f"- **Contracts Failed (Issues Surfaced for Milestone 5 Cleaning)**: `{failed_tables}`",
        f"- **SimBench Referential Integrity Failures**: `{ref_failed}` / `{len(ref_checks)}` checks",
        "",
        "## Failed Tables Summary",
    ]
    for item in report_payload["failed_table_details"]:
        md_lines.append(
            f"- `{item['table_key']}` (`{item['contract_name']}`): "
            + "; ".join(f"{f['column']} -> {f['check']} ({f['failure_count']})" for f in item["failures"][:5])
        )
    config.validation_summary_md.write_text("\n".join(md_lines), encoding="utf-8")

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        record_validation_results_pg(pg_entries, required=pg_required)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone4_pandera_contracts",
            started_at=started_at,
            completed_at=completed_at,
            status="completed_with_contract_findings" if (failed_tables > 0 or ref_failed > 0) else "success",
            summary={
                "tables_validated": len(table_results),
                "tables_passed": passed_tables,
                "tables_failed": failed_tables,
                "simbench_referential_failures": ref_failed,
            },
            required=pg_required,
        )

    logger.info(
        "milestone4_completed pg_run_id=%s validated=%d passed=%d failed=%d ref_failed=%d",
        pg_run_id,
        len(table_results),
        passed_tables,
        failed_tables,
        ref_failed,
    )
    return {
        "pg_run_id": pg_run_id,
        "exported_contracts": exported_contracts,
        "tables_validated": len(table_results),
        "tables_passed": passed_tables,
        "tables_failed": failed_tables,
        "simbench_referential_failures": ref_failed,
        "failed_table_details": report_payload["failed_table_details"],
    }
