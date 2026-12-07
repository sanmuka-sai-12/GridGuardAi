"""Baseline dispatch strategies (No-Optimization & Rule-Based) for DT-7 benchmarks."""

from __future__ import annotations

from typing import Any

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.models import ForecastWindow, NetworkModel
from digital_twin.optimization.milp_optimizer import OptimizationScheduleResult


def run_no_optimization_baseline(
    network: NetworkModel,
    forecast: ForecastWindow,
    *,
    critical_load_share: float = 0.45,
    cfg: DTConfig | None = None,
) -> OptimizationScheduleResult:
    """Greedy Grid-First / Unmanaged Renewable pass-through (no BESS peak shaving, no lookahead)."""
    cfg = cfg or load_dt_config()
    dt = cfg.dt_step_hours
    assump = cfg.assumptions
    grid_cap = network.grid_import_limit_kw
    exp_cap = network.grid_export_limit_kw
    total_diesel_cap = sum(d.rated_kw for d in network.diesel_units.values())

    rows: list[dict[str, Any]] = []
    tot_grid_cost = 0.0
    tot_diesel_cost = 0.0
    tot_diesel_liters = 0.0

    for t in range(forecast.horizon_hours):
        dem = forecast.demand_kw[t]
        crit = dem * critical_load_share
        sol = forecast.solar_kw[t]
        wnd = forecast.wind_kw[t]
        net_load = dem - (sol + wnd)

        if net_load >= 0.0:
            imp = min(net_load, grid_cap)
            exp = 0.0
            rem = net_load - imp
            dies = min(rem, total_diesel_cap)
            shed = max(rem - dies, 0.0)
            sol_curt = 0.0
        else:
            imp = 0.0
            surplus = -net_load
            exp = min(surplus, exp_cap)
            sol_curt = max(surplus - exp, 0.0)
            dies = 0.0
            shed = 0.0

        crit_shed = max(shed - (dem - crit), 0.0)
        if dies > 0 and network.diesel_units:
            du = next(iter(network.diesel_units.values()))
            liters = (du.fuel_slope_l_per_kwh * dies + du.fuel_intercept_l_per_h) * dt
            tot_diesel_liters += liters
            tot_diesel_cost += du.fuel_cost_per_liter * liters

        tot_grid_cost += (forecast.grid_price_import_per_kwh[t] * imp - forecast.grid_price_export_per_kwh[t] * exp) * dt
        rows.append({
            "hour": t,
            "timestamp": forecast.timestamps[t],
            "demand_kw": round(dem, 4),
            "critical_demand_kw": round(crit, 4),
            "solar_used_kw": round(max(sol - sol_curt, 0.0), 4),
            "solar_curtailed_kw": round(sol_curt, 4),
            "wind_used_kw": round(wnd, 4),
            "wind_curtailed_kw": 0.0,
            "grid_import_kw": round(imp, 4),
            "grid_export_kw": round(exp, 4),
            "bess_charge_kw": 0.0,
            "bess_discharge_kw": 0.0,
            "diesel_kw": round(dies, 4),
            "non_critical_shed_kw": round(shed - crit_shed, 4),
            "critical_shed_kw": round(crit_shed, 4),
            "total_shed_kw": round(shed, 4),
            "soc_total_kwh": round(sum(s.soc_initial_ratio * s.effective_energy_kwh for s in network.storage_units.values()), 4),
        })

    tot_dem = sum(r["demand_kw"] for r in rows) * dt
    tot_crit = sum(r["critical_demand_kw"] for r in rows) * dt
    tot_ren_avail = (sum(forecast.solar_kw) + sum(forecast.wind_kw)) * dt
    tot_ren_used = sum(r["solar_used_kw"] + r["wind_used_kw"] for r in rows) * dt
    tot_shed = sum(r["total_shed_kw"] for r in rows) * dt
    tot_crit_shed = sum(r["critical_shed_kw"] for r in rows) * dt

    return OptimizationScheduleResult(
        mode="no_optimization_baseline",
        solver_name="unmanaged_grid_baseline",
        termination_condition="RULE_EXECUTED",
        is_optimal=False,
        is_feasible=True,
        fallback_used=False,
        solve_time_seconds=0.001,
        objective_value=round(tot_grid_cost + tot_diesel_cost, 4),
        cost_breakdown={
            "grid_net_cost": round(tot_grid_cost, 4),
            "diesel_total_cost": round(tot_diesel_cost, 4),
            "bess_degradation_cost": 0.0,
            "true_operating_cost": round(tot_grid_cost + tot_diesel_cost, 4),
        },
        kpis={
            "total_demand_kwh": round(tot_dem, 4),
            "diesel_energy_kwh": round(sum(r["diesel_kw"] for r in rows) * dt, 4),
            "diesel_fuel_liters": round(tot_diesel_liters, 4),
            "renewable_available_kwh": round(tot_ren_avail, 4),
            "renewable_used_kwh": round(tot_ren_used, 4),
            "renewable_utilization_pct": round(tot_ren_used * 100.0 / max(tot_ren_avail, 1e-6), 2),
            "renewable_curtailment_kwh": round(sum(r["solar_curtailed_kw"] for r in rows) * dt, 4),
            "bess_throughput_kwh": 0.0,
            "grid_import_kwh": round(sum(r["grid_import_kw"] for r in rows) * dt, 4),
            "grid_export_kwh": round(sum(r["grid_export_kw"] for r in rows) * dt, 4),
            "unserved_energy_kwh": round(tot_shed, 4),
            "critical_unserved_kwh": round(tot_crit_shed, 4),
            "critical_load_served_pct": round((1.0 - tot_crit_shed / max(tot_crit, 1e-6)) * 100.0, 2),
        },
        hourly_schedule=rows,
        per_storage_schedules={},
        per_diesel_schedules={},
    )


def run_rule_based_baseline(
    network: NetworkModel,
    forecast: ForecastWindow,
    *,
    critical_load_share: float = 0.45,
    cfg: DTConfig | None = None,
) -> OptimizationScheduleResult:
    """Deterministic myopic Rule-Based EMS: excess RES -> charge BESS -> discharge on deficit -> Grid -> Diesel."""
    cfg = cfg or load_dt_config()
    dt = cfg.dt_step_hours
    assump = cfg.assumptions
    deg_c = float(assump["battery_degradation_cost_per_kwh"]["value"])

    grid_cap = network.grid_import_limit_kw
    exp_cap = network.grid_export_limit_kw
    stor_list = list(network.storage_units.values())
    soc_map = {s.storage_id: s.soc_initial_ratio * s.effective_energy_kwh for s in stor_list}
    per_stor: dict[str, list[dict[str, float]]] = {s.storage_id: [] for s in stor_list}
    total_diesel_cap = sum(d.rated_kw for d in network.diesel_units.values())

    rows: list[dict[str, Any]] = []
    tot_grid_cost = 0.0
    tot_diesel_cost = 0.0
    tot_diesel_liters = 0.0
    tot_bess_tp = 0.0

    for t in range(forecast.horizon_hours):
        dem = forecast.demand_kw[t]
        crit = dem * critical_load_share
        sol = forecast.solar_kw[t]
        wnd = forecast.wind_kw[t]
        net_load = dem - (sol + wnd)

        ch_total = 0.0
        dis_total = 0.0
        imp = 0.0
        exp = 0.0
        dies = 0.0
        sol_curt = 0.0
        shed = 0.0

        if net_load < 0.0:
            surplus = -net_load
            for s in stor_list:
                headroom_kwh = max(s.soc_max_ratio * s.effective_energy_kwh - soc_map[s.storage_id], 0.0)
                ch = min(surplus, s.max_charge_kw, headroom_kwh / max(s.charge_efficiency * dt, 1e-6))
                soc_map[s.storage_id] += ch * s.charge_efficiency * dt
                ch_total += ch
                surplus -= ch
                per_stor[s.storage_id].append({"hour": t, "charge_kw": round(ch, 4), "discharge_kw": 0.0, "soc_kwh": round(soc_map[s.storage_id], 4)})
            exp = min(surplus, exp_cap)
            sol_curt = max(surplus - exp, 0.0)
        else:
            rem = net_load
            for s in stor_list:
                avail_kwh = max(soc_map[s.storage_id] - s.soc_min_ratio * s.effective_energy_kwh, 0.0)
                dis = min(rem, s.max_discharge_kw, avail_kwh * s.discharge_efficiency / max(dt, 1e-6))
                soc_map[s.storage_id] -= (dis / max(s.discharge_efficiency, 1e-6)) * dt
                dis_total += dis
                rem -= dis
                per_stor[s.storage_id].append({"hour": t, "charge_kw": 0.0, "discharge_kw": round(dis, 4), "soc_kwh": round(soc_map[s.storage_id], 4)})
            imp = min(rem, grid_cap)
            rem -= imp
            dies = min(rem, total_diesel_cap)
            rem -= dies
            shed = max(rem, 0.0)

        crit_shed = max(shed - (dem - crit), 0.0)
        if dies > 0 and network.diesel_units:
            du = next(iter(network.diesel_units.values()))
            liters = (du.fuel_slope_l_per_kwh * dies + du.fuel_intercept_l_per_h) * dt
            tot_diesel_liters += liters
            tot_diesel_cost += du.fuel_cost_per_liter * liters

        tot_bess_tp += (ch_total + dis_total) * dt
        tot_grid_cost += (forecast.grid_price_import_per_kwh[t] * imp - forecast.grid_price_export_per_kwh[t] * exp) * dt
        rows.append({
            "hour": t,
            "timestamp": forecast.timestamps[t],
            "demand_kw": round(dem, 4),
            "critical_demand_kw": round(crit, 4),
            "solar_used_kw": round(max(sol - sol_curt, 0.0), 4),
            "solar_curtailed_kw": round(sol_curt, 4),
            "wind_used_kw": round(wnd, 4),
            "wind_curtailed_kw": 0.0,
            "grid_import_kw": round(imp, 4),
            "grid_export_kw": round(exp, 4),
            "bess_charge_kw": round(ch_total, 4),
            "bess_discharge_kw": round(dis_total, 4),
            "diesel_kw": round(dies, 4),
            "non_critical_shed_kw": round(shed - crit_shed, 4),
            "critical_shed_kw": round(crit_shed, 4),
            "total_shed_kw": round(shed, 4),
            "soc_total_kwh": round(sum(soc_map.values()), 4),
        })

    true_cost = tot_grid_cost + tot_diesel_cost + deg_c * tot_bess_tp
    tot_dem = sum(r["demand_kw"] for r in rows) * dt
    tot_crit = sum(r["critical_demand_kw"] for r in rows) * dt
    tot_ren_avail = (sum(forecast.solar_kw) + sum(forecast.wind_kw)) * dt
    tot_ren_used = sum(r["solar_used_kw"] + r["wind_used_kw"] for r in rows) * dt
    tot_shed = sum(r["total_shed_kw"] for r in rows) * dt
    tot_crit_shed = sum(r["critical_shed_kw"] for r in rows) * dt

    return OptimizationScheduleResult(
        mode="rule_based_dispatch",
        solver_name="myopic_rule_ems",
        termination_condition="RULE_EXECUTED",
        is_optimal=False,
        is_feasible=True,
        fallback_used=False,
        solve_time_seconds=0.002,
        objective_value=round(true_cost, 4),
        cost_breakdown={
            "grid_net_cost": round(tot_grid_cost, 4),
            "diesel_total_cost": round(tot_diesel_cost, 4),
            "bess_degradation_cost": round(deg_c * tot_bess_tp, 4),
            "true_operating_cost": round(true_cost, 4),
        },
        kpis={
            "total_demand_kwh": round(tot_dem, 4),
            "diesel_energy_kwh": round(sum(r["diesel_kw"] for r in rows) * dt, 4),
            "diesel_fuel_liters": round(tot_diesel_liters, 4),
            "renewable_available_kwh": round(tot_ren_avail, 4),
            "renewable_used_kwh": round(tot_ren_used, 4),
            "renewable_utilization_pct": round(tot_ren_used * 100.0 / max(tot_ren_avail, 1e-6), 2),
            "renewable_curtailment_kwh": round(sum(r["solar_curtailed_kw"] for r in rows) * dt, 4),
            "bess_throughput_kwh": round(tot_bess_tp, 4),
            "grid_import_kwh": round(sum(r["grid_import_kw"] for r in rows) * dt, 4),
            "grid_export_kwh": round(sum(r["grid_export_kw"] for r in rows) * dt, 4),
            "unserved_energy_kwh": round(tot_shed, 4),
            "critical_unserved_kwh": round(tot_crit_shed, 4),
            "critical_load_served_pct": round((1.0 - tot_crit_shed / max(tot_crit, 1e-6)) * 100.0, 2),
        },
        hourly_schedule=rows,
        per_storage_schedules=per_stor,
        per_diesel_schedules={},
    )
