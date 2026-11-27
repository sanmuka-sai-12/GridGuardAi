"""Integration test for Milestone 10 feature engineering and model-ready prep."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.model_preparation.model_prep import run_milestone10


def test_features_chronological_splits_no_leakage_and_baselines(tmp_path: Path) -> None:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text("rules: []\n", encoding="utf-8")
    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "silver_dir": "data/silver",
            "gold_dir": "data/gold",
            "features_dir": "data/features",
            "model_ready_dir": "data/model_ready",
            "features_lineage_json": "metadata/features_lineage.json",
            "features_report_json": "data/quality_reports/features_report.json",
            "features_log": "logs/features.log",
            "model_ready_report_json": "data/quality_reports/model_ready_report.json",
            "model_ready_log": "logs/model_ready.log",
        },
        "platform_directories": ["data/silver", "data/gold", "data/features", "data/model_ready", "metadata", "data/quality_reports", "logs"],
        "discovery": {"classification_config": "config/sources/dataset_classification.yaml"},
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    # Build minimal Gold inputs (72 hourly points so lags 1h and 24h are populated cleanly)
    g = tmp_path / "data" / "gold"
    for d in ("demand", "weather", "renewable", "battery", "grid"):
        (g / d).mkdir(parents=True)

    ts = pd.date_range("2024-01-01", periods=72, freq="h")
    hrs = np.arange(72)
    demand = 10000.0 + 1500.0 * np.sin(2 * np.pi * hrs / 24.0) + np.linspace(0, 200, 72)
    solar = np.maximum(0.0, 2500.0 * np.sin(np.pi * ((hrs % 24) - 6) / 12.0)) * (((hrs % 24) >= 6) & ((hrs % 24) <= 18))
    wind = 1200.0 + 300.0 * np.cos(2 * np.pi * hrs / 24.0)

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "timestamp_hour": ts,
        "demand_mw": demand,
        "wind_mw": wind,
        "solar_mw": solar,
        "total_generation_mw": demand + 500.0,
        "interval_samples": 12,
        "source": "test",
    }), preserve_index=False), g / "demand" / "india_demand_hourly.parquet")

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "date": pd.date_range("2024-01-01", periods=30, freq="D").strftime("%Y-%m-%d"),
        "total_energy_mu": np.linspace(300.0, 350.0, 30),
        "total_energy_mwh": np.linspace(300000.0, 350000.0, 30),
        "peak_demand_mw": np.linspace(15000.0, 16000.0, 30),
        "telangana_energy_mu": np.linspace(50.0, 60.0, 30),
        "telangana_peak_mw": np.linspace(3000.0, 3200.0, 30),
        "load_factor": 0.85,
        "source": "test",
        "quality_flag": "clean",
    }), preserve_index=False), g / "demand" / "india_demand_daily.parquet")

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "timestamp": ts,
        "temperature_2m_c": 26.0 + 6.0 * np.sin(2 * np.pi * (hrs - 8) / 24.0),
        "specific_humidity_g_kg": 10.0,
        "solar_irradiance_wh_m2": np.where((hrs % 24 >= 6) & (hrs % 24 <= 18), 700.0, 0.0),
        "wind_speed_10m_ms": 5.5 + 1.5 * np.cos(2 * np.pi * hrs / 24.0),
        "location": "Telangana_NASA_Point",
    }), preserve_index=False), g / "weather" / "india_weather_hourly.parquet")

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "timestamp_hour": ts,
        "wind_mw": wind,
        "solar_mw": solar,
        "renewable_total_mw": wind + solar,
        "renewable_share_pct": (wind + solar) / (demand + 500.0) * 100.0,
        "data_origin": "india_measured",
    }), preserve_index=False), g / "renewable" / "india_renewable_observations_hourly.parquet")

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "timestamp": pd.date_range("2024-01-01", periods=60, freq="4min"),
        "pv_power_kw": 2.0,
        "load_power_kw": 1.5,
        "battery_power_kw": np.where(np.arange(60) % 15 == 0, -4.0, 0.5),
        "grid_power_kw": 0.1,
        "state_of_charge_pct": np.linspace(40.0, 80.0, 60),
        "ess_max_kwh": 30.72,
        "available_charge_kwh": 10.0,
        "available_discharge_kwh": 15.0,
        "depth_of_discharge_pct": np.linspace(60.0, 20.0, 60),
        "quality_flag": ["clean"] * 60,
        "outlier_flag": ["iqr_outlier" if i % 15 == 0 else "" for i in range(60)],
    }), preserve_index=False), g / "battery" / "battery_operations.parquet")

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "subnet": ["LV1"],
        "voltage_level": ["7"],
        "bus_count": [14],
        "load_count": [12],
        "total_load_mw": [0.5],
        "res_count": [3],
        "total_res_mw": [0.2],
        "storage_count": [1],
        "total_storage_mwh": [0.1],
        "benchmark_origin": ["SimBench_German_Benchmark"],
    }), preserve_index=False), g / "grid" / "simbench_network_summary.parquet")

    summary = run_milestone10(project_root=tmp_path)
    assert summary["feature_datasets"] == 6
    assert summary["model_ready_tasks"] == 5

    # Check chronological split & leakage removal on demand_forecasting
    df_dir = tmp_path / "data" / "model_ready" / "demand_forecasting"
    tr = pq.read_table(df_dir / "train.parquet").to_pandas()
    va = pq.read_table(df_dir / "val.parquet").to_pandas()
    te = pq.read_table(df_dir / "test.parquet").to_pandas()
    assert tr["timestamp_hour"].max() <= va["timestamp_hour"].min()
    assert va["timestamp_hour"].max() <= te["timestamp_hour"].min()
    for leaked in ("total_generation_mw", "solar_mw", "wind_mw"):
        assert leaked not in tr.columns

    ver = json.loads((df_dir / "dataset_version.json").read_text(encoding="utf-8"))
    fdef = json.loads((df_dir / "feature_definitions.json").read_text(encoding="utf-8"))
    assert "persistence_test" in ver["baselines"]
    assert "ridge_linear_test" in ver["baselines"]
    assert fdef["prediction_horizon"] == "1h_ahead"
    assert fdef["train_file"] == "train.parquet"
    assert fdef["dataset_version"] == "v1.0.0"

    # Check anomaly label distinguishes benign has_optional_nulls from real outliers
    bat_feat = pq.read_table(tmp_path / "data" / "features" / "battery_features.parquet").to_pandas()
    assert (bat_feat["is_anomalous"] == 0).sum() > 0
    assert (bat_feat["is_anomalous"] == 1).sum() > 0

    # Check SimBench stays isolated with benchmark_origin
    sb = pq.read_table(tmp_path / "data" / "features" / "simbench_grid_features.parquet").to_pandas()
    assert sb["benchmark_origin"].iloc[0] == "SimBench_German_Benchmark"
