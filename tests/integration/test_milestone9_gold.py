"""Integration tests for Milestone 9 Gold energy-domain data products."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.transformations.gold_builder import run_milestone9


def test_gold_products_built_and_separated(tmp_path: Path) -> None:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text("rules: []\n", encoding="utf-8")
    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "silver_dir": "data/silver",
            "gold_dir": "data/gold",
            "gold_lineage_json": "metadata/gold_lineage.json",
            "gold_report_json": "data/quality_reports/gold_report.json",
            "gold_log": "logs/gold.log",
        },
        "platform_directories": ["data/silver", "data/gold", "metadata", "data/quality_reports", "logs"],
        "discovery": {"classification_config": "config/sources/dataset_classification.yaml"},
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    # Minimal Silver inputs across all 6 domains
    s = tmp_path / "data" / "silver"
    (s / "india" / "demand").mkdir(parents=True)
    (s / "india" / "generation").mkdir(parents=True)
    (s / "india" / "weather").mkdir(parents=True)
    (s / "india" / "battery").mkdir(parents=True)
    (s / "india" / "diesel").mkdir(parents=True)
    (s / "equipment").mkdir(parents=True)
    (s / "simbench").mkdir(parents=True)

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"date": ["2024-01-01"], "total": [300.0], "total_mwh": [300000.0], "telangana": [50.0], "quality_flag": ["clean"]}), preserve_index=False), s / "india" / "demand" / "daily_demand.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"date": ["2024-01-01"], "total": [15000.0], "telangana": [3000.0]}), preserve_index=False), s / "india" / "demand" / "daily_peak.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"timestamp": pd.to_datetime(["2024-01-01 12:00"]), "demand_mw": [15000.0], "wind_mw": [2000.0], "solar_mw": [3000.0], "solar_nldc_mw": [3000.0], "total_generation_mw": [15500.0]}), preserve_index=False), s / "india" / "generation" / "nldc_generation_hourly.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"timestamp": pd.to_datetime(["2024-01-01 12:00"]), "temperature_2m_c": [30.0], "specific_humidity_g_kg": [10.0], "solar_irradiance_wh_m2": [800.0], "wind_speed_10m_ms": [6.0]}), preserve_index=False), s / "india" / "weather" / "nasa_weather_hourly.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"wind_speed_m_s": [3.0, 12.0], "power_kw": [100.0, 3400.0]}), preserve_index=False), s / "equipment" / "wind_turbine_power_curves.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"timestamp": pd.to_datetime(["2024-01-01 00:00"]), "pv_power_kw": [0.0], "load_power_kw": [1.0], "battery_power_kw": [-0.5], "grid_power_kw": [0.5], "state_of_charge_pct": [60.0], "ess_max_kwh": [30.72], "depth_of_discharge_pct": [40.0], "quality_flag": ["clean"], "outlier_flag": [""]}), preserve_index=False), s / "india" / "battery" / "battery_observations.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"date": ["2024-01-01", "2024-01-01"], "state_name": ["Telangana", "Delhi"], "plant_name": ["DG1", "COAL1"], "unit": ["0", "1"], "plant_type": ["THER (DG)", "THERMAL"], "fiscal_year": ["2023-24", "2023-24"], "actual_gwh": [0.5, 10.0], "actual_mwh": [500.0, 10000.0], "net_generation_gwh": [0.48, 9.5], "outage_flag": ["0", "0"], "emissions_tonnes": [300.0, 9000.0], "prediction_flag": ["", ""], "is_diesel_unit": [True, False]}), preserve_index=False), s / "india" / "diesel" / "diesel_daily_generation.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"generator_model": ["Cat C7.1"], "rated_power_kw": [200.0], "load_percent": [50.0], "fuel_l_per_hour": [31.6]}), preserve_index=False), s / "equipment" / "diesel_fuel_curves.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["B1"], "subnet": ["EHV1"], "voltLvl": ["1"]}), preserve_index=False), s / "simbench" / "Node.parquet")

    summary = run_milestone9(project_root=tmp_path)
    assert summary["domains_built"] == ["battery", "demand", "diesel", "grid", "renewable", "weather"]

    mod = pq.read_table(tmp_path / "data" / "gold" / "renewable" / "india_renewable_modeled_hourly.parquet").to_pandas()
    assert mod["data_origin"].iloc[0] == "modelled_estimate"
    assert float(mod["wind_85kw_modeled_kw"].iloc[0]) > 0.0

    diesel_fleet = pq.read_table(tmp_path / "data" / "gold" / "diesel" / "diesel_fleet_daily.parquet").to_pandas()
    assert len(diesel_fleet) == 1
    assert diesel_fleet["plant_name"].iloc[0] == "DG1"

    grid_sum = pq.read_table(tmp_path / "data" / "gold" / "grid" / "simbench_network_summary.parquet").to_pandas()
    assert grid_sum["benchmark_origin"].iloc[0] == "SimBench_German_Benchmark"
