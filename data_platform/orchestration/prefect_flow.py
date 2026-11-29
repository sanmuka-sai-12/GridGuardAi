"""Optional Prefect flow wrapper for scheduled & monitored GridGuard pipeline execution."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from data_platform.orchestration.pipeline_runner import PIPELINE_STAGES, _utc_now
from data_platform.config import ensure_platform_directories, load_pipeline_config
from data_platform.reporting.observability import generate_master_reports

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
def _run_prefect_stage(stage_idx: int, project_root: Path | None, config_path: Path | None, sync_postgres: bool | None) -> dict[str, Any]:
    stage = PIPELINE_STAGES[stage_idx]
    res = stage.fn(project_root=project_root, config_path=config_path, sync_postgres=sync_postgres)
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
) -> dict[str, Any]:
    """Run the 10-stage GridGuard DAG via Prefect (or direct fallback if Prefect isn't installed)."""
    timings: list[dict[str, Any]] = []
    for idx, stage in enumerate(PIPELINE_STAGES):
        _run_prefect_stage(idx, project_root, config_path, sync_postgres)
        timings.append({"stage": stage.name, "status": "success", "timestamp": _utc_now()})
    cfg = load_pipeline_config(project_root=project_root, config_path=config_path)
    ensure_platform_directories(cfg)
    return generate_master_reports(cfg, stage_timings=timings)
