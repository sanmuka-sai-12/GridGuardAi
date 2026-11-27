"""End-to-end automated pipeline test (Milestone 12)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from data_platform.orchestration.pipeline_runner import run_full_pipeline


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed_mini_workspace(tmp_path: Path) -> list[Path]:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    # Create required catalog dictionaries used by Silver standardization
    if (repo_root / "catalog" / "dictionaries").exists():
        shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")

    raw = tmp_path / "data" / "raw"
    (raw / "demand").mkdir(parents=True)
    (raw / "grid_network" / "simbench").mkdir(parents=True)
    (raw / "india" / "battery_reference" / "sub").mkdir(parents=True)
    (raw / "india" / "weather").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)
    (tmp_path / "data" / "reference" / "equipment_specs" / "diesel").mkdir(parents=True)

    # Daily energy & peak demand CSVs
    dates = pd.date_range("2024-01-01", periods=35, freq="D").strftime("%Y-%m-%d")
    pd.DataFrame({"Date": dates, "Telangana": np.linspace(150.0, 180.0, 35), "Total": np.linspace(4000.0, 4500.0, 35)}).to_csv(
        raw / "demand" / "corrected_daily_energy_met_MU.csv", index=False
    )
    pd.DataFrame({"Date": dates, "Telangana": np.linspace(8000.0, 9000.0, 35), "Total": np.linspace(180000.0, 200000.0, 35)}).to_csv(
        raw / "demand" / "corrected_peak_met_MW.csv", index=False
    )
    # Telangana daily weather CSV matching real ERA5 raw columns
    pd.DataFrame({
        "date": dates,
        "2m_temperature_mean": np.linspace(295.15, 304.15, 35),
        "surface_solar_radiation_downwards_mean": [500000.0] * 35,
        "10m_u_component_of_wind_mean": [3.0] * 35,
        "10m_v_component_of_wind_mean": [4.0] * 35,
        "total_cloud_cover_mean": [0.3] * 35,
        "utci_mean": np.linspace(296.0, 305.0, 35),
    }).to_csv(raw / "india" / "weather" / "telangana.csv", index=False)

    # Battery reference log matching real BESS CSV columns
    ts_b = pd.date_range("2024-01-01", periods=40, freq="4min")
    pd.DataFrame({
        "TIME": ts_b.strftime("%Y-%m-%d %H:%M:%S"),
        "P_PV": [2.0] * 40,
        "LOAD": [1.5] * 40,
        "P_BAT": [-120.0 if i == 10 else -0.5 for i in range(40)],
        "P_GRID": [0.1] * 40,
        "SOC_REAL": np.linspace(45.0, 75.0, 40),
        "ESS_MAX": [30.72] * 40,
        "DOD(%)": np.linspace(55.0, 25.0, 40),
    }).to_csv(raw / "india" / "battery_reference" / "sub" / "20240101.csv", index=False)

    # Minimal SimBench semicolon CSVs matching SimBench FK integrity rules
    sb = raw / "grid_network" / "simbench"
    pd.DataFrame({"id": ["B1", "B2"], "type": ["busbar", "b"], "vmSetp": [1.0, 1.0], "vaSetp": [0.0, 0.0], "vmR": [20.0, 20.0], "vmMin": [0.9, 0.9], "vmMax": [1.1, 1.1], "subnet": ["MV1", "MV1"], "voltLvl": ["5", "5"]}).to_csv(sb / "Node.csv", sep=";", index=False)
    pd.DataFrame({"id": ["LT1"], "r": [0.2], "x": [0.1], "b": [0.0], "iMax": [300.0], "type": ["cable"]}).to_csv(sb / "LineType.csv", sep=";", index=False)
    pd.DataFrame({"id": ["L1"], "nodeA": ["B1"], "nodeB": ["B2"], "type": ["LT1"], "length": [2.5], "loadingMax": [100.0], "subnet": ["MV1"], "voltLvl": ["5"]}).to_csv(sb / "Line.csv", sep=";", index=False)
    pd.DataFrame({"id": ["LD1"], "node": ["B2"], "profile": ["H0-A"], "pLoad": [1.5], "qLoad": [0.2], "sR": [2.0], "subnet": ["MV1"], "voltLvl": ["5"]}).to_csv(sb / "Load.csv", sep=";", index=False)
    pd.DataFrame({"Study Case": ["hW"], "pload": [1.0], "qload": [1.0], "Wind_p": [1.0], "PV_p": [1.0], "RES_p": [1.0], "Slack_vm": [1.0]}).to_csv(sb / "StudyCases.csv", sep=";", index=False)
    pd.DataFrame({"time": ["01.01.2016 00:00", "01.01.2016 00:15"], "H0-A_pload": [0.5, 0.6]}).to_csv(sb / "LoadProfile.csv", sep=";", index=False)

    return [p for p in raw.rglob("*") if p.is_file()]


def test_end_to_end_pipeline_and_source_immutability(tmp_path: Path) -> None:
    raw_files = _seed_mini_workspace(tmp_path)
    before_hashes = {p: _sha256(p) for p in raw_files}

    res = run_full_pipeline(project_root=tmp_path, sync_postgres=False)
    assert res["status"] == "success"
    assert res["production_ready"] is True

    # 1. Verify raw files are completely untouched
    for p, h in before_hashes.items():
        assert _sha256(p) == h

    # 2. Verify all major outputs across Silver, Gold, Features, Model-Ready, Simulation, Reports exist
    assert (tmp_path / "data" / "silver" / "simbench" / "Node.parquet").exists()
    assert (tmp_path / "data" / "gold" / "demand" / "india_demand_daily.parquet").exists()
    assert (tmp_path / "data" / "gold" / "grid" / "simbench_network_summary.parquet").exists()
    assert (tmp_path / "data" / "features" / "demand_daily_features.parquet").exists()
    assert (tmp_path / "data" / "model_ready" / "anomaly_detection" / "train.parquet").exists()
    assert (tmp_path / "data" / "simulation_ready" / "optimization_input" / "scenario.json").exists()

    # 3. Verify master observability report & lineage graph
    rep = json.loads((tmp_path / "data" / "quality_reports" / "pipeline_quality_report.json").read_text(encoding="utf-8"))
    lin = json.loads((tmp_path / "metadata" / "pipeline_lineage.json").read_text(encoding="utf-8"))
    assert rep["production_ready"] is True
    assert rep["summary_counts"]["files_discovered"] == len(raw_files)
    assert len(lin["stages"]) == 8

    # 4. Verify India vs SimBench kept isolated in Gold
    sb_grid = pq.read_table(tmp_path / "data" / "gold" / "grid" / "simbench_network_summary.parquet").to_pandas()
    assert sb_grid["benchmark_origin"].iloc[0] == "SimBench_German_Benchmark"


def test_critical_reconciliation_gate_halts_gold_publication(tmp_path: Path) -> None:
    _seed_mini_workspace(tmp_path)

    def _failing_reconciler(**_kwargs):
        return {"total_checks": 1, "passed": 0, "uncertain": 0, "failed": 1}

    res = run_full_pipeline(
        project_root=tmp_path,
        sync_postgres=False,
        stage_overrides={"reconciliation": _failing_reconciler},
    )
    assert res["status"] == "failed"
    assert res["production_ready"] is False
    assert not (tmp_path / "data" / "gold" / "demand" / "india_demand_daily.parquet").exists()
