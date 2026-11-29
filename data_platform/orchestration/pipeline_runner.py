"""Stage 20: Unified end-to-end pipeline orchestrator with fail-safe gating."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any, Callable

from data_platform.cleaning.engine import run_milestone5
from data_platform.config import ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import register_pipeline_run_pg
from data_platform.feature_engineering import __name__ as _fe_pkg  # noqa: F401
from data_platform.ingestion.runner import run_milestone2
from data_platform.logging_utils import get_logger
from data_platform.model_preparation.model_prep import run_milestone10
from data_platform.profiling.profiler import run_milestone3
from data_platform.reconciliation.reconciler import run_milestone8
from data_platform.reporting.observability import generate_master_reports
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


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def run_full_pipeline(
    project_root: Path | None = None,
    config_path: Path | None = None,
    from_stage: str | None = None,
    stages: list[str] | None = None,
    sync_postgres: bool | None = None,
    stage_overrides: dict[str, Callable[..., Any]] | None = None,
) -> dict[str, Any]:
    """Execute the full GridGuard data pipeline end-to-end with observability and fail-stop gates."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path)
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

    do_pg = sync_postgres if sync_postgres is not None else (project_root is None)
    overrides = stage_overrides or {}
    started_at = _utc_now()

    stage_timings: list[dict[str, Any]] = []
    stage_results: dict[str, Any] = {}
    task_records: list[dict[str, Any]] = []
    overall_status = "success"
    failure_reason: str | None = None

    for stage in PIPELINE_STAGES:
        if stage.name not in selected:
            continue
        t_start_iso = _utc_now()
        t0 = time.perf_counter()
        fn = overrides.get(stage.name, stage.fn)
        try:
            logger.info("stage_started name=%s", stage.name)
            res = fn(project_root=project_root, config_path=config_path, sync_postgres=do_pg)
            dur = round(time.perf_counter() - t0, 3)
            t_end_iso = _utc_now()
            gate_err = stage.critical_check(res) if (stage.critical_check and isinstance(res, dict)) else None
            if gate_err:
                overall_status = "failed"
                failure_reason = gate_err
                stage_timings.append({"stage": stage.name, "status": "failed", "duration_seconds": dur, "error": gate_err})
                task_records.append({"task_name": stage.name, "status": "failed", "started_at": t_start_iso, "completed_at": t_end_iso, "details": {"error": gate_err}})
                logger.error("stage_gate_failed name=%s error=%s", stage.name, gate_err)
                break
            stage_results[stage.name] = res
            stage_timings.append({"stage": stage.name, "status": "success", "duration_seconds": dur})
            task_records.append({"task_name": stage.name, "status": "success", "started_at": t_start_iso, "completed_at": t_end_iso, "details": res if isinstance(res, dict) else {}})
            logger.info("stage_completed name=%s duration_s=%.3f", stage.name, dur)
        except Exception as exc:
            dur = round(time.perf_counter() - t0, 3)
            t_end_iso = _utc_now()
            overall_status = "failed"
            failure_reason = f"{stage.name}: {exc}"
            stage_timings.append({"stage": stage.name, "status": "failed", "duration_seconds": dur, "error": str(exc)})
            task_records.append({"task_name": stage.name, "status": "failed", "started_at": t_start_iso, "completed_at": t_end_iso, "details": {"error": str(exc)}})
            logger.exception("stage_exception name=%s", stage.name)
            break

    # Always run master observability reporting even if an upstream gate failed (so failures stay visible)
    rep_start = _utc_now()
    r0 = time.perf_counter()
    quality_report = generate_master_reports(config, stage_timings=stage_timings)
    rep_dur = round(time.perf_counter() - r0, 3)
    stage_timings.append({"stage": "reporting", "status": "success", "duration_seconds": rep_dur})
    task_records.append({"task_name": "reporting", "status": "success", "started_at": rep_start, "completed_at": _utc_now(), "details": {"production_ready": quality_report["production_ready"]}})

    completed_at = _utc_now()
    pg_run_id = None
    if do_pg:
        pg_run_id = register_pipeline_run_pg(
            stage_name="pipeline_full_all",
            started_at=started_at,
            completed_at=completed_at,
            status=overall_status,
            summary={
                "production_ready": quality_report["production_ready"],
                "failure_reason": failure_reason,
                "summary_counts": quality_report["summary_counts"],
                "stage_timings": stage_timings,
            },
            tasks=task_records,
        )

    return {
        "status": overall_status,
        "failure_reason": failure_reason,
        "production_ready": quality_report["production_ready"],
        "pg_run_id": pg_run_id,
        "stage_timings": stage_timings,
        "summary_counts": quality_report["summary_counts"],
    }
