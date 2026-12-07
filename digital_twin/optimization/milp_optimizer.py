"""Pyomo + HiGHS Classical MILP Dispatch Optimizer (DT-5)."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import pyomo.environ as pyo

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.exceptions import OptimizationInfeasibleError, SolverFailureError
from digital_twin.core.models import ForecastWindow, NetworkModel
from digital_twin.topology import analyze_topology

VALID_OPTIMIZATION_MODES: tuple[str, ...] = (
    "baseline_economic",
    "renewable_priority",
    "battery_supported",
    "diesel_supported",
    "emergency_resilience",
    "critical_load_preservation",
)


@dataclass
class OptimizationScheduleResult:
    mode: str
    solver_name: str
    termination_condition: str
    is_optimal: bool
    is_feasible: bool
    fallback_used: bool
    solve_time_seconds: float
    objective_value: float | None
    cost_breakdown: dict[str, float]
    kpis: dict[str, float]
    hourly_schedule: list[dict[str, Any]]
    per_storage_schedules: dict[str, list[dict[str, float]]]
    per_diesel_schedules: dict[str, list[dict[str, float]]]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _heuristic_emergency_fallback(
    network: NetworkModel,
    forecast: ForecastWindow,
    mode: str,
    critical_load_share: float,
    termination: str,
    cfg: DTConfig,
) -> OptimizationScheduleResult:
    """Explicit greedy physical fallback invoked only when MILP is infeasible or errors."""
    T = forecast.horizon_hours
    grid_cap = network.grid_import_limit_kw
    total_diesel_cap = sum(d.rated_kw for d in network.diesel_units.values())
    bess_cap_kw = sum(s.max_discharge_kw for s in network.storage_units.values())
    bess_e_kwh = sum(s.effective_energy_kwh for s in network.storage_units.values())
    soc_e = sum(s.soc_initial_ratio * s.effective_energy_kwh for s in network.storage_units.values())
    soc_min_e = sum(s.soc_min_ratio * s.effective_energy_kwh for s in network.storage_units.values())

    rows: list[dict[str, Any]] = []
    unserved_total = 0.0
    crit_unserved_total = 0.0
    for t in range(T):
        dem = forecast.demand_kw[t]
        crit = dem * critical_load_share
        ren = forecast.solar_kw[t] + forecast.wind_kw[t]
        used_ren = min(ren, dem)
        rem = dem - used_ren

        dis = min(rem, bess_cap_kw, max(soc_e - soc_min_e, 0.0) * 0.95)
        soc_e -= dis / 0.95 if bess_e_kwh > 0 else 0.0
        rem -= dis

        dies = min(rem, total_diesel_cap)
        rem -= dies

        imp = min(rem, grid_cap)
        rem -= imp

        shed = max(rem, 0.0)
        crit_shed = max(shed - (dem - crit), 0.0)
        unserved_total += shed
        crit_unserved_total += crit_shed

        rows.append({
            "hour": t,
            "timestamp": forecast.timestamps[t],
            "demand_kw": round(dem, 4),
            "critical_demand_kw": round(crit, 4),
            "solar_used_kw": round(min(forecast.solar_kw[t], used_ren), 4),
            "wind_used_kw": round(max(used_ren - min(forecast.solar_kw[t], used_ren), 0.0), 4),
            "solar_curtailed_kw": round(max(ren - used_ren, 0.0), 4),
            "wind_curtailed_kw": 0.0,
            "grid_import_kw": round(imp, 4),
            "grid_export_kw": 0.0,
            "bess_charge_kw": 0.0,
            "bess_discharge_kw": round(dis, 4),
            "diesel_kw": round(dies, 4),
            "non_critical_shed_kw": round(shed - crit_shed, 4),
            "critical_shed_kw": round(crit_shed, 4),
            "total_shed_kw": round(shed, 4),
            "soc_total_kwh": round(soc_e, 4),
        })

    return OptimizationScheduleResult(
        mode=mode,
        solver_name="heuristic_emergency_fallback",
        termination_condition=f"FALLBACK_FROM_{termination}",
        is_optimal=False,
        is_feasible=False,
        fallback_used=True,
        solve_time_seconds=0.0,
        objective_value=None,
        cost_breakdown={},
        kpis={
            "total_unserved_kwh": round(unserved_total, 4),
            "critical_unserved_kwh": round(crit_unserved_total, 4),
            "critical_served_pct": round((1.0 - crit_unserved_total / max(sum(forecast.demand_kw) * critical_load_share, 1e-6)) * 100.0, 2),
        },
        hourly_schedule=rows,
        per_storage_schedules={},
        per_diesel_schedules={},
        warnings=[f"MILP solver reported '{termination}'; heuristic physical rationing fallback applied."],
    )


def solve_milp_dispatch(
    network: NetworkModel,
    forecast: ForecastWindow,
    *,
    mode: str = "baseline_economic",
    critical_load_share: float = 0.45,
    outage_lines: list[str] | tuple[str, ...] = (),
    allow_load_shed: bool = True,
    raise_on_infeasible: bool = False,
    allow_fallback: bool = True,
    cfg: DTConfig | None = None,
) -> OptimizationScheduleResult:
    """Formulate and solve multi-period Classical MILP microgrid dispatch via Pyomo + HiGHS."""
    cfg = cfg or load_dt_config()
    if mode not in VALID_OPTIMIZATION_MODES:
        raise ValueError(f"Unsupported optimization mode {mode!r}; expected one of {VALID_OPTIMIZATION_MODES}")

    T = forecast.horizon_hours
    dt = cfg.dt_step_hours
    assump = cfg.assumptions

    # Mode-dependent weights cleanly built on explicit configurable assumptions
    curt_cost = float(assump["renewable_curtailment_cost_per_kwh"]["value"])
    bess_deg_cost = float(assump["battery_degradation_cost_per_kwh"]["value"])
    nc_shed_cost = float(assump["non_critical_load_shed_penalty_per_kwh"]["value"])
    crit_shed_cost = float(assump["critical_load_shed_penalty_per_kwh"]["value"])
    grid_scale = 1.0
    diesel_cost_scale = 1.0
    reserve_soc_floor_bonus = 0.0

    if mode == "renewable_priority":
        curt_cost *= 8.0
    elif mode == "battery_supported":
        bess_deg_cost *= 0.25
        diesel_cost_scale = 1.4
        reserve_soc_floor_bonus = 0.05
    elif mode == "diesel_supported":
        bess_deg_cost *= 4.0
        diesel_cost_scale = 0.85
    elif mode == "emergency_resilience":
        nc_shed_cost *= 2.0
        crit_shed_cost *= 10.0
        reserve_soc_floor_bonus = 0.10
    elif mode == "critical_load_preservation":
        crit_shed_cost *= 25.0

    # Check whether substation transformer/grid or outaged island restricts connected supply
    grid_ok = network.grid_import_limit_kw > 0.0
    topo = analyze_topology(network, outage_lines=outage_lines, grid_available=grid_ok)

    # Compute islanded demand if radial line outage occurs (still accounted truthfully!)
    warnings: list[str] = []
    if not topo.is_fully_connected and grid_ok:
        warnings.append(
            f"Topology warning: {len(topo.islanded_buses)} bus(es) islanded ({topo.islanded_load_kw:.2f} kW nominal load)."
        )

    # Account cleanly for transformer apparent MVA rating S^2 = P^2 + Q^2 + ~6% loss headroom
    tot_nom_p = max(sum(l.p_nominal_kw for l in network.loads.values()), 1e-6)
    tot_nom_q = abs(sum(l.q_nominal_kvar for l in network.loads.values()))
    s_trafo_kva = network.grid_import_limit_kw
    grid_p_lim_by_t: list[float] = []
    for t in range(T):
        if s_trafo_kva <= 0.0:
            grid_p_lim_by_t.append(0.0)
        else:
            q_est_t = tot_nom_q * (forecast.demand_kw[t] / tot_nom_p)
            p_ac_safe = 0.94 * float(np.sqrt(max(s_trafo_kva ** 2 - q_est_t ** 2, 0.0)))
            grid_p_lim_by_t.append(round(p_ac_safe, 4))

    m = pyo.ConcreteModel(name=f"GridGuard_MILP_{mode}")
    m.T = pyo.RangeSet(0, T - 1)
    m.S = pyo.Set(initialize=sorted(network.storage_units.keys()))
    m.D = pyo.Set(initialize=sorted(network.diesel_units.keys()))

    # Variables
    m.p_imp = pyo.Var(m.T, domain=pyo.NonNegativeReals, bounds=(0.0, network.grid_import_limit_kw))
    m.p_exp = pyo.Var(m.T, domain=pyo.NonNegativeReals, bounds=(0.0, network.grid_export_limit_kw))
    m.y_imp = pyo.Var(m.T, domain=pyo.Binary)

    m.p_sol = pyo.Var(m.T, domain=pyo.NonNegativeReals)
    m.p_sol_curt = pyo.Var(m.T, domain=pyo.NonNegativeReals)
    m.p_wnd = pyo.Var(m.T, domain=pyo.NonNegativeReals)
    m.p_wnd_curt = pyo.Var(m.T, domain=pyo.NonNegativeReals)

    # Critical & non-critical load shedding bounds
    if mode == "critical_load_preservation" or not allow_load_shed:
        crit_ub = 0.0
    else:
        crit_ub = None
    nc_ub = None if allow_load_shed else 0.0

    m.p_shed_nc = pyo.Var(m.T, domain=pyo.NonNegativeReals)
    m.p_shed_crit = pyo.Var(m.T, domain=pyo.NonNegativeReals)

    # Storage variables
    m.p_ch = pyo.Var(m.S, m.T, domain=pyo.NonNegativeReals)
    m.p_dis = pyo.Var(m.S, m.T, domain=pyo.NonNegativeReals)
    m.u_dis = pyo.Var(m.S, m.T, domain=pyo.Binary)  # 1 = discharging, 0 = charging/idle
    m.e_soc = pyo.Var(m.S, m.T, domain=pyo.NonNegativeReals)

    # Diesel variables
    m.p_dies = pyo.Var(m.D, m.T, domain=pyo.NonNegativeReals)
    m.z_on = pyo.Var(m.D, m.T, domain=pyo.Binary)
    m.w_start = pyo.Var(m.D, m.T, domain=pyo.Binary)

    # Constraints
    def _grid_imp_lim(mdl, t):
        return mdl.p_imp[t] <= grid_p_lim_by_t[t] * mdl.y_imp[t]

    def _grid_exp_lim(mdl, t):
        # Conservative export thermal cap including feeder reactive/loss headroom (~88% MVA)
        exp_safe = min(network.grid_export_limit_kw * 0.88, grid_p_lim_by_t[t])
        return mdl.p_exp[t] <= exp_safe * (1 - mdl.y_imp[t])

    m.c_grid_imp = pyo.Constraint(m.T, rule=_grid_imp_lim)
    m.c_grid_exp = pyo.Constraint(m.T, rule=_grid_exp_lim)

    def _sol_split(mdl, t):
        return mdl.p_sol[t] + mdl.p_sol_curt[t] == forecast.solar_kw[t]

    def _wnd_split(mdl, t):
        return mdl.p_wnd[t] + mdl.p_wnd_curt[t] == forecast.wind_kw[t]

    m.c_sol = pyo.Constraint(m.T, rule=_sol_split)
    m.c_wnd = pyo.Constraint(m.T, rule=_wnd_split)

    def _shed_nc_cap(mdl, t):
        cap = (1.0 - critical_load_share) * forecast.demand_kw[t]
        return mdl.p_shed_nc[t] <= (0.0 if nc_ub == 0.0 else cap)

    def _shed_crit_cap(mdl, t):
        cap = critical_load_share * forecast.demand_kw[t]
        return mdl.p_shed_crit[t] <= (0.0 if crit_ub == 0.0 else cap)

    m.c_shed_nc = pyo.Constraint(m.T, rule=_shed_nc_cap)
    m.c_shed_crit = pyo.Constraint(m.T, rule=_shed_crit_cap)

    def _power_balance(mdl, t):
        supply = (
            mdl.p_imp[t]
            + mdl.p_sol[t]
            + mdl.p_wnd[t]
            + sum(mdl.p_dis[s, t] for s in mdl.S)
            + sum(mdl.p_dies[d, t] for d in mdl.D)
        )
        consumption = (
            forecast.demand_kw[t]
            - mdl.p_shed_nc[t]
            - mdl.p_shed_crit[t]
            + mdl.p_exp[t]
            + sum(mdl.p_ch[s, t] for s in mdl.S)
        )
        return supply == consumption

    m.c_balance = pyo.Constraint(m.T, rule=_power_balance)

    # Storage dynamics & exclusivity
    if len(network.storage_units) > 0:
        def _ch_max(mdl, s, t):
            st = network.storage_units[s]
            return mdl.p_ch[s, t] <= st.max_charge_kw * (1 - mdl.u_dis[s, t])

        def _dis_max(mdl, s, t):
            st = network.storage_units[s]
            return mdl.p_dis[s, t] <= st.max_discharge_kw * mdl.u_dis[s, t]

        def _soc_evol(mdl, s, t):
            st = network.storage_units[s]
            prev_e = st.soc_initial_ratio * st.effective_energy_kwh if t == 0 else mdl.e_soc[s, t - 1]
            return mdl.e_soc[s, t] == prev_e + (
                st.charge_efficiency * mdl.p_ch[s, t] - (1.0 / max(st.discharge_efficiency, 1e-6)) * mdl.p_dis[s, t]
            ) * dt

        def _soc_min(mdl, s, t):
            st = network.storage_units[s]
            floor_ratio = min(st.soc_min_ratio + reserve_soc_floor_bonus, st.soc_max_ratio - 0.05)
            return mdl.e_soc[s, t] >= floor_ratio * st.effective_energy_kwh

        def _soc_max(mdl, s, t):
            st = network.storage_units[s]
            return mdl.e_soc[s, t] <= st.soc_max_ratio * st.effective_energy_kwh

        m.c_ch_max = pyo.Constraint(m.S, m.T, rule=_ch_max)
        m.c_dis_max = pyo.Constraint(m.S, m.T, rule=_dis_max)
        m.c_soc_evol = pyo.Constraint(m.S, m.T, rule=_soc_evol)
        m.c_soc_min = pyo.Constraint(m.S, m.T, rule=_soc_min)
        m.c_soc_max = pyo.Constraint(m.S, m.T, rule=_soc_max)

    # Diesel commitment, min/max load, ramp, and startup
    if len(network.diesel_units) > 0:
        def _d_min(mdl, d, t):
            du = network.diesel_units[d]
            return mdl.p_dies[d, t] >= du.min_load_kw * mdl.z_on[d, t]

        def _d_max(mdl, d, t):
            du = network.diesel_units[d]
            return mdl.p_dies[d, t] <= du.rated_kw * mdl.z_on[d, t]

        def _d_start(mdl, d, t):
            prev_z = 0 if t == 0 else mdl.z_on[d, t - 1]
            return mdl.w_start[d, t] >= mdl.z_on[d, t] - prev_z

        def _d_ramp_up(mdl, d, t):
            if t == 0:
                return pyo.Constraint.Skip
            du = network.diesel_units[d]
            return mdl.p_dies[d, t] - mdl.p_dies[d, t - 1] <= du.ramp_rate_kw_per_h * dt + du.min_load_kw * mdl.w_start[d, t]

        def _d_ramp_dn(mdl, d, t):
            if t == 0:
                return pyo.Constraint.Skip
            du = network.diesel_units[d]
            return mdl.p_dies[d, t - 1] - mdl.p_dies[d, t] <= du.ramp_rate_kw_per_h * dt + du.min_load_kw * (1 - mdl.z_on[d, t])

        m.c_d_min = pyo.Constraint(m.D, m.T, rule=_d_min)
        m.c_d_max = pyo.Constraint(m.D, m.T, rule=_d_max)
        m.c_d_start = pyo.Constraint(m.D, m.T, rule=_d_start)
        m.c_d_ramp_up = pyo.Constraint(m.D, m.T, rule=_d_ramp_up)
        m.c_d_ramp_dn = pyo.Constraint(m.D, m.T, rule=_d_ramp_dn)

    # Objective function
    def _obj(mdl):
        grid_cost = sum(
            grid_scale
            * (
                forecast.grid_price_import_per_kwh[t] * mdl.p_imp[t]
                - forecast.grid_price_export_per_kwh[t] * mdl.p_exp[t]
            )
            * dt
            for t in mdl.T
        )
        diesel_cost = sum(
            diesel_cost_scale
            * (
                du.fuel_cost_per_liter * (du.fuel_slope_l_per_kwh * mdl.p_dies[d, t] + du.fuel_intercept_l_per_h * mdl.z_on[d, t]) * dt
                + du.startup_cost * mdl.w_start[d, t]
            )
            for d, du in network.diesel_units.items()
            for t in mdl.T
        )
        bess_cost = sum(bess_deg_cost * (mdl.p_ch[s, t] + mdl.p_dis[s, t]) * dt for s in mdl.S for t in mdl.T)
        curtail_cost = sum(curt_cost * (mdl.p_sol_curt[t] + mdl.p_wnd_curt[t]) * dt for t in mdl.T)
        shed_cost = sum((nc_shed_cost * mdl.p_shed_nc[t] + crit_shed_cost * mdl.p_shed_crit[t]) * dt for t in mdl.T)
        return grid_cost + diesel_cost + bess_cost + curtail_cost + shed_cost

    m.obj = pyo.Objective(rule=_obj, sense=pyo.minimize)

    # Solve with Pyomo HiGHS (using direct appsi Highs interface so infeasibility is captured cleanly)
    if cfg.solver_name in ("appsi_highs", "highs"):
        from pyomo.contrib.appsi.solvers import Highs

        opt = Highs()
        if not opt.available():
            if raise_on_infeasible or not allow_fallback:
                raise SolverFailureError(f"MILP solver {cfg.solver_name!r} is unavailable.")
            return _heuristic_emergency_fallback(network, forecast, mode, critical_load_share, "SOLVER_UNAVAILABLE", cfg)
        opt.config.load_solution = False
        opt.config.time_limit = cfg.solver_time_limit_seconds
        opt.config.mip_gap = cfg.solver_mip_rel_gap
        is_appsi_highs = True
    else:
        opt = pyo.SolverFactory(cfg.solver_name)
        is_avail = False
        if opt is not None:
            try:
                is_avail = bool(opt.available(exception_flag=False))
            except Exception:  # noqa: BLE001
                is_avail = False
        if not is_avail:
            if raise_on_infeasible or not allow_fallback:
                raise SolverFailureError(f"MILP solver {cfg.solver_name!r} is unavailable.")
            return _heuristic_emergency_fallback(network, forecast, mode, critical_load_share, "SOLVER_UNAVAILABLE", cfg)
        is_appsi_highs = False

    t0 = time.perf_counter()
    try:
        res = opt.solve(m) if is_appsi_highs else opt.solve(m, tee=False, load_solutions=False)
    except Exception as exc:  # noqa: BLE001
        if raise_on_infeasible or not allow_fallback:
            raise SolverFailureError(f"HiGHS solver failure: {exc}") from exc
        return _heuristic_emergency_fallback(network, forecast, mode, critical_load_share, f"SOLVER_ERROR:{exc}", cfg)
    solve_s = time.perf_counter() - t0

    term = str(res.termination_condition)
    is_opt = "optimal" in term.lower()
    has_solution = is_opt or (getattr(res, "best_feasible_objective", None) is not None)
    if "infeasible" in term.lower() or not is_opt or not has_solution:
        if raise_on_infeasible:
            raise OptimizationInfeasibleError(
                f"MILP optimization infeasible/non-optimal under mode={mode!r}: termination={term}"
            )
        if allow_fallback:
            return _heuristic_emergency_fallback(network, forecast, mode, critical_load_share, term, cfg)
        return OptimizationScheduleResult(
            mode=mode,
            solver_name=cfg.solver_name,
            termination_condition=term,
            is_optimal=False,
            is_feasible=False,
            fallback_used=False,
            solve_time_seconds=round(solve_s, 4),
            objective_value=None,
            cost_breakdown={},
            kpis={},
            hourly_schedule=[],
            per_storage_schedules={},
            per_diesel_schedules={},
            warnings=[f"Infeasible without fallback: {term}"],
        )

    if is_appsi_highs and hasattr(res, "solution_loader") and res.solution_loader is not None:
        res.solution_loader.load_vars()
    elif not is_appsi_highs:
        m.solutions.load_from(res)

    # Extract clean numeric solution
    hourly_rows: list[dict[str, Any]] = []
    per_stor: dict[str, list[dict[str, float]]] = {s: [] for s in network.storage_units}
    per_dies: dict[str, list[dict[str, float]]] = {d: [] for d in network.diesel_units}

    tot_grid_cost = 0.0
    tot_diesel_cost = 0.0
    tot_diesel_liters = 0.0
    tot_bess_cost = 0.0
    tot_curt_cost = 0.0
    tot_shed_cost = 0.0

    for t in range(T):
        imp = float(pyo.value(m.p_imp[t]))
        exp = float(pyo.value(m.p_exp[t]))
        sol_u = float(pyo.value(m.p_sol[t]))
        sol_c = float(pyo.value(m.p_sol_curt[t]))
        wnd_u = float(pyo.value(m.p_wnd[t]))
        wnd_c = float(pyo.value(m.p_wnd_curt[t]))
        sh_nc = float(pyo.value(m.p_shed_nc[t]))
        sh_cr = float(pyo.value(m.p_shed_crit[t]))

        ch_sum = 0.0
        dis_sum = 0.0
        soc_kwh_sum = 0.0
        for s in network.storage_units:
            ch = float(pyo.value(m.p_ch[s, t]))
            dis = float(pyo.value(m.p_dis[s, t]))
            soc_e = float(pyo.value(m.e_soc[s, t]))
            ch_sum += ch
            dis_sum += dis
            soc_kwh_sum += soc_e
            per_stor[s].append({
                "hour": t,
                "charge_kw": round(ch, 4),
                "discharge_kw": round(dis, 4),
                "soc_kwh": round(soc_e, 4),
                "soc_ratio": round(soc_e / max(network.storage_units[s].effective_energy_kwh, 1e-6), 4),
            })

        dies_sum = 0.0
        for d, du in network.diesel_units.items():
            pd_val = float(pyo.value(m.p_dies[d, t]))
            zon = int(round(float(pyo.value(m.z_on[d, t]))))
            w_st = int(round(float(pyo.value(m.w_start[d, t]))))
            dies_sum += pd_val
            liters = (du.fuel_slope_l_per_kwh * pd_val + du.fuel_intercept_l_per_h * zon) * dt
            tot_diesel_liters += liters
            tot_diesel_cost += diesel_cost_scale * (du.fuel_cost_per_liter * liters + du.startup_cost * w_st)
            per_dies[d].append({"hour": t, "output_kw": round(pd_val, 4), "on": zon, "startup": w_st})

        tot_grid_cost += grid_scale * (
            forecast.grid_price_import_per_kwh[t] * imp - forecast.grid_price_export_per_kwh[t] * exp
        ) * dt
        tot_bess_cost += bess_deg_cost * (ch_sum + dis_sum) * dt
        tot_curt_cost += curt_cost * (sol_c + wnd_c) * dt
        tot_shed_cost += (nc_shed_cost * sh_nc + crit_shed_cost * sh_cr) * dt

        hourly_rows.append({
            "hour": t,
            "timestamp": forecast.timestamps[t],
            "demand_kw": round(forecast.demand_kw[t], 4),
            "critical_demand_kw": round(critical_load_share * forecast.demand_kw[t], 4),
            "solar_used_kw": round(sol_u, 4),
            "solar_curtailed_kw": round(sol_c, 4),
            "wind_used_kw": round(wnd_u, 4),
            "wind_curtailed_kw": round(wnd_c, 4),
            "grid_import_kw": round(imp, 4),
            "grid_export_kw": round(exp, 4),
            "bess_charge_kw": round(ch_sum, 4),
            "bess_discharge_kw": round(dis_sum, 4),
            "diesel_kw": round(dies_sum, 4),
            "non_critical_shed_kw": round(sh_nc, 4),
            "critical_shed_kw": round(sh_cr, 4),
            "total_shed_kw": round(sh_nc + sh_cr, 4),
            "soc_total_kwh": round(soc_kwh_sum, 4),
        })

    tot_dem = sum(r["demand_kw"] for r in hourly_rows) * dt
    tot_crit = sum(r["critical_demand_kw"] for r in hourly_rows) * dt
    tot_ren_avail = (sum(forecast.solar_kw) + sum(forecast.wind_kw)) * dt
    tot_ren_used = sum(r["solar_used_kw"] + r["wind_used_kw"] for r in hourly_rows) * dt
    tot_curt = sum(r["solar_curtailed_kw"] + r["wind_curtailed_kw"] for r in hourly_rows) * dt
    tot_shed = sum(r["total_shed_kw"] for r in hourly_rows) * dt
    tot_crit_shed = sum(r["critical_shed_kw"] for r in hourly_rows) * dt
    tot_dies_kwh = sum(r["diesel_kw"] for r in hourly_rows) * dt
    tot_bess_tp = sum(r["bess_charge_kw"] + r["bess_discharge_kw"] for r in hourly_rows) * dt

    total_real_cost = (tot_grid_cost / grid_scale) + (tot_diesel_cost / diesel_cost_scale) + (
        float(assump["battery_degradation_cost_per_kwh"]["value"]) * tot_bess_tp
    )

    return OptimizationScheduleResult(
        mode=mode,
        solver_name=cfg.solver_name,
        termination_condition=term,
        is_optimal=True,
        is_feasible=True,
        fallback_used=False,
        solve_time_seconds=round(solve_s, 4),
        objective_value=round(float(pyo.value(m.obj)), 4),
        cost_breakdown={
            "grid_net_cost": round(tot_grid_cost / grid_scale, 4),
            "diesel_total_cost": round(tot_diesel_cost / diesel_cost_scale, 4),
            "bess_degradation_cost": round(float(assump["battery_degradation_cost_per_kwh"]["value"]) * tot_bess_tp, 4),
            "true_operating_cost": round(total_real_cost, 4),
            "weighted_curtailment_penalty": round(tot_curt_cost, 4),
            "weighted_shed_penalty": round(tot_shed_cost, 4),
        },
        kpis={
            "total_demand_kwh": round(tot_dem, 4),
            "diesel_energy_kwh": round(tot_dies_kwh, 4),
            "diesel_fuel_liters": round(tot_diesel_liters, 4),
            "renewable_available_kwh": round(tot_ren_avail, 4),
            "renewable_used_kwh": round(tot_ren_used, 4),
            "renewable_utilization_pct": round(tot_ren_used * 100.0 / max(tot_ren_avail, 1e-6), 2),
            "renewable_curtailment_kwh": round(tot_curt, 4),
            "bess_throughput_kwh": round(tot_bess_tp, 4),
            "grid_import_kwh": round(sum(r["grid_import_kw"] for r in hourly_rows) * dt, 4),
            "grid_export_kwh": round(sum(r["grid_export_kw"] for r in hourly_rows) * dt, 4),
            "unserved_energy_kwh": round(tot_shed, 4),
            "critical_unserved_kwh": round(tot_crit_shed, 4),
            "critical_load_served_pct": round((1.0 - tot_crit_shed / max(tot_crit, 1e-6)) * 100.0, 2),
        },
        hourly_schedule=hourly_rows,
        per_storage_schedules=per_stor,
        per_diesel_schedules=per_dies,
        warnings=warnings,
    )
