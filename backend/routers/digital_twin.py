"""FastAPI routes for Digital Twin, Scenarios, MILP Optimization, and AC Validation (DT-8)."""

from __future__ import annotations

from pathlib import Path
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.security.auth import require_rate_limit, require_simulation_role
from digital_twin.core.config_loader import load_dt_config
from digital_twin.core.exceptions import DigitalTwinError
from digital_twin.core.models import ScenarioDefinition
from digital_twin.network import load_simbench_network
from digital_twin.optimization import VALID_OPTIMIZATION_MODES
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window
from digital_twin.services.dt_service import (
    create_and_persist_scenario,
    execute_optimization_pipeline,
    fetch_optimization_run,
    fetch_optimization_validation,
    get_digital_twin_network_view,
    get_digital_twin_status,
    list_all_scenarios,
)
from digital_twin.services.persistence_service import get_scenario
from digital_twin.simulation import solve_ac_power_flow
from digital_twin.topology import analyze_topology
from data_platform.db.models import OptimizationResult
from data_platform.db.session import get_session_factory, is_postgres_available
from sqlalchemy import select

router = APIRouter(tags=["digital-twin-optimization"])


class ScenarioCreateRequest(BaseModel):
    scenario_id: str = Field(..., min_length=2, max_length=120)
    scenario_type: str = Field(default="custom", max_length=64)
    description: str = Field(default="User-defined disturbance scenario")
    subnet: str = Field(default="LV1.101")
    demand_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    solar_multiplier: float = Field(default=1.0, ge=0.0, le=2.0)
    wind_multiplier: float = Field(default=1.0, ge=0.0, le=2.0)
    battery_available: bool = True
    diesel_cap_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    grid_available: bool = True
    outage_lines: list[str] = Field(default_factory=list)
    disturbance_start_hour: int = Field(default=0, ge=0, le=24)
    disturbance_end_hour: int = Field(default=24, ge=1, le=24)
    critical_load_share: float = Field(default=0.45, ge=0.0, le=1.0)


class OptimizationRunRequest(BaseModel):
    scenario_id: str = Field(default="baseline_normal")
    mode: str = Field(default="baseline_economic")
    subnet: str = Field(default="LV1.101")
    asset_mode: str = Field(default="simbench_lv1_hybrid_india_wind")
    horizon_hours: int = Field(default=24, ge=1, le=168)
    demand_task: str = Field(default="demand_nldc_hourly")
    allow_fallback: bool = True


@router.get("/api/digital-twin/network")
def api_get_network(
    subnet: str = Query(default="LV1.101"),
    asset_mode: str = Query(default="simbench_lv1_hybrid_india_wind"),
):
    try:
        return get_digital_twin_network_view(subnet=subnet, asset_mode=asset_mode)
    except DigitalTwinError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/digital-twin/status")
def api_get_status():
    return get_digital_twin_status()


@router.get("/api/scenarios")
def api_list_scenarios():
    return {"scenarios": list_all_scenarios()}


@router.post("/api/scenarios", status_code=201, dependencies=[
    Depends(require_simulation_role("administrator", "operator")),
    Depends(require_rate_limit("scenario_create", max_requests=25)),
])
def api_create_scenario(req: ScenarioCreateRequest):
    sc = ScenarioDefinition(
        scenario_id=req.scenario_id,
        scenario_type=req.scenario_type,
        description=req.description,
        subnet=req.subnet,
        demand_multiplier=req.demand_multiplier,
        solar_multiplier=req.solar_multiplier,
        wind_multiplier=req.wind_multiplier,
        battery_available=req.battery_available,
        diesel_cap_ratio=req.diesel_cap_ratio,
        grid_available=req.grid_available,
        outage_lines=req.outage_lines,
        disturbance_start_hour=req.disturbance_start_hour,
        disturbance_end_hour=req.disturbance_end_hour,
        critical_load_share=req.critical_load_share,
    )
    saved = create_and_persist_scenario(sc)
    return {"status": "created", "scenario": saved}


@router.post("/api/optimization/run", dependencies=[
    Depends(require_simulation_role("administrator", "operator")),
    Depends(require_rate_limit("milp_direct", max_requests=10)),
])
def api_run_optimization(req: OptimizationRunRequest):
    if req.mode not in VALID_OPTIMIZATION_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid optimization mode {req.mode!r}. Expected one of {VALID_OPTIMIZATION_MODES}.",
        )
    try:
        return execute_optimization_pipeline(
            scenario_id=req.scenario_id,
            mode=req.mode,
            subnet=req.subnet,
            asset_mode=req.asset_mode,
            horizon_hours=req.horizon_hours,
            demand_task=req.demand_task,
            allow_fallback=req.allow_fallback,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DigitalTwinError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/optimization/runs")
def api_list_optimization_runs(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rows = (
                    sess.execute(select(OptimizationResult).order_by(OptimizationResult.optimization_id.desc()).limit(limit))
                    .scalars()
                    .all()
                )
                return {
                    "runs": [
                        {
                            "run_id": r.optimization_id,
                            "scenario_id": r.scenario_id,
                            "solver_name": r.solver_name,
                            "objective_value": r.objective_value,
                            "solve_time_seconds": r.solve_time_seconds,
                            "feasible": r.feasible,
                            "mode": r.schedule_json.get("mode") if isinstance(r.schedule_json, dict) else None,
                            "created_at": r.created_at,
                        }
                        for r in rows
                    ]
                }
        except Exception:
            pass
    return {"runs": []}


class SimulateSnapshotRequest(BaseModel):
    scenario_id: str = Field(default="baseline_normal")
    hour: int = Field(default=19, ge=0, le=23)
    subnet: str = Field(default="LV1.101")
    asset_mode: str = Field(default="simbench_lv1_hybrid_india_wind")


@router.post("/api/digital-twin/simulate", dependencies=[
    Depends(require_rate_limit("digital_twin_simulate", max_requests=30)),
])
def api_simulate_digital_twin_snapshot(req: SimulateSnapshotRequest) -> dict[str, Any]:
    """Compare Normal vs Disturbed SimBench AC Newton-Raphson power-flow snapshot at a target hour (UI-5)."""
    cfg = load_dt_config()
    builtins = get_builtin_scenarios(req.subnet, cfg)
    if req.scenario_id in builtins:
        sc = builtins[req.scenario_id]
    else:
        db_row = get_scenario(req.scenario_id)
        if db_row is None:
            raise HTTPException(status_code=404, detail=f"Scenario {req.scenario_id!r} not found.")
        sc = ScenarioDefinition(**db_row["parameters"])

    net = load_simbench_network(req.subnet, asset_mode=req.asset_mode, cfg=cfg)
    fc = generate_ml_forecast_window(net, horizon_hours=24, cfg=cfg)
    sc_net, sc_fc, sc_summary = apply_scenario_to_inputs(net, fc, sc)

    def _run_hour_pf(n_obj, f_obj, outage_list):
        tot_p = max(sum(l.p_nominal_kw for l in n_obj.loads.values()), 1e-6)
        tot_q = sum(l.q_nominal_kvar for l in n_obj.loads.values())
        tot_sol = max(sum(r.p_rated_kw for r in n_obj.res_units.values() if r.res_type == "solar"), 1e-6)
        tot_wnd = max(sum(r.p_rated_kw for r in n_obj.res_units.values() if r.res_type == "wind"), 1e-6)
        d_hr = f_obj.demand_kw[req.hour]
        s_hr = f_obj.solar_kw[req.hour]
        w_hr = f_obj.wind_kw[req.hour]
        bus_p, bus_q = {}, {}
        for l in n_obj.loads.values():
            w = l.p_nominal_kw / tot_p
            wq = l.q_nominal_kvar / max(abs(tot_q), 1e-6) if abs(tot_q) > 1e-6 else 0.0
            bus_p[l.bus_id] = bus_p.get(l.bus_id, 0.0) - w * d_hr
            bus_q[l.bus_id] = bus_q.get(l.bus_id, 0.0) - wq * abs(tot_q) * (d_hr / tot_p)
        for r in n_obj.res_units.values():
            if r.res_type == "solar":
                bus_p[r.bus_id] = bus_p.get(r.bus_id, 0.0) + (r.p_rated_kw / tot_sol) * s_hr
            else:
                bus_p[r.bus_id] = bus_p.get(r.bus_id, 0.0) + (r.p_rated_kw / tot_wnd) * w_hr
        pf = solve_ac_power_flow(n_obj, bus_p, bus_q, outage_lines=outage_list, grid_available=(n_obj.grid_import_limit_kw > 0))
        topo = analyze_topology(n_obj, outage_lines=outage_list, grid_available=(n_obj.grid_import_limit_kw > 0))
        return {
            "hour": req.hour,
            "demand_kw": round(d_hr, 3),
            "solar_kw": round(s_hr, 3),
            "wind_kw": round(w_hr, 3),
            "converged": pf.converged,
            "min_v_pu": pf.min_voltage_pu,
            "max_v_pu": pf.max_voltage_pu,
            "max_line_loading_pct": pf.max_line_loading_pct,
            "max_trafo_loading_pct": pf.max_trafo_loading_pct,
            "ac_losses_kw": pf.total_losses_kw,
            "bus_voltages_pu": pf.bus_voltages_pu,
            "line_loading_pct": pf.line_loading_pct,
            "trafo_loading_pct": pf.trafo_loading_pct,
            "islanded_buses": topo.islanded_buses,
            "is_radial": topo.is_radial_main_component,
        }

    return {
        "scenario_id": sc.scenario_id,
        "scenario_summary": sc_summary,
        "network_origin_notice": "SimBench LV1.101 German 50Hz Distribution Benchmark (shape-scaled with Indian ML forecasts).",
        "normal_state": _run_hour_pf(net, fc, []),
        "disturbed_state": _run_hour_pf(sc_net, sc_fc, sc.outage_lines),
    }


@router.get("/api/resilience/summary")
def api_resilience_summary() -> dict[str, Any]:
    """Return measured scenario resilience & quantum-vs-MILP metrics from verified DT & Quantum benchmarks (UI-10)."""
    cfg = load_dt_config()
    dt_path = cfg.project_root / "reports" / "digital_twin" / "dt_benchmark_results.json"
    q_path = cfg.project_root / "reports" / "quantum" / "quantum_benchmark_results.json"
    dt_data = json.loads(dt_path.read_text(encoding="utf-8")) if dt_path.exists() else {}
    q_data = json.loads(q_path.read_text(encoding="utf-8")) if q_path.exists() else {}
    return {
        "dt_available": bool(dt_data),
        "quantum_available": bool(q_data),
        "dt_scenarios": dt_data.get("scenario_benchmarks", []),
        "dt_6_mode_sweep": dt_data.get("baseline_6_mode_sweep", []),
        "quantum_scenarios": q_data.get("scenario_benchmarks", []),
        "scaling_sweep": q_data.get("qubit_scaling_sweep", []),
        "depth_and_shot_sweep": q_data.get("depth_and_shot_sweep", []),
        "formula_note": (
            "All metrics (Critical Served %, Unserved Energy kWh, Renewable Utilization %, Trafo Loading %, Cost) "
            "are directly measured KPIs; no unvalidated composite index is invented."
        ),
    }


@router.get("/api/optimization/{run_id}")
def api_get_optimization_run(run_id: int):
    row = fetch_optimization_run(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Optimization run_id={run_id} not found.")
    return row


@router.get("/api/optimization/{run_id}/validation")
def api_get_optimization_validation(run_id: int):
    row = fetch_optimization_validation(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Validation report for run_id={run_id} not found.")
    return row
