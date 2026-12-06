"""Causal v5.1 feature engineering extensions (multi-city IST ERA5, CEA lagged outages, CEEW, Godishala, NASA RW)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from data_platform.feature_engineering.feature_builder import (
    _add_calendar_columns,
    _save_features,
    add_gap_aware_lags,
)
from data_platform.config import PipelineConfig
from data_platform.standardization.timezone_geo import align_intervals_backward_asof


_INDIAN_FIXED_NATIONAL_HOLIDAYS: frozenset[tuple[int, int]] = frozenset({
    (1, 26),   # Republic Day
    (8, 15),   # Independence Day
    (10, 2),   # Gandhi Jayanti
})


def _esc(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def _add_indian_holiday_flag(df: pd.DataFrame, ts_col: str) -> pd.DataFrame:
    ts = pd.to_datetime(df[ts_col], errors="coerce")
    df["is_holiday"] = [
        1 if (pd.notna(t) and (int(t.month), int(t.day)) in _INDIAN_FIXED_NATIONAL_HOLIDAYS) else 0
        for t in ts
    ]
    df["is_holiday"] = df["is_holiday"].astype("int8")
    return df


def build_v5_1_feature_extensions(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    lineage: list[dict[str, Any]],
    pipeline_run_id: str | None = None,
) -> None:
    """Build leakage-free v5.1 domain feature tables across new verified Gold products."""
    # 1. Grid Sentinel National & Regional Hourly Demand + Multi-City ERA5 IST + Lagged CEA Outages
    gs_h = config.gold_dir / "grid" / "india_grid_hourly.parquet"
    wx_ext = config.gold_dir / "weather" / "india_weather_external_hourly.parquet"
    out_d = config.gold_dir / "grid" / "india_outage_daily.parquet"

    if gs_h.exists():
        df_gs = con.execute(f"SELECT * FROM read_parquet('{_esc(gs_h)}') ORDER BY timestamp_hour").df()
        if not df_gs.empty:
            df_gs["timestamp_hour"] = pd.to_datetime(df_gs["timestamp_hour"], errors="coerce").dt.as_unit("ns")
            df_gs["date"] = df_gs["timestamp_hour"].dt.normalize()

            # Causal gap-aware lags and past-only rolling stats
            df_gs = add_gap_aware_lags(
                df_gs,
                timestamp_col="timestamp_hour",
                expected_freq_seconds=3600,
                lags=(
                    ("demand_lag_1h", "national_hourly_demand_mw", 1),
                    ("demand_lag_3h", "national_hourly_demand_mw", 3),
                    ("demand_lag_6h", "national_hourly_demand_mw", 6),
                    ("demand_lag_24h", "national_hourly_demand_mw", 24),
                    ("demand_lag_48h", "national_hourly_demand_mw", 48),
                    ("demand_lag_168h", "national_hourly_demand_mw", 168),
                ),
                rolling_means=(
                    ("demand_rolling_mean_6h", "national_hourly_demand_mw", 6),
                    ("demand_rolling_mean_24h", "national_hourly_demand_mw", 24),
                    ("demand_rolling_mean_168h", "national_hourly_demand_mw", 168),
                ),
                complete_windows=True,
            )
            past_d = pd.to_numeric(df_gs["national_hourly_demand_mw"], errors="coerce").shift(1)
            df_gs["demand_rolling_std_24h"] = past_d.rolling(24, min_periods=24).std().fillna(0.0)
            df_gs = _add_calendar_columns(df_gs, "timestamp_hour", hourly=True)
            df_gs = _add_indian_holiday_flag(df_gs, "timestamp_hour")
            df_gs["is_monsoon"] = (df_gs["season"] == "Monsoon").astype("int8")

            srcs = ["india_grid_hourly.parquet"]
            # Multi-city ERA5 IST-aligned weather strictly backward-asof aligned (e.g. 11:30 IST -> 12:00 IST target)
            if wx_ext.exists():
                wx_agg = con.execute(
                    f"""
                    SELECT
                        CAST(timestamp_ist AS TIMESTAMP) AS timestamp_ist,
                        AVG(temperature_2m_c) AS era5_4city_mean_temp_lag_1h,
                        AVG(shortwave_radiation_wm2) AS era5_4city_mean_ghi_lag_1h,
                        AVG(wind_speed_100m_ms) AS era5_4city_mean_wind100m_lag_1h,
                        AVG(precipitation_mm) AS era5_4city_mean_precip_lag_1h,
                        AVG(surface_pressure_hpa) AS era5_4city_mean_pressure_lag_1h,
                        MAX(CASE WHEN city = 'Delhi' THEN temperature_2m_c ELSE NULL END) AS delhi_temp_lag_1h,
                        MAX(CASE WHEN city = 'Mumbai' THEN temperature_2m_c ELSE NULL END) AS mumbai_temp_lag_1h,
                        MAX(CASE WHEN city = 'Chennai' THEN temperature_2m_c ELSE NULL END) AS chennai_temp_lag_1h,
                        MAX(CASE WHEN city = 'Kolkata' THEN temperature_2m_c ELSE NULL END) AS kolkata_temp_lag_1h
                    FROM read_parquet('{_esc(wx_ext)}')
                    WHERE weather_source = 'open_meteo_era5' AND timestamp_ist IS NOT NULL
                    GROUP BY 1
                    ORDER BY 1
                    """
                ).df()
                if not wx_agg.empty:
                    wx_agg["timestamp_ist"] = pd.to_datetime(wx_agg["timestamp_ist"], errors="coerce").dt.as_unit("ns")
                    df_gs = align_intervals_backward_asof(
                        df_gs,
                        wx_agg,
                        left_ts="timestamp_hour",
                        right_ts="timestamp_ist",
                        tolerance_seconds=3600,
                    ).drop(columns=["timestamp_ist"], errors="ignore")
                    srcs.append("india_weather_external_hourly.parquet")

            # Strictly lagged t-1d & prior-7d CEA domestic outage context (never same-day contemporaneous outage)
            if out_d.exists():
                out_df = con.execute(
                    f"""
                    SELECT
                        CAST(date AS DATE) AS outage_date_join,
                        outage_mw_lag_1d,
                        outage_mw_rolling_7d,
                        thermal_outage_rate_lag_1d
                    FROM read_parquet('{_esc(out_d)}')
                    """
                ).df()
                if not out_df.empty:
                    out_df["outage_date_join"] = pd.to_datetime(out_df["outage_date_join"], errors="coerce").dt.normalize().dt.as_unit("ns")
                    df_gs = df_gs.merge(out_df, left_on="date", right_on="outage_date_join", how="left").drop(columns=["outage_date_join"])
                    srcs.append("india_outage_daily.parquet")

            df_gs["weather_spatial_scope"] = "India_4Metro_ERA5_IST"
            df_gs["is_proxy_weather"] = False
            _save_features(
                df_gs,
                config.features_dir / "grid_sentinel_demand_features.parquet",
                srcs,
                "grid_sentinel_demand",
                config,
                lineage,
                pipeline_run_id=pipeline_run_id,
            )

    # 2. Godishala 33/11 kV Substation Hourly Features (8,760 continuous 2021 hours)
    god_p = config.gold_dir / "substation" / "godishala_substation_hourly.parquet"
    if god_p.exists():
        df_god = con.execute(f"SELECT * FROM read_parquet('{_esc(god_p)}') ORDER BY timestamp").df()
        if not df_god.empty:
            df_god["timestamp"] = pd.to_datetime(df_god["timestamp"], errors="coerce")
            df_god = add_gap_aware_lags(
                df_god,
                timestamp_col="timestamp",
                expected_freq_seconds=3600,
                lags=(
                    ("power_lag_1h", "power_kw", 1),
                    ("power_lag_24h", "power_kw", 24),
                    ("power_lag_168h", "power_kw", 168),
                    ("voltage_kv_lag_1h", "voltage_kv", 1),
                    ("current_a_lag_1h", "current_a", 1),
                    ("power_factor_lag_1h", "power_factor", 1),
                    ("temp_c_lag_1h", "temp_c", 1),
                    ("humidity_pct_lag_1h", "humidity_pct", 1),
                ),
                rolling_means=(("power_rolling_mean_24h", "power_kw", 24),),
                complete_windows=True,
            )
            past_g = pd.to_numeric(df_god["power_kw"], errors="coerce").shift(1)
            df_god["power_rolling_std_24h"] = past_g.rolling(24, min_periods=24).std().fillna(0.0)
            df_god = _add_calendar_columns(df_god, "timestamp", hourly=True)
            df_god = _add_indian_holiday_flag(df_god, "timestamp")
            _save_features(
                df_god,
                config.features_dir / "godishala_substation_features.parquet",
                ["godishala_substation_hourly.parquet"],
                "substation_load",
                config,
                lineage,
                pipeline_run_id=pipeline_run_id,
            )

    # 3. CEEW City-Grouped Hourly Smart Meter Features (Active-meter normalized consumption & power quality)
    ceew_h = config.gold_dir / "smart_meter" / "ceew_hourly.parquet"
    if ceew_h.exists():
        df_cw = con.execute(f"SELECT * FROM read_parquet('{_esc(ceew_h)}') ORDER BY city, timestamp").df()
        if not df_cw.empty:
            df_cw["timestamp"] = pd.to_datetime(df_cw["timestamp"], errors="coerce")
            df_cw = add_gap_aware_lags(
                df_cw,
                timestamp_col="timestamp",
                expected_freq_seconds=3600,
                lags=(
                    ("energy_lag_1h", "average_energy_per_meter_kwh", 1),
                    ("energy_lag_24h", "average_energy_per_meter_kwh", 24),
                    ("energy_lag_168h", "average_energy_per_meter_kwh", 168),
                    ("zero_voltage_count_lag_1h", "zero_voltage_count", 1),
                    ("under_voltage_count_lag_1h", "under_voltage_count", 1),
                    ("over_voltage_count_lag_1h", "over_voltage_count", 1),
                    ("freq_excursion_count_lag_1h", "frequency_excursion_count", 1),
                    ("mean_voltage_v_lag_1h", "mean_voltage_v", 1),
                ),
                rolling_means=(("energy_rolling_mean_24h", "average_energy_per_meter_kwh", 24),),
                group_col="city",
                complete_windows=True,
            )
            df_cw = _add_calendar_columns(df_cw, "timestamp", hourly=True)
            df_cw = _add_indian_holiday_flag(df_cw, "timestamp")
            _save_features(
                df_cw,
                config.features_dir / "ceew_smart_meter_features.parquet",
                ["ceew_hourly.parquet"],
                "smart_meter",
                config,
                lineage,
                pipeline_run_id=pipeline_run_id,
            )

    # 4. NASA RW9-11 Clean Cell-Grouped SOH Features (Leakage-free predictors only)
    nasa_g = config.gold_dir / "battery" / "zenodo_nasa_rw_clean.parquet"
    if nasa_g.exists():
        df_ns = con.execute(f"SELECT * FROM read_parquet('{_esc(nasa_g)}') ORDER BY battery, start_abs_time_s").df()
        if not df_ns.empty:
            _save_features(
                df_ns,
                config.features_dir / "battery_nasa_rw_features.parquet",
                ["zenodo_nasa_rw_clean.parquet"],
                "battery_external_nasa_rw",
                config,
                lineage,
                pipeline_run_id=pipeline_run_id,
            )
