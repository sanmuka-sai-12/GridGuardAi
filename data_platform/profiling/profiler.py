"""DuckDB-powered data profiler and domain-specific quality analysis (Milestone 3)."""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig, ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import record_catalog_and_quality_pg, register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.ingestion.base import sanitize_name
from data_platform.logging_utils import get_logger
from data_platform.profiling.schema_discovery import discover_table_schema
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _profile_columns_duckdb(
    con: duckdb.DuckDBPyConnection,
    parquet_path: Path,
    inferred_types: dict[str, str] | None = None,
) -> tuple[int, int, list[dict[str, Any]]]:
    """Compute column-level metrics and exact duplicate row count via DuckDB."""
    escaped = parquet_path.as_posix().replace("'", "''")
    desc_rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{escaped}')").fetchall()
    col_names = [str(r[0]) for r in desc_rows]
    row_count = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{escaped}')").fetchone()[0])

    if row_count == 0 or not col_names:
        return row_count, 0, [
            {
                "name": c,
                "null_count": 0,
                "null_pct": 0.0,
                "unique_count": 0,
                "min": None,
                "max": None,
                "mean": None,
                "median": None,
                "std_dev": None,
                "q25": None,
                "q75": None,
            }
            for c in col_names
        ]

    # Exact row duplicates (or key-based duplicate count on ultra-wide profile tables)
    if len(col_names) <= 100:
        distinct_count = int(
            con.execute(
                f"SELECT COUNT(*) FROM (SELECT DISTINCT * FROM read_parquet('{escaped}'))"
            ).fetchone()[0]
            or 0
        )
        dup_row_count = max(0, row_count - distinct_count)
    else:
        # Wide SimBench profile tables: check duplicate timestamp key
        key_col = _quote_ident(col_names[0])
        dup_row_count = int(
            con.execute(
                f"SELECT COUNT(*) - COUNT(DISTINCT {key_col}) FROM read_parquet('{escaped}')"
            ).fetchone()[0]
            or 0
        )

    col_stats: list[dict[str, Any]] = []
    batch_size = 30
    for start in range(0, len(col_names), batch_size):
        batch = col_names[start : start + batch_size]
        exprs: list[str] = []
        for col in batch:
            q = _quote_ident(col)
            clean = f"NULLIF(NULLIF(TRIM(CAST({q} AS VARCHAR)), ''), 'NULL')"
            num = f"TRY_CAST({clean} AS DOUBLE)"
            exprs.append(f"COUNT(*) - COUNT({clean})")
            exprs.append(f"COUNT(DISTINCT {clean})")
            exprs.append(f"MIN({num})")
            exprs.append(f"MAX({num})")
            exprs.append(f"AVG({num})")
            exprs.append(f"MEDIAN({num})")
            exprs.append(f"STDDEV_SAMP({num})")
            exprs.append(f"QUANTILE_CONT({num}, 0.25)")
            exprs.append(f"QUANTILE_CONT({num}, 0.75)")
            exprs.append(f"MIN({clean})")
            exprs.append(f"MAX({clean})")

        res = con.execute(f"SELECT {', '.join(exprs)} FROM read_parquet('{escaped}')").fetchone()
        idx = 0
        for col in batch:
            null_cnt = int(res[idx] or 0)
            uniq_cnt = int(res[idx + 1] or 0)
            num_min, num_max, num_mean, num_med, num_std, q25, q75 = res[idx + 2 : idx + 9]
            str_min, str_max = res[idx + 9], res[idx + 10]
            idx += 11

            col_stats.append(
                {
                    "name": col,
                    "null_count": null_cnt,
                    "null_pct": round((null_cnt / row_count) * 100.0, 4),
                    "unique_count": uniq_cnt,
                    "min": float(num_min) if num_min is not None else (str(str_min) if str_min is not None else None),
                    "max": float(num_max) if num_max is not None else (str(str_max) if str_max is not None else None),
                    "mean": round(float(num_mean), 6) if num_mean is not None else None,
                    "median": round(float(num_med), 6) if num_med is not None else None,
                    "std_dev": round(float(num_std), 6) if num_std is not None else None,
                    "q25": round(float(q25), 6) if q25 is not None else None,
                    "q75": round(float(q75), 6) if q75 is not None else None,
                }
            )

    return row_count, dup_row_count, col_stats


def _compute_domain_insights(
    con: duckdb.DuckDBPyConnection,
    project_root: Path,
    records: list[dict[str, object]],
) -> dict[str, Any]:
    """Run domain-specific profiling across weather, demand, battery, diesel, and SimBench."""
    insights: dict[str, Any] = {}
    by_family: dict[str, list[dict[str, object]]] = defaultdict(list)
    for rec in records:
        by_family[str(rec["dataset_family"])].append(rec)

    # 1. Battery domain profiling across all battery Parquet files
    if by_family["battery"]:
        paths = [
            (project_root / str(r["bronze_output_path"])).as_posix().replace("'", "''")
            for r in by_family["battery"]
        ]
        # Note: battery files include 4 with Unnamed: 9 and 1 with '9' instead of TIME
        invalid_soc = 0
        soc_min = None
        soc_max = None
        total_rows = 0
        anomalies = []
        for r in by_family["battery"]:
            p = (project_root / str(r["bronze_output_path"])).as_posix().replace("'", "''")
            cols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall()]
            if "9" in cols or "Unnamed: 9" in cols:
                anomalies.append({"file": r["relative_path"], "columns": cols})
            if "SOC_REAL" in cols:
                s = con.execute(
                    f"SELECT COUNT(*), MIN(TRY_CAST(SOC_REAL AS DOUBLE)), MAX(TRY_CAST(SOC_REAL AS DOUBLE)), "
                    f"COUNT(*) FILTER (WHERE TRY_CAST(SOC_REAL AS DOUBLE) < 0 OR TRY_CAST(SOC_REAL AS DOUBLE) > 100) "
                    f"FROM read_parquet('{p}')"
                ).fetchone()
                total_rows += int(s[0] or 0)
                if s[1] is not None:
                    soc_min = float(s[1]) if soc_min is None else min(soc_min, float(s[1]))
                if s[2] is not None:
                    soc_max = float(s[2]) if soc_max is None else max(soc_max, float(s[2]))
                invalid_soc += int(s[3] or 0)
        insights["battery"] = {
            "files_count": len(paths),
            "total_observations": total_rows,
            "soc_real_min": soc_min,
            "soc_real_max": soc_max,
            "invalid_soc_rows": invalid_soc,
            "header_anomaly_files": anomalies,
        }

    # 2. Diesel domain profiling
    diesel_daily = [r for r in by_family["diesel"] if "daily" in str(r["file_name"]).lower()]
    if diesel_daily:
        p = (project_root / str(diesel_daily[0]["bronze_output_path"])).as_posix().replace("'", "''")
        by_type = con.execute(
            f"SELECT type, COUNT(*), COUNT(DISTINCT plant_name), "
            f"SUM(CASE WHEN outage_flag = '1' THEN 1 ELSE 0 END), "
            f"AVG(TRY_CAST(actual_GWh AS DOUBLE)) "
            f"FROM read_parquet('{p}') GROUP BY type ORDER BY COUNT(*) DESC"
        ).fetchall()
        pred_flags = con.execute(
            f"SELECT prediction_flag, COUNT(*) FROM read_parquet('{p}') GROUP BY prediction_flag ORDER BY COUNT(*) DESC"
        ).fetchall()
        date_rng = con.execute(f"SELECT MIN(date), MAX(date) FROM read_parquet('{p}')").fetchone()
        insights["diesel"] = {
            "date_range": [date_rng[0], date_rng[1]],
            "by_plant_type": [
                {
                    "type": r[0],
                    "rows": int(r[1]),
                    "distinct_plants": int(r[2]),
                    "outage_flagged_rows": int(r[3] or 0),
                    "mean_actual_gwh": round(float(r[4]), 4) if r[4] is not None else None,
                }
                for r in by_type
            ],
            "prediction_flag_counts": {str(r[0] or "<empty>"): int(r[1]) for r in pred_flags},
        }

    # 3. SimBench topology & referential integrity profiling
    if by_family["simbench"]:
        sb_paths = {
            Path(str(r["relative_path"])).stem: (project_root / str(r["bronze_output_path"])).as_posix().replace("'", "''")
            for r in by_family["simbench"]
        }
        counts = {
            name: int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p}')").fetchone()[0])
            for name, p in sorted(sb_paths.items())
        }
        ref_checks: list[dict[str, Any]] = []
        if "Node" in sb_paths:
            node_p = sb_paths["Node"]
            for tbl, col in [
                ("Load", "node"),
                ("RES", "node"),
                ("Storage", "node"),
                ("PowerPlant", "node"),
                ("ExternalNet", "node"),
                ("Line", "nodeA"),
                ("Line", "nodeB"),
                ("Switch", "nodeA"),
                ("Switch", "nodeB"),
                ("Transformer", "nodeHV"),
                ("Transformer", "nodeLV"),
            ]:
                if tbl in sb_paths:
                    tp = sb_paths[tbl]
                    unmatched = int(
                        con.execute(
                            f"SELECT COUNT(*) FROM read_parquet('{tp}') a "
                            f"LEFT JOIN read_parquet('{node_p}') n ON a.{col} = n.id "
                            f"WHERE a.{col} IS NOT NULL AND a.{col} != 'NULL' AND n.id IS NULL"
                        ).fetchone()[0]
                    )
                    ref_checks.append({"source": f"{tbl}.{col}", "target": "Node.id", "unmatched_count": unmatched})
        if "Line" in sb_paths and "LineType" in sb_paths:
            unmatched = int(
                con.execute(
                    f"SELECT COUNT(*) FROM read_parquet('{sb_paths['Line']}') a "
                    f"LEFT JOIN read_parquet('{sb_paths['LineType']}') lt ON a.type = lt.id "
                    f"WHERE lt.id IS NULL"
                ).fetchone()[0]
            )
            ref_checks.append({"source": "Line.type", "target": "LineType.id", "unmatched_count": unmatched})
        if "Transformer" in sb_paths and "TransformerType" in sb_paths:
            unmatched = int(
                con.execute(
                    f"SELECT COUNT(*) FROM read_parquet('{sb_paths['Transformer']}') a "
                    f"LEFT JOIN read_parquet('{sb_paths['TransformerType']}') tt ON a.type = tt.id "
                    f"WHERE tt.id IS NULL"
                ).fetchone()[0]
            )
            ref_checks.append({"source": "Transformer.type", "target": "TransformerType.id", "unmatched_count": unmatched})

        insights["simbench"] = {
            "table_row_counts": counts,
            "referential_integrity_checks": ref_checks,
            "total_unmatched_references": sum(c["unmatched_count"] for c in ref_checks),
        }

    # 4. Weather domain summary
    if by_family["weather"]:
        weather_summary = []
        for r in by_family["weather"]:
            p = (project_root / str(r["bronze_output_path"])).as_posix().replace("'", "''")
            fn = str(r["file_name"])
            if fn == "telangana.csv":
                rng = con.execute(f"SELECT MIN(date), MAX(date), COUNT(*) FROM read_parquet('{p}')").fetchone()
                weather_summary.append({"file": fn, "rows": int(rng[2]), "date_range": [rng[0], rng[1]]})
            else:
                cols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall()]
                val_col = cols[-1]
                s = con.execute(
                    f"SELECT COUNT(*), COUNT(*) FILTER (WHERE {val_col} = '-999'), "
                    f"MIN(TRY_CAST({val_col} AS DOUBLE)), MAX(TRY_CAST({val_col} AS DOUBLE)) "
                    f"FROM read_parquet('{p}') WHERE {val_col} != '-999'"
                ).fetchone()
                missing_999 = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{p}') WHERE {val_col} = '-999'").fetchone()[0])
                weather_summary.append(
                    {
                        "file": fn,
                        "parameter": val_col,
                        "valid_rows": int(s[0]),
                        "sentinel_minus999_rows": missing_999,
                        "min": round(float(s[2]), 4) if s[2] is not None else None,
                        "max": round(float(s[3]), 4) if s[3] is not None else None,
                    }
                )
        insights["weather"] = weather_summary

    # 5. Demand domain summary
    if by_family["demand"]:
        demand_daily = [r for r in by_family["demand"] if str(r["relative_path"]).lower().endswith(".csv")]
        demand_summary = []
        for r in demand_daily:
            p = (project_root / str(r["bronze_output_path"])).as_posix().replace("'", "''")
            s = con.execute(
                f"SELECT COUNT(*), MIN(Date), MAX(Date), MAX(TRY_CAST(Total AS DOUBLE)) FROM read_parquet('{p}')"
            ).fetchone()
            demand_summary.append(
                {
                    "file": r["file_name"],
                    "rows": int(s[0]),
                    "date_range": [s[1], s[2]],
                    "max_india_total": round(float(s[3]), 2) if s[3] is not None else None,
                }
            )
        insights["demand"] = {
            "daily_state_files": demand_summary,
            "nldc_excel_sheets_count": len(by_family["demand"]) - len(demand_daily),
        }

    return insights


def run_milestone3(
    project_root: Path | None = None,
    config_path: Path | None = None,
    dataset_family: str | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Execute Milestone 3 schema discovery & DuckDB profiling across Bronze Parquet tables."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone3", log_file=config.profiling_log)
    registry = SQLiteDatasetRegistry(config.registry_db)

    started_at = _utc_now()
    records = registry.fetch_ingested_records(dataset_family=dataset_family)
    if not records:
        raise RuntimeError("No ingested Bronze records found. Run Milestone 2 ingestion first.")

    con = duckdb.connect(database=":memory:")
    table_profiles: list[dict[str, Any]] = []
    schemas_by_family: dict[str, dict[str, Any]] = defaultdict(dict)
    pg_schema_entries: list[dict[str, Any]] = []
    pg_profile_entries: list[dict[str, Any]] = []
    schema_changes_detected = 0

    try:
        for rec in records:
            bronze_rel = str(rec["bronze_output_path"])
            bronze_abs = config.project_root / bronze_rel
            family = str(rec["dataset_family"])
            dataset_id = str(rec["dataset_id"])
            sheet = str(rec["sheet_name"] or "")
            table_stem = Path(str(rec["relative_path"])).stem
            table_key = f"{rec['relative_path']}::{sheet}" if sheet else str(rec["relative_path"])

            row_count, dup_row_count, col_stats = _profile_columns_duckdb(con, bronze_abs)
            columns_schema, fingerprint = discover_table_schema(
                con=con,
                parquet_path=bronze_abs.as_posix(),
                dataset_family=family,
                table_stem=table_stem,
                row_count=row_count,
                col_stats=col_stats,
            )

            evo_status = registry.record_schema_snapshot(
                dataset_id=dataset_id,
                dataset_family=family,
                table_key=table_key,
                schema_fingerprint=fingerprint,
                column_count=len(columns_schema),
                columns_json=json.dumps(columns_schema),
                captured_at=started_at,
            )
            if evo_status == "evolved":
                schema_changes_detected += 1

            # Merge type info into column stats
            type_lookup = {c["name"]: c["inferred_type"] for c in columns_schema}
            for cs in col_stats:
                cs["inferred_type"] = type_lookup.get(cs["name"], "string")

            null_cells_total = sum(int(c["null_count"]) for c in col_stats)
            profile_filename = (
                sanitize_name(f"{family}__{Path(bronze_rel).stem}_{str(rec['source_file_id'])[-6:]}")
                + ".json"
            )
            profile_path = config.profiles_dir / profile_filename
            profile_rel = profile_path.relative_to(config.project_root).as_posix()

            profile_payload = {
                "table_key": table_key,
                "dataset_id": dataset_id,
                "dataset_family": family,
                "source_file_id": rec["source_file_id"],
                "file_hash": rec["file_hash"],
                "bronze_output_path": bronze_rel,
                "schema_fingerprint": fingerprint,
                "schema_evolution_status": evo_status,
                "row_count": row_count,
                "column_count": len(col_stats),
                "duplicate_row_count": dup_row_count,
                "null_cells_total": null_cells_total,
                "columns": col_stats,
            }
            profile_path.write_text(json.dumps(profile_payload, indent=2), encoding="utf-8")

            table_profiles.append(
                {
                    "table_key": table_key,
                    "dataset_id": dataset_id,
                    "dataset_family": family,
                    "row_count": row_count,
                    "column_count": len(col_stats),
                    "duplicate_row_count": dup_row_count,
                    "null_cells_total": null_cells_total,
                    "schema_fingerprint": fingerprint,
                    "schema_evolution_status": evo_status,
                    "profile_path": profile_rel,
                }
            )

            schemas_by_family[family][table_key] = {
                "dataset_id": dataset_id,
                "schema_fingerprint": fingerprint,
                "evolution_status": evo_status,
                "row_count": row_count,
                "column_count": len(columns_schema),
                "columns": columns_schema,
            }

            pg_schema_entries.append(
                {
                    "dataset_id": dataset_id,
                    "dataset_family": family,
                    "table_key": table_key,
                    "schema_fingerprint": fingerprint,
                    "column_count": len(columns_schema),
                    "evolution_status": evo_status,
                    "columns": columns_schema,
                    "captured_at": started_at,
                }
            )
            pg_profile_entries.append(
                {
                    "dataset_id": dataset_id,
                    "dataset_family": family,
                    "table_key": table_key,
                    "file_hash": str(rec["file_hash"]),
                    "row_count": row_count,
                    "column_count": len(col_stats),
                    "duplicate_row_count": dup_row_count,
                    "null_cells_total": null_cells_total,
                    "report_path": profile_rel,
                    "profiled_at": started_at,
                }
            )

        domain_insights = _compute_domain_insights(con, config.project_root, records)
    finally:
        con.close()

    # Write catalog/schemas/<family>_schema.json
    schema_files_written: list[str] = []
    for family, tables_dict in sorted(schemas_by_family.items()):
        out_path = config.catalog_schemas_dir / f"{family}_schema.json"
        unique_fps = sorted({v["schema_fingerprint"] for v in tables_dict.values()})
        out_path.write_text(
            json.dumps(
                {
                    "dataset_family": family,
                    "generated_at": started_at,
                    "tables_count": len(tables_dict),
                    "unique_schema_fingerprints": unique_fps,
                    "tables": tables_dict,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        schema_files_written.append(out_path.relative_to(config.project_root).as_posix())

    completed_at = _utc_now()
    total_rows = sum(int(t["row_count"]) for t in table_profiles)
    total_dups = sum(int(t["duplicate_row_count"]) for t in table_profiles)
    total_nulls = sum(int(t["null_cells_total"]) for t in table_profiles)

    consolidated = {
        "dataset_version": config.dataset_version,
        "generated_at": completed_at,
        "tables_profiled": len(table_profiles),
        "total_rows_profiled": total_rows,
        "total_duplicate_rows": total_dups,
        "total_null_cells": total_nulls,
        "schema_changes_detected": schema_changes_detected,
        "schema_catalog_files": schema_files_written,
        "domain_insights": domain_insights,
        "tables": table_profiles,
    }
    config.consolidated_profile_json.write_text(json.dumps(consolidated, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Consolidated Data Profiling Report",
        "",
        f"- **Generated At**: `{completed_at}`",
        f"- **Bronze Tables Profiled**: `{len(table_profiles)}`",
        f"- **Total Rows Profiled**: `{total_rows:,}`",
        f"- **Exact Duplicate Rows Found**: `{total_dups:,}`",
        f"- **Total Missing/Null Cells**: `{total_nulls:,}`",
        f"- **Schema Changes Detected**: `{schema_changes_detected}`",
        "",
        "## Domain Insights",
        "```json",
        json.dumps(domain_insights, indent=2),
        "```",
    ]
    config.consolidated_profile_md.write_text("\n".join(md_lines), encoding="utf-8")

    run_id = registry.record_profiling_run(
        started_at=started_at,
        completed_at=completed_at,
        tables_profiled=len(table_profiles),
        schema_changes_detected=schema_changes_detected,
        consolidated_report_path=config.consolidated_profile_json.relative_to(config.project_root).as_posix(),
    )

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        record_catalog_and_quality_pg(pg_schema_entries, pg_profile_entries, required=pg_required)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone3_profiling_and_schema",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={
                "tables_profiled": len(table_profiles),
                "total_rows_profiled": total_rows,
                "total_duplicate_rows": total_dups,
                "total_null_cells": total_nulls,
                "schema_changes_detected": schema_changes_detected,
            },
            required=pg_required,
        )

    logger.info(
        "milestone3_completed run_id=%d pg_run_id=%s tables=%d rows=%d dups=%d nulls=%d",
        run_id,
        pg_run_id,
        len(table_profiles),
        total_rows,
        total_dups,
        total_nulls,
    )
    return {
        "run_id": run_id,
        "pg_run_id": pg_run_id,
        "tables_profiled": len(table_profiles),
        "total_rows_profiled": total_rows,
        "total_duplicate_rows": total_dups,
        "total_null_cells": total_nulls,
        "schema_changes_detected": schema_changes_detected,
        "schema_files": schema_files_written,
        "domain_insights": domain_insights,
    }
