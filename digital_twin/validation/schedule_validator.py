"""Independent physical, algebraic, and 24h AC Power-Flow validation engine (DT-6)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.models import ForecastWindow, NetworkModel
from digital_twin.optimization.milp_optimizer import OptimizationScheduleResult
from digital_twin.simulation import solve_ac_power_flow


@dataclass
class ScheduleValidationReport:
    validation_status: str  # VALIDATED_FEASIBLE | VALIDATED_WITH_GRID_VIOLATIONS | INVALID_INFEASIBLE
    grid_feasible: bool
    algebraic_checks_passed: bool
    power_flow_all_converged: bool
    solver_reported_optimal: bool
    max_power_balance_error_kw: float
    max_soc_conservation_error_kwh: float
    simultaneous_bess_violations: int
    simultaneous_grid_violations: int
    diesel_limit_violations: int
    min_bus_voltage_pu: float
    max_bus_voltage_pu: float
    max_line_loading_pct: float
    max_trafo_loading_pct: float
    total_ac_losses_kwh: float
    unserved_energy_kwh: float
    critical_load_served_pct: float
    voltage_violation_hours: int
    line_violation_hours: int
    trafo_violation_hours: int
    islanded_buses: list[str]
    hourly_pf_summary: list[dict[str, Any]]
    failure_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_dispatch_schedule(
    network: NetworkModel,
    forecast: ForecastWindow,
    schedule: OptimizationScheduleResult,
    *,
    outage_lines: list[str] | tuple[str, ...] = (),
    cfg: DTConfig | None = None,
) -> ScheduleValidationReport:
    """Independently check algebra, battery conservation, limits, and 24-hour AC power flow."""
    cfg = cfg or load_dt_config()
    dt = cfg.dt_step_hours
    if not schedule.hourly_schedule:
        return ScheduleValidationReport(
            validation_status="INVALID_INFEASIBLE",
            grid_feasible=False,
            algebraic_checks_passed=False,
            power_flow_all_converged=False,
            solver_reported_optimal=schedule.is_optimal,
            max_power_balance_error_kw=float("inf"),
            max_soc_conservation_error_kwh=float("inf"),
            simultaneous_bess_violations=0,
            simultaneous_grid_violations=0,
            diesel_limit_violations=0,
            min_bus_voltage_pu=0.0,
            max_bus_voltage_pu=0.0,
            max_line_loading_pct=0.0,
            max_trafo_loading_pct=0.0,
            total_ac_losses_kwh=0.0,
            unserved_energy_kwh=0.0,
            critical_load_served_pct=0.0,
            voltage_violation_hours=0,
            line_violation_hours=0,
            trafo_violation_hours=0,
            islanded_buses=[],
            hourly_pf_summary=[],
            failure_reasons=["Empty dispatch schedule; optimization infeasible."],
        )

    failures: list[str] = []
    T = len(schedule.hourly_schedule)

    # 1. Power balance & simultaneous grid import/export check
    max_pb_err = 0.0
    sim_grid = 0
    for row in schedule.hourly_schedule:
        supply = (
            row["grid_import_kw"]
            + row["solar_used_kw"]
            + row["wind_used_kw"]
            + row["bess_discharge_kw"]
            + row["diesel_kw"]
        )
        demand_side = (row["demand_kw"] - row["total_shed_kw"]) + row["grid_export_kw"] + row["bess_charge_kw"]
        err = abs(supply - demand_side)
        max_pb_err = max(max_pb_err, err)
        if row["grid_import_kw"] > 1e-3 and row["grid_export_kw"] > 1e-3:
            sim_grid += 1
        if row["grid_import_kw"] > network.grid_import_limit_kw + 1e-2:
            failures.append(f"Hour {row['hour']} grid_import {row['grid_import_kw']} > limit {network.grid_import_limit_kw}")
    if max_pb_err > 1e-2:
        failures.append(f"Power balance mismatch max={max_pb_err:.4f} kW > 1e-2 kW.")
    if sim_grid > 0:
        failures.append(f"Simultaneous grid import and export detected in {sim_grid} hours.")

    # 2. Battery SOC evolution & no simultaneous charge/discharge
    max_soc_err = 0.0
    sim_bess = 0
    for s_id, stor in network.storage_units.items():
        if s_id not in schedule.per_storage_schedules:
            continue
        sched_s = schedule.per_storage_schedules[s_id]
        e_check = stor.soc_initial_ratio * stor.effective_energy_kwh
        e_min = stor.soc_min_ratio * stor.effective_energy_kwh - 1e-2
        e_max = stor.soc_max_ratio * stor.effective_energy_kwh + 1e-2
        for entry in sched_s:
            ch = entry["charge_kw"]
            dis = entry["discharge_kw"]
            if ch > 1e-3 and dis > 1e-3:
                sim_bess += 1
            e_check = e_check + (stor.charge_efficiency * ch - dis / max(stor.discharge_efficiency, 1e-6)) * dt
            max_soc_err = max(max_soc_err, abs(e_check - entry["soc_kwh"]))
            if entry["soc_kwh"] < e_min or entry["soc_kwh"] > e_max:
                failures.append(f"Storage {s_id} hr {entry['hour']} SOC {entry['soc_kwh']} outside [{e_min:.2f}, {e_max:.2f}].")
    if max_soc_err > 1e-2:
        failures.append(f"Battery SOC conservation mismatch={max_soc_err:.4f} kWh.")
    if sim_bess > 0:
        failures.append(f"Simultaneous BESS charge/discharge detected {sim_bess} times.")

    # 3. Diesel operating & ramp bounds
    diesel_viols = 0
    for d_id, du in network.diesel_units.items():
        sched_d = schedule.per_diesel_schedules.get(d_id, [])
        for entry in sched_d:
            out_kw = entry["output_kw"]
            if entry["on"] == 1:
                if out_kw < du.min_load_kw - 1e-2 or out_kw > du.rated_kw + 1e-2:
                    diesel_viols += 1
            elif out_kw > 1e-2:
                diesel_viols += 1
    if diesel_viols > 0:
        failures.append(f"Diesel limit violations: {diesel_viols}")

    alg_ok = len(failures) == 0

    # 4. Nodal Power Allocation & Independent 24-Hour AC Power Flow Verification
    tot_nom_p = max(sum(l.p_nominal_kw for l in network.loads.values()), 1e-6)
    tot_nom_q = sum(l.q_nominal_kvar for l in network.loads.values())
    tot_sol_cap = max(sum(r.p_rated_kw for r in network.res_units.values() if r.res_type == "solar"), 1e-6)
    tot_wnd_cap = max(sum(r.p_rated_kw for r in network.res_units.values() if r.res_type == "wind"), 1e-6)

    load_bus_weights: dict[str, float] = {}
    q_bus_weights: dict[str, float] = {}
    for l in network.loads.values():
        load_bus_weights[l.bus_id] = load_bus_weights.get(l.bus_id, 0.0) + l.p_nominal_kw / tot_nom_p
        q_bus_weights[l.bus_id] = q_bus_weights.get(l.bus_id, 0.0) + (
            l.q_nominal_kvar / max(abs(tot_nom_q), 1e-6) if abs(tot_nom_q) > 1e-6 else 0.0
        )

    sol_bus_weights: dict[str, float] = {}
    wnd_bus_weights: dict[str, float] = {}
    for r in network.res_units.values():
        if r.res_type == "solar":
            sol_bus_weights[r.bus_id] = sol_bus_weights.get(r.bus_id, 0.0) + r.p_rated_kw / tot_sol_cap
        else:
            wnd_bus_weights[r.bus_id] = wnd_bus_weights.get(r.bus_id, 0.0) + r.p_rated_kw / tot_wnd_cap

    pf_conv_all = True
    min_v_all = 999.0
    max_v_all = 0.0
    max_l_all = 0.0
    max_t_all = 0.0
    tot_losses_kwh = 0.0
    v_viol_hrs = 0
    l_viol_hrs = 0
    t_viol_hrs = 0
    islanded_seen: set[str] = set()
    hourly_pf: list[dict[str, Any]] = []

    grid_available = network.grid_import_limit_kw > 0.0
    for t in range(T):
        row = schedule.hourly_schedule[t]
        served_kw = row["demand_kw"] - row["total_shed_kw"]
        scale_factor = served_kw / tot_nom_p
        bus_p: dict[str, float] = {b: 0.0 for b in network.buses}
        bus_q: dict[str, float] = {b: 0.0 for b in network.buses}

        for b_id, w in load_bus_weights.items():
            bus_p[b_id] -= served_kw * w
        for b_id, w in q_bus_weights.items():
            bus_q[b_id] -= tot_nom_q * scale_factor * w
        for b_id, w in sol_bus_weights.items():
            bus_p[b_id] += row["solar_used_kw"] * w
        for b_id, w in wnd_bus_weights.items():
            bus_p[b_id] += row["wind_used_kw"] * w

        for s_id, stor in network.storage_units.items():
            if s_id in schedule.per_storage_schedules and t < len(schedule.per_storage_schedules[s_id]):
                se = schedule.per_storage_schedules[s_id][t]
                bus_p[stor.bus_id] += se["discharge_kw"] - se["charge_kw"]
            elif len(network.storage_units) > 0:
                bus_p[stor.bus_id] += (row["bess_discharge_kw"] - row["bess_charge_kw"]) / len(network.storage_units)

        for d_id, du in network.diesel_units.items():
            if d_id in schedule.per_diesel_schedules and t < len(schedule.per_diesel_schedules[d_id]):
                bus_p[du.bus_id] += schedule.per_diesel_schedules[d_id][t]["output_kw"]
            elif len(network.diesel_units) > 0:
                bus_p[du.bus_id] += row["diesel_kw"] / len(network.diesel_units)

        pf = solve_ac_power_flow(
            network,
            bus_p,
            bus_q,
            outage_lines=outage_lines,
            grid_available=grid_available,
        )
        pf_conv_all &= pf.converged
        min_v_all = min(min_v_all, pf.min_voltage_pu)
        max_v_all = max(max_v_all, pf.max_voltage_pu)
        max_l_all = max(max_l_all, pf.max_line_loading_pct)
        max_t_all = max(max_t_all, pf.max_trafo_loading_pct)
        tot_losses_kwh += pf.total_losses_kw * dt
        islanded_seen.update(pf.islanded_buses)
        if pf.voltage_violations:
            v_viol_hrs += 1
        if pf.line_violations:
            l_viol_hrs += 1
        if pf.trafo_violations:
            t_viol_hrs += 1

        hourly_pf.append({
            "hour": t,
            "converged": pf.converged,
            "min_v_pu": pf.min_voltage_pu,
            "max_v_pu": pf.max_voltage_pu,
            "max_line_pct": pf.max_line_loading_pct,
            "max_trafo_pct": pf.max_trafo_loading_pct,
            "slack_kw": pf.slack_import_kw,
            "losses_kw": pf.total_losses_kw,
            "feasible": pf.is_grid_feasible,
        })

    if not pf_conv_all:
        failures.append("AC Newton-Raphson power flow failed to converge or slack grid offline in >=1 hour.")
    if islanded_seen:
        failures.append(f"Topology islanding detected on bus(es): {sorted(islanded_seen)}")
    if v_viol_hrs > 0:
        failures.append(f"Bus voltage limit violations ({cfg.voltage_min_pu}..{cfg.voltage_max_pu} pu) in {v_viol_hrs} hour(s).")
    if l_viol_hrs > 0:
        failures.append(f"Line thermal overload (>100%) in {l_viol_hrs} hour(s).")
    if t_viol_hrs > 0:
        failures.append(f"Transformer thermal overload (>100%, max={max_t_all:.2f}%) in {t_viol_hrs} hour(s).")

    grid_feasible = bool(schedule.is_feasible and alg_ok and pf_conv_all and len(islanded_seen) == 0 and v_viol_hrs == 0 and l_viol_hrs == 0 and t_viol_hrs == 0)

    if not schedule.is_feasible:
        v_status = "INVALID_INFEASIBLE"
    elif grid_feasible:
        v_status = "VALIDATED_FEASIBLE"
    else:
        v_status = "VALIDATED_WITH_GRID_VIOLATIONS"

    return ScheduleValidationReport(
        validation_status=v_status,
        grid_feasible=grid_feasible,
        algebraic_checks_passed=alg_ok,
        power_flow_all_converged=pf_conv_all,
        solver_reported_optimal=schedule.is_optimal,
        max_power_balance_error_kw=round(max_pb_err, 6),
        max_soc_conservation_error_kwh=round(max_soc_err, 6),
        simultaneous_bess_violations=sim_bess,
        simultaneous_grid_violations=sim_grid,
        diesel_limit_violations=diesel_viols,
        min_bus_voltage_pu=round(min_v_all if min_v_all < 900 else 0.0, 5),
        max_bus_voltage_pu=round(max_v_all, 5),
        max_line_loading_pct=round(max_l_all, 3),
        max_trafo_loading_pct=round(max_t_all, 3),
        total_ac_losses_kwh=round(tot_losses_kwh, 4),
        unserved_energy_kwh=float(schedule.kpis.get("unserved_energy_kwh", 0.0)),
        critical_load_served_pct=float(schedule.kpis.get("critical_load_served_pct", 0.0)),
        voltage_violation_hours=v_viol_hrs,
        line_violation_hours=l_viol_hrs,
        trafo_violation_hours=t_viol_hrs,
        islanded_buses=sorted(islanded_seen),
        hourly_pf_summary=hourly_pf,
        failure_reasons=failures,
    )
