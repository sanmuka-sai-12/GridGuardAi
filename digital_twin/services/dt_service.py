"""Unified Digital Twin orchestration service for FastAPI and CLI consumers (DT-8)."""

from __future__ import annotations

from typing import Any

from data_platform.db.session import is_postgres_available
from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.models import ScenarioDefinition
from digital_twin.network import load_simbench_network
from digital_twin.optimization import VALID_OPTIMIZATION_MODES, solve_milp_dispatch
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services.forecast_adapter import generate_ml_forecast_window
from digital_twin.services.persistence_service import (
    get_optimization_run,
    get_optimization_validation,
    get_scenario,
    list_scenarios,
    persist_optimization_run,
    upsert_scenario,
)
from digital_twin.topology import analyze_topology
from digital_twin.validation import validate_dispatch_schedule
from ml.registry import list_registered_models


def get_digital_twin_network_view(
    *,
    subnet: str | None = None,
    asset_mode: str | None = None,
    cfg: DTConfig | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_dt_config()
    net = load_simbench_network(subnet, asset_mode=asset_mode, cfg=cfg)
    topo = analyze_topology(net)
    return {
        "network_summary": net.to_summary_dict(),
        "topology": {
            "total_buses": topo.total_buses,
            "connected_buses": topo.connected_buses,
            "is_fully_connected": topo.is_fully_connected,
            "is_radial": topo.is_radial_main_component,
            "active_lines": topo.active_lines,
        },
        "buses": [
            {
                "bus_id": b.bus_id,
                "voltage_kv": b.voltage_kv,
                "is_slack": b.is_slack,
                "vm_min_pu": b.vm_min_pu,
                "vm_max_pu": b.vm_max_pu,
                "x_coord": b.x_coord,
                "y_coord": b.y_coord,
            }
            for b in net.buses.values()
        ],
        "lines": [
            {
                "line_id": l.line_id,
                "from_bus": l.from_bus,
                "to_bus": l.to_bus,
                "line_type": l.line_type,
                "length_km": l.length_km,
                "i_max_ka": l.i_max_ka,
                "loading_max_pct": l.loading_max_pct,
                "in_service": l.in_service,
            }
            for l in net.lines.values()
        ],
        "transformers": [
            {
                "trafo_id": tr.trafo_id,
                "hv_bus": tr.hv_bus,
                "lv_bus": tr.lv_bus,
                "s_mva": tr.s_mva,
                "vm_hv_kv": tr.vm_hv_kv,
                "vm_lv_kv": tr.vm_lv_kv,
                "loading_max_pct": tr.loading_max_pct,
                "in_service": tr.in_service,
            }
            for tr in net.transformers.values()
        ],
        "loads": [
            {"load_id": ld.load_id, "bus_id": ld.bus_id, "p_nominal_kw": ld.p_nominal_kw, "q_nominal_kvar": ld.q_nominal_kvar}
            for ld in net.loads.values()
        ],
        "res_units": [
            {"res_id": r.res_id, "bus_id": r.bus_id, "res_type": r.res_type, "p_rated_kw": r.p_rated_kw}
            for r in net.res_units.values()
        ],
        "storage_units": [
            {
                "storage_id": s.storage_id,
                "bus_id": s.bus_id,
                "energy_capacity_kwh": s.energy_capacity_kwh,
                "effective_energy_kwh": s.effective_energy_kwh,
                "max_discharge_kw": s.max_discharge_kw,
                "soh_health_factor": s.soh_health_factor,
            }
            for s in net.storage_units.values()
        ],
        "diesel_units": [
            {"unit_id": d.unit_id, "bus_id": d.bus_id, "rated_kw": d.rated_kw, "min_load_kw": d.min_load_kw}
            for d in net.diesel_units.values()
        ],
        "decision_support_notice": "Simulation and optimization only; zero physical SCADA actuation endpoints.",
    }


def get_digital_twin_status(cfg: DTConfig | None = None) -> dict[str, Any]:
    cfg = cfg or load_dt_config()
    try:
        from pyomo.contrib.appsi.solvers import Highs

        solver_ok = bool(Highs().available())
    except Exception:
        solver_ok = False

    reg = list_registered_models()
    return {
        "status": "operational",
        "project_version": "v5.2-dt-1.0",
        "dataset_version": cfg.dataset_version,
        "default_subnet": cfg.default_subnet,
        "default_asset_mode": cfg.default_asset_mode,
        "highs_milp_available": solver_ok,
        "postgres_available": is_postgres_available(),
        "ml_models_registered": len(reg),
        "supported_optimization_modes": list(VALID_OPTIMIZATION_MODES),
        "builtin_scenarios": sorted(get_builtin_scenarios(cfg.default_subnet, cfg).keys()),
    }


def list_all_scenarios(cfg: DTConfig | None = None) -> list[dict[str, Any]]:
    cfg = cfg or load_dt_config()
    builtins = get_builtin_scenarios(cfg.default_subnet, cfg)
    db_list = list_scenarios()
    merged: dict[str, dict[str, Any]] = {
        k: {"scenario_id": k, "scenario_type": v.scenario_type, "network_name": f"SimBench_{v.subnet}", "parameters": v.to_dict()}
        for k, v in builtins.items()
    }
    for row in db_list:
        merged[row["scenario_id"]] = row
    return sorted(merged.values(), key=lambda x: x["scenario_id"])


def create_and_persist_scenario(scenario: ScenarioDefinition) -> dict[str, Any]:
    return upsert_scenario(scenario)


def execute_optimization_pipeline(
    *,
    scenario_id: str = "baseline_normal",
    mode: str = "baseline_economic",
    subnet: str = "LV1.101",
    asset_mode: str = "simbench_lv1_hybrid_india_wind",
    horizon_hours: int = 24,
    demand_task: str = "demand_nldc_hourly",
    allow_fallback: bool = True,
    cfg: DTConfig | None = None,
) -> dict[str, Any]:
    """Run Forecast -> Scenario -> MILP -> Independent AC PF Validation and persist results."""
    cfg = cfg or load_dt_config()
    builtins = get_builtin_scenarios(subnet, cfg)
    if scenario_id in builtins:
        scenario = builtins[scenario_id]
    else:
        db_row = get_scenario(scenario_id)
        if db_row is None:
            raise KeyError(f"Scenario {scenario_id!r} not found.")
        raw_p = db_row.get("parameters", {})
        scenario = ScenarioDefinition(
            scenario_id=scenario_id,
            scenario_type=db_row.get("scenario_type", "custom"),
            description=raw_p.get("description", "Custom API scenario"),
            subnet=raw_p.get("subnet", subnet),
            demand_multiplier=float(raw_p.get("demand_multiplier", 1.0)),
            solar_multiplier=float(raw_p.get("solar_multiplier", 1.0)),
            wind_multiplier=float(raw_p.get("wind_multiplier", 1.0)),
            battery_available=bool(raw_p.get("battery_available", True)),
            diesel_cap_ratio=float(raw_p.get("diesel_cap_ratio", 1.0)),
            grid_available=bool(raw_p.get("grid_available", True)),
            outage_lines=list(raw_p.get("outage_lines", [])),
            disturbance_start_hour=int(raw_p.get("disturbance_start_hour", 0)),
            disturbance_end_hour=int(raw_p.get("disturbance_end_hour", horizon_hours)),
            critical_load_share=float(raw_p.get("critical_load_share", 0.45)),
        )

    base_net = load_simbench_network(scenario.subnet, asset_mode=asset_mode, cfg=cfg)
    fc = generate_ml_forecast_window(base_net, horizon_hours=horizon_hours, demand_task=demand_task, cfg=cfg)
    base_net = load_simbench_network(
        scenario.subnet,
        asset_mode=asset_mode,
        soh_health_factor=fc.battery_soh_pct / 100.0,
        cfg=cfg,
    )
    sc_net, sc_fc, sc_sum = apply_scenario_to_inputs(base_net, fc, scenario)

    schedule = solve_milp_dispatch(
        sc_net,
        sc_fc,
        mode=mode,
        critical_load_share=scenario.critical_load_share,
        outage_lines=scenario.outage_lines,
        allow_fallback=allow_fallback,
        cfg=cfg,
    )
    validation = validate_dispatch_schedule(
        sc_net,
        sc_fc,
        schedule,
        outage_lines=scenario.outage_lines,
        cfg=cfg,
    )

    sched_dict = schedule.to_dict()
    sched_dict["ml_provenance"] = sc_fc.ml_provenance
    sched_dict["scenario_summary"] = sc_sum
    val_dict = validation.to_dict()

    run_id = persist_optimization_run(scenario, sched_dict, val_dict)
    return {
        "run_id": run_id,
        "scenario_id": scenario.scenario_id,
        "mode": mode,
        "subnet": scenario.subnet,
        "solver_status": schedule.termination_condition,
        "is_optimal": schedule.is_optimal,
        "is_feasible": schedule.is_feasible,
        "fallback_used": schedule.fallback_used,
        "validation_status": validation.validation_status,
        "grid_feasible": validation.grid_feasible,
        "cost_breakdown": schedule.cost_breakdown,
        "kpis": schedule.kpis,
        "validation_summary": {
            "min_bus_voltage_pu": validation.min_bus_voltage_pu,
            "max_bus_voltage_pu": validation.max_bus_voltage_pu,
            "max_line_loading_pct": validation.max_line_loading_pct,
            "max_trafo_loading_pct": validation.max_trafo_loading_pct,
            "total_ac_losses_kwh": validation.total_ac_losses_kwh,
            "islanded_buses": validation.islanded_buses,
            "failure_reasons": validation.failure_reasons,
        },
        "ml_provenance": sc_fc.ml_provenance,
    }


def fetch_optimization_run(run_id: int) -> dict[str, Any] | None:
    return get_optimization_run(run_id)


def fetch_optimization_validation(run_id: int) -> dict[str, Any] | None:
    return get_optimization_validation(run_id)
