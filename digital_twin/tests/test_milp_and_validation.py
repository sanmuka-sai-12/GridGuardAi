"""DT-9 Tests: MILP optimization constraints, 6 modes, infeasibility/solver handling, and AC PF validation."""

from __future__ import annotations

import pytest

from digital_twin.core.exceptions import OptimizationInfeasibleError, SolverFailureError
from digital_twin.optimization import (
    VALID_OPTIMIZATION_MODES,
    run_no_optimization_baseline,
    run_rule_based_baseline,
    solve_milp_dispatch,
)
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.validation import validate_dispatch_schedule


def test_milp_all_6_modes_satisfy_physics_and_ac_pf(lv1_network, lv1_forecast, dt_cfg):
    for mode in VALID_OPTIMIZATION_MODES:
        res = solve_milp_dispatch(lv1_network, lv1_forecast, mode=mode, cfg=dt_cfg)
        assert res.is_optimal is True
        assert res.is_feasible is True
        val = validate_dispatch_schedule(lv1_network, lv1_forecast, res, cfg=dt_cfg)
        assert val.algebraic_checks_passed is True
        assert val.max_power_balance_error_kw <= 1e-2
        assert val.max_soc_conservation_error_kwh <= 1e-2
        assert val.simultaneous_bess_violations == 0
        assert val.simultaneous_grid_violations == 0
        assert val.power_flow_all_converged is True
        assert val.grid_feasible is True


def test_milp_beats_no_opt_and_is_reproducible(lv1_network, lv1_forecast, dt_cfg):
    no_opt = run_no_optimization_baseline(lv1_network, lv1_forecast, cfg=dt_cfg)
    rule_b = run_rule_based_baseline(lv1_network, lv1_forecast, cfg=dt_cfg)
    milp1 = solve_milp_dispatch(lv1_network, lv1_forecast, mode="baseline_economic", cfg=dt_cfg)
    milp2 = solve_milp_dispatch(lv1_network, lv1_forecast, mode="baseline_economic", cfg=dt_cfg)

    assert milp1.cost_breakdown["true_operating_cost"] < no_opt.cost_breakdown["true_operating_cost"]
    assert milp1.cost_breakdown["true_operating_cost"] < rule_b.cost_breakdown["true_operating_cost"]
    assert milp1.objective_value == pytest.approx(milp2.objective_value, abs=1e-6)


def test_infeasible_blackout_critical_load_raises_and_triggers_fallback(lv1_network, lv1_forecast, dt_cfg):
    scens = get_builtin_scenarios("LV1.101", cfg=dt_cfg)
    b_net, b_fc, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scens["grid_blackout_islanded"])

    with pytest.raises(OptimizationInfeasibleError):
        solve_milp_dispatch(
            b_net, b_fc, mode="critical_load_preservation", raise_on_infeasible=True, cfg=dt_cfg
        )

    fb = solve_milp_dispatch(
        b_net, b_fc, mode="critical_load_preservation", allow_fallback=True, raise_on_infeasible=False, cfg=dt_cfg
    )
    assert fb.fallback_used is True
    assert fb.is_optimal is False
    assert fb.is_feasible is False


def test_unavailable_solver_error_handling(lv1_network, lv1_forecast, dt_cfg):
    from dataclasses import replace

    bad_cfg = replace(dt_cfg, solver_name="nonexistent_solver_xyz")
    with pytest.raises(SolverFailureError):
        solve_milp_dispatch(lv1_network, lv1_forecast, allow_fallback=False, cfg=bad_cfg)


def test_line_outage_detected_by_independent_ac_pf_validator(lv1_network, lv1_forecast, dt_cfg):
    scens = get_builtin_scenarios("LV1.101", cfg=dt_cfg)
    l_net, l_fc, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scens["line_outage"])
    sched = solve_milp_dispatch(l_net, l_fc, outage_lines=scens["line_outage"].outage_lines, cfg=dt_cfg)
    val = validate_dispatch_schedule(l_net, l_fc, sched, outage_lines=scens["line_outage"].outage_lines, cfg=dt_cfg)
    assert val.grid_feasible is False
    assert "LV1.101 Bus 1" in val.islanded_buses
