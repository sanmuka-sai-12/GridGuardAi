"""PostgreSQL persistence for quantum QUBO/Ising/QAOA experiments & validation results (Q11)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from data_platform.db.models import Base, ScenarioRecord
from data_platform.db.session import get_session_factory, is_postgres_available
from digital_twin.core.models import ScenarioDefinition


class QuantumExperimentDB(Base):
    """Structured PostgreSQL persistence model in ``gridguard.quantum_experiments`` (zero credentials stored)."""

    __tablename__ = "quantum_experiments"
    __table_args__ = {"schema": "gridguard"}

    experiment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    scenario_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("gridguard.scenarios.scenario_id"), nullable=False
    )
    problem_id: Mapped[str] = mapped_column(String(64), nullable=False)
    num_qubits: Mapped[int] = mapped_column(Integer, nullable=False)
    qaoa_reps: Mapped[int] = mapped_column(Integer, nullable=False)
    backend_name: Mapped[str] = mapped_column(String(64), nullable=False)
    optimizer_name: Mapped[str] = mapped_column(String(32), nullable=False)
    shots: Mapped[int] = mapped_column(Integer, nullable=False)
    source_selected: Mapped[str] = mapped_column(String(64), nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    best_bitstring: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    best_feasible_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    milp_reference_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    approximation_gap_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    runtime_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


_MEMORY_EXPERIMENTS: dict[str, dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def persist_quantum_experiment(
    experiment_record: dict[str, Any],
    *,
    scenario: ScenarioDefinition | None = None,
    use_db: bool = True,
) -> dict[str, Any]:
    """Persist full QuantumExperimentRecord JSON cleanly into ``gridguard.quantum_experiments`` (zero secrets)."""
    exp_id = str(experiment_record["experiment_id"])
    qaoa = experiment_record["qaoa_result"]
    best_c = experiment_record.get("best_feasible_candidate")
    milp_ref = experiment_record.get("milp_reference", {})
    comp = experiment_record.get("comparison_metrics", {})

    row_dict = {
        "experiment_id": exp_id,
        "scenario_id": str(experiment_record["scenario_id"]),
        "problem_id": str(experiment_record["problem_id"]),
        "num_qubits": int(experiment_record["num_qubits"]),
        "qaoa_reps": int(qaoa.get("reps", 0)),
        "backend_name": str(qaoa.get("simulator_name", "unknown")),
        "optimizer_name": str(qaoa.get("optimizer_name", "unknown")),
        "shots": int(qaoa.get("shots", 0)),
        "source_selected": str(experiment_record["source_selected"]),
        "fallback_used": bool(experiment_record["fallback_used"]),
        "best_bitstring": str(best_c["bitstring"]) if best_c else str(qaoa.get("best_bitstring", "")),
        "best_feasible_cost": best_c.get("true_operating_cost") if best_c else None,
        "milp_reference_cost": milp_ref.get("objective_value"),
        "approximation_gap_pct": comp.get("ac_cost_approx_gap_pct"),
        "runtime_seconds": float(qaoa.get("runtime_seconds", 0.0)),
        "payload_json": experiment_record,
        "created_at": _utc_now(),
    }
    _MEMORY_EXPERIMENTS[exp_id] = row_dict

    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                sc_id = row_dict["scenario_id"]
                if sess.get(ScenarioRecord, sc_id) is None:
                    sc_params = scenario.to_dict() if scenario is not None else {"scenario_id": sc_id}
                    sess.add(
                        ScenarioRecord(
                            scenario_id=sc_id,
                            scenario_type=scenario.scenario_type if scenario else "quantum_probe",
                            network_name=f"SimBench_{scenario.subnet if scenario else 'LV1.101'}",
                            parameters_json=sc_params,
                            created_at=row_dict["created_at"],
                        )
                    )
                    sess.flush()
                sess.merge(QuantumExperimentDB(**row_dict))
                sess.commit()
        except SQLAlchemyError:
            pass
    return row_dict


def list_quantum_experiments(*, limit: int = 50, use_db: bool = True) -> list[dict[str, Any]]:
    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rows = (
                    sess.execute(
                        select(QuantumExperimentDB).order_by(QuantumExperimentDB.created_at.desc()).limit(limit)
                    )
                    .scalars()
                    .all()
                )
                return [
                    {
                        "experiment_id": r.experiment_id,
                        "scenario_id": r.scenario_id,
                        "problem_id": r.problem_id,
                        "num_qubits": r.num_qubits,
                        "qaoa_reps": r.qaoa_reps,
                        "backend_name": r.backend_name,
                        "optimizer_name": r.optimizer_name,
                        "shots": r.shots,
                        "source_selected": r.source_selected,
                        "fallback_used": r.fallback_used,
                        "best_bitstring": r.best_bitstring,
                        "best_feasible_cost": r.best_feasible_cost,
                        "milp_reference_cost": r.milp_reference_cost,
                        "approximation_gap_pct": r.approximation_gap_pct,
                        "runtime_seconds": r.runtime_seconds,
                        "created_at": r.created_at,
                    }
                    for r in rows
                ]
        except SQLAlchemyError:
            pass
    return list(reversed(list(_MEMORY_EXPERIMENTS.values())))[:limit]


def get_quantum_experiment(experiment_id: str, *, use_db: bool = True) -> dict[str, Any] | None:
    if use_db and is_postgres_available():
        try:
            with get_session_factory()() as sess:
                r = sess.get(QuantumExperimentDB, experiment_id)
                if r is not None:
                    return r.payload_json
        except SQLAlchemyError:
            pass
    row = _MEMORY_EXPERIMENTS.get(experiment_id)
    return row["payload_json"] if row else None
