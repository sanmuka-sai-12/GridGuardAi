"""End-to-end Hybrid Quantum-Classical optimization workflow with MILP baseline & fallback (Q8)."""

from __future__ import annotations

import uuid
from typing import Any

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.network import load_simbench_network
from digital_twin.optimization import solve_milp_dispatch
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window
from digital_twin.services.persistence_service import get_scenario
from digital_twin.core.models import ForecastWindow, NetworkModel, ScenarioDefinition
from digital_twin.validation import validate_dispatch_schedule
from quantum.core.config_loader import QuantumConfig, load_quantum_config
from quantum.core.exceptions import QAOAExecutionError, QuantumOptimizationError
from quantum.core.models import DecodedCandidate, QAOAExecutionResult, QuantumExperimentRecord
from quantum.decoders import extract_top_candidates
from quantum.ising import qubo_to_ising
from quantum.qaoa import run_qaoa_optimization
from quantum.qubo import build_recovery_qubo, solve_qubo_exact, solve_qubo_simulated_annealing
from quantum.services.persistence_service import persist_quantum_experiment
from quantum.validation import validate_quantum_candidate


def _resolve_scenario(scenario_id: str, subnet: str, dt_cfg: DTConfig) -> ScenarioDefinition:
    builtins = get_builtin_scenarios(subnet, dt_cfg)
    if scenario_id in builtins:
        return builtins[scenario_id]
    db_row = get_scenario(scenario_id)
    if db_row is not None:
        p = dict(db_row["parameters"])
        return ScenarioDefinition(**p)
    raise QuantumOptimizationError(f"Unknown scenario_id={scenario_id!r}.")


def _safe_approx_gap_pct(candidate_val: float | None, ref_val: float | None) -> float | None:
    if candidate_val is None or ref_val is None:
        return None
    denom = abs(float(ref_val))
    if denom < 1e-6:
        return 0.0 if abs(candidate_val - ref_val) < 1e-6 else None
    return round(((float(candidate_val) - float(ref_val)) / denom) * 100.0, 4)


def run_hybrid_quantum_optimization(
    *,
    scenario_id: str = "demand_spike",
    problem_id: str = "discrete_recovery_v1",
    subnet: str = "LV1.101",
    asset_mode: str = "simbench_lv1_hybrid_india_wind",
    reps: int = 2,
    shots: int = 1024,
    simulator_name: str = "aer_qasm_simulator",
    optimizer_name: str = "COBYLA",
    max_evals: int = 80,
    seed: int = 42,
    max_candidates_to_validate: int = 10,
    require_critical_served: bool = True,
    persist: bool = True,
    dt_cfg: DTConfig | None = None,
    q_cfg: QuantumConfig | None = None,
    base_network: NetworkModel | None = None,
    base_forecast: ForecastWindow | None = None,
    simulate_qaoa_failure: bool = False,
) -> dict[str, Any]:
    """Execute complete ML -> Digital Twin -> Scenario -> MILP -> QUBO -> Ising -> QAOA -> AC Validation flow (Q8)."""
    dt_cfg = dt_cfg or load_dt_config()
    q_cfg = q_cfg or load_quantum_config()
    exp_id = f"qexp-{scenario_id}-{uuid.uuid4().hex[:8]}"

    # Steps 1-3: Load scenario, verified ML forecasts, and SimBench Digital Twin network
    scenario = _resolve_scenario(scenario_id, subnet, dt_cfg)
    if base_network is not None and base_forecast is not None:
        base_net = base_network
        base_fc = base_forecast
    else:
        base_net = load_simbench_network(subnet, asset_mode=asset_mode, cfg=dt_cfg)
        base_fc = generate_ml_forecast_window(base_net, horizon_hours=24, cfg=dt_cfg)
        base_net = load_simbench_network(
            subnet,
            asset_mode=asset_mode,
            soh_health_factor=base_fc.battery_soh_pct / 100.0,
            cfg=dt_cfg,
        )
    sc_net, sc_fc, _ = apply_scenario_to_inputs(base_net, base_fc, scenario)

    # Step 4-5: Classical MILP reference solution (trusted baseline!)
    milp_mode = "emergency_resilience" if scenario_id in ("multi_disturbance", "demand_spike", "diesel_unavailable") else "baseline_economic"
    milp_res = solve_milp_dispatch(
        sc_net,
        sc_fc,
        mode=milp_mode,
        critical_load_share=scenario.critical_load_share,
        outage_lines=scenario.outage_lines,
        cfg=dt_cfg,
    )
    milp_val = validate_dispatch_schedule(sc_net, sc_fc, milp_res, outage_lines=scenario.outage_lines, cfg=dt_cfg)
    milp_ref = {
        "mode": milp_mode,
        "solver": milp_res.solver_name,
        "termination": milp_res.termination_condition,
        "is_optimal": milp_res.is_optimal,
        "objective_value": milp_res.objective_value,
        "solve_time_seconds": milp_res.solve_time_seconds,
        "grid_feasible": milp_val.grid_feasible,
        "validation_status": milp_val.validation_status,
        "max_trafo_pct": round(milp_val.max_trafo_loading_pct, 3),
        "min_v_pu": round(milp_val.min_bus_voltage_pu, 5),
        "unserved_kwh": round(milp_val.unserved_energy_kwh, 4),
        "critical_served_pct": round(milp_val.critical_load_served_pct, 2),
    }

    # Step 6: Build QUBO & run classical QUBO baselines (Exact Enumeration + Simulated Annealing)
    qubo = build_recovery_qubo(sc_net, sc_fc, scenario, problem_id=problem_id, cfg=q_cfg)
    exact_qubo = solve_qubo_exact(qubo)
    sa_qubo = solve_qubo_simulated_annealing(qubo, seed=seed)

    # Step 7: Convert QUBO -> Ising Hamiltonian
    ising = qubo_to_ising(qubo)

    # Steps 8-12: QAOA circuit construction, simulation, bitstring decoding & classical AC feasibility checks
    fallback_used = False
    fallback_reason: str | None = None
    candidates: list[DecodedCandidate] = []
    qaoa_res: QAOAExecutionResult

    try:
        if simulate_qaoa_failure:
            raise QAOAExecutionError("Simulated QAOA provider/circuit failure test hook.")
        qaoa_res = run_qaoa_optimization(
            ising,
            reps=reps,
            shots=shots,
            simulator_name=simulator_name,
            optimizer_name=optimizer_name,
            max_evals=max_evals,
            seed=seed,
            cfg=q_cfg,
        )
        raw_candidates = extract_top_candidates(
            qubo, qaoa_res.measurement_counts, max_candidates=max_candidates_to_validate
        )
        for cand in raw_candidates:
            candidates.append(
                validate_quantum_candidate(
                    sc_net,
                    sc_fc,
                    scenario,
                    qubo,
                    cand,
                    require_critical_served=require_critical_served,
                    cfg=dt_cfg,
                )
            )
    except (QAOAExecutionError, QuantumOptimizationError) as exc:
        fallback_used = True
        fallback_reason = f"qaoa_execution_error:{exc}"
        qaoa_res = QAOAExecutionResult(
            problem_id=problem_id,
            scenario_id=scenario_id,
            num_qubits=qubo.num_variables,
            reps=reps,
            simulator_name=simulator_name,
            backend_type="error_fallback",
            optimizer_name=optimizer_name,
            shots=shots,
            seed=seed,
            initial_params=[],
            optimized_params=[],
            objective_evals=0,
            converged=False,
            optimizer_status=f"FAILED:{exc}",
            runtime_seconds=0.0,
            circuit_depth=0,
            gate_counts={},
            expected_ising_energy=float("inf"),
            best_bitstring="",
            best_qubo_energy=float("inf"),
            measurement_counts={},
            hardware_metadata={"is_real_quantum_hardware": False, "error": str(exc)},
        )

    feasible_pool = [c for c in candidates if c.grid_feasible]
    feasible_pool.sort(key=lambda c: (c.true_operating_cost if c.true_operating_cost is not None else float("inf")))
    best_feasible: DecodedCandidate | None = feasible_pool[0] if feasible_pool else None

    if best_feasible is not None and not fallback_used:
        source_selected = "qaoa_validated_feasible"
    elif milp_val.grid_feasible:
        source_selected = "classical_milp_fallback"
        fallback_used = True
        if fallback_reason is None:
            fallback_reason = "no_qaoa_candidate_passed_classical_ac_validation"
    else:
        source_selected = "infeasible_all"
        fallback_used = True
        if fallback_reason is None:
            fallback_reason = "neither_qaoa_nor_milp_grid_feasible_under_outage"

    # Fair objective & approximation-gap calculations (never comparing raw QUBO energy directly to MILP!)
    qubo_exact_energy = exact_qubo.best_qubo_total_energy
    qubo_best_sampled_energy = qaoa_res.best_qubo_energy if candidates else None
    qubo_energy_gap = _safe_approx_gap_pct(qubo_best_sampled_energy, qubo_exact_energy)

    best_ac_cost = best_feasible.true_operating_cost if best_feasible else None
    milp_cost = milp_ref["objective_value"] if milp_val.grid_feasible else None
    ac_cost_gap = _safe_approx_gap_pct(best_ac_cost, milp_cost)

    feas_rate = round((len(feasible_pool) / max(len(candidates), 1)) * 100.0, 2) if candidates else 0.0
    violation_rate = round(100.0 - feas_rate, 2) if candidates else 100.0

    record = QuantumExperimentRecord(
        experiment_id=exp_id,
        scenario_id=scenario_id,
        problem_id=problem_id,
        num_qubits=qubo.num_variables,
        source_selected=source_selected,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        milp_reference=milp_ref,
        classical_qubo={
            "exact_enumeration": exact_qubo.to_dict(),
            "simulated_annealing": sa_qubo.to_dict(),
        },
        qaoa_result=qaoa_res.to_dict(),
        candidates=[c.to_dict() for c in candidates],
        best_feasible_candidate=best_feasible.to_dict() if best_feasible else None,
        comparison_metrics={
            "candidates_evaluated": len(candidates),
            "feasible_candidates_count": len(feasible_pool),
            "feasible_candidate_rate_pct": feas_rate,
            "constraint_violation_rate_pct": violation_rate,
            "qubo_energy_approx_gap_pct": qubo_energy_gap,
            "ac_cost_approx_gap_pct": ac_cost_gap,
            "exact_qubo_matched_by_qaoa": bool(candidates and any(c.bitstring == exact_qubo.best_bitstring for c in candidates)),
            "milp_vs_hybrid_note": (
                "MILP optimizes full 24h continuous+binary schedule; Hybrid evaluates QAOA top-K binary decisions "
                "through continuous dispatch and 24h AC Newton-Raphson validation."
            ),
        },
        metadata={
            "qubo": qubo.to_dict(),
            "ising": ising.to_dict(),
            "ml_provenance": sc_fc.ml_provenance,
            "decision_support_notice": "Simulation and discrete recovery decision-support only; zero live grid control.",
        },
    )
    payload = record.to_dict()
    if persist:
        persist_quantum_experiment(payload, scenario=scenario)
    return payload
