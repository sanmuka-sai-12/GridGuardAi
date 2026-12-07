"""Build scenario-grounded QUBO matrices x^T Q x + offset from Digital Twin + ML inputs (Q3)."""

from __future__ import annotations

from typing import Any

import numpy as np

from digital_twin.core.models import ForecastWindow, NetworkModel, ScenarioDefinition
from quantum.core.config_loader import QuantumConfig, load_quantum_config
from quantum.core.exceptions import QUBOFormulationError
from quantum.core.models import QUBOMatrixModel, QuantumVariableSpec

SUPPORTED_QUANTUM_PROBLEMS: tuple[str, ...] = (
    "discrete_recovery_v1",       # 6 qubits (core scenario contingency recovery)
    "discrete_recovery_8q",       # 8 qubits (2-window split + contingency levers)
    "discrete_recovery_10q",      # 10 qubits (2-window + extended wind/grid guard)
    "discrete_recovery_12q",      # 12 qubits (3-window split across 24h)
)


def _compute_window_slice(scenario: ScenarioDefinition, horizon_hours: int) -> tuple[int, int]:
    s_hr = max(0, int(scenario.disturbance_start_hour))
    e_hr = min(horizon_hours, int(scenario.disturbance_end_hour))
    # For full-day [0, 24) scenarios, focus recovery decisions on high-stress window [10, 22)
    if s_hr == 0 and e_hr >= 24 and horizon_hours >= 22:
        return 10, 22
    if e_hr <= s_hr:
        return 0, horizon_hours
    return s_hr, e_hr


def _build_variables_for_problem(
    problem_id: str,
    network: NetworkModel,
    forecast: ForecastWindow,
    scenario: ScenarioDefinition,
    cfg: QuantumConfig,
) -> list[QuantumVariableSpec]:
    T = forecast.horizon_hours
    w_s, w_e = _compute_window_slice(scenario, T)
    diesel_avail = len(network.diesel_units) > 0 and scenario.diesel_cap_ratio > 0.0
    diesel_kw = sum(d.rated_kw for d in network.diesel_units.values()) if diesel_avail else 0.0
    bess_avail = len(network.storage_units) > 0 and scenario.battery_available
    bess_kw = sum(s.max_discharge_kw for s in network.storage_units.values()) if bess_avail else 0.0

    avg_d = float(np.mean(forecast.demand_kw[w_s:w_e]))
    avg_pv = float(np.mean(forecast.solar_kw[w_s:w_e]))
    avg_wnd = float(np.mean(forecast.wind_kw[w_s:w_e]))
    shares = cfg.recovery_tier_shares

    if problem_id == "discrete_recovery_v1":
        return [
            QuantumVariableSpec(0, "commit_diesel_backup", "generator_commit", 0, (w_s, w_e), "Commit CAT C7.1 diesel unit in stress window", round(diesel_kw, 3), diesel_avail),
            QuantumVariableSpec(1, "activate_bess_discharge", "storage_action", 0, (w_s, w_e), "Activate BESS peak discharge commitment", round(bess_kw, 3), bess_avail),
            QuantumVariableSpec(2, "restore_critical_feeder", "load_restoration", 0, (w_s, w_e), "Restore critical load tier (45%)", round(avg_d * shares["critical_share"], 3), True),
            QuantumVariableSpec(3, "restore_noncrit_commercial", "load_restoration", 0, (w_s, w_e), "Restore tier-1 commercial non-critical load (30%)", round(avg_d * shares["noncrit_t1_share"], 3), True),
            QuantumVariableSpec(4, "restore_noncrit_deferrable", "load_restoration", 0, (w_s, w_e), "Restore tier-2 deferrable non-critical load (25%)", round(avg_d * shares["noncrit_t2_share"], 3), True),
            QuantumVariableSpec(5, "curtail_surplus_pv", "curtailment", 0, (w_s, w_e), "Activate surplus PV export protection curtailment", round(0.25 * avg_pv, 3), avg_pv > 0.1),
        ]

    # Multi-window scaled variants (8q, 10q, 12q) for Q9 qubit-scaling benchmarks
    if problem_id in ("discrete_recovery_8q", "discrete_recovery_10q", "discrete_recovery_12q"):
        w0 = (max(0, w_s), min(T, w_s + max(1, (w_e - w_s) // 2)))
        w1 = (w0[1], max(w0[1] + 1, min(T, w_e)))
        vars_list = [
            QuantumVariableSpec(0, "commit_diesel_w0", "generator_commit", 0, w0, "Commit diesel in sub-window W0", round(diesel_kw, 3), diesel_avail),
            QuantumVariableSpec(1, "commit_diesel_w1", "generator_commit", 1, w1, "Commit diesel in sub-window W1", round(diesel_kw, 3), diesel_avail),
            QuantumVariableSpec(2, "activate_bess_w0", "storage_action", 0, w0, "Activate BESS discharge in sub-window W0", round(bess_kw, 3), bess_avail),
            QuantumVariableSpec(3, "activate_bess_w1", "storage_action", 1, w1, "Activate BESS discharge in sub-window W1", round(bess_kw, 3), bess_avail),
            QuantumVariableSpec(4, "restore_critical_feeder", "load_restoration", 0, (w_s, w_e), "Restore critical feeder tier (45%)", round(avg_d * shares["critical_share"], 3), True),
            QuantumVariableSpec(5, "restore_noncrit_commercial", "load_restoration", 0, (w_s, w_e), "Restore commercial non-critical tier (30%)", round(avg_d * shares["noncrit_t1_share"], 3), True),
            QuantumVariableSpec(6, "restore_noncrit_deferrable", "load_restoration", 0, (w_s, w_e), "Restore deferrable non-critical tier (25%)", round(avg_d * shares["noncrit_t2_share"], 3), True),
            QuantumVariableSpec(7, "curtail_surplus_pv", "curtailment", 0, (w_s, w_e), "Curtail surplus PV peak generation", round(0.25 * avg_pv, 3), avg_pv > 0.1),
        ]
        if problem_id in ("discrete_recovery_10q", "discrete_recovery_12q"):
            vars_list.extend([
                QuantumVariableSpec(8, "curtail_wind_protect", "curtailment", 0, (w_s, w_e), "Curtail excess wind during reverse export congestion", round(0.25 * avg_wnd, 3), avg_wnd > 0.1),
                QuantumVariableSpec(9, "engage_bess_valley_charge", "storage_action", 0, (0, max(1, w_s)), "Pre-charge BESS during off-peak window", round(bess_kw * 0.6, 3), bess_avail),
            ])
        if problem_id == "discrete_recovery_12q":
            vars_list.extend([
                QuantumVariableSpec(10, "restore_critical_w1", "load_restoration", 1, w1, "Maintain critical tier across late peak W1", round(avg_d * shares["critical_share"], 3), True),
                QuantumVariableSpec(11, "commit_diesel_reserve", "generator_commit", 1, w1, "Enable hot diesel spinning reserve margin", round(diesel_kw * 0.4, 3), diesel_avail),
            ])
        return vars_list

    raise QUBOFormulationError(
        f"Unsupported problem_id={problem_id!r}; expected one of {SUPPORTED_QUANTUM_PROBLEMS}."
    )


def build_recovery_qubo(
    network: NetworkModel,
    forecast: ForecastWindow,
    scenario: ScenarioDefinition,
    *,
    problem_id: str = "discrete_recovery_v1",
    penalty_scale_override: dict[str, float] | None = None,
    cfg: QuantumConfig | None = None,
) -> QUBOMatrixModel:
    """Construct canonical symmetric QUBO Q_total = Q_obj + Q_pen for discrete microgrid recovery."""
    cfg = cfg or load_quantum_config()
    variables = _build_variables_for_problem(problem_id, network, forecast, scenario, cfg)
    n = len(variables)
    if n > cfg.max_local_simulation_qubits:
        raise QUBOFormulationError(f"Requested {n} qubits exceeds local cap {cfg.max_local_simulation_qubits}.")

    w_s, w_e = _compute_window_slice(scenario, forecast.horizon_hours)
    hours_w = max(1, w_e - w_s)
    dem_w = float(np.sum(forecast.demand_kw[w_s:w_e]))
    res_w = float(np.sum(forecast.solar_kw[w_s:w_e])) + float(np.sum(forecast.wind_kw[w_s:w_e]))
    pv_w = float(np.sum(forecast.solar_kw[w_s:w_e]))

    avg_imp_price = float(np.mean(forecast.grid_price_import_per_kwh[w_s:w_e]))
    avg_exp_price = float(np.mean(forecast.grid_price_export_per_kwh[w_s:w_e]))
    shares = cfg.recovery_tier_shares

    # Reference cost/VOLL parameters sourced identically from optimization assumptions / forecast provenance
    voll_crit = 12.00
    voll_nc1 = 1.50
    voll_nc2 = 1.25
    bess_deg_cost = 0.03
    curt_cost = 0.06

    # Diesel effective cost per kWh + amortized startup
    if network.diesel_units:
        du = next(iter(network.diesel_units.values()))
        dies_energy_kwh = du.rated_kw * hours_w * 0.55
        dies_op_cost = (
            du.fuel_cost_per_liter * (du.fuel_slope_l_per_kwh * dies_energy_kwh + du.fuel_intercept_l_per_h * hours_w)
            + du.startup_cost
        )
    else:
        dies_energy_kwh = 0.0
        dies_op_cost = 50.0  # nominal fallback cost if asset absent

    # BESS peak energy shifted (SOH-derated)
    tot_bess_eff = sum(s.effective_energy_kwh for s in network.storage_units.values())
    tot_bess_p = sum(s.max_discharge_kw for s in network.storage_units.values())
    bess_shift_kwh = min(tot_bess_p * hours_w, 0.70 * tot_bess_eff)

    # Grid transformer safe peak import capacity per hour (MVA-aware ~88%) + exact hourly unbacked deficit
    hourly_safe_grid = network.grid_import_limit_kw * 0.88 if scenario.grid_available else 0.0
    grid_cap_kwh = hourly_safe_grid * hours_w
    hourly_unbacked_kwh = float(
        sum(
            max(0.0, forecast.demand_kw[t] - (forecast.solar_kw[t] + forecast.wind_kw[t]) - hourly_safe_grid)
            for t in range(w_s, w_e)
        )
    )
    # Also check peak-evening hours across full 24h if window had daytime solar buffering
    full_unbacked_kwh = float(
        sum(
            max(0.0, forecast.demand_kw[t] - (forecast.solar_kw[t] + forecast.wind_kw[t]) - hourly_safe_grid)
            for t in range(forecast.horizon_hours)
        )
    )
    net_shortfall_kwh = max(hourly_unbacked_kwh, full_unbacked_kwh)

    # Operational objective matrix Q_obj (symmetric: diag = c_i, off-diag = w_ij / 2)
    q_obj = np.zeros((n, n), dtype=float)
    q_pen = np.zeros((n, n), dtype=float)

    e_crit = shares["critical_share"] * dem_w
    e_nc1 = shares["noncrit_t1_share"] * dem_w
    e_nc2 = shares["noncrit_t2_share"] * dem_w

    # Constant baseline assuming all load initially unserved until restored by x_load=1
    const_obj = voll_crit * e_crit + voll_nc1 * e_nc1 + voll_nc2 * e_nc2

    # Map indices cleanly by variable category/role
    idx = {v.name: v.index for v in variables}

    # --- Linear Operational Terms (Diagonal of Q_obj) ---
    # 1. Load restorations avoid VOLL penalty while incurring grid import/service energy cost
    q_obj[idx["restore_critical_feeder"], idx["restore_critical_feeder"]] += -(voll_crit - avg_imp_price) * e_crit
    q_obj[idx["restore_noncrit_commercial"], idx["restore_noncrit_commercial"]] += -(voll_nc1 - avg_imp_price) * e_nc1
    q_obj[idx["restore_noncrit_deferrable"], idx["restore_noncrit_deferrable"]] += -(voll_nc2 - avg_imp_price) * e_nc2

    # 2. Asset activation operating costs (diesel startup+fuel, BESS cycle degradation minus TOU arbitrage)
    if "commit_diesel_backup" in idx:
        i = idx["commit_diesel_backup"]
        # Committing diesel displaces VOLL/shortfall import if deficit exists, minus fuel/startup expense
        shortfall_credit = avg_imp_price * min(dies_energy_kwh, max(net_shortfall_kwh, 0.0) + 0.25 * dem_w)
        q_obj[i, i] += dies_op_cost - shortfall_credit * 0.50
    for w_name in ("commit_diesel_w0", "commit_diesel_w1", "commit_diesel_reserve"):
        if w_name in idx:
            i = idx[w_name]
            q_obj[i, i] += 0.55 * dies_op_cost

    if "activate_bess_discharge" in idx:
        i = idx["activate_bess_discharge"]
        tou_arbitrage_saving = (avg_imp_price - 0.08) * bess_shift_kwh
        q_obj[i, i] += bess_deg_cost * bess_shift_kwh - max(tou_arbitrage_saving, 0.04 * bess_shift_kwh)
    for b_name in ("activate_bess_w0", "activate_bess_w1", "engage_bess_valley_charge"):
        if b_name in idx:
            i = idx[b_name]
            q_obj[i, i] += -0.03 * max(bess_shift_kwh, 50.0)

    if "curtail_surplus_pv" in idx:
        i = idx["curtail_surplus_pv"]
        pv_curt_kwh = 0.25 * pv_w
        # Slight penalty when no reverse export risk exists; beneficial when surplus PV threatens trafo export ceiling
        surplus_excess = max(0.0, res_w - dem_w - network.grid_export_limit_kw * 0.85 * hours_w)
        curt_benefit = 0.25 * min(pv_curt_kwh, surplus_excess)
        q_obj[i, i] += (curt_cost + avg_exp_price) * pv_curt_kwh - curt_benefit

    for opt_name in ("curtail_wind_protect", "restore_critical_w1"):
        if opt_name in idx:
            i = idx[opt_name]
            if opt_name == "restore_critical_w1":
                q_obj[i, i] += -(voll_crit - avg_imp_price) * 0.45 * e_crit
            else:
                q_obj[i, i] += (curt_cost + avg_exp_price) * 0.10 * max(res_w, 10.0)

    # --- Principled Penalty Coefficient Scaling ---
    ref_span = max(float(np.sum(np.abs(np.diag(q_obj)))), 100.0)
    p_scales = dict(cfg.penalties)
    if penalty_scale_override:
        p_scales.update({k: float(v) for k, v in penalty_scale_override.items()})

    lam_unavail = p_scales["asset_unavailable_scale"] * ref_span
    lam_prec = p_scales["precedence_violation_scale"] * ref_span
    lam_therm = p_scales["thermal_adequacy_scale"] * ref_span
    lam_mutex = p_scales["mutex_contradiction_scale"] * ref_span

    pen_const = 0.0
    penalty_metadata: dict[str, Any] = {
        "ref_span_energy_cost": round(ref_span, 4),
        "lambda_asset_unavailable": round(lam_unavail, 4),
        "lambda_precedence": round(lam_prec, 4),
        "lambda_thermal_adequacy": round(lam_therm, 4),
        "lambda_mutex": round(lam_mutex, 4),
    }

    # Helper to add symmetric weight onto Q_pen
    def _add_pair(a: int, b: int, coeff: float) -> None:
        if a == b:
            q_pen[a, a] += coeff
        else:
            q_pen[a, b] += 0.5 * coeff
            q_pen[b, a] += 0.5 * coeff

    # Penalty 1: Unavailable / offline assets cannot be selected (lambda * x_i)
    for var in variables:
        if not var.available:
            q_pen[var.index, var.index] += lam_unavail

    # Penalty 2: Tiered load restoration precedence
    # x_nc1 <= x_crit => x_nc1*(1 - x_crit) = x_nc1 - x_nc1*x_crit
    ic = idx["restore_critical_feeder"]
    i1 = idx["restore_noncrit_commercial"]
    i2 = idx["restore_noncrit_deferrable"]
    _add_pair(i1, i1, lam_prec)
    _add_pair(i1, ic, -lam_prec)
    _add_pair(i2, i2, lam_prec)
    _add_pair(i2, ic, -lam_prec)
    _add_pair(i2, i2, 0.5 * lam_prec)
    _add_pair(i2, i1, -0.5 * lam_prec)

    # Penalty 3: Mutual exclusion against counterproductive PV curtailment when critical load is shed
    if "curtail_surplus_pv" in idx and scenario.solar_multiplier < 0.5:
        ipv = idx["curtail_surplus_pv"]
        # Under solar collapse scenarios, curtailing depleted PV violates common operational logic
        _add_pair(ipv, ipv, 0.35 * lam_mutex)

    # Penalty 4: Quadratic transformer adequacy & deficit balance over net stress load
    # Normalized weights w_i representing fraction of net shortfall relieved/added:
    # sum(l_load * x_load) - sum(s_gen * x_gen) <= margin => penalize positive imbalance quadratically around target
    norm_e = max(dem_w, 1.0)
    w_vec = np.zeros(n, dtype=float)
    w_vec[ic] = e_crit / norm_e
    w_vec[i1] = e_nc1 / norm_e
    w_vec[i2] = e_nc2 / norm_e
    if "commit_diesel_backup" in idx and diesel_avail_cap(variables[idx["commit_diesel_backup"]]):
        w_vec[idx["commit_diesel_backup"]] = -min(dies_energy_kwh / norm_e, 1.0)
    if "activate_bess_discharge" in idx and diesel_avail_cap(variables[idx["activate_bess_discharge"]]):
        w_vec[idx["activate_bess_discharge"]] = -min(bess_shift_kwh / norm_e, 1.0)

    # Target safe grid+RES fraction computed from true hourly unbacked stress (never masked by midday surplus)
    effective_unbacked = max(hourly_unbacked_kwh, 0.75 * full_unbacked_kwh)
    safe_supply_ratio = max(0.0, min(1.0, 1.0 - effective_unbacked / norm_e))
    # Apply quadratic balance (w^T x - safe_supply_ratio)^2 whenever hourly net demand threatens feeder/trafo limits
    if safe_supply_ratio < 0.96:
        # Expand lambda_therm * (sum w_i x_i - c)^2 = lam_therm*(sum w_i^2 x_i - 2c sum w_i x_i + 2 sum_{i<j} w_i w_j x_i x_j + c^2)
        for i in range(n):
            if abs(w_vec[i]) > 1e-9:
                q_pen[i, i] += lam_therm * (w_vec[i] ** 2 - 2.0 * safe_supply_ratio * w_vec[i])
            for j in range(i + 1, n):
                if abs(w_vec[i] * w_vec[j]) > 1e-9:
                    _add_pair(i, j, 2.0 * lam_therm * w_vec[i] * w_vec[j])
        pen_const += lam_therm * (safe_supply_ratio ** 2)

    q_total = q_obj + q_pen

    return QUBOMatrixModel(
        problem_id=problem_id,
        scenario_id=scenario.scenario_id,
        num_variables=n,
        variables=variables,
        q_matrix=[[round(float(val), 8) for val in row] for row in q_total],
        q_objective=[[round(float(val), 8) for val in row] for row in q_obj],
        q_penalty=[[round(float(val), 8) for val in row] for row in q_pen],
        constant_offset=round(float(const_obj), 6),
        penalty_offset=round(float(pen_const), 6),
        penalty_weights=penalty_metadata,
        metadata={
            "window_hours": [w_s, w_e],
            "window_demand_kwh": round(dem_w, 3),
            "window_res_kwh": round(res_w, 3),
            "window_grid_safe_cap_kwh": round(grid_cap_kwh, 3),
            "safe_supply_ratio": round(safe_supply_ratio, 4),
            "symmetry_convention": "symmetric_quadratic_form_xT_Q_x",
        },
    )


def diesel_avail_cap(v: QuantumVariableSpec) -> bool:
    return bool(v.available and v.capacity_kw > 0.0)


def evaluate_qubo_components(qubo: QUBOMatrixModel, x: list[int] | np.ndarray) -> dict[str, Any]:
    """Evaluate exact Q_total(x), Q_objective(x), and Q_penalty(x) separately plus violated constraints."""
    xv = np.asarray(x, dtype=float)
    if xv.shape != (qubo.num_variables,):
        raise QUBOFormulationError(f"Expected binary vector of length {qubo.num_variables}, got {xv.shape}")
    if not np.all((xv == 0.0) | (xv == 1.0)):
        raise QUBOFormulationError("QUBO decision vector must be strictly binary (0/1).")

    q_obj = np.asarray(qubo.q_objective, dtype=float)
    q_pen = np.asarray(qubo.q_penalty, dtype=float)

    obj_val = float(xv @ q_obj @ xv) + qubo.constant_offset
    pen_val = float(xv @ q_pen @ xv) + qubo.penalty_offset
    tot_val = obj_val + pen_val

    # Check hard constraint rules explicitly for clear reporting
    reasons: list[str] = []
    idx = {v.name: v.index for v in qubo.variables}
    for v in qubo.variables:
        if not v.available and xv[v.index] > 0.5:
            reasons.append(f"Selected unavailable asset/action {v.name!r}")

    if xv[idx["restore_noncrit_commercial"]] > 0.5 and xv[idx["restore_critical_feeder"]] < 0.5:
        reasons.append("Precedence violation: non-critical commercial load restored while critical feeder shed.")
    if xv[idx["restore_noncrit_deferrable"]] > 0.5 and xv[idx["restore_critical_feeder"]] < 0.5:
        reasons.append("Precedence violation: deferrable non-critical load restored while critical feeder shed.")
    if xv[idx["restore_noncrit_deferrable"]] > 0.5 and xv[idx["restore_noncrit_commercial"]] < 0.5:
        reasons.append("Tier order violation: tier-2 deferrable restored before tier-1 commercial.")

    return {
        "qubo_total_energy": round(tot_val, 6),
        "qubo_objective_value": round(obj_val, 6),
        "qubo_penalty_violation": round(pen_val, 6),
        "is_qubo_constraint_valid": len(reasons) == 0,
        "penalty_reasons": reasons,
    }


def run_penalty_sensitivity(
    network: NetworkModel,
    forecast: ForecastWindow,
    scenario: ScenarioDefinition,
    *,
    multipliers: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 5.0),
    cfg: QuantumConfig | None = None,
) -> list[dict[str, Any]]:
    """Measure exact optimum stability & objective-vs-penalty ratio across penalty multipliers."""
    from quantum.qubo.classical_solver import solve_qubo_exact

    cfg = cfg or load_quantum_config()
    rows: list[dict[str, Any]] = []
    for mult in multipliers:
        scaled = {
            k: round(float(v) * mult, 6) for k, v in cfg.penalties.items()
        }
        q_model = build_recovery_qubo(
            network, forecast, scenario, problem_id="discrete_recovery_v1", penalty_scale_override=scaled, cfg=cfg
        )
        sol = solve_qubo_exact(q_model)
        eval_res = evaluate_qubo_components(q_model, sol.best_binary_vector)
        rows.append({
            "penalty_multiplier": mult,
            "best_bitstring": sol.best_bitstring,
            "best_qubo_total_energy": sol.best_qubo_total_energy,
            "best_qubo_objective_value": sol.best_qubo_objective_value,
            "best_penalty_violation": sol.best_penalty_violation,
            "is_qubo_constraint_valid": eval_res["is_qubo_constraint_valid"],
            "penalty_reasons": eval_res["penalty_reasons"],
            "ref_span": q_model.penalty_weights["ref_span_energy_cost"],
        })
    return rows
