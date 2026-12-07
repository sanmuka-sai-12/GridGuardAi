"""Q12 Tests: QAOA circuits, AerSimulator/Statevector execution, COBYLA/SPSA, reproducibility, and error bounds."""

from __future__ import annotations

import pytest

from quantum.circuits import build_qaoa_ansatz, qiskit_bitstring_to_canonical
from quantum.core.exceptions import QAOAExecutionError
from quantum.ising import qubo_to_ising
from quantum.qaoa import run_qaoa_optimization
from quantum.qubo import build_recovery_qubo, solve_qubo_exact


def test_qaoa_circuit_depth_bitstring_ordering_and_reproducibility(demand_spike_inputs, q_cfg):
    sn, sfc, sc = demand_spike_inputs
    q = build_recovery_qubo(sn, sfc, sc, problem_id="discrete_recovery_v1", cfg=q_cfg)
    exact = solve_qubo_exact(q)
    ising = qubo_to_ising(q)

    # Verify circuit depth increases strictly with reps
    b1 = build_qaoa_ansatz(ising, reps=1)
    b3 = build_qaoa_ansatz(ising, reps=3)
    assert b3.circuit.depth() > b1.circuit.depth()
    assert qiskit_bitstring_to_canonical("100000") == "000001"

    r_a = run_qaoa_optimization(ising, reps=2, shots=1024, simulator_name="aer_qasm_simulator", optimizer_name="COBYLA", max_evals=60, seed=42, cfg=q_cfg)
    r_b = run_qaoa_optimization(ising, reps=2, shots=1024, simulator_name="aer_qasm_simulator", optimizer_name="COBYLA", max_evals=60, seed=42, cfg=q_cfg)
    assert r_a.best_bitstring == r_b.best_bitstring
    assert r_a.measurement_counts == r_b.measurement_counts
    assert sum(r_a.measurement_counts.values()) == 1024
    assert abs(r_a.best_qubo_energy - exact.best_qubo_total_energy) < 1e-3

    # Statevector & SPSA mode check
    r_sv = run_qaoa_optimization(ising, reps=1, shots=512, simulator_name="statevector", optimizer_name="SPSA", max_evals=30, seed=42, cfg=q_cfg)
    assert r_sv.backend_type == "statevector"
    assert r_sv.objective_evals > 10


def test_qaoa_error_handling_guards(demand_spike_inputs, q_cfg):
    sn, sfc, sc = demand_spike_inputs
    q = build_recovery_qubo(sn, sfc, sc, problem_id="discrete_recovery_v1", cfg=q_cfg)
    ising = qubo_to_ising(q)

    with pytest.raises(QAOAExecutionError):
        run_qaoa_optimization(ising, simulator_name="nonexistent_sim", cfg=q_cfg)
    with pytest.raises(QAOAExecutionError):
        run_qaoa_optimization(ising, optimizer_name="NONEXISTENT_OPT", cfg=q_cfg)
    with pytest.raises(QAOAExecutionError):
        build_qaoa_ansatz(ising, reps=0)
