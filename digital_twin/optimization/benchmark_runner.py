"""Multi-scenario, multi-mode benchmark runner comparing No-Opt, Rule-Based, and MILP (DT-7)."""

from __future__ import annotations

import json
from typing import Any

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.network import load_simbench_network
from digital_twin.optimization.baselines import run_no_optimization_baseline, run_rule_based_baseline
from digital_twin.optimization.milp_optimizer import VALID_OPTIMIZATION_MODES, solve_milp_dispatch
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window
from digital_twin.validation import validate_dispatch_schedule


def run_dt_benchmarks(
    *,
    subnet: str = "LV1.101",
    asset_mode: str = "simbench_lv1_hybrid_india_wind",
    demand_task: str = "demand_nldc_hourly",
    cfg: DTConfig | None = None,
) -> dict[str, Any]:
    """Run all built-in scenarios comparing No-Opt Baseline, Rule-Based, and MILP + AC PF validation."""
    cfg = cfg or load_dt_config()
    base_net = load_simbench_network(subnet, asset_mode=asset_mode, cfg=cfg)
    base_fc = generate_ml_forecast_window(base_net, horizon_hours=24, demand_task=demand_task, cfg=cfg)
    # Apply verified Battery SOH capacity fade factor cleanly onto network storage
    base_net = load_simbench_network(
        subnet,
        asset_mode=asset_mode,
        soh_health_factor=base_fc.battery_soh_pct / 100.0,
        cfg=cfg,
    )

    scenarios = get_builtin_scenarios(subnet, cfg=cfg)
    scenario_rows: list[dict[str, Any]] = []

    for sc_id, sc in scenarios.items():
        s_net, s_fc, _ = apply_scenario_to_inputs(base_net, base_fc, sc)
        strategies: list[dict[str, Any]] = []

        # 1. No-optimization baseline
        res_no = run_no_optimization_baseline(s_net, s_fc, critical_load_share=sc.critical_load_share, cfg=cfg)
        val_no = validate_dispatch_schedule(s_net, s_fc, res_no, outage_lines=sc.outage_lines, cfg=cfg)
        strategies.append(_pack_row("no_optimization", res_no, val_no))

        # 2. Rule-based EMS
        res_rb = run_rule_based_baseline(s_net, s_fc, critical_load_share=sc.critical_load_share, cfg=cfg)
        val_rb = validate_dispatch_schedule(s_net, s_fc, res_rb, outage_lines=sc.outage_lines, cfg=cfg)
        strategies.append(_pack_row("rule_based", res_rb, val_rb))

        # 3. MILP baseline_economic + mode-appropriate resilience solve on compound scenarios
        milp_mode = "emergency_resilience" if sc_id in ("multi_disturbance", "demand_spike", "diesel_unavailable") else "baseline_economic"
        res_milp = solve_milp_dispatch(
            s_net, s_fc, mode=milp_mode, critical_load_share=sc.critical_load_share, outage_lines=sc.outage_lines, cfg=cfg
        )
        val_milp = validate_dispatch_schedule(s_net, s_fc, res_milp, outage_lines=sc.outage_lines, cfg=cfg)
        strategies.append(_pack_row(f"milp:{milp_mode}", res_milp, val_milp))

        scenario_rows.append({
            "scenario_id": sc_id,
            "scenario_type": sc.scenario_type,
            "description": sc.description,
            "strategies": strategies,
        })

    # 6-Mode sweep on baseline_normal + strict infeasibility test on grid_blackout_islanded
    mode_sweep: list[dict[str, Any]] = []
    for mode in VALID_OPTIMIZATION_MODES:
        res_m = solve_milp_dispatch(base_net, base_fc, mode=mode, cfg=cfg)
        val_m = validate_dispatch_schedule(base_net, base_fc, res_m, cfg=cfg)
        mode_sweep.append(_pack_row(mode, res_m, val_m))

    blackout_net, blackout_fc, _ = apply_scenario_to_inputs(base_net, base_fc, scenarios["grid_blackout_islanded"])
    infeas_strict = solve_milp_dispatch(
        blackout_net,
        blackout_fc,
        mode="critical_load_preservation",
        allow_fallback=False,
        raise_on_infeasible=False,
        cfg=cfg,
    )

    out_dir = cfg.project_root / "reports" / "digital_twin"
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "subnet": subnet,
        "asset_mode": asset_mode,
        "network_summary": base_net.to_summary_dict(),
        "ml_provenance": base_fc.ml_provenance,
        "scenario_benchmarks": scenario_rows,
        "baseline_6_mode_sweep": mode_sweep,
        "infeasibility_probe": {
            "scenario_id": "grid_blackout_islanded",
            "mode": "critical_load_preservation",
            "termination_condition": infeas_strict.termination_condition,
            "is_feasible": infeas_strict.is_feasible,
            "is_optimal": infeas_strict.is_optimal,
        },
    }
    (out_dir / "dt_benchmark_results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def _pack_row(label: str, res, val) -> dict[str, Any]:
    return {
        "strategy": label,
        "solver": res.solver_name,
        "termination": res.termination_condition,
        "fallback_used": res.fallback_used,
        "solve_time_s": res.solve_time_seconds,
        "true_operating_cost": res.cost_breakdown.get("true_operating_cost"),
        "diesel_kwh": res.kpis.get("diesel_energy_kwh"),
        "renewable_util_pct": res.kpis.get("renewable_utilization_pct"),
        "renewable_curtailment_kwh": res.kpis.get("renewable_curtailment_kwh"),
        "bess_throughput_kwh": res.kpis.get("bess_throughput_kwh"),
        "unserved_kwh": res.kpis.get("unserved_energy_kwh"),
        "critical_served_pct": res.kpis.get("critical_load_served_pct"),
        "validation_status": val.validation_status,
        "grid_feasible": val.grid_feasible,
        "min_v_pu": val.min_bus_voltage_pu,
        "max_v_pu": val.max_bus_voltage_pu,
        "max_line_pct": val.max_line_loading_pct,
        "max_trafo_pct": val.max_trafo_loading_pct,
        "ac_losses_kwh": val.total_ac_losses_kwh,
        "failure_reasons": val.failure_reasons,
    }


if __name__ == "__main__":
    out = run_dt_benchmarks()
    print("=== 6-Mode Baseline Sweep ===")
    for r in out["baseline_6_mode_sweep"]:
        print(f"  {r['strategy']:26s} cost={r['true_operating_cost']:7.2f} dies={r['diesel_kwh']:6.1f} bess={r['bess_throughput_kwh']:6.1f} ren%={r['renewable_util_pct']:5.1f} trafo%={r['max_trafo_pct']:5.1f} vmin={r['min_v_pu']:.4f} {r['validation_status']}")
    print("\n=== 10-Scenario Comparison ===")
    for sc in out["scenario_benchmarks"]:
        print(f"[{sc['scenario_id']}]")
        for s in sc["strategies"]:
            print(f"  {s['strategy']:26s} cost={str(s['true_operating_cost']):>7s} shed={str(s['unserved_kwh']):>6s} crit%={str(s['critical_served_pct']):>5s} trafo%={s['max_trafo_pct']:5.1f} t={s['solve_time_s']:.3f}s {s['validation_status']}")
    print("\n=== Infeasibility Probe ===")
    print(out["infeasibility_probe"])
