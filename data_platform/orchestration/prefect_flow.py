"""Optional Prefect flow wrapper for scheduled & monitored GridGuard pipeline execution."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from data_platform.config import ensure_platform_directories, load_pipeline_config
from data_platform.logging_utils import format_sanitized_exception
from data_platform.orchestration.pipeline_runner import PIPELINE_STAGES, _utc_now
from data_platform.reporting.observability import MANDATORY_STAGE_NAMES, generate_master_reports

try:
    from prefect import flow, task
    PREFECT_INSTALLED = True
except ImportError:  # pragma: no cover - lightweight decorator fallback when Prefect is absent
    PREFECT_INSTALLED = False

    def task(*_args: Any, **_kwargs: Any):  # type: ignore[misc]
        def _dec(fn: Any) -> Any:
            return fn
        return _dec

    def flow(*_args: Any, **_kwargs: Any):  # type: ignore[misc]
        def _dec(fn: Any) -> Any:
            return fn
        return _dec


@task(name="gridguard-stage-task", retries=1)
def _run_prefect_stage(
    stage_idx: int,
    project_root: Path | None,
    config_path: Path | None,
    sync_postgres: bool | None,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    import inspect
    stage = PIPELINE_STAGES[stage_idx]
    sig = inspect.signature(stage.fn)
    kwargs: dict[str, Any] = {"project_root": project_root, "config_path": config_path, "sync_postgres": sync_postgres}
    if "dataset_version" in sig.parameters:
        kwargs["dataset_version"] = dataset_version
    res = stage.fn(**kwargs)
    if stage.critical_check and isinstance(res, dict):
        err = stage.critical_check(res)
        if err:
            raise RuntimeError(err)
    return res if isinstance(res, dict) else {"result": res}


@flow(name="gridguard-data-platform")
def gridguard_prefect_flow(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    """Run the 10-stage GridGuard DAG via Prefect (or direct fallback if Prefect isn't installed)."""
    do_pg = sync_postgres if sync_postgres is not None else (project_root is None and dataset_version == "v1")
    effective_sync: bool | None = True if sync_postgres is True else (False if not do_pg else None)
    timings: list[dict[str, Any]] = []
    for idx, stage in enumerate(PIPELINE_STAGES):
        if dataset_version != "v1" and stage.name not in {"silver", "reconciliation", "gold", "features_and_models", "simulation_prep"}:
            continue
        try:
            _run_prefect_stage(idx, project_root, config_path, effective_sync, dataset_version)
            timings.append({"stage": stage.name, "status": "success", "timestamp": _utc_now()})
        except Exception as exc:
            timings.append({"stage": stage.name, "status": "failed", "timestamp": _utc_now(), "error": format_sanitized_exception(exc)})
            break
    cfg = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(cfg)
    return generate_master_reports(
        cfg,
        stage_timings=timings,
        expected_stages=MANDATORY_STAGE_NAMES,
        execution_mode="full" if dataset_version == "v1" else "partial",
    )
