"""Chunk-safe Milestone 5 cleaning orchestrator (Stages 6-9)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.cleaning.anomalies import apply_anomaly_and_outlier_rules
from data_platform.cleaning.deduplication import apply_deduplication
from data_platform.cleaning.missing_values import apply_missing_value_rules
from data_platform.cleaning.structural import apply_structural_cleaning
from data_platform.config import bronze_relative_subpath, ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import record_quarantine_summaries_pg, register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.ingestion.base import sanitize_name
from data_platform.logging_utils import get_logger
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_cleaning_rules(cleaning_rules_dir: Path) -> dict[str, dict[str, Any]]:
    """Load all YAML cleaning rule files keyed by dataset_family."""
    rules: dict[str, dict[str, Any]] = {}
    if not cleaning_rules_dir.exists():
        return rules
    for p in sorted(cleaning_rules_dir.glob("*.yaml")):
        payload = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        family = str(payload.get("dataset_family", p.stem))
        rules[family] = payload
    return rules


def _resolve_cleaning_context(
    family: str,
    table_key: str,
    rules_by_family: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    """Return (family_rules, essential_cols, timestamp_cols, business_key_cols)."""
    low_key = table_key.lower()
    stem = Path(table_key.split("::")[0]).stem
    sheet = table_key.split("::")[1] if "::" in table_key else ""

    if family in {"solar_equipment", "wind_equipment", "diesel_equipment"}:
        rules = dict(rules_by_family.get("equipment", {}))
    else:
        rules = dict(rules_by_family.get(family, {}))

    essential: list[str] = list(rules.get("essential_columns", []))
    ts_cols: list[str] = []
    bk_cols: list[str] = list(rules.get("business_key_columns", []))

    if family == "weather":
        sub = "telangana" if "telangana.csv" in low_key else "nasa_power"
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
        ts_cols = ["date"] if sub == "telangana" else []
    elif family == "demand":
        if low_key.endswith(".csv"):
            sub = "daily_state"
            ts_cols = ["Date"]
        elif sheet == "Report":
            sub = "nldc_report"
            ts_cols = ["Timestamp"]
        elif sheet == "Sheet1":
            sub = "nldc_sheet1"
            ts_cols = ["Time"]
        else:
            sub = "nldc_sheet2"
            ts_cols = ["Time"]
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
    elif family == "battery":
        ts_cols = ["TIME"]
    elif family == "diesel":
        sub = "chetna_daily" if "daily" in low_key else "chetna_inventory"
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
        bk_cols = list(rules.get("business_key_columns_by_table", {}).get(sub, []))
        if sub == "chetna_daily":
            ts_cols = ["date"]
    elif family == "simbench":
        essential = list(rules.get("essential_columns_by_table", {}).get(stem, ["id"] if "Profile" not in stem and stem != "StudyCases" else []))
    elif family in {"solar_equipment", "wind_equipment", "diesel_equipment"}:
        if "cec modules" in low_key:
            sub = "cec_modules"
        elif "cec inverters" in low_key:
            sub = "cec_inverters"
        elif "iea_reference" in low_key:
            sub = "iea_wind_curve"
        elif "fuel_curve" in low_key:
            sub = "cat_fuel_curve"
        else:
            sub = ""
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
    elif family == "battery_external":
        if "event_features" in low_key:
            sub = "nasa_rw_events"
        elif "reference_discharge" in low_key:
            sub = "nasa_rw_capacity"
        elif "qc_issues" in low_key:
            sub = "nasa_rw_qc"
        else:
            sub = "battery_alt_telemetry"
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
        ts_cols = list(rules.get("timestamp_columns_by_table", {}).get(sub, []))
    elif family == "generation_external":
        sub = "installed_state" if "installed-by-state" in low_key else "regional_daily"
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
        ts_cols = list(rules.get("timestamp_columns_by_table", {}).get(sub, []))
    elif family == "grid_sentinel":
        if "study1_daily" in low_key:
            sub = "study1_daily"
        elif "study1_hourly" in low_key:
            sub = "study1_hourly"
        elif "study2_scada" in low_key:
            sub = "study2_scada"
        elif "study3_states" in low_key:
            sub = "study3_states"
        else:
            sub = "data_dictionary"
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
        ts_cols = list(rules.get("timestamp_columns_by_table", {}).get(sub, []))
    elif family == "smart_meter":
        sub = "aggregated" if "aggregated" in low_key else "interval"
        essential = list(rules.get("essential_columns_by_table", {}).get(sub, []))
        ts_cols = list(rules.get("timestamp_columns_by_table", {}).get(sub, []))
    elif family == "grid_outage":
        ts_cols = list(rules.get("timestamp_columns", ["date"]))
    elif family == "weather_external":
        ts_cols = list(rules.get("timestamp_columns", ["time"]))
    elif family == "substation_load":
        essential = list(rules.get("essential_columns", ["TIME"]))
    elif family == "wind_equipment_external":
        essential = list(rules.get("essential_columns", ["Wind Speed [m/s]"]))

    return rules, essential, ts_cols, bk_cols


def _clean_single_table(
    bronze_abs: Path,
    cleaned_abs: Path,
    quarantine_abs: Path,
    family: str,
    table_key: str,
    rules_by_family: dict[str, dict[str, Any]],
    batch_size: int = 100_000,
) -> dict[str, Any]:
    rules, essential, ts_cols, bk_cols = _resolve_cleaning_context(family, table_key, rules_by_family)
    is_simbench = family == "simbench"

    cleaned_abs.parent.mkdir(parents=True, exist_ok=True)
    pf = pq.ParquetFile(bronze_abs)
    total_input_rows = int(pf.metadata.num_rows)

    totals = defaultdict(int)
    seen_hashes: set[int] = set()
    clean_writer: pq.ParquetWriter | None = None
    quarantine_frames: list[pd.DataFrame] = []
    rows_accepted = 0
    rows_quarantined = 0

    try:
        batches = pf.iter_batches(batch_size=batch_size) if total_input_rows > 0 else []
        for batch in batches:
            df = batch.to_pandas()

            # Stage 6: Structural cleaning
            df, s6 = apply_structural_cleaning(df, rules, is_simbench=is_simbench)
            for k, v in s6.items():
                totals[k] += v

            # Stage 7: Missing values
            df, q_missing, s7 = apply_missing_value_rules(df, essential, ts_cols)
            for k, v in s7.items():
                totals[k] += v
            if len(q_missing) > 0:
                quarantine_frames.append(q_missing)
                rows_quarantined += len(q_missing)

            drop_exact = bool(rules.get("drop_exact_duplicate_rows", rules.get("drop_exact_duplicates", True)))
            # Stage 8: Deduplication (with cross-chunk exact hash tracking)
            df, s8 = apply_deduplication(
                df,
                drop_exact_duplicates=drop_exact,
                business_key_columns=bk_cols,
            )
            for k, v in s8.items():
                totals[k] += v

            if drop_exact and len(df) > 0 and total_input_rows > batch_size:
                feat_cols = [c for c in df.columns if c not in {"missing_fields_count", "quality_flag", "is_business_key_duplicate"}]
                row_hashes = pd.util.hash_pandas_object(df[feat_cols].fillna("<NA>"), index=False)
                keep_mask = []
                cross_dups = 0
                for h in row_hashes:
                    hi = int(h)
                    if hi in seen_hashes:
                        keep_mask.append(False)
                        cross_dups += 1
                    else:
                        seen_hashes.add(hi)
                        keep_mask.append(True)
                if cross_dups:
                    df = df.loc[keep_mask].reset_index(drop=True)
                    totals["exact_duplicates_removed"] += cross_dups

            # Stage 9: Physical bounds quarantine & statistical outlier flags
            df, q_phys, s9 = apply_anomaly_and_outlier_rules(
                df,
                physical_bounds=dict(rules.get("physical_bounds", {})),
                outlier_columns=list(rules.get("outlier_columns", [])),
            )
            for k, v in s9.items():
                totals[k] += v
            if len(q_phys) > 0:
                quarantine_frames.append(q_phys)
                rows_quarantined += len(q_phys)

            # Convert to uniform string/basic PyArrow schema across chunks (avoid pa.null() drift across batches)
            for col in df.columns:
                if df[col].dtype == object or str(df[col].dtype) == "str":
                    df[col] = df[col].where(df[col].notna(), None)
            table = pa.Table.from_pandas(df, preserve_index=False)
            if clean_writer is None:
                norm_fields = [
                    pa.field(f.name, pa.string() if pa.types.is_null(f.type) else f.type, nullable=True)
                    for f in table.schema
                ]
                writer_schema = pa.schema(norm_fields)
                table = table.cast(writer_schema)
                clean_writer = pq.ParquetWriter(cleaned_abs, writer_schema, compression="snappy")
            else:
                table = table.cast(clean_writer.schema)
            clean_writer.write_table(table)
            rows_accepted += len(df)
    finally:
        if clean_writer is None:
            empty_tbl = pq.ParquetFile(bronze_abs).read().slice(0, 0)
            norm_fields = [
                pa.field(f.name, pa.string() if pa.types.is_null(f.type) else f.type, nullable=True)
                for f in empty_tbl.schema
            ]
            pq.write_table(empty_tbl.cast(pa.schema(norm_fields)), cleaned_abs, compression="snappy")
        else:
            clean_writer.close()

    quarantine_rel = ""
    if quarantine_frames:
        quarantine_abs.parent.mkdir(parents=True, exist_ok=True)
        q_all = pd.concat(quarantine_frames, ignore_index=True)
        for col in q_all.columns:
            q_all[col] = q_all[col].astype(str)
        pq.write_table(pa.Table.from_pandas(q_all, preserve_index=False), quarantine_abs, compression="snappy")
        quarantine_rel = str(quarantine_abs)

    return {
        "rows_in": total_input_rows,
        "rows_accepted": rows_accepted,
        "rows_quarantined": rows_quarantined,
        "quarantine_abs_path": quarantine_rel,
        "stats": dict(totals),
    }


def run_milestone5(
    project_root: Path | None = None,
    config_path: Path | None = None,
    dataset_family: str | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Execute Milestone 5 cleaning engine (Stages 6-9) across Bronze Parquet tables."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone5", log_file=config.cleaning_log)
    registry = SQLiteDatasetRegistry(config.registry_db)

    started_at = _utc_now()
    rules_by_family = load_cleaning_rules(config.cleaning_rules_dir)
    records = registry.fetch_ingested_records(dataset_family=dataset_family)
    if not records:
        raise RuntimeError("No ingested Bronze records found. Run Milestone 2 first.")

    table_summaries: list[dict[str, Any]] = []
    pg_quarantine_entries: list[dict[str, Any]] = []
    agg = defaultdict(int)

    for rec in records:
        family = str(rec["dataset_family"])
        dataset_id = str(rec["dataset_id"])
        sheet = str(rec["sheet_name"] or "")
        table_key = f"{rec['relative_path']}::{sheet}" if sheet else str(rec["relative_path"])

        bronze_rel = str(rec["bronze_output_path"])
        bronze_abs = config.project_root / bronze_rel
        # Mirror Bronze relative subpath under cleaned_dir
        sub_parts = bronze_relative_subpath(config, bronze_rel)
        cleaned_abs = config.cleaned_dir.joinpath(*sub_parts)
        quarantine_name = sanitize_name(f"{Path(bronze_rel).stem}_{str(rec['source_file_id'])[-6:]}") + ".parquet"
        quarantine_abs = config.quarantine_dir / family / quarantine_name

        res = _clean_single_table(
            bronze_abs=bronze_abs,
            cleaned_abs=cleaned_abs,
            quarantine_abs=quarantine_abs,
            family=family,
            table_key=table_key,
            rules_by_family=rules_by_family,
        )

        agg["rows_in"] += int(res["rows_in"])
        agg["rows_accepted"] += int(res["rows_accepted"])
        agg["rows_quarantined"] += int(res["rows_quarantined"])
        for k, v in res["stats"].items():
            agg[k] += int(v)

        q_rel = (
            Path(res["quarantine_abs_path"]).relative_to(config.project_root).as_posix()
            if res["quarantine_abs_path"]
            else ""
        )
        if res["rows_quarantined"] > 0:
            pg_quarantine_entries.append(
                {
                    "dataset_id": dataset_id,
                    "table_key": table_key,
                    "reason": "missing_essential_or_physical_violation",
                    "quarantined_rows": int(res["rows_quarantined"]),
                    "quarantine_path": q_rel,
                    "recorded_at": started_at,
                }
            )

        table_summaries.append(
            {
                "dataset_id": dataset_id,
                "dataset_family": family,
                "table_key": table_key,
                "cleaned_output_path": cleaned_abs.relative_to(config.project_root).as_posix(),
                "quarantine_output_path": q_rel,
                "rows_in": res["rows_in"],
                "rows_accepted": res["rows_accepted"],
                "rows_quarantined": res["rows_quarantined"],
                "stats": res["stats"],
            }
        )

    completed_at = _utc_now()
    report_payload = {
        "dataset_version": config.dataset_version,
        "generated_at": completed_at,
        "tables_cleaned": len(table_summaries),
        "totals": dict(agg),
        "quarantined_tables": [t for t in table_summaries if t["rows_quarantined"] > 0],
        "tables": table_summaries,
    }
    config.cleaning_report_json.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Cleaning Engine Report (Milestone 5 — Stages 6–9)",
        "",
        f"- **Generated At**: `{completed_at}`",
        f"- **Tables Cleaned**: `{len(table_summaries)}`",
        f"- **Rows Read**: `{agg['rows_in']:,}`",
        f"- **Rows Accepted**: `{agg['rows_accepted']:,}`",
        f"- **Rows Quarantined**: `{agg['rows_quarantined']:,}`",
        f"- **Exact Duplicates Removed**: `{agg['exact_duplicates_removed']:,}`",
        f"- **Repeated Header Rows Removed**: `{agg['removed_repeated_header_rows']:,}`",
        f"- **Blank Rows Removed**: `{agg['removed_blank_rows']:,}`",
        f"- **Empty Unnamed Columns Dropped**: `{agg['dropped_empty_unnamed_columns']:,}`",
        f"- **Sentinels Normalized**: `{agg['sentinels_normalized']:,}`",
        f"- **Values Clamped (ERA5 noise)**: `{agg['values_clamped']:,}`",
        f"- **Statistical Outliers Flagged (Preserved)**: `{agg['statistical_outliers_flagged']:,}`",
        "",
        "## Quarantined Tables",
    ]
    for q in report_payload["quarantined_tables"]:
        md_lines.append(
            f"- `{q['table_key']}`: `{q['rows_quarantined']}` row(s) -> `{q['quarantine_output_path']}`"
        )
    config.cleaning_summary_md.write_text("\n".join(md_lines), encoding="utf-8")

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        record_quarantine_summaries_pg(pg_quarantine_entries, required=pg_required)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone5_cleaning_engine",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={
                "tables_cleaned": len(table_summaries),
                **dict(agg),
            },
            required=pg_required,
        )

    logger.info(
        "milestone5_completed pg_run_id=%s tables=%d rows_in=%d accepted=%d quarantined=%d dups_removed=%d outliers_flagged=%d",
        pg_run_id,
        len(table_summaries),
        agg["rows_in"],
        agg["rows_accepted"],
        agg["rows_quarantined"],
        agg["exact_duplicates_removed"],
        agg["statistical_outliers_flagged"],
    )
    return {
        "pg_run_id": pg_run_id,
        "tables_cleaned": len(table_summaries),
        **dict(agg),
    }
