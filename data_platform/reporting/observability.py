"""Stage 19: Consolidated pipeline quality reports, observability metrics, and lineage."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from data_platform.config import PipelineConfig, ensure_platform_directories, load_pipeline_config


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def generate_master_reports(
    config: PipelineConfig,
    stage_timings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Aggregate stage reports into master observability report (.json + .md) and lineage graph."""
    ensure_platform_directories(config)
    generated_at = _utc_now()

    disc = _load_json(config.discovery_report_json)
    ing = _load_json(config.ingestion_report_json)
    prof = _load_json(config.consolidated_profile_json)
    val = _load_json(config.validation_report_json)
    cln = _load_json(config.cleaning_report_json)
    slv = _load_json(config.silver_report_json)
    slv_lin = _load_json(config.silver_lineage_json)
    rec = _load_json(config.reconciliation_report_json)
    gld = _load_json(config.gold_report_json)
    gld_lin = _load_json(config.gold_lineage_json)
    ftr = _load_json(config.features_report_json)
    ftr_lin = _load_json(config.features_lineage_json)
    mdl = _load_json(config.model_ready_report_json)
    sim = _load_json(config.simulation_report_json)

    timings = stage_timings or []
    total_duration_s = round(sum(float(t.get("duration_seconds", 0.0)) for t in timings), 3)
    failed_stages = [t["stage"] for t in timings if t.get("status") == "failed"]

    files_discovered = int(disc.get("total_files_discovered", 0))
    cln_totals = cln.get("totals", {}) if isinstance(cln.get("totals"), dict) else {}
    rows_ingested = int(prof.get("total_rows_profiled", cln_totals.get("rows_in", 0)))
    rows_accepted = int(cln_totals.get("rows_accepted", rows_ingested))
    rows_quarantined = int(cln_totals.get("rows_quarantined", 0))
    total_nulls = int(prof.get("total_null_cells", 0))
    schema_changes = int(prof.get("schema_changes_detected", 0))

    rec_failed = int(rec.get("failed", 0))
    ref_checks = val.get("simbench_referential_checks", [])
    simbench_fk_failed = sum(1 for c in ref_checks if c.get("status") == "failed")
    ing_failed = int(ing.get("files_failed", 0))

    completeness_ratio = round(rows_accepted / rows_ingested, 6) if rows_ingested > 0 else 1.0
    stage_success_rate = (
        round((len(timings) - len(failed_stages)) / len(timings), 4)
        if timings
        else 1.0
    )
    production_ready = (
        len(failed_stages) == 0
        and ing_failed == 0
        and rec_failed == 0
        and simbench_fk_failed == 0
        and int(gld.get("gold_outputs_count", 0)) > 0
    )

    quality_report: dict[str, Any] = {
        "generated_at": generated_at,
        "production_ready": production_ready,
        "blocking_issues": {
            "failed_stages": failed_stages,
            "ingestion_failures": ing_failed,
            "reconciliation_failures": rec_failed,
            "simbench_fk_failures": simbench_fk_failed,
        },
        "summary_counts": {
            "files_discovered": files_discovered,
            "dataset_families": len(disc.get("counts_by_family", {})),
            "bronze_tables": int(prof.get("tables_profiled", 0)),
            "rows_read": rows_ingested,
            "rows_accepted": rows_accepted,
            "rows_quarantined": rows_quarantined,
            "duplicates_removed": int(cln_totals.get("exact_duplicates_removed", 0)),
            "sentinels_normalized": int(cln_totals.get("sentinels_normalized", 0)),
            "outliers_flagged": int(cln_totals.get("statistical_outliers_flagged", 0)),
            "null_cells_profiled": total_nulls,
            "schema_changes_detected": schema_changes,
            "silver_outputs": int(slv.get("silver_outputs_count", 0)),
            "silver_rows": int(slv.get("total_silver_rows", 0)),
            "gold_outputs": int(gld.get("gold_outputs_count", 0)),
            "gold_rows": int(gld.get("total_gold_rows", 0)),
            "feature_datasets": int(ftr.get("feature_datasets_count", 0)),
            "feature_rows": int(ftr.get("total_feature_rows", 0)),
            "model_ready_tasks": int(mdl.get("model_ready_tasks_count", 0)),
            "simulation_scenarios": int(sim.get("scenarios_count", 0)),
        },
        "observability_pillars": {
            "freshness_latest_utc": generated_at,
            "completeness_acceptance_ratio": completeness_ratio,
            "validity_contracts_passed": int(val.get("tables_passed", 0)),
            "validity_contracts_total": int(val.get("tables_validated", 0)),
            "uniqueness_exact_duplicates_removed": int(cln_totals.get("exact_duplicates_removed", 0)),
            "consistency_reconciliation_checks": f"{rec.get('passed', 0)}/{rec.get('total_checks', 0)} passed ({rec.get('uncertain', 0)} uncertain)",
            "referential_integrity_simbench_fk_failures": simbench_fk_failed,
            "schema_drift_changes": schema_changes,
            "pipeline_success_rate": stage_success_rate,
            "total_run_duration_seconds": total_duration_s,
        },
        "stage_timings": timings,
    }

    lineage_graph: dict[str, Any] = {
        "generated_at": generated_at,
        "stages": [
            "source_files",
            "bronze_parquet",
            "cleaned_parquet",
            "silver_parquet",
            "gold_products",
            "feature_store",
            "model_ready_splits",
            "simulation_and_optimization_inputs",
        ],
        "counts": quality_report["summary_counts"],
        "silver_lineage": slv_lin.get("outputs", []),
        "gold_lineage": gld_lin.get("outputs", []),
        "feature_lineage": ftr_lin.get("feature_datasets", []),
        "model_tasks": [t.get("task_name") for t in mdl.get("tasks", [])],
        "simulation_scenarios": sim.get("scenario_ids", []),
    }

    config.master_quality_report_json.parent.mkdir(parents=True, exist_ok=True)
    config.master_quality_report_json.write_text(json.dumps(quality_report, indent=2), encoding="utf-8")
    config.master_lineage_json.parent.mkdir(parents=True, exist_ok=True)
    config.master_lineage_json.write_text(json.dumps(lineage_graph, indent=2), encoding="utf-8")

    sc = quality_report["summary_counts"]
    obs = quality_report["observability_pillars"]
    md_lines = [
        "# GridGuard Data Platform Quality & Observability Report",
        "",
        f"- **Generated (UTC)**: `{generated_at}`",
        f"- **Production Ready Gate**: `{production_ready}`",
        f"- **Pipeline Success Rate**: `{obs['pipeline_success_rate']}` (`{total_duration_s}s`)",
        "",
        "## Layer Summary",
        f"- Source Discovery: `{sc['files_discovered']}` files across `{sc['dataset_families']}` dataset families",
        f"- Bronze & Profiling: `{sc['bronze_tables']}` tables (`{sc['rows_read']:,}` rows, `{sc['schema_changes_detected']}` schema changes)",
        f"- Cleaning & Quarantine: `{sc['rows_accepted']:,}` accepted, `{sc['rows_quarantined']:,}` quarantined, `{sc['duplicates_removed']:,}` exact duplicates removed, `{sc['sentinels_normalized']:,}` sentinels normalized, `{sc['outliers_flagged']:,}` outliers flagged",
        f"- Silver Standardized: `{sc['silver_outputs']}` tables (`{sc['silver_rows']:,}` rows)",
        f"- Reconciliation: `{obs['consistency_reconciliation_checks']}` (`{rec_failed}` failed)",
        f"- SimBench Referential Integrity: `{simbench_fk_failed}` failures",
        f"- Gold Products: `{sc['gold_outputs']}` products (`{sc['gold_rows']:,}` rows)",
        f"- Features & Models: `{sc['feature_datasets']}` feature tables (`{sc['feature_rows']:,}` rows), `{sc['model_ready_tasks']}` chronological tasks",
        f"- Simulation Scenarios: `{sc['simulation_scenarios']}` scenarios + common optimization package",
    ]
    if timings:
        md_lines.extend(["", "## Stage Execution Timings", ""])
        for t in timings:
            md_lines.append(f"- `{t['stage']}`: `{t['status']}` (`{t.get('duration_seconds', 0.0)}s`)")
    config.master_quality_report_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return quality_report


def run_reporting(project_root: Path | None = None, config_path: Path | None = None) -> dict[str, Any]:
    config = load_pipeline_config(project_root=project_root, config_path=config_path)
    return generate_master_reports(config)
