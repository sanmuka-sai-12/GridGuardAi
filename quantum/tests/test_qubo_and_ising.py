"""Q12 Tests: QUBO formulation, penalty rules, sensitivity, classical QUBO solvers, and Ising equivalence."""

from __future__ import annotations

import numpy as np
import pytest

from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from quantum.core.exceptions import QUBOFormulationError
from quantum.ising import ising_to_qubo_matrix, qubo_to_ising, verify_qubo_ising_equivalence
from quantum.qubo import (
    build_recovery_qubo,
    evaluate_qubo_components,
    run_penalty_sensitivity,
    solve_qubo_exact,
    solve_qubo_simulated_annealing,
)


def test_qubo_symmetry_and_unavailable_asset_and_precedence_penalties(lv1_network, lv1_forecast, dt_cfg, q_cfg):
    sc_bess_fail = get_builtin_scenarios("LV1.101", dt_cfg)["battery_failure"]
    sn, sfc, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, sc_bess_fail)
    q = build_recovery_qubo(sn, sfc, sc_bess_fail, problem_id="discrete_recovery_v1", cfg=q_cfg)

    q_mat = np.asarray(q.q_matrix, dtype=float)
    assert q.num_variables == 6
    assert np.allclose(q_mat, q_mat.T, atol=1e-7)

    # Selecting failed BESS (index 1) MUST be flagged and carry large penalty
    ev_bad_bess = evaluate_qubo_components(q, [0, 1, 1, 1, 1, 0])
    assert ev_bad_bess["is_qubo_constraint_valid"] is False
    assert ev_bad_bess["qubo_penalty_violation"] > 1000.0

    # Restoring non-critical commercial (idx 3) while critical feeder (idx 2) is OFF MUST violate precedence
    ev_bad_prec = evaluate_qubo_components(q, [0, 0, 0, 1, 0, 0])
    assert ev_bad_prec["is_qubo_constraint_valid"] is False
    assert any("Precedence" in r for r in ev_bad_prec["penalty_reasons"])

    with pytest.raises(QUBOFormulationError):
        evaluate_qubo_components(q, [0, 2, 1, 1, 0, 0])  # non-binary rejected


def test_qubo_exact_and_simulated_annealing_and_sensitivity(demand_spike_inputs, q_cfg):
    sn, sfc, sc = demand_spike_inputs
    q = build_recovery_qubo(sn, sfc, sc, problem_id="discrete_recovery_v1", cfg=q_cfg)
    exact = solve_qubo_exact(q)
    sa = solve_qubo_simulated_annealing(q, num_reads=30, sweeps=60, seed=42)

    assert exact.states_evaluated == 64
    assert sa.best_qubo_total_energy >= exact.best_qubo_total_energy - 1e-6
    assert sa.best_qubo_total_energy <= exact.best_qubo_total_energy + 1e-5

    sens = run_penalty_sensitivity(sn, sfc, sc, cfg=q_cfg)
    assert len(sens) == 5
    assert all(row["is_qubo_constraint_valid"] for row in sens if row["penalty_multiplier"] >= 0.5)


def test_ising_conversion_exact_energy_and_reverse_equivalence(demand_spike_inputs, q_cfg):
    sn, sfc, sc = demand_spike_inputs
    for prob_id in ("discrete_recovery_v1", "discrete_recovery_8q"):
        q = build_recovery_qubo(sn, sfc, sc, problem_id=prob_id, cfg=q_cfg)
        ising = qubo_to_ising(q)
        eq = verify_qubo_ising_equivalence(q, ising)
        assert eq["states_checked"] == (1 << q.num_variables)
        assert eq["equivalent"] is True
        assert eq["max_energy_diff"] < 1e-5
        assert eq["max_reverse_q_diff"] < 1e-5

        q_rec, _ = ising_to_qubo_matrix(ising)
        assert np.allclose(q_rec, np.asarray(q.q_matrix, dtype=float), atol=1e-5)
