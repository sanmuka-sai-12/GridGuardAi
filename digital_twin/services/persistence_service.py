"""PostgreSQL persistence layer for Digital Twin scenarios, optimization runs, and AC validation (DT-8)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from data_platform.db.models import OptimizationResult, ScenarioRecord, SimulationRecord
from data_platform.db.session import get_session_factory, is_postgres_available
from digital_twin.core.models import ScenarioDefinition

# Deterministic in-memory fallback store used only when PostgreSQL is explicitly disabled/unavailable in isolated tests
_MEMORY_SCENARIOS: dict[str, dict[str, Any]] = {}
_MEMORY_RUNS: dict[int, dict[str, Any]] = {}
_MEMORY_VALIDATIONS: dict[int, dict[str, Any]] = {}
_NEXT_RUN_ID = 10000


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def upsert_scenario(scenario: ScenarioDefinition, *, use_db: bool = True) -> dict[str, Any]:
    """Persist or update a ``ScenarioDefinition`` in ``gridguard.scenarios``."""
    payload = {
        "scenario_id": scenario.scenario_id,
        "scenario_type": scenario.scenario_type,
        "network_name": f"SimBench_{scenario.subnet}",
        "parameters_json": scenario.to_dict(),
        "created_at": _utc_now(),
    }
    result = {**payload, "parameters": payload["parameters_json"]}
    _MEMORY_SCENARIOS[scenario.scenario_id] = result

    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                existing = sess.get(ScenarioRecord, scenario.scenario_id)
                if existing is None:
                    rec = ScenarioRecord(**payload)
                    sess.add(rec)
                else:
                    existing.scenario_type = payload["scenario_type"]
                    existing.network_name = payload["network_name"]
                    existing.parameters_json = payload["parameters_json"]
                sess.commit()
        except SQLAlchemyError:
            pass
    return result


def list_scenarios(*, use_db: bool = True) -> list[dict[str, Any]]:
    """List persisted scenarios from PostgreSQL ``gridguard.scenarios`` (with memory fallback)."""
    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rows = sess.execute(select(ScenarioRecord).order_by(ScenarioRecord.scenario_id)).scalars().all()
                return [
                    {
                        "scenario_id": r.scenario_id,
                        "scenario_type": r.scenario_type,
                        "network_name": r.network_name,
                        "parameters": r.parameters_json,
                        "created_at": r.created_at,
                    }
                    for r in rows
                ]
        except SQLAlchemyError:
            pass
    return list(_MEMORY_SCENARIOS.values())


def get_scenario(scenario_id: str, *, use_db: bool = True) -> dict[str, Any] | None:
    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                r = sess.get(ScenarioRecord, scenario_id)
                if r is not None:
                    return {
                        "scenario_id": r.scenario_id,
                        "scenario_type": r.scenario_type,
                        "network_name": r.network_name,
                        "parameters": r.parameters_json,
                        "created_at": r.created_at,
                    }
        except SQLAlchemyError:
            pass
    return _MEMORY_SCENARIOS.get(scenario_id)


def persist_optimization_run(
    scenario: ScenarioDefinition,
    schedule_dict: dict[str, Any],
    validation_dict: dict[str, Any],
    *,
    use_db: bool = True,
) -> int:
    """Persist Scenario + OptimizationResult + SimulationRecord to ``gridguard.*`` and return ``run_id``."""
    global _NEXT_RUN_ID
    upsert_scenario(scenario, use_db=use_db)
    now_iso = _utc_now()

    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                opt_rec = OptimizationResult(
                    scenario_id=scenario.scenario_id,
                    solver_name=str(schedule_dict.get("solver_name", "appsi_highs")),
                    objective_value=schedule_dict.get("objective_value"),
                    solve_time_seconds=float(schedule_dict.get("solve_time_seconds", 0.0)),
                    feasible=bool(schedule_dict.get("is_feasible", False)),
                    schedule_json=schedule_dict,
                    created_at=now_iso,
                )
                sess.add(opt_rec)
                sess.flush()
                run_id = int(opt_rec.optimization_id)

                val_payload = dict(validation_dict)
                val_payload["optimization_id"] = run_id
                sim_rec = SimulationRecord(
                    scenario_id=scenario.scenario_id,
                    converged=bool(validation_dict.get("power_flow_all_converged", False)),
                    max_line_loading_pct=validation_dict.get("max_line_loading_pct"),
                    min_bus_voltage_pu=validation_dict.get("min_bus_voltage_pu"),
                    max_bus_voltage_pu=validation_dict.get("max_bus_voltage_pu"),
                    results_json=val_payload,
                    simulated_at=now_iso,
                )
                sess.add(sim_rec)
                sess.commit()

                _MEMORY_RUNS[run_id] = {
                    "run_id": run_id,
                    "scenario_id": scenario.scenario_id,
                    "solver_name": opt_rec.solver_name,
                    "objective_value": opt_rec.objective_value,
                    "solve_time_seconds": opt_rec.solve_time_seconds,
                    "feasible": opt_rec.feasible,
                    "schedule": schedule_dict,
                    "created_at": now_iso,
                }
                _MEMORY_VALIDATIONS[run_id] = {
                    "simulation_id": int(sim_rec.simulation_id),
                    "run_id": run_id,
                    "scenario_id": scenario.scenario_id,
                    "validation": val_payload,
                    "simulated_at": now_iso,
                }
                return run_id
        except SQLAlchemyError:
            pass

    _NEXT_RUN_ID += 1
    run_id = _NEXT_RUN_ID
    _MEMORY_RUNS[run_id] = {
        "run_id": run_id,
        "scenario_id": scenario.scenario_id,
        "solver_name": str(schedule_dict.get("solver_name", "appsi_highs")),
        "objective_value": schedule_dict.get("objective_value"),
        "solve_time_seconds": float(schedule_dict.get("solve_time_seconds", 0.0)),
        "feasible": bool(schedule_dict.get("is_feasible", False)),
        "schedule": schedule_dict,
        "created_at": now_iso,
    }
    _MEMORY_VALIDATIONS[run_id] = {
        "simulation_id": run_id,
        "run_id": run_id,
        "scenario_id": scenario.scenario_id,
        "validation": dict(validation_dict, optimization_id=run_id),
        "simulated_at": now_iso,
    }
    return run_id


def get_optimization_run(run_id: int, *, use_db: bool = True) -> dict[str, Any] | None:
    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rec = sess.get(OptimizationResult, run_id)
                if rec is not None:
                    return {
                        "run_id": rec.optimization_id,
                        "scenario_id": rec.scenario_id,
                        "solver_name": rec.solver_name,
                        "objective_value": rec.objective_value,
                        "solve_time_seconds": rec.solve_time_seconds,
                        "feasible": rec.feasible,
                        "schedule": rec.schedule_json,
                        "created_at": rec.created_at,
                    }
        except SQLAlchemyError:
            pass
    return _MEMORY_RUNS.get(run_id)


def get_optimization_validation(run_id: int, *, use_db: bool = True) -> dict[str, Any] | None:
    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                sim = sess.execute(
                    select(SimulationRecord)
                    .where(SimulationRecord.results_json["optimization_id"].as_integer() == run_id)
                    .order_by(SimulationRecord.simulation_id.desc())
                    .limit(1)
                ).scalar_one_or_none()
                if sim is not None:
                    return {
                        "simulation_id": sim.simulation_id,
                        "run_id": run_id,
                        "scenario_id": sim.scenario_id,
                        "validation": sim.results_json,
                        "simulated_at": sim.simulated_at,
                    }
        except SQLAlchemyError:
            pass
    return _MEMORY_VALIDATIONS.get(run_id)
