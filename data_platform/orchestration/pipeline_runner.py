"""Stage 20: Unified end-to-end pipeline orchestrator with fail-safe gating."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import inspect
from pathlib import Path
import time
from typing import Any, Callable
import uuid

from data_platform.cleaning.engine import run_milestone5
from data_platform.config import dataset_version_major, ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import PostgresSyncError, register_pipeline_run_pg
from data_platform.feature_engineering import __name__ as _fe_pkg  # noqa: F401
from data_platform.ingestion.base import atomic_write_text
from data_platform.ingestion.runner import run_milestone2
from data_platform.logging_utils import format_sanitized_exception, get_logger, redact_data, redact_secrets
from data_platform.model_preparation.model_prep import run_milestone10
from data_platform.profiling.profiler import run_milestone3
from data_platform.reconciliation.reconciler import run_milestone8
from data_platform.reporting.observability import MANDATORY_STAGE_NAMES, generate_master_reports
from data_platform.run_discovery import run_milestone1
from data_platform.simulation_preparation.sim_prep import run_milestone11
from data_platform.transformations.gold_builder import run_milestone9
from data_platform.transformations.silver_builder import run_milestone6_7
from data_platform.validation.validator import run_milestone4


@dataclass(frozen=True)
class PipelineStage:
    name: str
    description: str
    fn: Callable[..., Any]
    critical_check: Callable[[dict[str, Any]], str | None] | None = None


def _check_ingestion(res: dict[str, Any]) -> str | None:
    if int(res.get("files_failed", 0)) > 0:
        return f"Ingestion failed on {res['files_failed']} files"
    return None


def _check_reconciliation(res: dict[str, Any]) -> str | None:
    if int(res.get("failed", 0)) > 0:
        return f"Critical reconciliation gate failed ({res['failed']} failed checks); halting Gold publication"
    return None


PIPELINE_STAGES: tuple[PipelineStage, ...] = (
    PipelineStage("discovery", "Discover & classify source files", run_milestone1),
    PipelineStage("ingestion", "Incremental Bronze ingestion", run_milestone2, critical_check=_check_ingestion),
    PipelineStage("profiling", "Schema discovery & DuckDB profiling", run_milestone3),
    PipelineStage("validation", "Pandera & referential contracts", run_milestone4),
    PipelineStage("cleaning", "Structural, sentinel, dedup & anomaly cleaning", run_milestone5),
    PipelineStage("silver", "Standardized domain Silver Parquet", run_milestone6_7),
    PipelineStage("reconciliation", "Cross-dataset engineering reconciliation", run_milestone8, critical_check=_check_reconciliation),
    PipelineStage("gold", "Six Gold energy data products", run_milestone9),
    PipelineStage("features_and_models", "Feature store & chronological model splits", run_milestone10),
    PipelineStage("simulation_prep", "SimBench, India scenarios & optimization package", run_milestone11),
)

STAGE_NAMES: tuple[str, ...] = tuple(s.name for s in PIPELINE_STAGES) + ("reporting",)
V2_SUPPORTED_STAGES: frozenset[str] = frozenset({
    "silver", "reconciliation", "gold", "features_and_models", "simulation_prep", "reporting",
})


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def run_full_pipeline(
    project_root: Path | None = None,
    config_path: Path | None = None,
    from_stage: str | None = None,
    stages: list[str] | None = None,
    sync_postgres: bool | None = None,
    stage_overrides: dict[str, Callable[..., Any]] | None = None,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    """Execute the full GridGuard data pipeline end-to-end with observability and fail-stop gates."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.orchestration", log_file=config.orchestration_log)

    if stages:
        invalid = [s for s in stages if s not in STAGE_NAMES]
        if invalid:
            raise ValueError(f"Unknown pipeline stages: {invalid}. Valid: {STAGE_NAMES}")
        selected = set(stages)
    elif from_stage:
        if from_stage not in STAGE_NAMES:
            raise ValueError(f"Unknown from_stage: {from_stage}. Valid: {STAGE_NAMES}")
        idx = STAGE_NAMES.index(from_stage)
        selected = set(STAGE_NAMES[idx:])
    else:
        selected = set(STAGE_NAMES)

    execution_mode = "full" if set(MANDATORY_STAGE_NAMES).issubset(selected) else "partial"
    overrides = stage_overrides or {}
    if dataset_version != "v1" and dataset_version_major(dataset_version) < 4 and not overrides:
        unsupported = sorted(s for s in selected if s not in V2_SUPPORTED_STAGES)
        if unsupported:
            raise ValueError(
                f"Stages {unsupported} are read-only upstream inputs in {dataset_version}; "
                f"supported stages: {sorted(V2_SUPPORTED_STAGES)}"
            )
    do_pg = sync_postgres if sync_postgres is not None else (
        project_root is None and (dataset_version == "v1" or dataset_version_major(dataset_version) >= 4)
    )
    effective_stage_sync: bool | None = True if sync_postgres is True else (False if not do_pg else None)
    pg_required = sync_postgres is True
    pipeline_run_id = f"run_{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    started_at = _utc_now()

    stage_timings: list[dict[str, Any]] = []
    stage_results: dict[str, Any] = {}
    task_records: list[dict[str, Any]] = []
    overall_status = "success"
    failure_reason: str | None = None
    pg_sync_status = "skipped" if not do_pg else "pending"
    pg_sync_error: str | None = None

    for stage in PIPELINE_STAGES:
        if stage.name not in selected:
            continue
        t_start_iso = _utc_now()
        t0 = time.perf_counter()
        fn = overrides.get(stage.name, stage.fn)
        try:
            logger.info("stage_started name=%s dataset_version=%s run_id=%s", stage.name, dataset_version, pipeline_run_id)
            sig = inspect.signature(fn)
            call_kwargs: dict[str, Any] = {
                "project_root": project_root,
                "config_path": config_path,
                "sync_postgres": effective_stage_sync,
            }
            if "dataset_version" in sig.parameters:
                call_kwargs["dataset_version"] = dataset_version
            if "pipeline_run_id" in sig.parameters:
                call_kwargs["pipeline_run_id"] = pipeline_run_id
            res = fn(**call_kwargs)
            dur = round(time.perf_counter() - t0, 3)
            t_end_iso = _utc_now()
            gate_err = stage.critical_check(res) if (stage.critical_check and isinstance(res, dict)) else None
            if gate_err:
                sanitized_err = redact_secrets(gate_err)
                overall_status = "failed"
                failure_reason = sanitized_err
                stage_timings.append({"stage": stage.name, "status": "failed", "duration_seconds": dur, "error": sanitized_err})
                task_records.append({"task_name": stage.name, "status": "failed", "started_at": t_start_iso, "completed_at": t_end_iso, "details": {"error": sanitized_err}})
                logger.error("stage_gate_failed name=%s error=%s", stage.name, sanitized_err)
                break
            stage_results[stage.name] = res
            stage_timings.append({"stage": stage.name, "status": "success", "duration_seconds": dur})
            task_records.append({"task_name": stage.name, "status": "success", "started_at": t_start_iso, "completed_at": t_end_iso, "details": redact_data(res) if isinstance(res, dict) else {}})
            logger.info("stage_completed name=%s duration_s=%.3f", stage.name, dur)
        except Exception as exc:
            dur = round(time.perf_counter() - t0, 3)
            t_end_iso = _utc_now()
            sanitized_exc = format_sanitized_exception(exc)
            overall_status = "failed"
            failure_reason = f"{stage.name}: {sanitized_exc}"
            if isinstance(exc, PostgresSyncError):
                pg_sync_status = "failed"
                pg_sync_error = redact_secrets(str(exc))
            stage_timings.append({"stage": stage.name, "status": "failed", "duration_seconds": dur, "error": sanitized_exc})
            task_records.append({"task_name": stage.name, "status": "failed", "started_at": t_start_iso, "completed_at": t_end_iso, "details": {"error": sanitized_exc}})
            logger.exception("stage_exception name=%s", stage.name)
            break

    # Always run master observability reporting even if an upstream gate failed (so failures stay visible)
    rep_start = _utc_now()
    r0 = time.perf_counter()
    reporting_failed = False

    try:
        quality_report = generate_master_reports(
            config,
            stage_timings=stage_timings,
            expected_stages=MANDATORY_STAGE_NAMES,
            execution_mode=execution_mode,
            pg_sync_status=pg_sync_status,
            pg_sync_error=pg_sync_error,
            pipeline_run_id=pipeline_run_id,
            run_started_at=started_at,
        )
        rep_dur = round(time.perf_counter() - r0, 3)
        stage_timings.append({"stage": "reporting", "status": "success", "duration_seconds": rep_dur})
        task_records.append({
            "task_name": "reporting",
            "status": "success",
            "started_at": rep_start,
            "completed_at": _utc_now(),
            "details": {"data_pipeline_validated": quality_report["data_pipeline_validated"]},
        })
    except Exception as exc:
        reporting_failed = True
        rep_dur = round(time.perf_counter() - r0, 3)
        sanitized_exc = format_sanitized_exception(exc)
        overall_status = "failed"
        failure_reason = failure_reason or f"reporting: {sanitized_exc}"
        stage_timings.append({"stage": "reporting", "status": "failed", "duration_seconds": rep_dur, "error": sanitized_exc})
        task_records.append({"task_name": "reporting", "status": "failed", "started_at": rep_start, "completed_at": _utc_now(), "details": {"error": sanitized_exc}})
        logger.exception("stage_exception name=reporting")
        quality_report = {
            "generated_at": _utc_now(),
            "dataset_version": dataset_version,
            "pipeline_run_id": pipeline_run_id,
            "data_pipeline_validated": False,
            "production_ready": False,
            "summary_counts": {},
            "blocking_issues": {"reporting_failed": True, "failed_stages": ["reporting"], "missing_stages": []},
        }
        try:
            import json as _json
            atomic_write_text(config.master_quality_report_json, _json.dumps(quality_report, indent=2), encoding="utf-8")
        except Exception:
            pass

    completed_at = _utc_now()
    pg_run_id = None
    if do_pg:
        try:
            pg_run_id = register_pipeline_run_pg(
                stage_name="pipeline_full_all" if execution_mode == "full" else "pipeline_partial",
                started_at=started_at,
                completed_at=completed_at,
                status=overall_status,
                summary=redact_data({
                    "execution_mode": execution_mode,
                    "data_pipeline_validated": quality_report["data_pipeline_validated"],
                    "production_ready": quality_report["data_pipeline_validated"],
                    "failure_reason": failure_reason,
                    "summary_counts": quality_report["summary_counts"],
                    "stage_timings": stage_timings,
                }),
                tasks=redact_data(task_records),
                required=pg_required,
            )
            if pg_sync_status != "failed":
                pg_sync_status = "synced" if pg_run_id is not None else "unavailable"
        except PostgresSyncError as exc:
            pg_sync_status = "failed"
            pg_sync_error = redact_secrets(str(exc))
            overall_status = "failed"
            failure_reason = failure_reason or pg_sync_error
            logger.error("postgres_run_registration_failed error=%s", pg_sync_error)
            if not reporting_failed:
                quality_report = generate_master_reports(
                    config,
                    stage_timings=[t for t in stage_timings if t.get("stage") != "reporting"],
                    expected_stages=MANDATORY_STAGE_NAMES,
                    execution_mode=execution_mode,
                    pg_sync_status=pg_sync_status,
                    pg_sync_error=pg_sync_error,
                )

    validated = bool(quality_report.get("data_pipeline_validated", False)) and not reporting_failed and overall_status == "success"
    blocking = quality_report.get("blocking_issues", {})

    return {
        "status": overall_status,
        "dataset_version": dataset_version,
        "pipeline_run_id": pipeline_run_id,
        "execution_mode": execution_mode,
        "failure_reason": redact_secrets(failure_reason) if failure_reason else None,
        "data_pipeline_validated": validated,
        # Temporary backward-compatible alias for legacy callers; use data_pipeline_validated.
        "production_ready": validated,
        "pg_run_id": pg_run_id,
        "pg_sync_status": pg_sync_status,
        "missing_stages": blocking.get("missing_stages", []),
        "failed_stages": blocking.get("failed_stages", []),
        "stage_timings": stage_timings,
        "summary_counts": quality_report["summary_counts"],
    }
