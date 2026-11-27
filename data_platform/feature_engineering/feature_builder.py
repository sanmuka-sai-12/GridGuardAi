"""Stage 14: Advanced physics-informed and time-series feature engineering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import PipelineConfig


def _season_series(months: pd.Series) -> pd.Series:
    """Map calendar month (1..12) to Indian meteorological season cleanly."""
    mapping = {
        12: "Winter", 1: "Winter", 2: "Winter",
        3: "Summer", 4: "Summer", 5: "Summer",
        6: "Monsoon", 7: "Monsoon", 8: "Monsoon", 9: "Monsoon",
        10: "PostMonsoon", 11: "PostMonsoon",
    }
    return months.map(mapping).fillna("Unknown")


def _add_calendar_columns(df: pd.DataFrame, ts_col: str, hourly: bool) -> pd.DataFrame:
    ts = pd.to_datetime(df[ts_col], errors="coerce")
    doy = ts.dt.day_of_year.astype(float)
    df["day_of_week"] = ts.dt.day_of_week.astype("int32")
    df["is_weekend"] = (df["day_of_week"] >= 5).astype("int8")
    df["month"] = ts.dt.month.astype("int32")
    df["quarter"] = ts.dt.quarter.astype("int32")
    df["season"] = _season_series(df["month"])
    df["sin_doy"] = np.sin(2.0 * np.pi * doy / 365.25)
    df["cos_doy"] = np.cos(2.0 * np.pi * doy / 365.25)
    if hourly:
        hr = ts.dt.hour.astype(float)
        df["hour"] = hr.astype("int32")
        df["sin_hour"] = np.sin(2.0 * np.pi * hr / 24.0)
        df["cos_hour"] = np.cos(2.0 * np.pi * hr / 24.0)
    return df


def _add_causal_lags(
    df: pd.DataFrame,
    target_col: str,
    lags: tuple[tuple[str, int], ...],
    windows: tuple[tuple[str, int], ...],
) -> pd.DataFrame:
    """Compute strictly past-only lags and rolling stats (shifted by 1 before rolling)."""
    series = pd.to_numeric(df[target_col], errors="coerce")
    past = series.shift(1)
    for name, k in lags:
        df[name] = series.shift(k)
    for prefix, w in windows:
        df[f"{prefix}_mean_{w}"] = past.rolling(window=w, min_periods=1).mean()
        df[f"{prefix}_std_{w}"] = past.rolling(window=w, min_periods=1).std().fillna(0.0)
    return df


def _save_features(df: pd.DataFrame, out_path: Path, sources: list[str], domain: str, config: PipelineConfig, lineage: list[dict[str, Any]]) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(table, out_path, compression="snappy")
    rel = out_path.relative_to(config.project_root).as_posix()
    lineage.append({
        "domain": domain,
        "feature_path": rel,
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "sources": sources,
    })
    return int(len(df))


def _esc(p: Path) -> str:
    return str(p).replace("\\", "/").replace("'", "''")


def build_demand_features(con: duckdb.DuckDBPyConnection, config: PipelineConfig, lineage: list[dict[str, Any]]) -> None:
    daily_p = config.gold_dir / "demand" / "india_demand_daily.parquet"
    if daily_p.exists():
        df_d = con.execute(f"SELECT * FROM read_parquet('{_esc(daily_p)}') ORDER BY date").df()
        if not df_d.empty:
            df_d["date_dt"] = pd.to_datetime(df_d["date"], errors="coerce")
            df_d = df_d.dropna(subset=["date_dt"]).sort_values("date_dt").reset_index(drop=True)
            df_d = _add_calendar_columns(df_d, "date_dt", hourly=False)
            df_d = _add_causal_lags(
                df_d,
                "total_energy_mu",
                lags=(("lag_1d", 1), ("lag_7d", 7), ("lag_14d", 14)),
                windows=(("rolling_7d", 7), ("rolling_30d", 30)),
            )
            # Expanding past-only 90th percentile flag (strictly causal)
            past_q90 = df_d["total_energy_mu"].shift(1).expanding(min_periods=7).quantile(0.90)
            df_d["is_peak_demand_day"] = (df_d["total_energy_mu"].shift(1) >= past_q90).fillna(False).astype("int8")
            df_d = df_d.drop(columns=["date_dt"])
            _save_features(df_d, config.features_dir / "demand_daily_features.parquet", ["india_demand_daily.parquet"], "demand_daily", config, lineage)

    hourly_p = config.gold_dir / "demand" / "india_demand_hourly.parquet"
    weather_p = config.gold_dir / "weather" / "india_weather_hourly.parquet"
    if hourly_p.exists():
        if weather_p.exists():
            q = f"""
                SELECT
                    d.*,
                    w.temperature_2m_c,
                    w.specific_humidity_g_kg,
                    w.solar_irradiance_wh_m2,
                    w.wind_speed_10m_ms
                FROM read_parquet('{_esc(hourly_p)}') d
                LEFT JOIN read_parquet('{_esc(weather_p)}') w
                    ON CAST(d.timestamp_hour AS TIMESTAMP) = CAST(w.timestamp AS TIMESTAMP)
                ORDER BY d.timestamp_hour
            """
        else:
            q = f"SELECT * FROM read_parquet('{_esc(hourly_p)}') ORDER BY timestamp_hour"
        df_h = con.execute(q).df()
        if not df_h.empty:
            df_h = df_h.sort_values("timestamp_hour").reset_index(drop=True)
            df_h = _add_calendar_columns(df_h, "timestamp_hour", hourly=True)
            df_h = _add_causal_lags(
                df_h,
                "demand_mw",
                lags=(("lag_1h", 1), ("lag_24h", 24), ("lag_168h", 168)),
                windows=(("rolling_24h", 24), ("rolling_168h", 168)),
            )
            df_h["is_evening_peak_hour"] = df_h["hour"].isin([18, 19, 20, 21, 22]).astype("int8")
            df_h["is_morning_peak_hour"] = df_h["hour"].isin([8, 9, 10, 11]).astype("int8")
            if "temperature_2m_c" in df_h.columns:
                temp = pd.to_numeric(df_h["temperature_2m_c"], errors="coerce")
                df_h["cooling_degree_c"] = np.maximum(0.0, temp - 24.0)
                df_h["heating_degree_c"] = np.maximum(0.0, 18.0 - temp)
            srcs = ["india_demand_hourly.parquet"] + (["india_weather_hourly.parquet"] if weather_p.exists() else [])
            _save_features(df_h, config.features_dir / "demand_hourly_features.parquet", srcs, "demand_hourly", config, lineage)


def build_solar_and_wind_features(con: duckdb.DuckDBPyConnection, config: PipelineConfig, lineage: list[dict[str, Any]]) -> None:
    ren_obs_p = config.gold_dir / "renewable" / "india_renewable_observations_hourly.parquet"
    ren_mod_p = config.gold_dir / "renewable" / "india_renewable_modeled_hourly.parquet"
    weather_p = config.gold_dir / "weather" / "india_weather_hourly.parquet"
    if not ren_obs_p.exists():
        return

    w_join = (
        f"LEFT JOIN read_parquet('{_esc(weather_p)}') w ON CAST(r.timestamp_hour AS TIMESTAMP) = CAST(w.timestamp AS TIMESTAMP)"
        if weather_p.exists()
        else ""
    )
    m_join = (
        f"LEFT JOIN (SELECT timestamp, wind_3400kw_modeled_kw, wind_85kw_modeled_kw, pv_capacity_factor_modeled, pv_100kw_modeled_kw FROM read_parquet('{_esc(ren_mod_p)}')) m ON CAST(r.timestamp_hour AS TIMESTAMP) = CAST(m.timestamp AS TIMESTAMP)"
        if ren_mod_p.exists()
        else ""
    )
    w_cols = "w.temperature_2m_c, w.specific_humidity_g_kg, w.solar_irradiance_wh_m2, w.wind_speed_10m_ms," if weather_p.exists() else ""
    m_cols = "m.wind_3400kw_modeled_kw, m.wind_85kw_modeled_kw, m.pv_capacity_factor_modeled, m.pv_100kw_modeled_kw," if ren_mod_p.exists() else ""

    df = con.execute(f"""
        SELECT
            r.timestamp_hour,
            r.wind_mw,
            r.solar_mw,
            r.renewable_total_mw,
            r.renewable_share_pct,
            {w_cols}
            {m_cols}
            r.data_origin
        FROM read_parquet('{_esc(ren_obs_p)}') r
        {w_join}
        {m_join}
        ORDER BY r.timestamp_hour
    """).df()
    if df.empty:
        return

    df = _add_calendar_columns(df, "timestamp_hour", hourly=True)
    # Solar physics features
    solar_df = df.copy()
    irr = pd.to_numeric(solar_df.get("solar_irradiance_wh_m2", pd.Series(np.nan, index=solar_df.index)), errors="coerce")
    temp = pd.to_numeric(solar_df.get("temperature_2m_c", pd.Series(25.0, index=solar_df.index)), errors="coerce")
    solar_df["irradiance_lag_1h"] = irr.shift(1)
    solar_df["irradiance_rolling_3h"] = irr.shift(1).rolling(3, min_periods=1).mean()
    # NOCT cell temperature model (NOCT=45C, gamma=-0.004/C, inverter_eff=0.96)
    cell_temp = temp + ((45.0 - 20.0) / 800.0) * irr.fillna(0.0)
    solar_df["pv_cell_temp_c"] = cell_temp
    solar_df["pv_temp_derate_factor"] = np.clip(1.0 - 0.004 * (cell_temp - 25.0), 0.70, 1.10)
    solar_df["inverter_efficiency"] = 0.96
    solar_df["pv_clearness_proxy"] = np.clip(irr / 1000.0, 0.0, 1.2)
    solar_df["is_daylight"] = ((solar_df["hour"] >= 6) & (solar_df["hour"] <= 18)).astype("int8")
    solar_df = _add_causal_lags(
        solar_df,
        "solar_mw",
        lags=(("solar_lag_1h", 1), ("solar_lag_24h", 24)),
        windows=(("solar_rolling_24h", 24),),
    )
    solar_srcs = ["india_renewable_observations_hourly.parquet"] + (["india_weather_hourly.parquet"] if weather_p.exists() else [])
    _save_features(solar_df, config.features_dir / "solar_features.parquet", solar_srcs, "solar", config, lineage)

    # Wind physics features
    wind_df = df.copy()
    ws = pd.to_numeric(wind_df.get("wind_speed_10m_ms", pd.Series(np.nan, index=wind_df.index)), errors="coerce")
    wind_df["wind_speed_sq"] = ws ** 2
    wind_df["wind_speed_cube"] = ws ** 3
    wind_df["wind_speed_lag_1h"] = ws.shift(1)
    wind_df["wind_speed_rolling_6h"] = ws.shift(1).rolling(6, min_periods=1).mean()
    wind_df["wind_operating_region"] = np.select(
        [ws.isna(), ws < 3.0, ws < 12.0, ws < 25.0],
        ["unknown", "below_cut_in", "ramp_region", "rated_region"],
        default="cut_out",
    )
    wind_df = _add_causal_lags(
        wind_df,
        "wind_mw",
        lags=(("wind_lag_1h", 1), ("wind_lag_24h", 24)),
        windows=(("wind_rolling_24h", 24),),
    )
    wind_srcs = ["india_renewable_observations_hourly.parquet"] + (["india_weather_hourly.parquet"] if weather_p.exists() else []) + (["india_renewable_modeled_hourly.parquet"] if ren_mod_p.exists() else [])
    _save_features(wind_df, config.features_dir / "wind_features.parquet", wind_srcs, "wind", config, lineage)


def build_battery_features(con: duckdb.DuckDBPyConnection, config: PipelineConfig, lineage: list[dict[str, Any]]) -> None:
    bat_p = config.gold_dir / "battery" / "battery_operations.parquet"
    if not bat_p.exists():
        return
    df = con.execute(f"SELECT * FROM read_parquet('{_esc(bat_p)}') ORDER BY timestamp").df()
    if df.empty:
        return
    df = _add_calendar_columns(df, "timestamp", hourly=True)
    df["remaining_energy_kwh"] = df["ess_max_kwh"] * (df["state_of_charge_pct"] / 100.0)
    df["charge_efficiency"] = 0.95
    df["discharge_efficiency"] = 0.95
    df["roundtrip_efficiency"] = 0.9025
    df["net_microgrid_kw"] = df["load_power_kw"] - df["pv_power_kw"]
    # Cumulative cycle-equivalent proxy from causal past power flow (assuming 4-min / 15 samples/hr -> 1/15 hr)
    throughput_kwh = df["battery_power_kw"].abs().shift(1).fillna(0.0) * (1.0 / 15.0)
    denom = np.maximum(2.0 * df["ess_max_kwh"].replace(0, np.nan).fillna(30.72), 1.0)
    df["degradation_cycle_equiv"] = (throughput_kwh / denom).cumsum()
    df["soc_lag_1"] = df["state_of_charge_pct"].shift(1)
    df["load_lag_1"] = df["load_power_kw"].shift(1)
    df["pv_lag_1"] = df["pv_power_kw"].shift(1)
    df["net_load_rolling_12"] = df["net_microgrid_kw"].shift(1).rolling(12, min_periods=1).mean()
    # Anomaly detection label uses genuine outliers / physical violations (ignoring benign has_optional_nulls)
    q_flag = df["quality_flag"].fillna("clean").astype(str)
    o_flag = df["outlier_flag"].fillna("").astype(str)
    has_critical_flag = q_flag.isin(["quarantined", "physical_violation", "structural_error"])
    df["is_anomalous"] = (has_critical_flag | (o_flag != "")).astype("int8")
    _save_features(df, config.features_dir / "battery_features.parquet", ["battery_operations.parquet"], "battery", config, lineage)


def build_simbench_grid_features(con: duckdb.DuckDBPyConnection, config: PipelineConfig, lineage: list[dict[str, Any]]) -> None:
    sb_gold = config.gold_dir / "grid" / "simbench_network_summary.parquet"
    if not sb_gold.exists():
        return
    line_p = config.silver_dir / "simbench" / "Line.parquet"
    lt_p = config.silver_dir / "simbench" / "LineType.parquet"
    if line_p.exists() and lt_p.exists():
        line_join = f"""LEFT JOIN (
            SELECT l.subnet, COUNT(*) AS line_count, AVG(l.length) AS avg_line_length_km,
                   AVG(l.loadingMax) AS avg_loading_max_pct, COALESCE(AVG(lt.r), 0.0) AS avg_resistance_ohm_km
            FROM read_parquet('{_esc(line_p)}') l
            LEFT JOIN read_parquet('{_esc(lt_p)}') lt ON l.type = lt.id
            GROUP BY l.subnet
        ) ln ON g.subnet = ln.subnet"""
    elif line_p.exists():
        line_join = f"LEFT JOIN (SELECT subnet, COUNT(*) AS line_count, AVG(length) AS avg_line_length_km, AVG(loadingMax) AS avg_loading_max_pct, 0.0 AS avg_resistance_ohm_km FROM read_parquet('{_esc(line_p)}') GROUP BY subnet) ln ON g.subnet = ln.subnet"
    else:
        line_join = "LEFT JOIN (SELECT CAST(NULL AS VARCHAR) AS subnet, 0 AS line_count, 0.0 AS avg_line_length_km, 0.0 AS avg_loading_max_pct, 0.0 AS avg_resistance_ohm_km WHERE FALSE) ln ON g.subnet = ln.subnet"
    df = con.execute(f"""
        SELECT
            g.subnet,
            g.voltage_level,
            g.bus_count,
            g.load_count,
            g.total_load_mw,
            g.res_count,
            g.total_res_mw,
            g.storage_count,
            g.total_storage_mwh,
            COALESCE(ln.line_count, 0) AS line_count,
            COALESCE(ln.avg_line_length_km, 0.0) AS avg_line_length_km,
            COALESCE(ln.avg_loading_max_pct, 0.0) AS avg_loading_max_pct,
            COALESCE(ln.avg_resistance_ohm_km, 0.0) AS avg_resistance_ohm_km,
            CASE WHEN g.total_load_mw > 0 THEN g.total_res_mw / g.total_load_mw ELSE 0.0 END AS renewable_penetration_ratio,
            GREATEST(0.0, g.total_load_mw - g.total_res_mw) AS power_deficit_mw,
            CASE WHEN g.bus_count > 0 THEN CAST(COALESCE(ln.line_count, 0) AS DOUBLE) / g.bus_count ELSE 0.0 END AS network_connectivity_ratio,
            g.benchmark_origin
        FROM read_parquet('{_esc(sb_gold)}') g
        {line_join}
        ORDER BY g.subnet
    """).df()
    if not df.empty:
        srcs = ["simbench_network_summary.parquet"] + (["simbench/Line.parquet"] if line_p.exists() else [])
        _save_features(df, config.features_dir / "simbench_grid_features.parquet", srcs, "grid_simbench", config, lineage)


def build_all_features(config: PipelineConfig) -> list[dict[str, Any]]:
    """Run Stage 14 across all energy domains."""
    con = duckdb.connect(database=":memory:")
    lineage: list[dict[str, Any]] = []
    build_demand_features(con, config, lineage)
    build_solar_and_wind_features(con, config, lineage)
    build_battery_features(con, config, lineage)
    build_simbench_grid_features(con, config, lineage)
    con.close()
    return lineage
