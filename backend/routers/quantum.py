"""FastAPI routes for Quantum QUBO, Ising, QAOA Simulation, Classical Validation, and Benchmarks (Q11)."""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import qiskit
from fastapi import APIRouter, Depends, HTTPException, Query

from backend.security.auth import require_rate_limit, require_simulation_role
from pydantic import BaseModel, Field

from data_platform.db.session import is_postgres_available
from digital_twin.core.config_loader import load_dt_config
from digital_twin.network import load_simbench_network
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window
from digital_twin.services.persistence_service import get_scenario
from digital_twin.core.models import ScenarioDefinition
from quantum.core.config_loader import load_quantum_config
from quantum.core.exceptions import QuantumOptimizationError
from quantum.ising import qubo_to_ising, verify_qubo_ising_equivalence
from quantum.providers import inspect_quantum_provider_status
from quantum.qaoa import SUPPORTED_OPTIMIZERS
from quantum.qubo import SUPPORTED_QUANTUM_PROBLEMS, build_recovery_qubo, solve_qubo_exact
from quantum.services import (
    get_quantum_experiment,
    list_quantum_experiments,
    run_hybrid_quantum_optimization,
)
from quantum.simulators import SUPPORTED_SIMULATORS

router = APIRouter(tags=["quantum-optimization"])


class QUBOGenerateRequest(BaseModel):
    scenario_id: str = Field(default="demand_spike")
    problem_id: str = Field(default="discrete_recovery_v1")
    subnet: str = Field(default="LV1.101")
    asset_mode: str = Field(default="simbench_lv1_hybrid_india_wind")


class QAOARunRequest(BaseModel):
    scenario_id: str = Field(default="demand_spike")
    problem_id: str = Field(default="discrete_recovery_v1")
    subnet: str = Field(default="LV1.101")
    asset_mode: str = Field(default="simbench_lv1_hybrid_india_wind")
    reps: int = Field(default=2, ge=1, le=5)
    shots: int = Field(default=1024, ge=64, le=16384)
    simulator_name: str = Field(default="aer_qasm_simulator")
    optimizer_name: str = Field(default="COBYLA")
    max_evals: int = Field(default=80, ge=5, le=300)
    seed: int = Field(default=42)
    require_critical_served: bool = True


def _resolve_api_scenario(scenario_id: str, subnet: str) -> ScenarioDefinition:
    dt_cfg = load_dt_config()
    builtins = get_builtin_scenarios(subnet, dt_cfg)
    if scenario_id in builtins:
        return builtins[scenario_id]
    row = get_scenario(scenario_id)
    if row is not None:
        return ScenarioDefinition(**row["parameters"])
    raise HTTPException(status_code=404, detail=f"Scenario {scenario_id!r} not found.")


@router.get("/api/quantum/status")
def api_quantum_status() -> dict[str, Any]:
    q_cfg = load_quantum_config()
    try:
        aer_version = version("qiskit-aer")
    except PackageNotFoundError:
        aer_version = "not installed"
    return {
        "status": "operational",
        "project_version": q_cfg.project_version,
        "framework": {"qiskit": str(qiskit.__version__), "qiskit_aer": aer_version},
        "supported_problems": list(SUPPORTED_QUANTUM_PROBLEMS),
        "supported_simulators": list(SUPPORTED_SIMULATORS),
        "supported_optimizers": list(SUPPORTED_OPTIMIZERS),
        "max_local_simulation_qubits": q_cfg.max_local_simulation_qubits,
        "postgres_available": is_postgres_available(),
        "hardware_provider_status": inspect_quantum_provider_status(q_cfg),
        "decision_support_notice": "Hybrid QAOA simulation research layer; MILP + AC PF remain feasibility authority.",
    }


@router.post("/api/quantum/qubo/generate", dependencies=[
    Depends(require_rate_limit("qubo_generate", max_requests=20)),
])
def api_generate_qubo(req: QUBOGenerateRequest) -> dict[str, Any]:
    if req.problem_id not in SUPPORTED_QUANTUM_PROBLEMS:
        raise HTTPException(status_code=400, detail=f"Unsupported problem_id={req.problem_id!r}.")
    dt_cfg = load_dt_config()
    q_cfg = load_quantum_config()
    sc = _resolve_api_scenario(req.scenario_id, req.subnet)
    net = load_simbench_network(req.subnet, asset_mode=req.asset_mode, cfg=dt_cfg)
    fc = generate_ml_forecast_window(net, horizon_hours=24, cfg=dt_cfg)
    sc_net, sc_fc, _ = apply_scenario_to_inputs(net, fc, sc)
    qubo = build_recovery_qubo(sc_net, sc_fc, sc, problem_id=req.problem_id, cfg=q_cfg)
    ising = qubo_to_ising(qubo)
    eq = verify_qubo_ising_equivalence(qubo, ising)
    exact = solve_qubo_exact(qubo)
    return {
        "qubo": qubo.to_dict(),
        "ising": ising.to_dict(),
        "equivalence": eq,
        "classical_exact_qubo": exact.to_dict(),
    }


@router.post("/api/quantum/qaoa/run", dependencies=[
    Depends(require_simulation_role("administrator", "operator")),
    Depends(require_rate_limit("qaoa_direct", max_requests=10)),
])
def api_run_qaoa(req: QAOARunRequest) -> dict[str, Any]:
    if req.problem_id not in SUPPORTED_QUANTUM_PROBLEMS:
        raise HTTPException(status_code=400, detail=f"Unsupported problem_id={req.problem_id!r}.")
    if req.simulator_name not in SUPPORTED_SIMULATORS:
        raise HTTPException(status_code=400, detail=f"Unsupported simulator_name={req.simulator_name!r}.")
    if req.optimizer_name not in SUPPORTED_OPTIMIZERS:
        raise HTTPException(status_code=400, detail=f"Unsupported optimizer_name={req.optimizer_name!r}.")
    try:
        return run_hybrid_quantum_optimization(
            scenario_id=req.scenario_id,
            problem_id=req.problem_id,
            subnet=req.subnet,
            asset_mode=req.asset_mode,
            reps=req.reps,
            shots=req.shots,
            simulator_name=req.simulator_name,
            optimizer_name=req.optimizer_name,
            max_evals=req.max_evals,
            seed=req.seed,
            require_critical_served=req.require_critical_served,
            persist=True,
        )
    except QuantumOptimizationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/quantum/runs")
def api_list_quantum_runs(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    return {"runs": list_quantum_experiments(limit=limit)}


@router.get("/api/quantum/runs/{run_id}")
def api_get_quantum_run(run_id: str) -> dict[str, Any]:
    data = get_quantum_experiment(run_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Quantum experiment {run_id!r} not found.")
    return data


@router.get("/api/quantum/runs/{run_id}/candidates")
def api_get_quantum_candidates(run_id: str) -> dict[str, Any]:
    data = get_quantum_experiment(run_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Quantum experiment {run_id!r} not found.")
    return {
        "experiment_id": run_id,
        "scenario_id": data["scenario_id"],
        "candidates": data["candidates"],
        "best_feasible_candidate": data["best_feasible_candidate"],
    }


@router.get("/api/quantum/runs/{run_id}/validation")
def api_get_quantum_validation(run_id: str) -> dict[str, Any]:
    data = get_quantum_experiment(run_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Quantum experiment {run_id!r} not found.")
    return {
        "experiment_id": run_id,
        "scenario_id": data["scenario_id"],
        "source_selected": data["source_selected"],
        "fallback_used": data["fallback_used"],
        "fallback_reason": data["fallback_reason"],
        "milp_reference": data["milp_reference"],
        "comparison_metrics": data["comparison_metrics"],
        "best_feasible_candidate": data["best_feasible_candidate"],
    }


@router.get("/api/quantum/benchmarks")
def api_get_quantum_benchmarks() -> dict[str, Any]:
    q_cfg = load_quantum_config()
    path = q_cfg.project_root / "reports" / "quantum" / "quantum_benchmark_results.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Benchmark artifact not generated yet.")
    return json.loads(path.read_text(encoding="utf-8"))
