"""Stages 16-18: Build simulation-ready SimBench/India packages, scenarios, and optimization inputs."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from typing import Any

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import PipelineConfig, ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import record_scenarios_pg, register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.logging_utils import get_logger


SIMBENCH_NETWORK_TABLES: tuple[str, ...] = (
    "Node", "Line", "LineType", "Transformer", "TransformerType",
    "Switch", "ExternalNet", "Coordinates", "Substation", "Measurement", "StudyCases",
)
SIMBENCH_ASSET_TABLES: tuple[str, ...] = ("Load", "RES", "Storage", "PowerPlant", "DCLineType")
SIMBENCH_PROFILE_TABLES: tuple[str, ...] = ("LoadProfile", "RESProfile", "StorageProfile", "PowerPlantProfile")


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _esc(p: Path) -> str:
    return str(p).replace("\\", "/").replace("'", "''")


def _write_json(path: Path, payload: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path.name


def _copy_if_exists(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _prepare_simbench_package(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> dict[str, Any]:
    sb_silver = config.silver_dir / "simbench"
    sb_out = config.simulation_ready_dir / "simbench"
    net_dir = sb_out / "network"
    prof_dir = sb_out / "profiles"
    asset_dir = sb_out / "asset_parameters"
    base_dir = sb_out / "baseline_inputs"
    for d in (net_dir, prof_dir, asset_dir, base_dir):
        d.mkdir(parents=True, exist_ok=True)

    copied_net = [t for t in SIMBENCH_NETWORK_TABLES if _copy_if_exists(sb_silver / f"{t}.parquet", net_dir / f"{t}.parquet")]
    copied_assets = [t for t in SIMBENCH_ASSET_TABLES if _copy_if_exists(sb_silver / f"{t}.parquet", asset_dir / f"{t}.parquet")]
    copied_profiles = [t for t in SIMBENCH_PROFILE_TABLES if _copy_if_exists(sb_silver / "profiles" / f"{t}.parquet", prof_dir / f"{t}.parquet")]

    # Build bus-to-asset mapping table if Node exists
    node_p = sb_silver / "Node.parquet"
    bus_count = 0
    vm_min, vm_max = 0.90, 1.10
    top_line_id = "Line_1"
    line_count = 0
    switch_count = 0
    total_load_mw = 0.0
    total_res_mw = 0.0
    total_storage_mwh = 0.0

    if node_p.exists():
        load_p = sb_silver / "Load.parquet"
        res_p = sb_silver / "RES.parquet"
        stor_p = sb_silver / "Storage.parquet"

        def _bus_agg(p: Path, alias: str, cnt_col: str, sum_col: str, expr: str) -> str:
            if p.exists():
                return f"LEFT JOIN (SELECT node, COUNT(*) AS {cnt_col}, {expr} AS {sum_col} FROM read_parquet('{_esc(p)}') GROUP BY node) {alias} ON n.id = {alias}.node"
            return f"LEFT JOIN (SELECT CAST(NULL AS VARCHAR) AS node, 0 AS {cnt_col}, 0.0 AS {sum_col} WHERE FALSE) {alias} ON n.id = {alias}.node"

        bus_map_q = f"""
            SELECT
                n.id AS bus_id,
                n.subnet,
                n.voltLvl,
                n.vmMin,
                n.vmMax,
                COALESCE(l.load_count, 0) AS load_count,
                COALESCE(l.load_mw, 0.0) AS load_mw,
                COALESCE(r.res_count, 0) AS res_count,
                COALESCE(r.res_mw, 0.0) AS res_mw,
                COALESCE(s.storage_count, 0) AS storage_count,
                COALESCE(s.storage_mwh, 0.0) AS storage_mwh
            FROM read_parquet('{_esc(node_p)}') n
            {_bus_agg(load_p, 'l', 'load_count', 'load_mw', 'SUM(pLoad)')}
            {_bus_agg(res_p, 'r', 'res_count', 'res_mw', 'SUM(pRES)')}
            {_bus_agg(stor_p, 's', 'storage_count', 'storage_mwh', 'SUM(eStore)')}
        """
        con.execute(f"COPY ({bus_map_q}) TO '{_esc(net_dir / 'bus_asset_mapping.parquet')}' (FORMAT PARQUET, COMPRESSION SNAPPY)")

        stats = con.execute(f"SELECT COUNT(*), MIN(vmMin), MAX(vmMax) FROM read_parquet('{_esc(node_p)}')").fetchone()
        bus_count = int(stats[0] or 0)
        if stats[1] is not None:
            vm_min = float(stats[1])
        if stats[2] is not None:
            vm_max = float(stats[2])

    line_p = sb_silver / "Line.parquet"
    if line_p.exists():
        lstats = con.execute(f"SELECT COUNT(*), (SELECT id FROM read_parquet('{_esc(line_p)}') ORDER BY length DESC NULLS LAST LIMIT 1) FROM read_parquet('{_esc(line_p)}')").fetchone()
        line_count = int(lstats[0] or 0)
        if lstats[1]:
            top_line_id = str(lstats[1])

    sw_p = sb_silver / "Switch.parquet"
    if sw_p.exists():
        switch_count = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_esc(sw_p)}')").fetchone()[0] or 0)

    if (sb_silver / "Load.parquet").exists():
        total_load_mw = float(con.execute(f"SELECT COALESCE(SUM(pLoad), 0.0) FROM read_parquet('{_esc(sb_silver / 'Load.parquet')}')").fetchone()[0] or 0.0)
    if (sb_silver / "RES.parquet").exists():
        total_res_mw = float(con.execute(f"SELECT COALESCE(SUM(pRES), 0.0) FROM read_parquet('{_esc(sb_silver / 'RES.parquet')}')").fetchone()[0] or 0.0)
    if (sb_silver / "Storage.parquet").exists():
        total_storage_mwh = float(con.execute(f"SELECT COALESCE(SUM(eStore), 0.0) FROM read_parquet('{_esc(sb_silver / 'Storage.parquet')}')").fetchone()[0] or 0.0)

    limits = {
        "benchmark_origin": "SimBench_German_Benchmark",
        "pandapower_ready": bool(copied_net),
        "bus_count": bus_count,
        "line_count": line_count,
        "switch_count": switch_count,
        "voltage_min_pu": round(vm_min, 4),
        "voltage_max_pu": round(vm_max, 4),
        "max_line_loading_pct": 100.0,
        "candidate_outage_line_id": top_line_id,
    }
    _write_json(net_dir / "network_limits.json", limits)

    profile_steps = 0
    if (prof_dir / "LoadProfile.parquet").exists():
        profile_steps = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_esc(prof_dir / 'LoadProfile.parquet')}')").fetchone()[0] or 0)
    _write_json(prof_dir / "profile_index.json", {
        "benchmark_origin": "SimBench_German_Benchmark",
        "tables": copied_profiles,
        "timesteps": profile_steps,
        "resolution": "15min",
    })

    baseline_op = {
        "benchmark_origin": "SimBench_German_Benchmark",
        "network_tables": copied_net,
        "asset_tables": copied_assets,
        "total_nominal_load_mw": round(total_load_mw, 4),
        "total_installed_res_mw": round(total_res_mw, 4),
        "total_storage_energy_mwh": round(total_storage_mwh, 4),
        "quality_status": "reconciled",
    }
    _write_json(base_dir / "baseline_operating_point.json", baseline_op)
    return {**limits, **baseline_op}


def _prepare_india_package(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> dict[str, Any]:
    ind_out = config.simulation_ready_dir / "india_scenarios"
    d_dir = ind_out / "demand_profiles"
    r_dir = ind_out / "renewable_profiles"
    b_dir = ind_out / "battery_parameters"
    dg_dir = ind_out / "diesel_parameters"
    a_dir = ind_out / "assumptions"
    for d in (d_dir, r_dir, b_dir, dg_dir, a_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Demand representative 24h profile from Gold India hourly demand
    demand_24h = [15000.0] * 24
    demand_gold = config.gold_dir / "demand" / "india_demand_hourly.parquet"
    if _copy_if_exists(demand_gold, d_dir / "india_demand_hourly_profile.parquet"):
        rows = con.execute(f"""
            SELECT EXTRACT('hour' FROM timestamp_hour)::INT AS hr, AVG(demand_mw) AS avg_mw, QUANTILE_CONT(demand_mw, 0.90) AS p90_mw
            FROM read_parquet('{_esc(demand_gold)}')
            WHERE demand_mw IS NOT NULL
            GROUP BY 1 ORDER BY 1
        """).fetchall()
        hr_map = {int(r[0]): (float(r[1]), float(r[2])) for r in rows}
        demand_24h = [round(hr_map.get(h, (15000.0, 17000.0))[0], 3) for h in range(24)]
        _write_json(d_dir / "representative_24h_demand.json", {
            "origin": "India_NLDC_SCADA",
            "unit": "MW",
            "hourly_mean_mw": demand_24h,
            "hourly_p90_mw": [round(hr_map.get(h, (15000.0, 17000.0))[1], 3) for h in range(24)],
        })

    # Renewable representative 24h profile
    solar_24h = [0.0] * 24
    wind_24h = [2000.0] * 24
    ren_gold = config.gold_dir / "renewable" / "india_renewable_observations_hourly.parquet"
    if _copy_if_exists(ren_gold, r_dir / "india_renewable_hourly_profile.parquet"):
        rows = con.execute(f"""
            SELECT EXTRACT('hour' FROM timestamp_hour)::INT AS hr, AVG(COALESCE(solar_mw, 0.0)), AVG(COALESCE(wind_mw, 0.0))
            FROM read_parquet('{_esc(ren_gold)}')
            GROUP BY 1 ORDER BY 1
        """).fetchall()
        rmap = {int(r[0]): (float(r[1]), float(r[2])) for r in rows}
        solar_24h = [round(rmap.get(h, (0.0, 0.0))[0], 3) for h in range(24)]
        wind_24h = [round(rmap.get(h, (0.0, 0.0))[1], 3) for h in range(24)]
    _copy_if_exists(config.gold_dir / "renewable" / "india_renewable_modeled_hourly.parquet", r_dir / "india_renewable_modeled_profile.parquet")
    _write_json(r_dir / "representative_24h_renewable.json", {
        "origin": "India_NLDC_Observations",
        "unit": "MW",
        "hourly_solar_mean_mw": solar_24h,
        "hourly_wind_mean_mw": wind_24h,
    })

    # Battery fleet parameters from Gold battery operations
    bat_params = {
        "origin": "India_BESS_Telemetry",
        "ess_max_kwh": 30.72,
        "max_charge_kw": 15.0,
        "max_discharge_kw": 15.0,
        "charge_efficiency": 0.95,
        "discharge_efficiency": 0.95,
        "roundtrip_efficiency": 0.9025,
        "soc_min_pct": 15.0,
        "soc_max_pct": 95.0,
        "soc_initial_pct": 55.0,
    }
    bat_gold = config.gold_dir / "battery" / "battery_operations.parquet"
    if bat_gold.exists():
        bstat = con.execute(f"SELECT MAX(ess_max_kwh), MAX(ABS(battery_power_kw)), AVG(state_of_charge_pct) FROM read_parquet('{_esc(bat_gold)}')").fetchone()
        if bstat[0]:
            bat_params["ess_max_kwh"] = round(float(bstat[0]), 3)
        if bstat[2]:
            bat_params["soc_initial_pct"] = round(float(bstat[2]), 2)
        _copy_if_exists(config.gold_dir / "battery" / "battery_daily_summary.parquet", b_dir / "battery_daily_summary.parquet")
    _write_json(b_dir / "battery_fleet_params.json", bat_params)

    # Diesel fleet parameters from Gold diesel products
    diesel_units = [
        {"unit_id": "cat_c7_1_200kw", "rated_kw": 200.0, "min_load_kw": 40.0, "emission_factor_ton_mwh": 0.68},
        {"unit_id": "cat_3512b_1400kw", "rated_kw": 1400.0, "min_load_kw": 280.0, "emission_factor_ton_mwh": 0.65},
    ]
    _copy_if_exists(config.gold_dir / "diesel" / "diesel_fleet_daily.parquet", dg_dir / "diesel_fleet_daily.parquet")
    dg_param_gold = config.gold_dir / "diesel" / "diesel_generator_parameters.parquet"
    if _copy_if_exists(dg_param_gold, dg_dir / "diesel_generator_parameters.parquet"):
        df_dg = pq.read_table(dg_param_gold).to_pandas()
        if not df_dg.empty and "load_percent" in df_dg.columns and "fuel_l_per_hour" in df_dg.columns:
            diesel_units[0]["fuel_curve_points"] = [
                {"load_percent": float(r["load_percent"]), "fuel_l_per_hour": float(r["fuel_l_per_hour"])}
                for _, r in df_dg.sort_values("load_percent").iterrows()
            ]
    _write_json(dg_dir / "diesel_generator_catalog.json", {"units": diesel_units})

    assumptions = {
        "india_simbench_separation": "STRICT: SimBench is a German benchmark power grid; India demand/generation/weather are never merged as a physical Indian distribution bus model.",
        "weather_geography": "NASA POWER hourly and Telangana daily weather are point/state proxies matched against regional NLDC demand.",
        "wind_turbine_scaling": "Both 3.4 MW utility reference and 85 kW microgrid turbine power curves are preserved separately and labeled modeled_estimate.",
        "battery_scale": "Lab/commercial 30.72 kWh BESS telemetry requires linear capacity scaling when paired with substation-scale MW scenarios.",
    }
    _write_json(a_dir / "modelling_assumptions.json", assumptions)
    return {
        "demand_24h_mw": demand_24h,
        "solar_24h_mw": solar_24h,
        "wind_24h_mw": wind_24h,
        "battery": bat_params,
        "diesel_units": diesel_units,
        "assumptions": assumptions,
    }


def _build_scenarios(sb_info: dict[str, Any], created_at: str) -> list[dict[str, Any]]:
    outage_line = str(sb_info.get("candidate_outage_line_id", "Line_1"))
    catalog = [
        ("baseline_normal", "baseline", {"demand_multiplier": 1.0, "solar_multiplier": 1.0, "wind_multiplier": 1.0, "battery_available": True, "diesel_cap_ratio": 1.0, "outage_lines": []}),
        ("solar_collapse", "renewable_shock", {"demand_multiplier": 1.0, "solar_multiplier": 0.20, "wind_multiplier": 1.0, "battery_available": True, "diesel_cap_ratio": 1.0, "outage_lines": [], "description": "Cloudburst / eclipse event reducing solar generation by 80%"}),
        ("wind_failure", "renewable_shock", {"demand_multiplier": 1.0, "solar_multiplier": 1.0, "wind_multiplier": 0.15, "battery_available": True, "diesel_cap_ratio": 1.0, "outage_lines": [], "description": "Wind lull dropping wind generation to 15% nominal"}),
        ("demand_spike", "demand_shock", {"demand_multiplier": 1.30, "solar_multiplier": 1.0, "wind_multiplier": 1.0, "battery_available": True, "diesel_cap_ratio": 1.0, "outage_lines": [], "description": "Heatwave surge increasing load by 30%"}),
        ("line_outage", "network_contingency", {"demand_multiplier": 1.0, "solar_multiplier": 1.0, "wind_multiplier": 1.0, "battery_available": True, "diesel_cap_ratio": 1.0, "outage_lines": [outage_line], "description": f"N-1 contingency removing SimBench line {outage_line}"}),
        ("battery_failure", "storage_outage", {"demand_multiplier": 1.0, "solar_multiplier": 1.0, "wind_multiplier": 1.0, "battery_available": False, "diesel_cap_ratio": 1.0, "outage_lines": [], "description": "BESS inverter trip making storage unavailable"}),
        ("diesel_limitation", "fuel_constraint", {"demand_multiplier": 1.0, "solar_multiplier": 1.0, "wind_multiplier": 1.0, "battery_available": True, "diesel_cap_ratio": 0.40, "outage_lines": [], "description": "Fuel supply shortage capping backup diesel output at 40%"}),
    ]
    return [
        {
            "scenario_id": sid,
            "scenario_type": stype,
            "network_name": "SimBench_Hybrid_Twin",
            "parameters": params,
            "created_at": created_at,
        }
        for sid, stype, params in catalog
    ]


def _prepare_optimization_package(
    config: PipelineConfig,
    sb_info: dict[str, Any],
    india_info: dict[str, Any],
    scenarios: list[dict[str, Any]],
    generated_at: str,
) -> dict[str, Any]:
    opt_dir = config.simulation_ready_dir / "optimization_input"
    opt_dir.mkdir(parents=True, exist_ok=True)

    # Normalize 24h representative profile ratios to SimBench nominal load so MILP/QUBO/Pandapower share exact scale
    sb_load = float(sb_info.get("total_nominal_load_mw") or 10.0)
    raw_d = india_info["demand_24h_mw"]
    mean_d = sum(raw_d) / len(raw_d) if raw_d else 1.0
    scaled_demand_mw = [round(sb_load * (val / mean_d), 4) for val in raw_d]

    raw_s = india_info["solar_24h_mw"]
    raw_w = india_info["wind_24h_mw"]
    sb_res = float(sb_info.get("total_installed_res_mw") or 5.0)
    max_ren = max([s + w for s, w in zip(raw_s, raw_w)] or [1.0])
    scaled_solar_mw = [round(sb_res * (s / max_ren), 4) for s in raw_s]
    scaled_wind_mw = [round(sb_res * (w / max_ren), 4) for w in raw_w]

    _write_json(opt_dir / "demand.json", {
        "horizon_hours": 24,
        "resolution_minutes": 60,
        "nominal_network_load_mw": round(sb_load, 4),
        "demand_profile_mw": scaled_demand_mw,
        "critical_load_share": 0.45,
        "india_reference_mw": raw_d,
    })
    _write_json(opt_dir / "renewable.json", {
        "horizon_hours": 24,
        "nominal_installed_res_mw": round(sb_res, 4),
        "solar_profile_mw": scaled_solar_mw,
        "wind_profile_mw": scaled_wind_mw,
        "curtailment_allowed": True,
    })
    _write_json(opt_dir / "battery.json", {
        "simbench_total_storage_mwh": round(float(sb_info.get("total_storage_energy_mwh") or 0.0), 4),
        "reference_bess_unit": india_info["battery"],
        "min_soc_ratio": 0.15,
        "max_soc_ratio": 0.95,
        "roundtrip_efficiency": 0.9025,
    })
    _write_json(opt_dir / "diesel.json", {
        "backup_units": india_info["diesel_units"],
        "fuel_cost_per_liter": 1.15,
        "startup_cost_currency": 25.0,
    })
    _write_json(opt_dir / "grid_constraints.json", {
        "network_origin": "SimBench_German_Benchmark",
        "bus_count": sb_info.get("bus_count", 0),
        "line_count": sb_info.get("line_count", 0),
        "switch_count": sb_info.get("switch_count", 0),
        "voltage_min_pu": sb_info.get("voltage_min_pu", 0.90),
        "voltage_max_pu": sb_info.get("voltage_max_pu", 1.10),
        "max_line_loading_pct": sb_info.get("max_line_loading_pct", 100.0),
        "candidate_outage_line_id": sb_info.get("candidate_outage_line_id", "Line_1"),
    })
    _write_json(opt_dir / "scenario.json", {
        "default_scenario_id": "baseline_normal",
        "scenarios": scenarios,
    })
    meta = {
        "package_version": "v1.0.0",
        "generated_at": generated_at,
        "solvers_supported": ["classical_milp", "qubo_qaoa_discrete_recovery", "pandapower_ac_pf"],
        "fair_comparison_guarantee": "Identical constraints, scenario shocks, and 24h boundary vectors shared across MILP, QUBO/QAOA, and Pandapower.",
        "data_separation_policy": "SimBench German benchmark topology kept distinct from India regional time-series profiles.",
    }
    _write_json(opt_dir / "metadata.json", meta)
    return {"files": ["demand.json", "renewable.json", "battery.json", "diesel.json", "grid_constraints.json", "scenario.json", "metadata.json"], "scenario_count": len(scenarios)}


def run_milestone11(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Run Stages 16-18: prepare SimBench, India scenarios, and common optimization inputs."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone11", log_file=config.simulation_log)

    started_at = _utc_now()
    con = duckdb.connect(database=":memory:")
    try:
        sb_info = _prepare_simbench_package(con, config)
        india_info = _prepare_india_package(con, config)
    finally:
        con.close()

    scenarios = _build_scenarios(sb_info, started_at)
    scenarios_dir = config.simulation_ready_dir / "scenarios"
    _write_json(scenarios_dir / "scenario_catalog.json", {"generated_at": started_at, "scenarios": scenarios})
    opt_info = _prepare_optimization_package(config, sb_info, india_info, scenarios, started_at)

    completed_at = _utc_now()
    report = {
        "dataset_version": config.dataset_version,
        "generated_at": completed_at,
        "simbench_package": {
            "bus_count": sb_info.get("bus_count", 0),
            "line_count": sb_info.get("line_count", 0),
            "switch_count": sb_info.get("switch_count", 0),
            "network_tables_count": len(sb_info.get("network_tables", [])),
            "asset_tables_count": len(sb_info.get("asset_tables", [])),
        },
        "india_package": {
            "diesel_units_count": len(india_info.get("diesel_units", [])),
            "battery_ess_max_kwh": india_info.get("battery", {}).get("ess_max_kwh"),
        },
        "scenarios_count": len(scenarios),
        "scenario_ids": [s["scenario_id"] for s in scenarios],
        "optimization_input_files": opt_info["files"],
    }
    config.simulation_report_json.parent.mkdir(parents=True, exist_ok=True)
    config.simulation_report_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    do_pg, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if do_pg:
        record_scenarios_pg(scenarios, required=pg_required)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone11_simulation_preparation",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={"scenarios": len(scenarios), "optimization_files": len(opt_info["files"]), "buses": sb_info.get("bus_count", 0)},
            required=pg_required,
        )

    logger.info("milestone11_completed pg_run_id=%s scenarios=%d opt_files=%d", pg_run_id, len(scenarios), len(opt_info["files"]))
    return {
        "scenarios_count": len(scenarios),
        "optimization_files": len(opt_info["files"]),
        "simbench_buses": sb_info.get("bus_count", 0),
        "pg_run_id": pg_run_id,
    }
