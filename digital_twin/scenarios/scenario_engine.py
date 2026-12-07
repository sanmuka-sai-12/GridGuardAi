"""Reproducible scenario & disturbance engine for Digital Twin and MILP benchmarks (DT-4)."""

from __future__ import annotations

import copy
from typing import Any

from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.models import ForecastWindow, NetworkModel, ScenarioDefinition


def get_builtin_scenarios(subnet: str = "LV1.101", cfg: DTConfig | None = None) -> dict[str, ScenarioDefinition]:
    """Return the complete catalog of 8+ deterministic required operational disturbance scenarios."""
    cfg = cfg or load_dt_config()
    seed = cfg.random_seed
    return {
        "baseline_normal": ScenarioDefinition(
            scenario_id="baseline_normal",
            scenario_type="baseline",
            description="Normal distribution operation with ML forecast load/PV and full asset availability.",
            subnet=subnet,
            random_seed=seed,
            assumptions={"source": "v5.2/scenario.json:baseline_normal"},
        ),
        "solar_collapse": ScenarioDefinition(
            scenario_id="solar_collapse",
            scenario_type="renewable_shock",
            description="Cloudburst/eclipse reducing solar generation by 80% during daytime [08:00..17:00].",
            subnet=subnet,
            solar_multiplier=0.20,
            disturbance_start_hour=8,
            disturbance_end_hour=17,
            random_seed=seed,
            assumptions={"source": "v5.2/scenario.json:solar_collapse"},
        ),
        "wind_failure": ScenarioDefinition(
            scenario_id="wind_failure",
            scenario_type="renewable_shock",
            description="Wind lull dropping wind generation to 15% across entire window.",
            subnet=subnet,
            wind_multiplier=0.15,
            disturbance_start_hour=0,
            disturbance_end_hour=24,
            random_seed=seed,
            assumptions={"source": "v5.2/scenario.json:wind_failure"},
        ),
        "demand_spike": ScenarioDefinition(
            scenario_id="demand_spike",
            scenario_type="demand_shock",
            description="Heatwave peak demand surge (+35% demand during hours [10:00..22:00], exceeding substation cap).",
            subnet=subnet,
            demand_multiplier=1.35,
            disturbance_start_hour=10,
            disturbance_end_hour=22,
            random_seed=seed,
            assumptions={"source": "v5.2/scenario.json:demand_spike_extended"},
        ),
        "line_outage": ScenarioDefinition(
            scenario_id="line_outage",
            scenario_type="network_contingency",
            description="N-1 radial feeder contingency removing LV1.101 Line 10 (islands Bus 1 unless served locally).",
            subnet=subnet,
            outage_lines=["LV1.101 Line 10"] if subnet == "LV1.101" else [],
            disturbance_start_hour=0,
            disturbance_end_hour=24,
            random_seed=seed,
            assumptions={"note": "Uses physical LV1.101 radial branch LV1.101 Line 10 instead of EHV dcline 5."},
        ),
        "battery_failure": ScenarioDefinition(
            scenario_id="battery_failure",
            scenario_type="storage_outage",
            description="BESS inverter trip disabling battery charging and discharging over full horizon.",
            subnet=subnet,
            battery_available=False,
            disturbance_start_hour=0,
            disturbance_end_hour=24,
            random_seed=seed,
            assumptions={"source": "v5.2/scenario.json:battery_failure"},
        ),
        "diesel_unavailable": ScenarioDefinition(
            scenario_id="diesel_unavailable",
            scenario_type="generator_outage",
            description="Diesel backup generator forced offline (0% availability) + peak surge stress.",
            subnet=subnet,
            demand_multiplier=1.20,
            diesel_cap_ratio=0.0,
            disturbance_start_hour=10,
            disturbance_end_hour=22,
            random_seed=seed,
            assumptions={"source": "required_dt4_diesel_unavailable"},
        ),
        "diesel_limitation": ScenarioDefinition(
            scenario_id="diesel_limitation",
            scenario_type="fuel_constraint",
            description="Fuel supply shortage capping backup diesel output at 40% rated capacity.",
            subnet=subnet,
            demand_multiplier=1.20,
            diesel_cap_ratio=0.40,
            disturbance_start_hour=0,
            disturbance_end_hour=24,
            random_seed=seed,
            assumptions={"source": "v5.2/scenario.json:diesel_limitation"},
        ),
        "multi_disturbance": ScenarioDefinition(
            scenario_id="multi_disturbance",
            scenario_type="compound_emergency",
            description="Compound emergency: +30% demand surge, 80% solar collapse [08..18], BESS trip, diesel 50%.",
            subnet=subnet,
            demand_multiplier=1.30,
            solar_multiplier=0.20,
            wind_multiplier=0.50,
            battery_available=False,
            diesel_cap_ratio=0.50,
            disturbance_start_hour=8,
            disturbance_end_hour=18,
            random_seed=seed,
            assumptions={"source": "required_dt4_multiple_simultaneous_disturbances"},
        ),
        "grid_blackout_islanded": ScenarioDefinition(
            scenario_id="grid_blackout_islanded",
            scenario_type="grid_outage_infeasibility_probe",
            description="Upstream grid blackout with battery + diesel offline -> tests MILP infeasibility & load shed detection.",
            subnet=subnet,
            demand_multiplier=1.20,
            grid_available=False,
            battery_available=False,
            diesel_cap_ratio=0.0,
            disturbance_start_hour=0,
            disturbance_end_hour=24,
            random_seed=seed,
            assumptions={"purpose": "Negative physical stress check for emergency/infeasible handling."},
        ),
    }


def apply_scenario_to_inputs(
    network: NetworkModel,
    forecast: ForecastWindow,
    scenario: ScenarioDefinition,
) -> tuple[NetworkModel, ForecastWindow, dict[str, Any]]:
    """Return cloned ``(scenario_network, scenario_forecast, summary)`` with zero source mutation."""
    net_out = copy.deepcopy(network)
    fc_out = copy.deepcopy(forecast)

    # Apply time-windowed shock multipliers onto demand, solar, and wind trajectories
    s_hr = max(0, scenario.disturbance_start_hour)
    e_hr = min(fc_out.horizon_hours, scenario.disturbance_end_hour)
    for t in range(fc_out.horizon_hours):
        if s_hr <= t < e_hr:
            fc_out.demand_kw[t] = round(fc_out.demand_kw[t] * scenario.demand_multiplier, 4)
            fc_out.demand_p10_kw[t] = round(fc_out.demand_p10_kw[t] * scenario.demand_multiplier, 4)
            fc_out.demand_p90_kw[t] = round(fc_out.demand_p90_kw[t] * scenario.demand_multiplier, 4)
            fc_out.solar_kw[t] = round(fc_out.solar_kw[t] * scenario.solar_multiplier, 4)
            fc_out.solar_p10_kw[t] = round(fc_out.solar_p10_kw[t] * scenario.solar_multiplier, 4)
            fc_out.solar_p90_kw[t] = round(fc_out.solar_p90_kw[t] * scenario.solar_multiplier, 4)
            fc_out.wind_kw[t] = round(fc_out.wind_kw[t] * scenario.wind_multiplier, 4)

    # Apply asset availability overrides strictly on the cloned network
    if not scenario.battery_available:
        net_out.storage_units = {}
    elif scenario.initial_soc_ratio is not None:
        from dataclasses import replace

        net_out.storage_units = {
            k: replace(v, soc_initial_ratio=float(scenario.initial_soc_ratio))
            for k, v in net_out.storage_units.items()
        }

    if scenario.diesel_cap_ratio <= 0.0:
        net_out.diesel_units = {}
    elif scenario.diesel_cap_ratio < 1.0:
        from dataclasses import replace

        net_out.diesel_units = {
            k: replace(
                v,
                rated_kw=v.rated_kw * scenario.diesel_cap_ratio,
                min_load_kw=min(v.min_load_kw, v.rated_kw * scenario.diesel_cap_ratio),
            )
            for k, v in net_out.diesel_units.items()
        }

    if not scenario.grid_available:
        net_out.grid_import_limit_kw = 0.0
        net_out.grid_export_limit_kw = 0.0

    # Mark outaged lines explicitly on the cloned NetworkModel
    if scenario.outage_lines:
        from dataclasses import replace

        out_set = set(scenario.outage_lines)
        net_out.lines = {
            k: (replace(v, in_service=False) if k in out_set else v)
            for k, v in net_out.lines.items()
        }

    summary = {
        "scenario_id": scenario.scenario_id,
        "scenario_type": scenario.scenario_type,
        "window_hours": [s_hr, e_hr],
        "peak_demand_kw": round(max(fc_out.demand_kw), 3),
        "peak_solar_kw": round(max(fc_out.solar_kw), 3),
        "battery_enabled": len(net_out.storage_units) > 0,
        "diesel_cap_kw": round(sum(d.rated_kw for d in net_out.diesel_units.values()), 3),
        "grid_enabled": net_out.grid_import_limit_kw > 0.0,
        "outage_lines": scenario.outage_lines,
    }
    return net_out, fc_out, summary
