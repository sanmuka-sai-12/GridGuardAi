"""Reproducible Classical MILP vs. Exact QUBO vs. Simulated Annealing vs. QAOA Benchmarks (Q6 & Q9)."""

from __future__ import annotations

import json
import os
from typing import Any

import psutil

from digital_twin.core.config_loader import load_dt_config
from digital_twin.network import load_simbench_network
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window
from quantum.core.config_loader import load_quantum_config
from quantum.ising import qubo_to_ising, verify_qubo_ising_equivalence
from quantum.qaoa import run_qaoa_optimization
from quantum.qubo import build_recovery_qubo, run_penalty_sensitivity, solve_qubo_exact
from quantum.services.hybrid_optimizer import run_hybrid_quantum_optimization

BENCHMARK_SCENARIOS: tuple[str, ...] = (
    "solar_collapse",
    "wind_failure",
    "demand_spike",
    "battery_failure",
    "line_outage",
    "multi_disturbance",
)


def run_quantum_classical_benchmarks(*, persist_experiments: bool = True) -> dict[str, Any]:
    """Execute complete Q4/Q5/Q6/Q9 reproducible experiments and store JSON artifact."""
    dt_cfg = load_dt_config()
    q_cfg = load_quantum_config()

    base_net = load_simbench_network("LV1.101", asset_mode="simbench_lv1_hybrid_india_wind", cfg=dt_cfg)
    base_fc = generate_ml_forecast_window(base_net, horizon_hours=24, cfg=dt_cfg)
    base_net = load_simbench_network(
        "LV1.101",
        asset_mode="simbench_lv1_hybrid_india_wind",
        soh_health_factor=base_fc.battery_soh_pct / 100.0,
        cfg=dt_cfg,
    )
    scenarios = get_builtin_scenarios("LV1.101", dt_cfg)

    # 1. Six-scenario Hybrid vs MILP vs Classical QUBO comparison (seed=42, reps=2, shots=1024)
    proc = psutil.Process(os.getpid())
    scenario_rows: list[dict[str, Any]] = []
    for sc_id in BENCHMARK_SCENARIOS:
        rss_before = proc.memory_info().rss
        exp = run_hybrid_quantum_optimization(
            scenario_id=sc_id,
            problem_id="discrete_recovery_v1",
            reps=2,
            shots=1024,
            optimizer_name="COBYLA",
            max_evals=80,
            seed=42,
            persist=persist_experiments,
            dt_cfg=dt_cfg,
            q_cfg=q_cfg,
            base_network=base_net,
            base_forecast=base_fc,
        )
        rss_after = proc.memory_info().rss

        best_c = exp["best_feasible_candidate"]
        milp = exp["milp_reference"]
        ex_q = exp["classical_qubo"]["exact_enumeration"]
        sa_q = exp["classical_qubo"]["simulated_annealing"]
        qaoa = exp["qaoa_result"]
        comp = exp["comparison_metrics"]

        scenario_rows.append({
            "scenario_id": sc_id,
            "num_qubits": exp["num_qubits"],
            "source_selected": exp["source_selected"],
            "fallback_used": exp["fallback_used"],
            "fallback_reason": exp["fallback_reason"],
            "milp_feasible": milp["grid_feasible"],
            "milp_cost": milp["objective_value"],
            "milp_runtime_s": milp["solve_time_seconds"],
            "exact_qubo_bits": ex_q["best_bitstring"],
            "exact_qubo_total_energy": ex_q["best_qubo_total_energy"],
            "exact_qubo_runtime_s": ex_q["runtime_seconds"],
            "sa_qubo_bits": sa_q["best_bitstring"],
            "sa_qubo_total_energy": sa_q["best_qubo_total_energy"],
            "sa_qubo_runtime_s": sa_q["runtime_seconds"],
            "qaoa_best_bits": qaoa["best_bitstring"],
            "qaoa_best_qubo_energy": qaoa["best_qubo_energy"],
            "qaoa_expected_energy": qaoa["expected_ising_energy"],
            "qaoa_runtime_s": qaoa["runtime_seconds"],
            "qaoa_depth": qaoa["circuit_depth"],
            "qaoa_evals": qaoa["objective_evals"],
            "qaoa_converged": qaoa["converged"],
            "hybrid_feasible_bits": best_c["bitstring"] if best_c else None,
            "hybrid_feasible_cost": best_c["true_operating_cost"] if best_c else None,
            "hybrid_max_trafo_pct": best_c["max_trafo_pct"] if best_c else None,
            "feasible_candidate_rate_pct": comp["feasible_candidate_rate_pct"],
            "constraint_violation_rate_pct": comp["constraint_violation_rate_pct"],
            "qubo_energy_approx_gap_pct": comp["qubo_energy_approx_gap_pct"],
            "ac_cost_approx_gap_pct": comp["ac_cost_approx_gap_pct"],
            "process_rss_mb": round(rss_after / (1024.0 * 1024.0), 2),
            "rss_delta_mb": round(max(0, rss_after - rss_before) / (1024.0 * 1024.0), 3),
        })

    # 2. QAOA depth (p=1,2,3), Shot counts (512, 1024, 2048), Optimizers (COBYLA, Nelder-Mead, SPSA), Simulator (Statevector vs Aer)
    sc_ds = scenarios["demand_spike"]
    sn_ds, sfc_ds, _ = apply_scenario_to_inputs(base_net, base_fc, sc_ds)
    q_ds = build_recovery_qubo(sn_ds, sfc_ds, sc_ds, problem_id="discrete_recovery_v1", cfg=q_cfg)
    exact_ds = solve_qubo_exact(q_ds)
    ising_ds = qubo_to_ising(q_ds)
    eq_ds = verify_qubo_ising_equivalence(q_ds, ising_ds)

    depth_shot_sweep: list[dict[str, Any]] = []
    for reps in (1, 2, 3):
        for shots in (512, 1024, 2048):
            r = run_qaoa_optimization(ising_ds, reps=reps, shots=shots, simulator_name="aer_qasm_simulator", optimizer_name="COBYLA", max_evals=80, seed=42, cfg=q_cfg)
            gap = ((r.best_qubo_energy - exact_ds.best_qubo_total_energy) / max(abs(exact_ds.best_qubo_total_energy), 1.0)) * 100.0
            depth_shot_sweep.append({
                "reps": reps,
                "shots": shots,
                "simulator": "aer_qasm_simulator",
                "optimizer": "COBYLA",
                "depth": r.circuit_depth,
                "evals": r.objective_evals,
                "converged": r.converged,
                "runtime_s": r.runtime_seconds,
                "best_bitstring": r.best_bitstring,
                "best_energy": r.best_qubo_energy,
                "expected_energy": r.expected_ising_energy,
                "qubo_gap_pct": round(gap, 4),
            })

    # Statevector exact simulator vs optimizer comparison
    optimizer_sweep: list[dict[str, Any]] = []
    for sim_name in ("statevector", "aer_qasm_simulator"):
        for opt_name in ("COBYLA", "Nelder-Mead", "SPSA"):
            r = run_qaoa_optimization(ising_ds, reps=2, shots=1024, simulator_name=sim_name, optimizer_name=opt_name, max_evals=80, seed=42, cfg=q_cfg)
            gap = ((r.best_qubo_energy - exact_ds.best_qubo_total_energy) / max(abs(exact_ds.best_qubo_total_energy), 1.0)) * 100.0
            optimizer_sweep.append({
                "simulator": sim_name,
                "optimizer": opt_name,
                "evals": r.objective_evals,
                "converged": r.converged,
                "status": r.optimizer_status,
                "runtime_s": r.runtime_seconds,
                "best_bitstring": r.best_bitstring,
                "best_energy": r.best_qubo_energy,
                "expected_energy": r.expected_ising_energy,
                "qubo_gap_pct": round(gap, 4),
            })

    # 3. Qubit Scaling Experiment (6 -> 8 -> 10 -> 12 qubits) measuring runtime, depth & memory
    scaling_rows: list[dict[str, Any]] = []
    for prob_id in ("discrete_recovery_v1", "discrete_recovery_8q", "discrete_recovery_10q", "discrete_recovery_12q"):
        rss_before = proc.memory_info().rss
        q_s = build_recovery_qubo(sn_ds, sfc_ds, sc_ds, problem_id=prob_id, cfg=q_cfg)
        ex_s = solve_qubo_exact(q_s)
        is_s = qubo_to_ising(q_s)
        r_s = run_qaoa_optimization(is_s, reps=2, shots=1024, simulator_name="aer_qasm_simulator", optimizer_name="COBYLA", max_evals=60, seed=42, cfg=q_cfg)
        rss_after = proc.memory_info().rss
        gap_s = ((r_s.best_qubo_energy - ex_s.best_qubo_total_energy) / max(abs(ex_s.best_qubo_total_energy), 1.0)) * 100.0
        scaling_rows.append({
            "problem_id": prob_id,
            "num_qubits": q_s.num_variables,
            "hilbert_states": 1 << q_s.num_variables,
            "circuit_depth": r_s.circuit_depth,
            "exact_energy": ex_s.best_qubo_total_energy,
            "exact_runtime_s": ex_s.runtime_seconds,
            "qaoa_best_energy": r_s.best_qubo_energy,
            "qaoa_runtime_s": r_s.runtime_seconds,
            "qubo_gap_pct": round(gap_s, 4),
            "process_rss_mb": round(rss_after / (1024.0 * 1024.0), 2),
        })

    # 4. Penalty Sensitivity Experiment (Q3)
    sensitivity_rows = run_penalty_sensitivity(sn_ds, sfc_ds, sc_ds, cfg=q_cfg)

    payload = {
        "project_version": q_cfg.project_version,
        "framework": "qiskit==2.6.3 + qiskit_aer==0.18.4",
        "demand_spike_ising_equivalence": eq_ds,
        "demand_spike_penalty_sensitivity": sensitivity_rows,
        "scenario_benchmarks": scenario_rows,
        "depth_and_shot_sweep": depth_shot_sweep,
        "simulator_and_optimizer_sweep": optimizer_sweep,
        "qubit_scaling_sweep": scaling_rows,
    }

    out_dir = dt_cfg.project_root / "reports" / "quantum"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "quantum_benchmark_results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    summary = run_quantum_classical_benchmarks(persist_experiments=False)
    print(json.dumps({
        "scenarios": len(summary["scenario_benchmarks"]),
        "depth_shot_runs": len(summary["depth_and_shot_sweep"]),
        "scaling_runs": len(summary["qubit_scaling_sweep"]),
    }, indent=2))
