"""Async background optimization jobs, unified experiment history, and real system monitoring (UI-11, UI-12, UI-13)."""

from __future__ import annotations

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Float, JSON, String, Text, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from backend.security.auth import (
    UserContext,
    list_audit_logs,
    record_audit_log,
    require_rate_limit,
    require_role,
    require_simulation_role,
    get_current_user_optional,
)
from data_platform.db.models import Base, OptimizationResult, SimulationRecord
from data_platform.db.session import get_session_factory, is_postgres_available
from digital_twin.core.config_loader import load_dt_config
from digital_twin.services.dt_service import execute_optimization_pipeline
from ml.registry import list_registered_models
from quantum.providers import inspect_quantum_provider_status
from quantum.services import list_quantum_experiments, run_hybrid_quantum_optimization

router = APIRouter(tags=["jobs-history-monitoring"])

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gridguard_job")


class OptimizationJobDB(Base):
    __tablename__ = "optimization_jobs"
    __table_args__ = {"schema": "gridguard"}

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scenario_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    runtime_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    completed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


_MEM_JOBS: dict[str, dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _save_job(row: dict[str, Any]) -> None:
    _MEM_JOBS[row["job_id"]] = dict(row)
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                sess.merge(OptimizationJobDB(**row))
                sess.commit()
        except SQLAlchemyError:
            pass


def _execute_milp_job(job_id: str, params: dict[str, Any], row_init: dict[str, Any]) -> None:
    t0 = time.perf_counter()
    running = {**row_init, "status": "running"}
    _save_job(running)
    try:
        res = execute_optimization_pipeline(
            scenario_id=params["scenario_id"],
            mode=params["mode"],
            subnet=params.get("subnet", "LV1.101"),
            asset_mode=params.get("asset_mode", "simbench_lv1_hybrid_india_wind"),
            horizon_hours=int(params.get("horizon_hours", 24)),
            allow_fallback=bool(params.get("allow_fallback", True)),
        )
        _save_job({
            **running,
            "status": "completed",
            "result_id": str(res["run_id"]),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "completed_at": _utc_now(),
        })
    except Exception as exc:  # noqa: BLE001
        _save_job({
            **running,
            "status": "failed",
            "error_message": str(exc),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "completed_at": _utc_now(),
        })


def _execute_qaoa_job(job_id: str, params: dict[str, Any], row_init: dict[str, Any]) -> None:
    t0 = time.perf_counter()
    running = {**row_init, "status": "running"}
    _save_job(running)
    try:
        res = run_hybrid_quantum_optimization(
            scenario_id=params["scenario_id"],
            problem_id=params.get("problem_id", "discrete_recovery_v1"),
            subnet=params.get("subnet", "LV1.101"),
            asset_mode=params.get("asset_mode", "simbench_lv1_hybrid_india_wind"),
            reps=int(params.get("reps", 2)),
            shots=int(params.get("shots", 1024)),
            simulator_name=params.get("simulator_name", "aer_qasm_simulator"),
            optimizer_name=params.get("optimizer_name", "COBYLA"),
            max_evals=int(params.get("max_evals", 80)),
            seed=int(params.get("seed", 42)),
            persist=True,
        )
        _save_job({
            **running,
            "status": "completed",
            "result_id": str(res["experiment_id"]),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "completed_at": _utc_now(),
        })
    except Exception as exc:  # noqa: BLE001
        _save_job({
            **running,
            "status": "failed",
            "error_message": str(exc),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "completed_at": _utc_now(),
        })


class AsyncMilpJobRequest(BaseModel):
    scenario_id: str = "baseline_normal"
    mode: str = "baseline_economic"
    subnet: str = "LV1.101"
    asset_mode: str = "simbench_lv1_hybrid_india_wind"
    horizon_hours: int = Field(default=24, ge=1, le=168)
    allow_fallback: bool = True


class AsyncQaoaJobRequest(BaseModel):
    scenario_id: str = "demand_spike"
    problem_id: str = "discrete_recovery_v1"
    subnet: str = "LV1.101"
    asset_mode: str = "simbench_lv1_hybrid_india_wind"
    reps: int = Field(default=2, ge=1, le=5)
    shots: int = Field(default=1024, ge=64, le=16384)
    simulator_name: str = "aer_qasm_simulator"
    optimizer_name: str = "COBYLA"
    max_evals: int = Field(default=80, ge=5, le=300)
    seed: int = 42


@router.post("/api/jobs/milp", status_code=202, dependencies=[Depends(require_rate_limit("jobs_submit", max_requests=25, window_seconds=60))])
def api_submit_milp_job(
    req: AsyncMilpJobRequest,
    user: UserContext = Depends(require_role("administrator", "operator")),
) -> dict[str, Any]:
    job_id = f"job-milp-{uuid.uuid4().hex[:8]}"
    params = req.model_dump()
    row = {
        "job_id": job_id,
        "job_type": "milp",
        "scenario_id": req.scenario_id,
        "status": "queued",
        "created_by": user.username,
        "params_json": params,
        "result_id": None,
        "error_message": None,
        "runtime_seconds": None,
        "created_at": _utc_now(),
        "completed_at": None,
    }
    _save_job(row)
    record_audit_log(user.username, user.role, "submit_milp_job", f"/api/jobs/{job_id}", 202, {"scenario_id": req.scenario_id})
    _EXECUTOR.submit(_execute_milp_job, job_id, params, row)
    return row


@router.post("/api/jobs/qaoa", status_code=202, dependencies=[Depends(require_rate_limit("jobs_submit", max_requests=25, window_seconds=60))])
def api_submit_qaoa_job(
    req: AsyncQaoaJobRequest,
    user: UserContext = Depends(require_role("administrator", "operator")),
) -> dict[str, Any]:
    job_id = f"job-qaoa-{uuid.uuid4().hex[:8]}"
    params = req.model_dump()
    row = {
        "job_id": job_id,
        "job_type": "qaoa",
        "scenario_id": req.scenario_id,
        "status": "queued",
        "created_by": user.username,
        "params_json": params,
        "result_id": None,
        "error_message": None,
        "runtime_seconds": None,
        "created_at": _utc_now(),
        "completed_at": None,
    }
    _save_job(row)
    record_audit_log(user.username, user.role, "submit_qaoa_job", f"/api/jobs/{job_id}", 202, {"scenario_id": req.scenario_id})
    _EXECUTOR.submit(_execute_qaoa_job, job_id, params, row)
    return row


@router.get("/api/jobs", dependencies=[Depends(require_simulation_role("administrator", "operator"))])
def api_list_jobs(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rows = sess.execute(select(OptimizationJobDB).order_by(OptimizationJobDB.created_at.desc()).limit(limit)).scalars().all()
                return {
                    "jobs": [
                        {
                            "job_id": r.job_id,
                            "job_type": r.job_type,
                            "scenario_id": r.scenario_id,
                            "status": r.status,
                            "created_by": r.created_by,
                            "params": r.params_json,
                            "result_id": r.result_id,
                            "error_message": r.error_message,
                            "runtime_seconds": r.runtime_seconds,
                            "created_at": r.created_at,
                            "completed_at": r.completed_at,
                        }
                        for r in rows
                    ]
                }
        except SQLAlchemyError:
            pass
    return {"jobs": list(reversed(list(_MEM_JOBS.values())))[:limit]}


@router.get("/api/jobs/{job_id}", dependencies=[Depends(require_simulation_role("administrator", "operator"))])
def api_get_job(job_id: str) -> dict[str, Any]:
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                r = sess.get(OptimizationJobDB, job_id)
                if r is not None:
                    return {
                        "job_id": r.job_id,
                        "job_type": r.job_type,
                        "scenario_id": r.scenario_id,
                        "status": r.status,
                        "created_by": r.created_by,
                        "params": r.params_json,
                        "result_id": r.result_id,
                        "error_message": r.error_message,
                        "runtime_seconds": r.runtime_seconds,
                        "created_at": r.created_at,
                        "completed_at": r.completed_at,
                    }
        except SQLAlchemyError:
            pass
    if job_id in _MEM_JOBS:
        return _MEM_JOBS[job_id]
    raise HTTPException(status_code=404, detail=f"Job {job_id!r} not found.")


@router.get("/api/experiments")
def api_unified_experiment_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str = Query(default=""),
    kind: str = Query(default="all"),
) -> dict[str, Any]:
    """Unified searchable & paginated history combining MILP runs + Quantum experiments (UI-11)."""
    items: list[dict[str, Any]] = []
    if kind in ("all", "quantum"):
        for qr in list_quantum_experiments(limit=200):
            items.append({
                "experiment_uid": qr["experiment_id"],
                "kind": "quantum_qaoa",
                "scenario_id": qr["scenario_id"],
                "model_or_problem": qr["problem_id"],
                "solver_or_backend": f"{qr['backend_name']} / {qr['optimizer_name']} (p={qr['qaoa_reps']}, shots={qr['shots']})",
                "status": qr["source_selected"],
                "feasible": qr["source_selected"] == "qaoa_validated_feasible" or (qr["source_selected"] == "classical_milp_fallback"),
                "objective_cost": qr["best_feasible_cost"],
                "runtime_seconds": qr["runtime_seconds"],
                "created_at": qr["created_at"],
                "raw_id": qr["experiment_id"],
            })
    if kind in ("all", "milp") and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                validation_query = (
                    select(SimulationRecord.results_json)
                    .where(SimulationRecord.results_json["optimization_id"].as_integer() == OptimizationResult.optimization_id)
                    .order_by(SimulationRecord.simulation_id.desc())
                    .limit(1)
                    .scalar_subquery()
                )
                mrows = sess.execute(
                    select(OptimizationResult, validation_query).order_by(OptimizationResult.optimization_id.desc()).limit(200)
                ).all()
                for mr, validation in mrows:
                    evidence = validation or {}
                    grid_feasible = evidence.get("grid_feasible")
                    mode_val = mr.schedule_json.get("mode", "baseline_economic") if isinstance(mr.schedule_json, dict) else "milp"
                    items.append({
                        "experiment_uid": f"milp-{mr.optimization_id}",
                        "kind": "classical_milp",
                        "scenario_id": mr.scenario_id,
                        "model_or_problem": mode_val,
                        "solver_or_backend": mr.solver_name,
                        "status": evidence.get("validation_status", "UNVERIFIED"),
                        "feasible": grid_feasible,
                        "objective_cost": mr.objective_value,
                        "runtime_seconds": mr.solve_time_seconds,
                        "created_at": mr.created_at,
                        "raw_id": mr.optimization_id,
                    })
        except SQLAlchemyError:
            pass

    if search.strip():
        q_low = search.strip().lower()
        items = [it for it in items if q_low in it["scenario_id"].lower() or q_low in str(it["experiment_uid"]).lower() or q_low in str(it["model_or_problem"]).lower()]

    items.sort(key=lambda x: str(x["created_at"]), reverse=True)
    total = len(items)
    start = (page - 1) * page_size
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items[start : start + page_size],
    }


@router.get("/api/monitoring/health")
def api_system_monitoring(user: UserContext | None = Depends(get_current_user_optional)) -> dict[str, Any]:
    """Real live service, DB, ML registry, HiGHS, Qiskit, job, and audit status (UI-12 — zero fabricated uptime)."""
    pg_ok = is_postgres_available()
    try:
        from pyomo.contrib.appsi.solvers import Highs

        highs_ok = bool(Highs().available())
    except Exception:
        highs_ok = False
    try:
        from qiskit_aer import AerSimulator

        aer_ok = True
        _ = AerSimulator
    except Exception:
        aer_ok = False

    reg = list_registered_models()
    dt_cfg = load_dt_config()
    dt_bench_ok = (dt_cfg.project_root / "reports" / "digital_twin" / "dt_benchmark_results.json").exists()
    q_bench_ok = (dt_cfg.project_root / "reports" / "quantum" / "quantum_benchmark_results.json").exists()

    proc = psutil.Process(os.getpid())
    jobs = api_list_jobs(limit=25)["jobs"]
    failed_jobs = [j for j in jobs if j["status"] == "failed"]

    return {
        "timestamp_utc": _utc_now(),
        "services": {
            "backend_api": "healthy",
            "postgres_db": "connected" if pg_ok else "unavailable",
            "ml_registry": f"verified ({len(reg)} active models)" if reg else "unavailable",
            "digital_twin": "ready (SimBench LV1.101)" if (dt_cfg.simbench_dir.exists()) else "unavailable",
            "milp_solver_highs": "available" if highs_ok else "unavailable",
            "qaoa_simulator_aer": "available" if aer_ok else "unavailable",
            "quantum_hardware": "ready" if inspect_quantum_provider_status()["ready_for_real_qpu"] else "disabled_simulator_only",
        },
        "artifacts": {
            "dt_benchmark_snapshot_present": dt_bench_ok,
            "quantum_benchmark_snapshot_present": q_bench_ok,
        },
        "process_metrics": {
            "rss_memory_mb": round(proc.memory_info().rss / (1024.0 * 1024.0), 2),
            "cpu_percent": proc.cpu_percent(interval=None),
        },
        "recent_jobs_count": len(jobs),
        "failed_jobs_count": len(failed_jobs),
        "recent_jobs": jobs[:10] if user and user.role in {"administrator", "operator"} else [],
        "recent_audit_logs": list_audit_logs(limit=15) if user and user.role == "administrator" else [],
    }
