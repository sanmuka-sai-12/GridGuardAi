"""Map discrete QAOA candidate bitstrings onto Digital Twin continuous dispatch & AC Power Flow (Q7)."""

from __future__ import annotations

import copy
import time

import numpy as np

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.models import ForecastWindow, NetworkModel, ScenarioDefinition
from digital_twin.optimization.milp_optimizer import OptimizationScheduleResult
from digital_twin.validation import validate_dispatch_schedule
from quantum.core.models import DecodedCandidate, QUBOMatrixModel


def _flag(dmap: dict[str, int], names: tuple[str, ...], default: int = 1) -> int:
    vals = [dmap[k] for k in names if k in dmap]
    return int(any(v == 1 for v in vals)) if vals else default


def _build_candidate_schedule(
    network: NetworkModel,
    forecast: ForecastWindow,
    scenario: ScenarioDefinition,
    candidate: DecodedCandidate,
    cfg: DTConfig,
) -> tuple[NetworkModel, ForecastWindow, OptimizationScheduleResult]:
    """Build physical 24h continuous dispatch constrained strictly by binary recovery choices in ``candidate``."""
    net_c = copy.deepcopy(network)
    fc_c = copy.deepcopy(forecast)
    dmap = candidate.decision_map

    # Extract window slice matching QUBO formulation
    T = fc_c.horizon_hours
    w_s = max(0, int(scenario.disturbance_start_hour))
    w_e = min(T, int(scenario.disturbance_end_hour))
    if w_s == 0 and w_e >= 24 and T >= 22:
        w_s, w_e = 10, 22

    # Determine binary choices (supporting both 6q and multi-window 8q/10q/12q names)
    diesel_on = _flag(dmap, ("commit_diesel_backup", "commit_diesel_w0", "commit_diesel_w1", "commit_diesel_reserve"), 1)
    bess_on = _flag(dmap, ("activate_bess_discharge", "activate_bess_w0", "activate_bess_w1"), 1)
    restore_crit = int(dmap.get("restore_critical_feeder", 1))
    restore_nc1 = int(dmap.get("restore_noncrit_commercial", 1))
    restore_nc2 = int(dmap.get("restore_noncrit_deferrable", 1))
    curtail_pv = int(dmap.get("curtail_surplus_pv", 0))

    # Apply PV curtailment cap if curtail_surplus_pv == 1
    if curtail_pv == 1:
        for t in range(w_s, w_e):
            fc_c.solar_kw[t] = round(fc_c.solar_kw[t] * 0.75, 4)

    # Compute hourly load shed fractions determined by discrete tier restoration bits in recovery window
    crit_share = float(scenario.critical_load_share)
    nc1_share = 0.30
    nc2_share = max(0.0, 1.0 - crit_share - nc1_share)

    # Asset state setup
    tot_bess_eff = sum(s.effective_energy_kwh for s in net_c.storage_units.values())
    tot_bess_p_ch = sum(s.max_charge_kw for s in net_c.storage_units.values())
    tot_bess_p_dis = sum(s.max_discharge_kw for s in net_c.storage_units.values())
    bess_eta = 0.95
    soc_min = 0.15 * tot_bess_eff
    soc_max = 0.95 * tot_bess_eff
    soc_e = 0.45 * tot_bess_eff

    diesel_unit = next(iter(net_c.diesel_units.values())) if net_c.diesel_units else None
    diesel_cap = diesel_unit.rated_kw if diesel_unit is not None else 0.0
    diesel_min = diesel_unit.min_load_kw if diesel_unit is not None else 0.0

    # Grid transformer MVA-aware active headroom (~88% of 160 kVA for safe AC import without overload)
    tot_nom_p = max(sum(l.p_nominal_kw for l in net_c.loads.values()), 1e-6)
    tot_nom_q = abs(sum(l.q_nominal_kvar for l in net_c.loads.values()))
    s_trafo = net_c.grid_import_limit_kw

    rows: list[dict[str, float | str]] = []
    tot_cost = 0.0
    tot_diesel_kwh = 0.0
    tot_unserved = 0.0
    tot_crit_unserved = 0.0
    tot_crit_dem = 0.0

    for t in range(T):
        d_t = fc_c.demand_kw[t]
        sol_t = fc_c.solar_kw[t]
        wnd_t = fc_c.wind_kw[t]
        crit_d_t = crit_share * d_t
        tot_crit_dem += crit_d_t

        # Binary load-block restoration shed inside window W (forces exact load-shed decisions into AC flow!)
        if w_s <= t < w_e:
            crit_shed = (1 - restore_crit) * crit_share * d_t
            nc_shed = ((1 - restore_nc1) * nc1_share + (1 - restore_nc2) * nc2_share) * d_t
        else:
            crit_shed = 0.0
            nc_shed = 0.0
        sched_shed = crit_shed + nc_shed
        served_d = d_t - sched_shed

        # Grid active capacity ceiling under reactive demand & transformer apparent MVA
        if s_trafo <= 0.0:
            p_grid_safe = 0.0
        else:
            q_est = tot_nom_q * (served_d / tot_nom_p)
            p_grid_safe = 0.94 * float(np.sqrt(max(s_trafo ** 2 - q_est ** 2, 0.0)))

        net_load = served_d - (sol_t + wnd_t)
        p_ch = 0.0
        p_dis = 0.0
        p_dies = 0.0
        p_imp = 0.0
        p_exp = 0.0
        p_curt = 0.0

        # Asset commitment control governed cleanly by decoded QAOA binary decisions
        allow_dies_t = diesel_on == 1
        allow_bess_dis_t = bess_on == 1

        # Check multi-window bits if present
        for v in net_c.storage_units.values():
            _ = v  # BESS aggregated cleanly below
        if net_load < 0.0:
            surplus = -net_load
            # Charge BESS cleanly from renewable surplus first, then export within safe limit
            headroom_e = max(0.0, (soc_max - soc_e) / bess_eta)
            p_ch = min(surplus, tot_bess_p_ch, headroom_e) if tot_bess_eff > 0.0 else 0.0
            soc_e += bess_eta * p_ch
            rem_surplus = surplus - p_ch
            if s_trafo > 0.0:
                p_exp = min(rem_surplus, s_trafo * 0.88)
            p_curt = max(0.0, rem_surplus - p_exp)
        else:
            deficit = net_load
            # Step 1: Discharge BESS up to allowed binary mode
            if allow_bess_dis_t and tot_bess_eff > 0.0 and deficit > p_grid_safe:
                avail_e = max(0.0, (soc_e - soc_min) * bess_eta)
                p_dis = min(deficit, tot_bess_p_dis, avail_e)
                soc_e -= p_dis / bess_eta
                deficit -= p_dis
            elif allow_bess_dis_t and tot_bess_eff > 0.0 and fc_c.grid_price_import_per_kwh[t] >= 0.14:
                avail_e = max(0.0, (soc_e - soc_min) * bess_eta)
                p_dis = min(deficit, tot_bess_p_dis, avail_e)
                soc_e -= p_dis / bess_eta
                deficit -= p_dis

            # Step 2: Use grid up to safe MVA limit, then Diesel if binary commit allows; any remainder
            # beyond grid+diesel stresses substation transformer cleanly (or becomes unserved if grid offline!)
            if allow_dies_t and diesel_unit is not None and deficit > p_grid_safe:
                needed_d = max(deficit - p_grid_safe, diesel_min)
                p_dies = min(deficit, max(needed_d, 0.0), diesel_cap)
                if p_dies < diesel_min and p_dies > 0.01:
                    p_dies = min(diesel_cap, diesel_min)
                deficit = max(0.0, deficit - p_dies)

            if s_trafo > 0.0:
                # Candidate without sufficient local backup forces actual grid draw through AC validator!
                # If transformer overloads > 100%, AC Newton-Raphson validator MUST flag & reject candidate!
                p_imp = deficit
            else:
                # Islanded blackout: excess unserved beyond RES/BESS/Diesel becomes real forced unserved load
                extra_shed = deficit
                sched_shed += extra_shed
                crit_shed += min(extra_shed, max(0.0, crit_d_t - crit_shed))

        sol_used = max(0.0, sol_t - min(sol_t, p_curt))
        wnd_used = max(0.0, wnd_t - max(0.0, p_curt - sol_t))

        tot_diesel_kwh += p_dies
        tot_unserved += sched_shed
        tot_crit_unserved += crit_shed

        grid_c = fc_c.grid_price_import_per_kwh[t] * p_imp - fc_c.grid_price_export_per_kwh[t] * p_exp
        dies_c = (
            diesel_unit.fuel_cost_per_liter * (diesel_unit.fuel_slope_l_per_kwh * p_dies + (diesel_unit.fuel_intercept_l_per_h if p_dies > 0 else 0.0))
            if diesel_unit is not None and p_dies > 0
            else 0.0
        )
        bess_c = 0.03 * (p_ch + p_dis)
        curt_c = 0.06 * p_curt
        shed_c = 1.50 * (sched_shed - crit_shed) + 12.00 * crit_shed
        tot_cost += grid_c + dies_c + bess_c + curt_c + shed_c

        rows.append({
            "hour": t,
            "timestamp": fc_c.timestamps[t],
            "demand_kw": round(d_t, 4),
            "solar_avail_kw": round(sol_t, 4),
            "solar_used_kw": round(sol_used, 4),
            "solar_curtailed_kw": round(sol_t - sol_used, 4),
            "wind_avail_kw": round(wnd_t, 4),
            "wind_used_kw": round(wnd_used, 4),
            "wind_curtailed_kw": round(wnd_t - wnd_used, 4),
            "grid_import_kw": round(p_imp, 4),
            "grid_export_kw": round(p_exp, 4),
            "bess_charge_kw": round(p_ch, 4),
            "bess_discharge_kw": round(p_dis, 4),
            "diesel_kw": round(p_dies, 4),
            "non_critical_shed_kw": round(sched_shed - crit_shed, 4),
            "critical_shed_kw": round(crit_shed, 4),
            "total_shed_kw": round(sched_shed, 4),
            "soc_total_kwh": round(soc_e, 4),
        })

    crit_pct = round((1.0 - tot_crit_unserved / max(tot_crit_dem, 1e-6)) * 100.0, 2)
    sched = OptimizationScheduleResult(
        mode="qaoa_decoded_candidate",
        solver_name="qaoa_hybrid_validator",
        termination_condition="CANDIDATE_MAPPED",
        is_optimal=False,
        is_feasible=True,
        fallback_used=False,
        solve_time_seconds=0.0,
        objective_value=round(tot_cost, 4),
        cost_breakdown={"total_operating_and_voll_cost": round(tot_cost, 4)},
        kpis={
            "diesel_kwh": round(tot_diesel_kwh, 4),
            "total_unserved_kwh": round(tot_unserved, 4),
            "critical_unserved_kwh": round(tot_crit_unserved, 4),
            "critical_served_pct": crit_pct,
        },
        hourly_schedule=rows,
        per_storage_schedules={},
        per_diesel_schedules={},
    )
    return net_c, fc_c, sched


def validate_quantum_candidate(
    network: NetworkModel,
    forecast: ForecastWindow,
    scenario: ScenarioDefinition,
    qubo: QUBOMatrixModel,
    candidate: DecodedCandidate,
    *,
    require_critical_served: bool = True,
    cfg: DTConfig | None = None,
) -> DecodedCandidate:
    """Strictly validate a QAOA decoded candidate through penalty checks + 24h AC Newton-Raphson PF (Q7)."""
    cfg = cfg or load_dt_config()
    t0 = time.perf_counter()

    # Gate 1: Reject hard asset-unavailability or load-precedence QUBO violations before grid simulation
    if not candidate.is_qubo_constraint_valid:
        candidate.validation_status = "REJECTED_QUBO_CONSTRAINT"
        candidate.grid_feasible = False
        candidate.validation_failures = list(candidate.penalty_reasons)
        return candidate

    # Gate 2: Map candidate bits onto physical 24h schedule & run untouched DT-6 AC PF validator
    net_c, fc_c, sched = _build_candidate_schedule(network, forecast, scenario, candidate, cfg)
    val = validate_dispatch_schedule(net_c, fc_c, sched, outage_lines=scenario.outage_lines, cfg=cfg)

    crit_pct = float(sched.kpis["critical_served_pct"])
    failures = list(val.failure_reasons)
    if require_critical_served and crit_pct < 99.9:
        failures.append(f"Critical load served {crit_pct:.2f}% below 99.9% policy requirement.")

    feasible = bool(val.grid_feasible and (not require_critical_served or crit_pct >= 99.9))
    candidate.true_operating_cost = float(sched.objective_value or 0.0)
    candidate.unserved_kwh = float(val.unserved_energy_kwh)
    candidate.critical_served_pct = crit_pct
    candidate.max_trafo_pct = round(val.max_trafo_loading_pct, 3)
    candidate.min_v_pu = round(val.min_bus_voltage_pu, 5)
    candidate.ac_losses_kwh = round(val.total_ac_losses_kwh, 4)
    candidate.grid_feasible = feasible
    candidate.validation_failures = failures
    candidate.validation_status = "VALIDATED_FEASIBLE" if feasible else "REJECTED_GRID_VIOLATION"
    _ = time.perf_counter() - t0
    return candidate
