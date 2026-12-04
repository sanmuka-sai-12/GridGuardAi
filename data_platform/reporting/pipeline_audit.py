"""Standalone, evidence-based pipeline audit for physical Parquet & lineage verification."""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import time
from typing import Any
import uuid

import pyarrow.parquet as pq

from data_platform.config import PipelineConfig, load_pipeline_config
from data_platform.discovery.scanner import compute_sha256_streaming
from data_platform.logging_utils import get_logger

_GIT_LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"

# Historical reference values from prior documentation; used strictly for comparison, never enforced.
HISTORICAL_REFERENCE_BASELINE: dict[str, dict[str, int]] = {
    "raw_reference": {"files": 320},
    "bronze": {"files": 348, "rows": 12_496_702},
    "cleaned": {"files": 348, "rows": 12_496_570},
    "silver": {"files": 34, "rows": 8_279_242},
    "gold": {"files": 11, "rows": 584_090},
    "features": {"files": 6, "rows": 472_588},
}


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _git_metadata(project_root: Path) -> dict[str, Any]:
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=project_root,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        porcelain = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=project_root,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return {"commit_sha": sha, "dirty_working_tree": bool(porcelain.strip())}
    except (OSError, subprocess.SubprocessError):
        return {"commit_sha": None, "dirty_working_tree": None}


def _load_json_safe(path: Path) -> tuple[dict[str, Any] | None, str]:
    if not path.exists():
        return None, "missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None, "malformed"
        return data, "ok"
    except (OSError, json.JSONDecodeError, ValueError):
        return None, "malformed"


def _infer_family(layer: str, rel_to_layer: str) -> str:
    parts = Path(rel_to_layer).parts
    if not parts:
        return "unknown"
    if layer in {"bronze", "cleaned"}:
        if parts[0] == "india" and len(parts) > 1:
            return parts[1]
        if parts[0] == "equipment" and len(parts) > 1:
            return parts[1]
        return parts[0]
    if layer == "silver":
        if parts[0] == "india" and len(parts) > 1:
            return parts[1]
        return parts[0]
    return parts[0]


def _inspect_parquet_file(path: Path, project_root: Path, layer: str, layer_dir: Path) -> dict[str, Any]:
    rel_path = path.relative_to(project_root).as_posix()
    rel_to_layer = path.relative_to(layer_dir).as_posix()
    family = _infer_family(layer, rel_to_layer)
    size_bytes = path.stat().st_size

    if size_bytes == 0:
        return {
            "relative_path": rel_path,
            "layer": layer,
            "dataset_family": family,
            "num_rows": None,
            "num_columns": None,
            "num_row_groups": None,
            "file_size_bytes": 0,
            "schema": [],
            "readability_status": "empty_file",
            "error": "Zero-byte Parquet file",
        }

    try:
        with path.open("rb") as fh:
            header = fh.read(len(_GIT_LFS_PREFIX))
        if header.startswith(_GIT_LFS_PREFIX):
            return {
                "relative_path": rel_path,
                "layer": layer,
                "dataset_family": family,
                "num_rows": None,
                "num_columns": None,
                "num_row_groups": None,
                "file_size_bytes": size_bytes,
                "schema": [],
                "readability_status": "lfs_pointer",
                "error": "Unresolved Git LFS pointer file",
            }

        pf = pq.ParquetFile(path)
        meta = pf.metadata
        arrow_schema = pf.schema_arrow
        schema_cols = [{"name": field.name, "type": str(field.type)} for field in arrow_schema]
        return {
            "relative_path": rel_path,
            "layer": layer,
            "dataset_family": family,
            "num_rows": int(meta.num_rows),
            "num_columns": int(meta.num_columns),
            "num_row_groups": int(meta.num_row_groups),
            "file_size_bytes": int(size_bytes),
            "schema": schema_cols,
            "readability_status": "readable",
            "error": None,
        }
    except Exception as exc:
        return {
            "relative_path": rel_path,
            "layer": layer,
            "dataset_family": family,
            "num_rows": None,
            "num_columns": None,
            "num_row_groups": None,
            "file_size_bytes": int(size_bytes),
            "schema": [],
            "readability_status": "unreadable",
            "error": f"{type(exc).__name__}: {exc}",
        }


def _scan_parquet_layer(
    project_root: Path,
    layer: str,
    layer_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    if not layer_dir.exists():
        summary = {
            "directory_exists": False,
            "file_count": 0,
            "readable_file_count": 0,
            "unreadable_file_count": 0,
            "empty_dataset_count": 0,
            "total_rows": 0,
            "total_size_bytes": 0,
        }
        return [], summary, []

    files = sorted(p for p in layer_dir.rglob("*.parquet") if p.is_file())
    inventory: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    total_rows = 0
    total_size = 0
    readable_count = 0
    empty_dataset_count = 0

    for fp in files:
        item = _inspect_parquet_file(fp, project_root, layer, layer_dir)
        inventory.append(item)
        total_size += int(item["file_size_bytes"])
        if item["readability_status"] == "readable":
            readable_count += 1
            rows = int(item["num_rows"])
            total_rows += rows
            if rows == 0:
                empty_dataset_count += 1
        else:
            unreadable.append({
                "relative_path": item["relative_path"],
                "layer": layer,
                "readability_status": item["readability_status"],
                "error": item["error"],
            })

    summary = {
        "directory_exists": True,
        "file_count": len(files),
        "readable_file_count": readable_count,
        "unreadable_file_count": len(unreadable),
        "empty_dataset_count": empty_dataset_count,
        "total_rows": total_rows,
        "total_size_bytes": total_size,
    }
    return inventory, summary, unreadable


def _scan_raw_sources(config: PipelineConfig) -> dict[str, Any]:
    supported = {ext.lower() for ext in config.supported_extensions}
    total_files = 0
    supported_files = 0
    total_bytes = 0
    missing_roots: list[str] = []

    for root in config.source_roots:
        if not root.exists():
            missing_roots.append(root.relative_to(config.project_root).as_posix() if root.is_relative_to(config.project_root) else str(root))
            continue
        for fp in root.rglob("*"):
            if fp.is_file():
                total_files += 1
                total_bytes += fp.stat().st_size
                if fp.suffix.lower() in supported:
                    supported_files += 1

    return {
        "source_roots_checked": [
            r.relative_to(config.project_root).as_posix() if r.is_relative_to(config.project_root) else str(r)
            for r in config.source_roots
        ],
        "missing_roots": missing_roots,
        "total_files": total_files,
        "supported_files": supported_files,
        "total_size_bytes": total_bytes,
    }


def _reconcile_bronze_to_cleaned(
    config: PipelineConfig,
    layer_summaries: dict[str, dict[str, Any]],
    inventory_by_path: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    cleaning_rep, cleaning_status = _load_json_safe(config.cleaning_report_json)
    if cleaning_rep is None:
        return {
            "status": "failed" if cleaning_status == "malformed" else "unverified",
            "reason": f"cleaning_report.json is {cleaning_status}",
            "equation": "bronze_rows = cleaned_rows + quarantined_rows + removed_duplicates + removed_headers + removed_blank_rows",
            "discrepancies": [f"cleaning_report.json is {cleaning_status}"],
        }

    totals = cleaning_rep.get("totals")
    if not isinstance(totals, dict):
        return {
            "status": "failed",
            "reason": "cleaning_report.json missing 'totals' object",
            "equation": "bronze_rows = cleaned_rows + quarantined_rows + removed_duplicates + removed_headers + removed_blank_rows",
            "discrepancies": ["cleaning_report.json missing 'totals' object"],
        }

    reported_in = int(totals.get("rows_in", 0))
    reported_accepted = int(totals.get("rows_accepted", 0))
    reported_quarantined = int(totals.get("rows_quarantined", 0))
    dup_removed = int(totals.get("exact_duplicates_removed", 0))
    headers_removed = int(totals.get("removed_repeated_header_rows", 0))
    blank_removed = int(totals.get("removed_blank_rows", 0))

    observed_bronze = int(layer_summaries["bronze"]["total_rows"])
    observed_cleaned = int(layer_summaries["cleaned"]["total_rows"])
    gold_quarantine_rows = sum(
        int(item["num_rows"] or 0)
        for item in inventory_by_path.values()
        if item.get("layer") == "quarantine" and Path(item["relative_path"]).name.startswith("gold_")
    )
    observed_quarantine = int(layer_summaries["quarantine"]["total_rows"]) - gold_quarantine_rows

    expected_from_observed = observed_cleaned + observed_quarantine + dup_removed + headers_removed + blank_removed
    observed_discrepancy = observed_bronze - expected_from_observed

    expected_from_reported = reported_accepted + reported_quarantined + dup_removed + headers_removed + blank_removed
    reported_discrepancy = reported_in - expected_from_reported

    discrepancies: list[str] = []
    if observed_discrepancy != 0:
        discrepancies.append(f"Observed Bronze vs Cleaned+Removed discrepancy: {observed_discrepancy} rows")
    if reported_discrepancy != 0:
        discrepancies.append(f"Reported Bronze vs Cleaned+Removed discrepancy: {reported_discrepancy} rows")
    if observed_bronze != reported_in:
        discrepancies.append(f"Observed Bronze rows ({observed_bronze}) != cleaning_report rows_in ({reported_in})")
    if observed_cleaned != reported_accepted:
        discrepancies.append(f"Observed Cleaned rows ({observed_cleaned}) != cleaning_report rows_accepted ({reported_accepted})")
    if observed_quarantine != reported_quarantined:
        discrepancies.append(f"Observed Quarantine rows ({observed_quarantine}) != cleaning_report rows_quarantined ({reported_quarantined})")
    if layer_summaries["bronze"]["unreadable_file_count"] > 0 or layer_summaries["cleaned"]["unreadable_file_count"] > 0:
        discrepancies.append("Unreadable Parquet files present in Bronze or Cleaned layer")

    per_table_mismatches: list[dict[str, Any]] = []
    tables_checked = 0
    for tbl in cleaning_rep.get("tables", []):
        if not isinstance(tbl, dict):
            continue
        tables_checked += 1
        stats = tbl.get("stats", {}) if isinstance(tbl.get("stats"), dict) else {}
        t_in = int(tbl.get("rows_in", 0))
        t_acc = int(tbl.get("rows_accepted", 0))
        t_q = int(tbl.get("rows_quarantined", 0))
        t_dup = int(stats.get("exact_duplicates_removed", 0))
        t_hdr = int(stats.get("removed_repeated_header_rows", 0))
        t_blk = int(stats.get("removed_blank_rows", 0))
        t_exp = t_acc + t_q + t_dup + t_hdr + t_blk
        if t_in != t_exp:
            per_table_mismatches.append({
                "table_key": tbl.get("table_key"),
                "issue": f"rows_in ({t_in}) != accounted ({t_exp})",
            })
        cleaned_path = str(tbl.get("cleaned_output_path", ""))
        inv_item = inventory_by_path.get(cleaned_path)
        if inv_item is None:
            per_table_mismatches.append({"table_key": tbl.get("table_key"), "issue": f"missing cleaned artifact: {cleaned_path}"})
        elif inv_item["readability_status"] != "readable" or inv_item["num_rows"] != t_acc:
            per_table_mismatches.append({
                "table_key": tbl.get("table_key"),
                "issue": f"cleaned Parquet rows ({inv_item.get('num_rows')}) != reported rows_accepted ({t_acc})",
            })

    if per_table_mismatches:
        discrepancies.append(f"{len(per_table_mismatches)} per-table reconciliation mismatches detected")

    status = "passed" if not discrepancies else "failed"
    return {
        "status": status,
        "equation": "bronze_rows = cleaned_rows + quarantined_rows + removed_duplicates + removed_headers + removed_blank_rows",
        "observed": {
            "bronze_rows": observed_bronze,
            "cleaned_rows": observed_cleaned,
            "quarantined_rows": observed_quarantine,
            "gold_conflict_quarantine_rows": gold_quarantine_rows,
            "expected_bronze_rows": expected_from_observed,
            "discrepancy_rows": observed_discrepancy,
        },
        "reported_cleaning": {
            "rows_in": reported_in,
            "rows_accepted": reported_accepted,
            "rows_quarantined": reported_quarantined,
            "exact_duplicates_removed": dup_removed,
            "removed_repeated_header_rows": headers_removed,
            "removed_blank_rows": blank_removed,
            "sentinels_normalized_non_removing": int(totals.get("sentinels_normalized", 0)),
            "statistical_outliers_flagged_non_removing": int(totals.get("statistical_outliers_flagged", 0)),
            "expected_rows_in": expected_from_reported,
            "discrepancy_rows": reported_discrepancy,
        },
        "tables_checked": tables_checked,
        "per_table_mismatches": per_table_mismatches[:25],
        "discrepancies": discrepancies,
    }


def _reconcile_lineage_layer(
    layer_name: str,
    report_path: Path,
    lineage_path: Path,
    path_key: str,
    outputs_key: str,
    inventory_by_path: dict[str, dict[str, Any]],
    layer_summary: dict[str, Any],
    transformation_notes: dict[str, str],
) -> dict[str, Any]:
    rep, rep_status = _load_json_safe(report_path)
    lin, lin_status = _load_json_safe(lineage_path)
    doc = lin if lin is not None else rep

    if doc is None:
        return {
            "layer": layer_name,
            "status": "failed" if (rep_status == "malformed" or lin_status == "malformed") else "unverified",
            "reason": f"Missing or malformed {layer_name} report/lineage ({rep_status}/{lin_status})",
            "outputs": [],
            "discrepancies": [f"{layer_name} lineage unavailable"],
        }

    entries = doc.get(outputs_key, [])
    if not isinstance(entries, list) or not entries:
        return {
            "layer": layer_name,
            "status": "unverified",
            "reason": f"No '{outputs_key}' entries found in {layer_name} lineage",
            "outputs": [],
            "discrepancies": [f"Empty '{outputs_key}' in {layer_name} lineage"],
        }

    discrepancies: list[str] = []
    unverified_count = 0
    output_checks: list[dict[str, Any]] = []
    sum_reported = 0

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        out_path = str(entry.get(path_key, ""))
        rep_rows = int(entry.get("row_count", 0))
        sum_reported += rep_rows
        sources = entry.get("sources") or entry.get("source_files") or []
        inv_item = inventory_by_path.get(out_path)

        obs_rows = inv_item["num_rows"] if (inv_item and inv_item["readability_status"] == "readable") else None
        if inv_item is None:
            discrepancies.append(f"Missing physical {layer_name} artifact: {out_path}")
        elif inv_item["readability_status"] != "readable":
            discrepancies.append(f"Unreadable {layer_name} artifact: {out_path} ({inv_item['readability_status']})")
        elif obs_rows != rep_rows:
            discrepancies.append(f"Row mismatch for {out_path}: observed={obs_rows} vs lineage={rep_rows}")

        if not sources:
            unverified_count += 1
            explanation = "unverified: no upstream sources recorded in lineage"
            lineage_status = "unverified"
        else:
            explanation = transformation_notes.get(
                Path(out_path).name,
                f"Derived from {len(sources)} upstream source(s) via documented {layer_name} transformation",
            )
            lineage_status = "verified"

        output_checks.append({
            "path": out_path,
            "reported_rows": rep_rows,
            "observed_rows": obs_rows,
            "upstream_sources_count": len(sources) if isinstance(sources, list) else 0,
            "lineage_status": lineage_status,
            "transformation_explanation": explanation,
        })

    if sum_reported != int(layer_summary["total_rows"]):
        discrepancies.append(
            f"{layer_name} total observed rows ({layer_summary['total_rows']}) != lineage sum ({sum_reported})"
        )

    if discrepancies:
        status = "failed"
    else:
        # Lineage JSONs record output row counts and source lists, not row-level transformation proofs.
        status = "unverified"

    return {
        "layer": layer_name,
        "status": status,
        "metadata_count_status": "passed" if not discrepancies else "failed",
        "transformation_evidence_status": "unverified",
        "outputs_checked": len(output_checks),
        "observed_total_rows": layer_summary["total_rows"],
        "lineage_total_rows": sum_reported,
        "unverified_lineage_entries": unverified_count,
        "outputs": output_checks,
        "discrepancies": discrepancies,
    }


def _check_india_simbench_separation(inventory: list[dict[str, Any]]) -> dict[str, Any]:
    india_paths = [i["relative_path"] for i in inventory if "/india/" in i["relative_path"] or "india_" in Path(i["relative_path"]).name]
    simbench_paths = [i["relative_path"] for i in inventory if "simbench" in i["relative_path"].lower()]
    overlap = sorted(set(india_paths) & set(simbench_paths))
    return {
        "status": "passed" if not overlap else "failed",
        "india_artifacts_count": len(india_paths),
        "simbench_artifacts_count": len(simbench_paths),
        "overlapping_artifacts": overlap,
    }


def _check_registry_integrity(
    config: PipelineConfig,
    verify_source_checksums: bool = False,
) -> dict[str, Any]:
    if not config.registry_db.exists():
        return {"status": "unverified", "reason": "Registry database does not exist"}

    missing_bronze: list[str] = []
    stale_sources: list[str] = []
    checksum_mismatches: list[str] = []
    verified_checksums = 0

    with sqlite3.connect(config.registry_db) as conn:
        conn.row_factory = sqlite3.Row
        sf_rows = conn.execute("SELECT source_file_id, relative_path, sha256, ingestion_status FROM source_files").fetchall()
        ing_rows = conn.execute("SELECT DISTINCT bronze_output_path FROM ingestion_records WHERE ingestion_status = 'ingested'").fetchall()

    for row in ing_rows:
        bp = str(row["bronze_output_path"])
        if not (config.project_root / bp).exists():
            missing_bronze.append(bp)

    for row in sf_rows:
        src_path = config.project_root / str(row["relative_path"])
        if not src_path.exists():
            stale_sources.append(str(row["relative_path"]))
            continue
        if verify_source_checksums:
            actual_sha = compute_sha256_streaming(src_path, chunk_size=config.checksum_chunk_size_bytes)
            verified_checksums += 1
            if actual_sha != str(row["sha256"]):
                checksum_mismatches.append(str(row["relative_path"]))

    issues: list[str] = []
    if missing_bronze:
        issues.append(f"{len(missing_bronze)} ingested Bronze outputs missing on disk")
    if stale_sources:
        issues.append(f"{len(stale_sources)} stale source_files entries missing raw file")
    if checksum_mismatches:
        issues.append(f"{len(checksum_mismatches)} source checksum mismatches")

    return {
        "status": "passed" if not issues else "failed",
        "registered_source_files": len(sf_rows),
        "ingested_bronze_paths_checked": len(ing_rows),
        "missing_bronze_outputs": missing_bronze[:20],
        "stale_source_entries": stale_sources[:20],
        "source_checksums_verified": verified_checksums if verify_source_checksums else 0,
        "checksum_verification_enabled": verify_source_checksums,
        "checksum_mismatches": checksum_mismatches[:20],
        "issues": issues,
    }


def run_pipeline_audit(
    project_root: Path | None = None,
    config_path: Path | None = None,
    *,
    verify_source_checksums: bool = False,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    """Execute independent physical Parquet, lineage, and report consistency audit."""
    t0 = time.perf_counter()
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    logger = get_logger("gridguard.pipeline_audit")
    audit_id = f"audit_{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    generated_at = _utc_now()
    git_meta = _git_metadata(config.project_root)

    raw_stats = _scan_raw_sources(config)
    layers = {
        "bronze": config.bronze_dir,
        "cleaned": config.cleaned_dir,
        "silver": config.silver_dir,
        "gold": config.gold_dir,
        "features": config.features_dir,
        "quarantine": config.quarantine_dir,
    }

    all_inventory: list[dict[str, Any]] = []
    layer_summaries: dict[str, dict[str, Any]] = {}
    unreadable_artifacts: list[dict[str, Any]] = []

    for layer_name, layer_dir in layers.items():
        inv, summary, unreadable = _scan_parquet_layer(config.project_root, layer_name, layer_dir)
        all_inventory.extend(inv)
        layer_summaries[layer_name] = summary
        unreadable_artifacts.extend(unreadable)

    inventory_by_path = {item["relative_path"]: item for item in all_inventory}

    family_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"file_count": 0, "readable_rows": 0, "size_bytes": 0})
    for item in all_inventory:
        key = f"{item['layer']}:{item['dataset_family']}"
        family_stats[key]["file_count"] += 1
        family_stats[key]["size_bytes"] += int(item["file_size_bytes"])
        if item["readability_status"] == "readable" and item["num_rows"] is not None:
            family_stats[key]["readable_rows"] += int(item["num_rows"])

    bronze_cleaned_rec = _reconcile_bronze_to_cleaned(config, layer_summaries, inventory_by_path)

    silver_notes = {
        "daily_demand.parquet": "Consolidated from daily energy CSV; filtered invalid/header rows",
        "daily_peak.parquet": "Consolidated from daily peak MW CSV",
        "nldc_generation_hourly.parquet": "Consolidated from multi-month NLDC hourly Excel/CSV workbooks",
        "telangana_weather_daily.parquet": "Single source CSV (telangana.csv) covering 33 Telangana districts (1 of 5 weather source files in discovery_report.json)",
        "nasa_weather_hourly.parquet": "Consolidated from 4 NASA POWER CSVs (Humidity, Solar_radiation, Temperature, wind)",
        "battery_operations.parquet": "Consolidated across 255 daily BESS CSV logs",
        "diesel_daily_generation.parquet": "Consolidated diesel daily generation CSV",
        "diesel_plant_inventory.parquet": "Consolidated diesel plant inventory",
        "regional_generation_reference.parquet": "CEA thermal/hydro/nuclear station-level generation reference rows",
        "regional_generation_subtotals.parquet": "CEA region/sector subtotal rows separated from station detail",
    }
    gold_notes = {
        "india_demand_daily.parquet": "Join of daily_demand + daily_peak on date/region",
        "india_demand_hourly.parquet": "Derived from nldc_generation_hourly",
        "india_weather_hourly.parquet": "Derived from nasa_weather_hourly",
        "india_weather_daily.parquet": "Derived from telangana_weather_daily",
        "india_renewable_observations_hourly.parquet": "Filtered/reshaped solar & wind observations from india_demand_hourly",
        "india_renewable_modeled_hourly.parquet": "Weather-to-power modeling join (nasa_weather_hourly + wind_turbine_power_curves)",
        "battery_operations.parquet": "Standardized BESS 4-min operations from battery_observations",
        "battery_daily_summary.parquet": "Daily aggregation of battery_operations (367,200 -> 255 days)",
        "diesel_fleet_daily.parquet": "Join of diesel_daily_generation + diesel_plant_inventory",
        "diesel_generator_parameters.parquet": "Equipment fuel curve parameters",
        "simbench_network_summary.parquet": "Bus-level aggregation of SimBench Node, Load, RES, Storage",
    }
    feature_notes = {
        "demand_daily_features.parquet": "Calendar + causal lag/rolling features on india_demand_daily",
        "demand_hourly_features.parquet": "Hourly demand joined with india_weather_hourly + lag/rolling features",
        "solar_features.parquet": "Solar observations joined with weather + lag/rolling features",
        "wind_features.parquet": "Wind observations joined with weather & modeled wind + lag/rolling features",
        "battery_features.parquet": "Causal lag/rolling & SoC delta features on battery_operations",
        "simbench_grid_features.parquet": "Network summary joined with SimBench Line topology metrics",
    }

    silver_rec = _reconcile_lineage_layer(
        "silver", config.silver_report_json, config.silver_lineage_json, "silver_path", "outputs",
        inventory_by_path, layer_summaries["silver"], silver_notes,
    )
    gold_rec = _reconcile_lineage_layer(
        "gold", config.gold_report_json, config.gold_lineage_json, "gold_path", "outputs",
        inventory_by_path, layer_summaries["gold"], gold_notes,
    )
    features_rec = _reconcile_lineage_layer(
        "features", config.features_report_json, config.features_lineage_json, "feature_path", "feature_datasets",
        inventory_by_path, layer_summaries["features"], feature_notes,
    )

    isolation_check = _check_india_simbench_separation(all_inventory)
    registry_check = _check_registry_integrity(config, verify_source_checksums=verify_source_checksums)

    # Historical & existing report consistency comparison
    ing_rep, _ = _load_json_safe(config.ingestion_report_json)
    pq_rep, _ = _load_json_safe(config.master_quality_report_json)
    disc_rep, _ = _load_json_safe(config.discovery_report_json)

    reported_vs_observed: dict[str, Any] = {
        "raw_reference": {
            "historical_baseline_files": HISTORICAL_REFERENCE_BASELINE["raw_reference"]["files"],
            "discovery_report_files": disc_rep.get("total_files_discovered") if disc_rep else None,
            "observed_supported_files": raw_stats["supported_files"],
            "observed_total_files": raw_stats["total_files"],
        },
        "bronze": {
            "historical_baseline": HISTORICAL_REFERENCE_BASELINE["bronze"],
            "observed": {"files": layer_summaries["bronze"]["file_count"], "rows": layer_summaries["bronze"]["total_rows"]},
        },
        "cleaned": {
            "historical_baseline": HISTORICAL_REFERENCE_BASELINE["cleaned"],
            "observed": {"files": layer_summaries["cleaned"]["file_count"], "rows": layer_summaries["cleaned"]["total_rows"]},
        },
        "silver": {
            "historical_baseline": HISTORICAL_REFERENCE_BASELINE["silver"],
            "observed": {"files": layer_summaries["silver"]["file_count"], "rows": layer_summaries["silver"]["total_rows"]},
        },
        "gold": {
            "historical_baseline": HISTORICAL_REFERENCE_BASELINE["gold"],
            "observed": {"files": layer_summaries["gold"]["file_count"], "rows": layer_summaries["gold"]["total_rows"]},
        },
        "features": {
            "historical_baseline": HISTORICAL_REFERENCE_BASELINE["features"],
            "observed": {"files": layer_summaries["features"]["file_count"], "rows": layer_summaries["features"]["total_rows"]},
        },
    }

    report_inconsistencies: list[str] = []
    if ing_rep is not None and int(ing_rep.get("files_skipped_incremental", 0)) > 0 and int(ing_rep.get("total_rows_ingested", 0)) == 0:
        report_inconsistencies.append(
            "ingestion_report.json reports incremental_rows_ingested=0 (field 'total_rows_ingested') because "
            f"{ing_rep.get('files_skipped_incremental')} files were skipped incrementally; "
            f"total stored Bronze rows on disk is {layer_summaries['bronze']['total_rows']:,}."
        )
    if pq_rep is not None and pq_rep.get("production_ready") is True and len(pq_rep.get("stage_timings", [])) < 10:
        report_inconsistencies.append(
            f"Historical pipeline_quality_report.json reported production_ready=True with only "
            f"{len(pq_rep.get('stage_timings', []))} stage(s) in stage_timings."
        )
    for layer_key in ("bronze", "cleaned", "silver", "gold", "features"):
        base = HISTORICAL_REFERENCE_BASELINE[layer_key]
        obs = layer_summaries[layer_key]
        if obs["file_count"] != base["files"] or obs["total_rows"] != base["rows"]:
            report_inconsistencies.append(
                f"{layer_key} observed ({obs['file_count']} files, {obs['total_rows']} rows) differs from "
                f"historical baseline ({base['files']} files, {base['rows']} rows)."
            )

    unexplained_discrepancies: list[str] = []
    for sub in (bronze_cleaned_rec, silver_rec, gold_rec, features_rec):
        unexplained_discrepancies.extend(sub.get("discrepancies", []))
    if unreadable_artifacts:
        unexplained_discrepancies.append(f"{len(unreadable_artifacts)} unreadable/corrupted/LFS-pointer Parquet artifacts detected")
    if registry_check.get("status") == "failed":
        unexplained_discrepancies.extend(registry_check.get("issues", []))

    sub_statuses = [
        bronze_cleaned_rec["status"],
        silver_rec["status"],
        gold_rec["status"],
        features_rec["status"],
        isolation_check["status"],
    ]
    if unreadable_artifacts or "failed" in sub_statuses or registry_check.get("status") == "failed":
        audit_status = "failed"
    elif "unverified" in sub_statuses or registry_check.get("status") == "unverified":
        audit_status = "unverified"
    else:
        audit_status = "passed"

    duration_s = round(time.perf_counter() - t0, 3)
    limitations = [
        "Parquet metadata readability checks verify footer/schema/row-count metadata only, not full row-by-row payload integrity.",
        "Silver, Gold, and Feature lineage JSONs record output row counts and source lists without row-level transformation proofs (marked unverified).",
        "Live PostgreSQL metadata comparison is deferred (offline audit).",
    ]
    if not verify_source_checksums:
        limitations.append("Source raw-file SHA-256 re-hashing skipped by default (--verify-source-checksums disabled).")

    audit_report: dict[str, Any] = {
        "audit_id": audit_id,
        "generated_at": generated_at,
        "duration_seconds": duration_s,
        "audit_status": audit_status,
        "git": git_meta,
        "raw_sources": raw_stats,
        "layer_summaries": layer_summaries,
        "dataset_family_statistics": dict(sorted(family_stats.items())),
        "reported_vs_observed": reported_vs_observed,
        "report_inconsistencies": report_inconsistencies,
        "reconciliation": {
            "bronze_to_cleaned": bronze_cleaned_rec,
            "silver": silver_rec,
            "gold": gold_rec,
            "features": features_rec,
            "india_simbench_isolation": isolation_check,
        },
        "registry_integrity": registry_check,
        "unreadable_artifacts": unreadable_artifacts,
        "unexplained_discrepancies": unexplained_discrepancies,
        "verification_limitations": limitations,
        "physical_inventory": all_inventory,
    }

    config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
    audit_json_path = config.quality_reports_dir / "pipeline_audit.json"
    audit_md_path = config.quality_reports_dir / "pipeline_audit.md"
    audit_json_path.write_text(json.dumps(audit_report, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Independent Pipeline Audit Report",
        "",
        f"- **Audit ID**: `{audit_id}`",
        f"- **Generated (UTC)**: `{generated_at}`",
        f"- **Audit Status**: `{audit_status}` (`{duration_s}s`)",
        f"- **Git Commit**: `{git_meta.get('commit_sha')}` (dirty=`{git_meta.get('dirty_working_tree')}`)",
        "",
        "## Physical Layer Counts",
        f"- Raw/Reference: `{raw_stats['supported_files']}` supported files (`{raw_stats['total_files']}` total)",
    ]
    for lname in ("bronze", "cleaned", "silver", "gold", "features", "quarantine"):
        ls = layer_summaries[lname]
        md_lines.append(
            f"- {lname.capitalize()}: `{ls['file_count']}` files "
            f"(`{ls['readable_file_count']}` readable, `{ls['unreadable_file_count']}` unreadable), "
            f"`{ls['total_rows']:,}` rows"
        )
    md_lines.extend([
        "",
        "## Reconciliation Status",
        f"- Bronze-to-Cleaned: `{bronze_cleaned_rec['status']}`",
        f"- Silver Lineage: `{silver_rec['status']}`",
        f"- Gold Lineage: `{gold_rec['status']}`",
        f"- Features Lineage: `{features_rec['status']}`",
        f"- India/SimBench Isolation: `{isolation_check['status']}`",
        f"- Registry Integrity: `{registry_check['status']}`",
    ])
    if report_inconsistencies:
        md_lines.extend(["", "## Historical Report Inconsistencies"])
        md_lines.extend(f"- {item}" for item in report_inconsistencies)
    if unexplained_discrepancies:
        md_lines.extend(["", "## Discrepancies"])
        md_lines.extend(f"- {item}" for item in unexplained_discrepancies)
    audit_md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    logger.info("pipeline_audit_completed audit_id=%s status=%s duration_s=%.3f", audit_id, audit_status, duration_s)
    return audit_report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run independent GridGuard Parquet & lineage audit.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--verify-source-checksums", action="store_true", help="Re-hash raw source files and compare to registry.")
    parser.add_argument("--dataset-version", type=str, default="v1", help="Target dataset version (v1 or v2).")
    args = parser.parse_args()

    res = run_pipeline_audit(
        project_root=args.project_root,
        config_path=args.config,
        verify_source_checksums=args.verify_source_checksums,
        dataset_version=args.dataset_version,
    )
    print(
        f"Pipeline audit completed: audit_id={res['audit_id']}, status={res['audit_status']}, "
        f"duration_s={res['duration_seconds']}"
    )
    return 0 if res["audit_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
