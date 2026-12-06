"""Stage 14: Advanced physics-informed and time-series feature engineering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import PipelineConfig, dataset_version_major, is_version_at_least
from data_platform.standardization.timezone_geo import align_intervals_backward_asof


def _normalize_naive_ist(series: pd.Series) -> pd.Series:
    """Parse timestamps (including tz-aware IST/UTC) into naive IST datetime64[ns]."""
    ts = pd.to_datetime(series, errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return ts


def _align_weather_v2(
    df_left: pd.DataFrame,
    weather_p: Path,
    con: duckdb.DuckDBPyConnection,
    left_fallback_col: str = "timestamp_hour",
) -> pd.DataFrame:
    """Causally align hourly weather onto target timestamps using interval-end availability."""
    df_w = con.execute(f"SELECT * FROM read_parquet('{_esc(weather_p)}')").df()
    if df_w.empty:
        return df_left

    left = df_left.copy()
    if "ts_ist" in left.columns and left["ts_ist"].notna().any():
        left["_align_ts"] = _normalize_naive_ist(left["ts_ist"])
    else:
        left["_align_ts"] = _normalize_naive_ist(left[left_fallback_col])

    if "ts_ist" in df_w.columns and df_w["ts_ist"].notna().any():
        w_ts = _normalize_naive_ist(df_w["ts_ist"])
    else:
        w_ts = _normalize_naive_ist(df_w["timestamp"])

    w_cols = [c for c in ("temperature_2m_c", "specific_humidity_g_kg", "solar_irradiance_wh_m2", "wind_speed_10m_ms") if c in df_w.columns]
    right = df_w[w_cols].copy()
    # Hourly weather interval [w_ts, w_ts + 1h) becomes causally available at w_ts + 1h.
    right["_weather_avail_ts"] = w_ts + pd.Timedelta(hours=1)
    right = right.dropna(subset=["_weather_avail_ts"]).drop_duplicates(subset=["_weather_avail_ts"], keep="last")

    aligned = align_intervals_backward_asof(
        left,
        right,
        left_ts="_align_ts",
        right_ts="_weather_avail_ts",
        tolerance_seconds=3600,
    )
    return aligned.drop(columns=[c for c in ("_align_ts", "_weather_avail_ts") if c in aligned.columns])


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


def add_gap_aware_lags(
    df: pd.DataFrame,
    timestamp_col: str,
    expected_freq_seconds: int,
    lags: tuple[tuple[str, str, int], ...] = (),
    rolling_means: tuple[tuple[str, str, int], ...] = (),
    group_col: str | None = None,
    complete_windows: bool = True,
) -> pd.DataFrame:
    """Compute strictly contiguous, gap-aware lags and past-only rolling means.

    A lag of ``k`` steps is populated only when ``k`` consecutive prior rows
    each have ``dt == expected_freq_seconds`` within the same ``group_col``.
    """
    out = df.copy()
    ts = pd.to_datetime(out[timestamp_col], errors="coerce")
    sort_cols = [group_col, timestamp_col] if group_col and group_col in out.columns else [timestamp_col]
    out["_ts_sort"] = ts
    out = out.sort_values([c if c != timestamp_col else "_ts_sort" for c in sort_cols]).reset_index(drop=True)

    if group_col and group_col in out.columns:
        dt = out.groupby(group_col, sort=False)["_ts_sort"].diff().dt.total_seconds()
        same_group = out[group_col] == out[group_col].shift(1)
        is_contiguous = same_group & (dt == float(expected_freq_seconds))
    else:
        dt = out["_ts_sort"].diff().dt.total_seconds()
        is_contiguous = dt == float(expected_freq_seconds)

    segment_id = (~is_contiguous).cumsum()
    out = out.drop(columns=["_ts_sort"])

    for out_col, src_col, k in lags:
        vals = pd.to_numeric(out[src_col], errors="coerce")
        out[out_col] = vals.groupby(segment_id, sort=False).shift(k)

    for out_col, src_col, window in rolling_means:
        vals = pd.to_numeric(out[src_col], errors="coerce")
        past = vals.groupby(segment_id, sort=False).shift(1)
        mp = window if complete_windows else 1
        out[out_col] = past.groupby(segment_id, sort=False).rolling(window=window, min_periods=mp).mean().reset_index(level=0, drop=True)

    return out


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


def _save_features(
    df: pd.DataFrame,
    out_path: Path,
    sources: list[str],
    domain: str,
    config: PipelineConfig,
    lineage: list[dict[str, Any]],
    pipeline_run_id: str | None = None,
) -> int:
    out = df.copy()
    if config.dataset_version != "v1":
        if "dataset_version" not in out.columns:
            out["dataset_version"] = config.dataset_version
        if pipeline_run_id:
            out["pipeline_run_id"] = pipeline_run_id
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(out, preserve_index=False)
    pq.write_table(table, out_path, compression="snappy")
    rel = out_path.relative_to(config.project_root).as_posix()
    entry: dict[str, Any] = {
        "domain": domain,
        "feature_path": rel,
        "row_count": int(len(out)),
        "column_count": int(len(out.columns)),
        "sources": sources,
        "dataset_version": config.dataset_version,
    }
    if pipeline_run_id and config.dataset_version != "v1":
        entry["pipeline_run_id"] = pipeline_run_id
    lineage.append(entry)
    return int(len(out))


def _esc(p: Path) -> str:
    return str(p).replace("\\", "/").replace("'", "''")


def build_demand_features(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    lineage: list[dict[str, Any]],
    pipeline_run_id: str | None = None,
) -> None:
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
            _save_features(df_d, config.features_dir / "demand_daily_features.parquet", ["india_demand_daily.parquet"], "demand_daily", config, lineage, pipeline_run_id=pipeline_run_id)

    hourly_p = config.gold_dir / "demand" / "india_demand_hourly.parquet"
    weather_p = config.gold_dir / "weather" / "india_weather_hourly.parquet"
    if hourly_p.exists():
        if weather_p.exists() and config.dataset_version == "v1":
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
            df_h = con.execute(q).df()
        else:
            q = f"SELECT * FROM read_parquet('{_esc(hourly_p)}') ORDER BY timestamp_hour"
            df_h = con.execute(q).df()
            if not df_h.empty and weather_p.exists() and config.dataset_version != "v1":
                df_h = _align_weather_v2(df_h, weather_p, con, left_fallback_col="timestamp_hour")
        if not df_h.empty:
            df_h = df_h.sort_values("timestamp_hour").reset_index(drop=True)
            df_h = _add_calendar_columns(df_h, "timestamp_hour", hourly=True)
            is_v4 = dataset_version_major(config.dataset_version) >= 4
            if config.dataset_version != "v1":
                lag_col = "demand_mw"
                if is_v4:
                    bad_dem = pd.Series(False, index=df_h.index)
                    for fc in ("demand_scada_outage_flag", "demand_freeze_flag"):
                        if fc in df_h.columns:
                            bad_dem = bad_dem | df_h[fc].fillna(False).astype(bool)
                    df_h["_demand_lag_src"] = pd.to_numeric(df_h["demand_mw"], errors="coerce").where(~bad_dem)
                    lag_col = "_demand_lag_src"
                df_h = add_gap_aware_lags(
                    df_h,
                    timestamp_col="timestamp_hour",
                    expected_freq_seconds=3600,
                    lags=(("lag_1h", lag_col, 1), ("lag_24h", lag_col, 24), ("lag_168h", lag_col, 168)),
                    rolling_means=(("rolling_24h_mean_24", lag_col, 24), ("rolling_168h_mean_168", lag_col, 168)),
                    complete_windows=True,
                )
                if "_demand_lag_src" in df_h.columns:
                    df_h = df_h.drop(columns=["_demand_lag_src"])
            else:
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
            if config.dataset_version != "v1":
                weather_lag_specs = tuple(
                    (dst_c, src_c, 1)
                    for src_c, dst_c in (
                        ("temperature_2m_c", "temperature_2m_lag_1h"),
                        ("solar_irradiance_wh_m2", "solar_irradiance_lag_1h"),
                        ("wind_speed_10m_ms", "wind_speed_10m_lag_1h"),
                    )
                    if src_c in df_h.columns
                )
                if weather_lag_specs:
                    df_h = add_gap_aware_lags(
                        df_h,
                        timestamp_col="timestamp_hour",
                        expected_freq_seconds=3600,
                        lags=weather_lag_specs,
                        complete_windows=True,
                    )
                df_h["weather_spatial_scope"] = "Hyderabad_Point_0.5x0.625deg"
                df_h["is_proxy_weather"] = True
                df_h["dataset_version"] = config.dataset_version
            srcs = ["india_demand_hourly.parquet"] + (["india_weather_hourly.parquet"] if weather_p.exists() else [])
            _save_features(df_h, config.features_dir / "demand_hourly_features.parquet", srcs, "demand_hourly", config, lineage, pipeline_run_id=pipeline_run_id)


def build_solar_and_wind_features(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    lineage: list[dict[str, Any]],
    pipeline_run_id: str | None = None,
) -> None:
    ren_obs_p = config.gold_dir / "renewable" / "india_renewable_observations_hourly.parquet"
    ren_mod_p = config.gold_dir / "renewable" / "india_renewable_modeled_hourly.parquet"
    weather_p = config.gold_dir / "weather" / "india_weather_hourly.parquet"
    if not ren_obs_p.exists():
        return

    w_join = (
        f"LEFT JOIN read_parquet('{_esc(weather_p)}') w ON CAST(r.timestamp_hour AS TIMESTAMP) = CAST(w.timestamp AS TIMESTAMP)"
        if (weather_p.exists() and config.dataset_version == "v1")
        else ""
    )
    m_join = (
        f"LEFT JOIN (SELECT timestamp, wind_3400kw_modeled_kw, wind_85kw_modeled_kw, pv_capacity_factor_modeled, pv_100kw_modeled_kw FROM read_parquet('{_esc(ren_mod_p)}')) m ON CAST(r.timestamp_hour AS TIMESTAMP) = CAST(m.timestamp AS TIMESTAMP)"
        if ren_mod_p.exists()
        else ""
    )
    w_cols = "w.temperature_2m_c, w.specific_humidity_g_kg, w.solar_irradiance_wh_m2, w.wind_speed_10m_ms," if (weather_p.exists() and config.dataset_version == "v1") else ""
    m_cols = "m.wind_3400kw_modeled_kw, m.wind_85kw_modeled_kw, m.pv_capacity_factor_modeled, m.pv_100kw_modeled_kw," if ren_mod_p.exists() else ""
    r_schema_names = set(pq.read_schema(ren_obs_p).names)
    r_ts_ist_col = "r.ts_ist," if (config.dataset_version != "v1" and "ts_ist" in r_schema_names) else ""
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    r_flag_candidates = (
        "nighttime_solar_flag",
        "nighttime_solar_anomaly_flag",
        "solar_quality_flag",
        "generation_freeze_flag",
        "demand_freeze_flag",
        "solar_freeze_flag",
        "wind_freeze_flag",
        "demand_scada_outage_flag",
        "astronomic_night_flag",
        "solar_night_corrupt_flag",
        "solar_irradiance_missing_flag",
        "solar_twilight_corruption_flag",
        "solar_physical_consistency_flag",
    )
    r_flag_cols = "".join(
        f"\n            r.{fc}," for fc in r_flag_candidates if (is_v4 and fc in r_schema_names)
    )

    df = con.execute(f"""
        SELECT
            r.timestamp_hour,
            {r_ts_ist_col}
            r.wind_mw,
            r.solar_mw,{r_flag_cols}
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

    if config.dataset_version != "v1" and weather_p.exists():
        df = _align_weather_v2(df, weather_p, con, left_fallback_col="timestamp_hour")

    df = _add_calendar_columns(df, "timestamp_hour", hourly=True)
    # Solar physics features
    solar_df = df.copy()
    irr = pd.to_numeric(solar_df.get("solar_irradiance_wh_m2", pd.Series(np.nan, index=solar_df.index)), errors="coerce")
    temp = pd.to_numeric(solar_df.get("temperature_2m_c", pd.Series(25.0, index=solar_df.index)), errors="coerce")
    if config.dataset_version != "v1" and "solar_irradiance_wh_m2" in solar_df.columns:
        solar_df = add_gap_aware_lags(
            solar_df,
            timestamp_col="timestamp_hour",
            expected_freq_seconds=3600,
            lags=(("irradiance_lag_1h", "solar_irradiance_wh_m2", 1),),
            rolling_means=(("irradiance_rolling_3h", "solar_irradiance_wh_m2", 3),),
            complete_windows=True,
        )
    else:
        solar_df["irradiance_lag_1h"] = irr.shift(1)
        solar_df["irradiance_rolling_3h"] = irr.shift(1).rolling(3, min_periods=1).mean()
    # NOCT cell temperature model (NOCT=45C, gamma=-0.004/C, inverter_eff=0.96)
    cell_temp = temp + ((45.0 - 20.0) / 800.0) * irr.fillna(0.0)
    solar_df["pv_cell_temp_c"] = cell_temp
    solar_df["pv_temp_derate_factor"] = np.clip(1.0 - 0.004 * (cell_temp - 25.0), 0.70, 1.10)
    solar_df["inverter_efficiency"] = 0.96
    solar_df["pv_clearness_proxy"] = np.clip(irr / 1000.0, 0.0, 1.2)
    solar_df["is_daylight"] = ((solar_df["hour"] >= 6) & (solar_df["hour"] <= 18)).astype("int8")
    if config.dataset_version != "v1":
        sol_lag_col = "solar_mw"
        if is_v4:
            astro_night = (
                solar_df["astronomic_night_flag"].fillna(False).astype(bool)
                if "astronomic_night_flag" in solar_df.columns
                else solar_df["hour"].isin([20, 21, 22, 23, 0, 1, 2, 3, 4])
            )
            bad_sol = pd.Series(False, index=solar_df.index)
            for fc in (
                "solar_night_corrupt_flag",
                "solar_twilight_corruption_flag",
                "solar_freeze_flag",
                "demand_scada_outage_flag",
            ):
                if fc in solar_df.columns:
                    bad_sol = bad_sol | solar_df[fc].fillna(False).astype(bool)
            sol_clean_lags = pd.to_numeric(solar_df["solar_mw"], errors="coerce").copy()
            sol_clean_lags = sol_clean_lags.where(~astro_night, 0.0).where(~bad_sol)
            solar_df["_solar_lag_src"] = sol_clean_lags
            sol_lag_col = "_solar_lag_src"
        solar_df = add_gap_aware_lags(
            solar_df,
            timestamp_col="timestamp_hour",
            expected_freq_seconds=3600,
            lags=(("solar_lag_1h", sol_lag_col, 1), ("solar_lag_24h", sol_lag_col, 24)),
            rolling_means=(("solar_rolling_24h_mean_24", sol_lag_col, 24),),
            complete_windows=True,
        )
        if "_solar_lag_src" in solar_df.columns:
            solar_df = solar_df.drop(columns=["_solar_lag_src"])
        if "temperature_2m_c" in solar_df.columns:
            solar_df = add_gap_aware_lags(
                solar_df,
                timestamp_col="timestamp_hour",
                expected_freq_seconds=3600,
                lags=(("temperature_2m_lag_1h", "temperature_2m_c", 1),),
                complete_windows=True,
            )
        solar_df["weather_spatial_scope"] = "Hyderabad_Point_0.5x0.625deg"
        solar_df["is_proxy_weather"] = True
        solar_df["dataset_version"] = config.dataset_version
    else:
        solar_df = _add_causal_lags(
            solar_df,
            "solar_mw",
            lags=(("solar_lag_1h", 1), ("solar_lag_24h", 24)),
            windows=(("solar_rolling_24h", 24),),
        )
    solar_srcs = ["india_renewable_observations_hourly.parquet"] + (["india_weather_hourly.parquet"] if weather_p.exists() else [])
    _save_features(solar_df, config.features_dir / "solar_features.parquet", solar_srcs, "solar", config, lineage, pipeline_run_id=pipeline_run_id)

    # Wind physics features
    wind_df = df.copy()
    ws = pd.to_numeric(wind_df.get("wind_speed_10m_ms", pd.Series(np.nan, index=wind_df.index)), errors="coerce")
    wind_df["wind_speed_sq"] = ws ** 2
    wind_df["wind_speed_cube"] = ws ** 3
    if config.dataset_version != "v1" and "wind_speed_10m_ms" in wind_df.columns:
        wind_df = add_gap_aware_lags(
            wind_df,
            timestamp_col="timestamp_hour",
            expected_freq_seconds=3600,
            lags=(("wind_speed_lag_1h", "wind_speed_10m_ms", 1),),
            rolling_means=(("wind_speed_rolling_6h", "wind_speed_10m_ms", 6),),
            complete_windows=True,
        )
    else:
        wind_df["wind_speed_lag_1h"] = ws.shift(1)
        wind_df["wind_speed_rolling_6h"] = ws.shift(1).rolling(6, min_periods=1).mean()
    wind_df["wind_operating_region"] = np.select(
        [ws.isna(), ws < 3.0, ws < 12.0, ws < 25.0],
        ["unknown", "below_cut_in", "ramp_region", "rated_region"],
        default="cut_out",
    )
    if config.dataset_version != "v1":
        wind_lag_col = "wind_mw"
        if is_v4:
            bad_wind = pd.Series(False, index=wind_df.index)
            for fc in ("wind_freeze_flag", "demand_scada_outage_flag"):
                if fc in wind_df.columns:
                    bad_wind = bad_wind | wind_df[fc].fillna(False).astype(bool)
            wind_df["_wind_lag_src"] = pd.to_numeric(wind_df["wind_mw"], errors="coerce").where(~bad_wind)
            wind_lag_col = "_wind_lag_src"
        wind_df = add_gap_aware_lags(
            wind_df,
            timestamp_col="timestamp_hour",
            expected_freq_seconds=3600,
            lags=(("wind_lag_1h", wind_lag_col, 1), ("wind_lag_24h", wind_lag_col, 24)),
            rolling_means=(("wind_rolling_24h_mean_24", wind_lag_col, 24),),
            complete_windows=True,
        )
        if "_wind_lag_src" in wind_df.columns:
            wind_df = wind_df.drop(columns=["_wind_lag_src"])
        wind_df["weather_spatial_scope"] = "Hyderabad_Point_0.5x0.625deg"
        wind_df["is_proxy_weather"] = True
        wind_df["dataset_version"] = config.dataset_version
    else:
        wind_df = _add_causal_lags(
            wind_df,
            "wind_mw",
            lags=(("wind_lag_1h", 1), ("wind_lag_24h", 24)),
            windows=(("wind_rolling_24h", 24),),
        )
    wind_srcs = ["india_renewable_observations_hourly.parquet"] + (["india_weather_hourly.parquet"] if weather_p.exists() else []) + (["india_renewable_modeled_hourly.parquet"] if ren_mod_p.exists() else [])
    _save_features(wind_df, config.features_dir / "wind_features.parquet", wind_srcs, "wind", config, lineage, pipeline_run_id=pipeline_run_id)


def build_battery_features(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    lineage: list[dict[str, Any]],
    pipeline_run_id: str | None = None,
) -> None:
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

    # Gap-aware 1-minute (60s) lags & rolling stats (never span missing calendar days)
    df = add_gap_aware_lags(
        df,
        timestamp_col="timestamp",
        expected_freq_seconds=60,
        lags=(
            ("soc_lag_1", "state_of_charge_pct", 1),
            ("load_lag_1", "load_power_kw", 1),
            ("pv_lag_1", "pv_power_kw", 1),
        ),
        rolling_means=(("net_load_rolling_12", "net_microgrid_kw", 12),),
    )

    ts_dt = pd.to_datetime(df["timestamp"], errors="coerce")
    dt_hours = (ts_dt.diff().dt.total_seconds() / 3600.0).where(lambda s: s == (1.0 / 60.0), 0.0).fillna(0.0)
    throughput_kwh = df["battery_power_kw"].abs().shift(1).fillna(0.0) * dt_hours
    denom = np.maximum(2.0 * df["ess_max_kwh"].replace(0, np.nan).fillna(30.72), 1.0)
    df["degradation_cycle_equiv"] = (throughput_kwh / denom).cumsum()
    # Anomaly detection separates statistical outlier flagging from unverified equipment fault ground truth
    q_flag = df["quality_flag"].fillna("clean").astype(str)
    o_flag = df["outlier_flag"].fillna("").astype(str)
    has_critical_flag = q_flag.isin(["quarantined", "physical_violation", "structural_error"])
    is_stat_anom = (has_critical_flag | (o_flag != "")).astype("int8")
    df["is_statistical_anomaly"] = is_stat_anom
    df["is_confirmed_fault"] = np.int8(0)
    df["is_anomalous"] = is_stat_anom
    if config.dataset_version != "v1":
        df["anomaly_label_source"] = "cleaning_outlier_flag_only"
        df["dataset_version"] = config.dataset_version
    _save_features(df, config.features_dir / "battery_features.parquet", ["battery_operations.parquet"], "battery", config, lineage, pipeline_run_id=pipeline_run_id)


def build_simbench_grid_features(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    lineage: list[dict[str, Any]],
    pipeline_run_id: str | None = None,
) -> None:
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
        _save_features(df, config.features_dir / "simbench_grid_features.parquet", srcs, "grid_simbench", config, lineage, pipeline_run_id=pipeline_run_id)


def build_all_features(config: PipelineConfig, pipeline_run_id: str | None = None) -> list[dict[str, Any]]:
    """Run Stage 14 across all energy domains."""
    if config.dataset_version != "v1" and not pipeline_run_id:
        import uuid
        pipeline_run_id = f"features_{uuid.uuid4().hex[:8]}"
    con = duckdb.connect(database=":memory:")
    lineage: list[dict[str, Any]] = []
    build_demand_features(con, config, lineage, pipeline_run_id=pipeline_run_id)
    build_solar_and_wind_features(con, config, lineage, pipeline_run_id=pipeline_run_id)
    build_battery_features(con, config, lineage, pipeline_run_id=pipeline_run_id)
    build_simbench_grid_features(con, config, lineage, pipeline_run_id=pipeline_run_id)
    if is_version_at_least(config.dataset_version, 5, 1):
        from data_platform.feature_engineering.features_v5_1_extensions import build_v5_1_feature_extensions

        build_v5_1_feature_extensions(con, config, lineage, pipeline_run_id=pipeline_run_id)
    con.close()
    return lineage
