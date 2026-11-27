"""Integration test for Milestone 11 simulation & optimization input packages."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.simulation_preparation.sim_prep import run_milestone11


def test_simulation_ready_packages_and_optimization_inputs(tmp_path: Path) -> None:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text("rules: []\n", encoding="utf-8")
    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "silver_dir": "data/silver",
            "gold_dir": "data/gold",
            "simulation_ready_dir": "data/simulation_ready",
            "simulation_report_json": "data/quality_reports/simulation_prep_report.json",
            "simulation_log": "logs/simulation_prep.log",
        },
        "platform_directories": ["data/silver", "data/gold", "data/simulation_ready", "metadata", "data/quality_reports", "logs"],
        "discovery": {"classification_config": "config/sources/dataset_classification.yaml"},
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    # Minimal SimBench Silver tables
    sb = tmp_path / "data" / "silver" / "simbench"
    (sb / "profiles").mkdir(parents=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["B1", "B2"], "subnet": ["LV1", "LV1"], "voltLvl": ["7", "7"], "vmMin": [0.9, 0.9], "vmMax": [1.1, 1.1]}), preserve_index=False), sb / "Node.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["L1"], "nodeA": ["B1"], "nodeB": ["B2"], "length": [1.5], "loadingMax": [100.0]}), preserve_index=False), sb / "Line.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["LD1"], "node": ["B2"], "pLoad": [2.5]}), preserve_index=False), sb / "Load.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["PV1"], "node": ["B2"], "pRES": [1.0]}), preserve_index=False), sb / "RES.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["ST1"], "node": ["B1"], "eStore": [0.5]}), preserve_index=False), sb / "Storage.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"time": ["01.01.2016 00:00"], "load": [0.5]}), preserve_index=False), sb / "profiles" / "LoadProfile.parquet")

    # Minimal Gold India data
    g = tmp_path / "data" / "gold"
    for d in ("demand", "renewable", "battery", "diesel"):
        (g / d).mkdir(parents=True)
    ts = pd.date_range("2024-01-01", periods=24, freq="h")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"timestamp_hour": ts, "demand_mw": [12000.0 + i * 50 for i in range(24)]}), preserve_index=False), g / "demand" / "india_demand_hourly.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"timestamp_hour": ts, "solar_mw": [1000.0] * 24, "wind_mw": [500.0] * 24}), preserve_index=False), g / "renewable" / "india_renewable_observations_hourly.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"ess_max_kwh": [30.72], "battery_power_kw": [5.0], "state_of_charge_pct": [60.0]}), preserve_index=False), g / "battery" / "battery_operations.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"load_percent": [50.0, 100.0], "fuel_l_per_hour": [31.6, 55.4]}), preserve_index=False), g / "diesel" / "diesel_generator_parameters.parquet")

    summary = run_milestone11(project_root=tmp_path)
    assert summary["scenarios_count"] == 7
    assert summary["optimization_files"] == 7
    assert summary["simbench_buses"] == 2

    opt_dir = tmp_path / "data" / "simulation_ready" / "optimization_input"
    for fname in ("demand.json", "renewable.json", "battery.json", "diesel.json", "grid_constraints.json", "scenario.json", "metadata.json"):
        assert (opt_dir / fname).exists()

    scen = json.loads((opt_dir / "scenario.json").read_text(encoding="utf-8"))
    ids = {s["scenario_id"] for s in scen["scenarios"]}
    assert {"baseline_normal", "solar_collapse", "wind_failure", "demand_spike", "line_outage", "battery_failure", "diesel_limitation"}.issubset(ids)
    # Check N-1 outage line picked real SimBench line id
    line_outage = [s for s in scen["scenarios"] if s["scenario_id"] == "line_outage"][0]
    assert line_outage["parameters"]["outage_lines"] == ["L1"]
