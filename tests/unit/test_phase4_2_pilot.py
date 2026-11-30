"""Phase 4.2 representative real-data pilot test (isolated in tmp_path, read-only on repo)."""

from __future__ import annotations

from pathlib import Path
import shutil

import duckdb
import pandas as pd
import pyarrow.parquet as pq
import pytest

from data_platform.config import load_pipeline_config
from data_platform.model_preparation.model_prep import run_milestone10
from data_platform.transformations.gold_builder import run_milestone9

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    not (REPO_ROOT / "data" / "silver" / "india" / "demand" / "daily_demand.parquet").exists(),
    reason="Real repository Silver datasets not present",
)
def test_representative_real_data_v2_pilot(tmp_path: Path) -> None:
    shutil.copytree(REPO_ROOT / "config", tmp_path / "config")
    cfg_v2 = load_pipeline_config(project_root=tmp_path, dataset_version="v2")
    slv_v2 = cfg_v2.silver_dir
    (slv_v2 / "india" / "demand").mkdir(parents=True, exist_ok=True)
    (slv_v2 / "india" / "generation").mkdir(parents=True, exist_ok=True)
    (slv_v2 / "india" / "weather").mkdir(parents=True, exist_ok=True)
    (slv_v2 / "india" / "battery").mkdir(parents=True, exist_ok=True)
    (slv_v2 / "india" / "diesel").mkdir(parents=True, exist_ok=True)
    (slv_v2 / "equipment").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "data/silver/equipment/wind_turbine_power_curves.parquet", slv_v2 / "equipment/wind_turbine_power_curves.parquet")

    con = duckdb.connect()
    try:
        # 1. Real daily demand slice including duplicate conflict date 2013-06-26
        con.execute(
            f"""
            COPY (
                SELECT * FROM read_parquet('{(REPO_ROOT / "data/silver/india/demand/daily_demand.parquet").as_posix()}')
                WHERE date IN ('2013-06-26', '2024-01-01', '2024-01-02', '2024-01-03')
            ) TO '{(slv_v2 / "india/demand/daily_demand.parquet").as_posix()}' (FORMAT PARQUET)
            """
        )
        con.execute(
            f"""
            COPY (
                SELECT * FROM read_parquet('{(REPO_ROOT / "data/silver/india/demand/daily_peak.parquet").as_posix()}')
                WHERE date IN ('2013-06-26', '2024-01-01', '2024-01-02', '2024-01-03')
            ) TO '{(slv_v2 / "india/demand/daily_peak.parquet").as_posix()}' (FORMAT PARQUET)
            """
        )

        # 2. Real NLDC hourly slice around Dec 2023 -> Jan 2024 transition
        con.execute(
            f"""
            COPY (
                SELECT * FROM read_parquet('{(REPO_ROOT / "data/silver/india/generation/nldc_generation_hourly.parquet").as_posix()}')
                WHERE timestamp >= TIMESTAMP '2023-12-31 00:00:00' AND timestamp < TIMESTAMP '2024-01-03 00:00:00'
            ) TO '{(slv_v2 / "india/generation/nldc_generation_hourly.parquet").as_posix()}' (FORMAT PARQUET)
            """
        )

        # 3. Real NASA POWER & Telangana ERA5 weather slices
        con.execute(
            f"""
            COPY (
                SELECT *, 'NASA_LST_78E' AS source_tz, 'interval_start_1h' AS interval_convention
                FROM read_parquet('{(REPO_ROOT / "data/silver/india/weather/nasa_weather_hourly.parquet").as_posix()}')
                WHERE timestamp >= TIMESTAMP '2023-12-31 00:00:00' AND timestamp < TIMESTAMP '2024-01-03 00:00:00'
            ) TO '{(slv_v2 / "india/weather/nasa_weather_hourly.parquet").as_posix()}' (FORMAT PARQUET)
            """
        )
        con.execute(
            f"""
            COPY (
                SELECT * FROM read_parquet('{(REPO_ROOT / "data/silver/india/weather/telangana_weather_daily.parquet").as_posix()}')
                WHERE date IN ('2013-06-26', '2024-01-01', '2024-01-02', '2024-01-03')
            ) TO '{(slv_v2 / "india/weather/telangana_weather_daily.parquet").as_posix()}' (FORMAT PARQUET)
            """
        )

        # 4. Real battery slice across a missing-day boundary (2019-03-04 -> 2019-03-06 or first 200 rows with gap)
        bat_df = con.execute(
            f"""
            SELECT * FROM read_parquet('{(REPO_ROOT / "data/silver/india/battery/battery_observations.parquet").as_posix()}')
            WHERE CAST(timestamp AS DATE) IN (DATE '2019-02-13', DATE '2019-02-15')
            ORDER BY timestamp
            """
        ).df()
        bat_df["ess_stored_energy_kwh"] = (bat_df["state_of_charge_pct"] / 100.0) * bat_df["ess_max_kwh"]
        ts_b = pd.to_datetime(bat_df["timestamp"])
        dt_b = ts_b.diff().dt.total_seconds()
        bat_df["gap_flag"] = (dt_b.notna() & (dt_b != 60.0)).astype("int8")
        bat_df["segment_id"] = (dt_b.isna() | (dt_b != 60.0)).cumsum().astype("int64")
        bat_df["true_delta_ess_kwh"] = (bat_df["ess_stored_energy_kwh"] - bat_df["ess_stored_energy_kwh"].shift(1)).where(dt_b == 60.0)
        bat_df.to_parquet(slv_v2 / "india/battery/battery_observations.parquet", index=False)

        # 5. Real CHETNA diesel slice including S/PS/P flags
        dsl_df = con.execute(
            f"""
            SELECT * FROM read_parquet('{(REPO_ROOT / "data/silver/india/diesel/diesel_daily_generation.parquet").as_posix()}')
            WHERE is_diesel_unit = TRUE
            LIMIT 100
            """
        ).df()
        dsl_df["value_origin"] = dsl_df["prediction_flag"].fillna("").astype(str).map(
            lambda x: "unknown" if x.strip() == "" else "flagged_source_indicator"
        )
        dsl_df["data_granularity"] = "daily_generation"
        dsl_df.to_parquet(slv_v2 / "india/diesel/diesel_daily_generation.parquet", index=False)
    finally:
        con.close()

    run_milestone9(project_root=tmp_path, sync_postgres=False, dataset_version="v2")
    run_milestone10(project_root=tmp_path, sync_postgres=False, dataset_version="v2")

    # Verify daily demand conflict 2013-06-26 was quarantined and gold table has unique dates
    dem_gold = pq.read_table(cfg_v2.gold_dir / "demand/india_demand_daily.parquet").to_pandas()
    assert dem_gold["date"].is_unique
    assert "2013-06-26" not in set(dem_gold["date"].astype(str))
    assert (cfg_v2.quarantine_dir / "gold_demand_daily_conflicts.parquet").exists()

    # Verify battery_features has 0 leaked lags across the 2019-02-13 -> 2019-02-15 gap
    bat_feat = pq.read_table(cfg_v2.features_dir / "battery_features.parquet").to_pandas()
    ts_f = pd.to_datetime(bat_feat["timestamp"])
    gap_mask = ts_f.diff().dt.total_seconds() != 60.0
    gap_mask.iloc[0] = False
    assert bat_feat.loc[gap_mask, "soc_lag_1"].isna().all()

    # Verify demand_forecasting v2 splits exclude same-timestamp observed weather
    tr = pq.read_table(cfg_v2.model_ready_dir / "demand_forecasting/train.parquet").to_pandas()
    assert "temperature_2m_c" not in tr.columns
    assert "temperature_2m_lag_1h" in tr.columns
