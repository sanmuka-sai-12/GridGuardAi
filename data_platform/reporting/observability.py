"""Stage 19: Consolidated pipeline quality reports, observability metrics, and lineage."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Sequence

from data_platform.config import PipelineConfig, ensure_platform_directories, load_pipeline_config
from data_platform.ingestion.base import atomic_write_text
from data_platform.logging_utils import redact_data

MANDATORY_STAGE_NAMES: tuple[str, ...] = (
    "discovery",
    "ingestion",
    "profiling",
    "validation",
    "cleaning",
    "silver",
    "reconciliation",
    "gold",
    "features_and_models",
    "simulation_prep",
)


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _load_report_json(
    path: Path,
    report_name: str,
    missing_reports: list[str],
    malformed_reports: list[str],
    stale_reports: list[str],
    mismatched_version_reports: list[str],
    *,
    expected_version: str,
    run_started_at: str | None = None,
    expected_run_id: str | None = None,
    required_fields: tuple[str, ...] = (),
) -> dict[str, Any]:
    if not path.exists():
        missing_reports.append(report_name)
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data:
            malformed_reports.append(report_name)
            return {}
        if any(f not in data for f in required_fields):
            malformed_reports.append(report_name)
            return {}
        rep_ver = data.get("dataset_version")
        if rep_ver is not None and str(rep_ver) != expected_version:
            mismatched_version_reports.append(report_name)
        if expected_run_id is not None and data.get("pipeline_run_id") != expected_run_id:
            stale_reports.append(report_name)
        if run_started_at is not None:
            gen_at = data.get("generated_at") or data.get("completed_at") or data.get("discovery_time")
            if not isinstance(gen_at, str) or not gen_at.strip() or gen_at < run_started_at:
                stale_reports.append(report_name)
        return data
    except (OSError, json.JSONDecodeError, ValueError):
        malformed_reports.append(report_name)
        return {}


def generate_master_reports(
    config: PipelineConfig,
    stage_timings: list[dict[str, Any]] | None = None,
    *,
    expected_stages: Sequence[str] | None = None,
    execution_mode: str = "report_only",
    pg_sync_status: str | None = None,
    pg_sync_error: str | None = None,
    pipeline_run_id: str | None = None,
    run_started_at: str | None = None,
) -> dict[str, Any]:
    """Aggregate stage reports into master observability report (.json + .md) and lineage graph."""
    ensure_platform_directories(config)
    generated_at = _utc_now()

    missing_reports: list[str] = []
    malformed_reports: list[str] = []
    stale_reports: list[str] = []
    mismatched_version_reports: list[str] = []

    def _ld(p: Path, name: str, *, check_run: bool = False) -> dict[str, Any]:
        return _load_report_json(
            p,
            name,
            missing_reports,
            malformed_reports,
            stale_reports,
            mismatched_version_reports,
            expected_version=config.dataset_version,
            run_started_at=run_started_at if execution_mode == "full" else None,
            expected_run_id=pipeline_run_id if (execution_mode == "full" and check_run) else None,
        )

    disc = _ld(config.discovery_report_json, "discovery_report")
    ing = _ld(config.ingestion_report_json, "ingestion_report")
    prof = _ld(config.consolidated_profile_json, "consolidated_profile")
    val = _ld(config.validation_report_json, "validation_report")
    cln = _ld(config.cleaning_report_json, "cleaning_report")
    slv = _ld(config.silver_report_json, "silver_report", check_run=True)
    slv_lin = _ld(config.silver_lineage_json, "silver_lineage", check_run=True)
    rec = _ld(config.reconciliation_report_json, "reconciliation_report")
    gld = _ld(config.gold_report_json, "gold_report", check_run=True)
    gld_lin = _ld(config.gold_lineage_json, "gold_lineage", check_run=True)
    ftr = _ld(config.features_report_json, "features_report")
    ftr_lin = _ld(config.features_lineage_json, "features_lineage")
    mdl = _ld(config.model_ready_report_json, "model_ready_report")
    sim = _ld(config.simulation_report_json, "simulation_report")

    timings = stage_timings or []
    total_duration_s = round(sum(float(t.get("duration_seconds", 0.0)) for t in timings), 3)
    failed_stages = [str(t["stage"]) for t in timings if t.get("status") == "failed"]
    succeeded_stages = {str(t["stage"]) for t in timings if t.get("status") == "success"}

    required_stages = tuple(expected_stages) if expected_stages is not None else MANDATORY_STAGE_NAMES
    missing_stages = [
        stage_name
        for stage_name in required_stages
        if stage_name not in succeeded_stages and stage_name not in failed_stages
    ]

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
        else 0.0
    )

    pg_sync_failed = pg_sync_status == "failed"
    is_full_execution = execution_mode == "full" and len(timings) > 0

    data_pipeline_validated = (
        is_full_execution
        and len(failed_stages) == 0
        and len(missing_stages) == 0
        and len(missing_reports) == 0
        and len(malformed_reports) == 0
        and len(stale_reports) == 0
        and len(mismatched_version_reports) == 0
        and not pg_sync_failed
        and ing_failed == 0
        and rec_failed == 0
        and simbench_fk_failed == 0
        and int(gld.get("gold_outputs_count", 0)) > 0
    )

    quality_report: dict[str, Any] = {
        "generated_at": generated_at,
        "dataset_version": config.dataset_version,
        "pipeline_run_id": pipeline_run_id,
        "execution_mode": execution_mode,
        "data_pipeline_validated": data_pipeline_validated,
        # Temporary backward-compatible alias for legacy consumers; use data_pipeline_validated.
        "production_ready": data_pipeline_validated,
        "pg_sync_status": pg_sync_status,
        "blocking_issues": {
            "failed_stages": failed_stages,
            "missing_stages": missing_stages,
            "missing_reports": missing_reports,
            "malformed_reports": malformed_reports,
            "stale_reports": stale_reports,
            "mismatched_version_reports": mismatched_version_reports,
            "ingestion_failures": ing_failed,
            "reconciliation_failures": rec_failed,
            "simbench_fk_failures": simbench_fk_failed,
            "pg_sync_failed": pg_sync_failed,
            "pg_sync_error": pg_sync_error,
            "report_only_mode": execution_mode == "report_only",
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

    quality_report = redact_data(quality_report)

    lineage_graph: dict[str, Any] = redact_data({
        "generated_at": generated_at,
        "execution_mode": execution_mode,
        "data_pipeline_validated": data_pipeline_validated,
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
    })

    atomic_write_text(config.master_quality_report_json, json.dumps(quality_report, indent=2), encoding="utf-8")
    atomic_write_text(config.master_lineage_json, json.dumps(lineage_graph, indent=2), encoding="utf-8")

    sc = quality_report["summary_counts"]
    obs = quality_report["observability_pillars"]
    md_lines = [
        "# GridGuard Data Platform Quality & Observability Report",
        "",
        f"- **Generated (UTC)**: `{generated_at}`",
        f"- **Execution Mode**: `{execution_mode}`",
        f"- **Data Pipeline Validated**: `{data_pipeline_validated}`",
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
    if missing_stages:
        md_lines.extend(["", f"- **Missing Stages**: `{', '.join(missing_stages)}`"])
    if failed_stages:
        md_lines.extend(["", f"- **Failed Stages**: `{', '.join(failed_stages)}`"])
    if timings:
        md_lines.extend(["", "## Stage Execution Timings", ""])
        for t in timings:
            md_lines.append(f"- `{t['stage']}`: `{t['status']}` (`{t.get('duration_seconds', 0.0)}s`)")
    config.master_quality_report_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return quality_report


def run_reporting(
    project_root: Path | None = None,
    config_path: Path | None = None,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    return generate_master_reports(config, execution_mode="report_only")
