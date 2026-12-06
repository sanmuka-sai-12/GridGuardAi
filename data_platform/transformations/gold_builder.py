"""Milestone 9: Build 6 integrated Gold energy-domain data products via DuckDB & PyArrow."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import (
    PipelineConfig,
    dataset_version_major,
    ensure_platform_directories,
    is_version_at_least,
    load_pipeline_config,
)
from data_platform.db.postgres_sync import record_gold_products_pg, register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.logging_utils import get_logger


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _consecutive_freeze_mask(
    series: pd.Series, min_run: int = 3, *, min_positive: float | None = None
) -> pd.Series:
    """Flag consecutive runs of >= min_run identical finite hourly values."""
    vals = pd.to_numeric(series, errors="coerce").round(6)
    run_ids = vals.ne(vals.shift()).cumsum()
    run_lens = vals.groupby(run_ids, sort=False).transform("size")
    mask = vals.notna() & (run_lens >= min_run)
    if min_positive is not None:
        mask = mask & (vals > min_positive)
    return mask.astype(bool)


def is_suspicious_winter_twilight(
    timestamp: Any,
    solar_mw: float,
    irradiance_18: float | None,
    irradiance_19: float | None,
) -> bool:
    """Flag winter 19:00 IST solar spikes >500 MW only when valid 18:00 and 19:00 irradiance are <= 0."""
    ts = pd.Timestamp(timestamp)
    if pd.isna(ts) or pd.isna(solar_mw):
        return False
    if irradiance_18 is None or irradiance_19 is None or pd.isna(irradiance_18) or pd.isna(irradiance_19):
        return False
    return bool(
        ts.hour == 19
        and ts.month in {10, 11, 12, 1, 2}
        and float(solar_mw) > 500.0
        and float(irradiance_18) <= 0.0
        and float(irradiance_19) <= 0.0
    )


def _to_naive_ist_series(series: pd.Series) -> pd.Series:
    ts = pd.to_datetime(series, errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return ts


def _add_v4_hourly_quality_flags(out_hourly: Path, nasa_silver_path: Path | None = None, *, apply_v5_2_solar_remediation: bool = False) -> int:
    """Attach non-destructive per-target freeze, outage, twilight, and night corruption flags on v4 Gold hourly."""
    df = pq.read_table(out_hourly).to_pandas()
    if df.empty:
        return 0
    df = df.sort_values("timestamp_hour").reset_index(drop=True)
    dem = pd.to_numeric(df["demand_mw"], errors="coerce")
    pos_dem = dem[dem > 0.0]
    med_dem = float(pos_dem.median()) if not pos_dem.empty else 0.0
    outage_cutoff = 0.50 * med_dem if med_dem >= 10000.0 else 0.0

    ts_dt = pd.to_datetime(df["timestamp_hour"], errors="coerce")
    hr = ts_dt.dt.hour
    mo = ts_dt.dt.month
    astronomic_night = hr.isin([20, 21, 22, 23, 0, 1, 2, 3, 4])
    sol = pd.to_numeric(df["solar_mw"], errors="coerce")

    df["demand_freeze_flag"] = _consecutive_freeze_mask(dem, min_run=3)
    df["solar_freeze_flag"] = _consecutive_freeze_mask(sol, min_run=3, min_positive=50.0)
    df["wind_freeze_flag"] = _consecutive_freeze_mask(df["wind_mw"], min_run=3, min_positive=0.0)
    df["demand_scada_outage_flag"] = ((dem <= 0.0) | ((outage_cutoff > 0.0) & (dem < outage_cutoff))).astype(bool)
    df["astronomic_night_flag"] = astronomic_night.astype(bool)
    df["solar_night_corrupt_flag"] = (astronomic_night & (sol > 500.0)).astype(bool)

    # Physical consistency check for winter 19:00 IST using concurrent IST-aligned irradiance (never treating NaN as 0)
    irr_missing = pd.Series(True, index=df.index, dtype=bool)
    irr_18 = pd.Series(np.nan, index=df.index, dtype=float)
    irr_19 = pd.Series(np.nan, index=df.index, dtype=float)
    if nasa_silver_path is not None and nasa_silver_path.exists():
        wdf = pq.read_table(nasa_silver_path).to_pandas()
        if not wdf.empty and "solar_irradiance_wh_m2" in wdf.columns:
            w_ts_col = "ts_ist" if ("ts_ist" in wdf.columns and wdf["ts_ist"].notna().any()) else "timestamp"
            wdf = wdf.assign(_wx_ist=_to_naive_ist_series(wdf[w_ts_col])).dropna(subset=["_wx_ist"])
            wdf = wdf.sort_values("_wx_ist").drop_duplicates(subset=["_wx_ist"], keep="last").reset_index(drop=True)
            wdf["_irr_cur"] = pd.to_numeric(wdf["solar_irradiance_wh_m2"], errors="coerce")
            wdf["_irr_prev"] = wdf["_irr_cur"].shift(1)
            merged = pd.merge_asof(
                pd.DataFrame({"_ts": ts_dt, "_orig_idx": df.index}).sort_values("_ts"),
                wdf[["_wx_ist", "_irr_cur", "_irr_prev"]],
                left_on="_ts",
                right_on="_wx_ist",
                direction="backward",
                tolerance=pd.Timedelta(hours=1),
            ).sort_values("_orig_idx")
            irr_19 = merged["_irr_cur"].reset_index(drop=True)
            irr_18 = merged["_irr_prev"].reset_index(drop=True)
            irr_missing = (irr_18.isna() | irr_19.isna()).astype(bool)

    twilight_corrupt = (
        (hr == 19)
        & mo.isin([10, 11, 12, 1, 2])
        & (sol > 500.0)
        & (~irr_missing)
        & (irr_18 <= 0.0)
        & (irr_19 <= 0.0)
    ).astype(bool)

    df["solar_irradiance_missing_flag"] = irr_missing
    df["solar_twilight_corruption_flag"] = twilight_corrupt
    df["solar_physical_consistency_flag"] = np.select(
        [
            twilight_corrupt,
            df["solar_night_corrupt_flag"],
            df["solar_freeze_flag"],
            irr_missing,
        ],
        [
            "winter_twilight_zero_irradiance_gt500mw",
            "nighttime_corrupt_gt500mw",
            "solar_freeze",
            "weather_missing_unverified",
        ],
        default="consistent",
    )
    if apply_v5_2_solar_remediation:
        from data_platform.validation.energy_physics.solar_root_cause_analyzer import (
            correct_confirmed_solar_errors,
            investigate_solar_records,
        )

        analyzed = investigate_solar_records(df)
        df = correct_confirmed_solar_errors(analyzed, analyzed["solar_night_positive"])
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), out_hourly, compression="snappy")
    return len(df)


def _esc(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def _copy_query_to_parquet(con: duckdb.DuckDBPyConnection, query: str, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({query}) TO '{_esc(out_path)}' (FORMAT PARQUET, COMPRESSION SNAPPY)")
    return int(pq.ParquetFile(out_path).metadata.num_rows)


def _write_df(df: pd.DataFrame, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), out_path, compression="snappy")
    return len(df)


def _build_gold_demand(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
) -> None:
    dem_p = config.silver_dir / "india" / "demand" / "daily_demand.parquet"
    pk_p = config.silver_dir / "india" / "demand" / "daily_peak.parquet"
    nldc_p = config.silver_dir / "india" / "generation" / "nldc_generation_hourly.parquet"
    out_dir = config.gold_dir / "demand"

    if dem_p.exists() and pk_p.exists():
        out_daily = out_dir / "india_demand_daily.parquet"
        if config.dataset_version == "v1":
            q = f"""
                SELECT
                    d.date,
                    d.total AS total_energy_mu,
                    d.total_mwh AS total_energy_mwh,
                    p.total AS peak_demand_mw,
                    d.telangana AS telangana_energy_mu,
                    p.telangana AS telangana_peak_mw,
                    CASE
                        WHEN p.total > 0 THEN d.total_mwh / (p.total * 24.0)
                        ELSE NULL
                    END AS load_factor,
                    'india_daily_energy_and_peak' AS source,
                    d.quality_flag
                FROM read_parquet('{_esc(dem_p)}') d
                LEFT JOIN read_parquet('{_esc(pk_p)}') p ON d.date = p.date
                ORDER BY d.date
            """
            rows = _copy_query_to_parquet(con, q, out_daily)
        else:
            # v2: Deduplicate exact rows and quarantine conflicting duplicate dates from BOTH sources
            d_all = con.execute(f"SELECT date, total, total_mwh, telangana, quality_flag FROM read_parquet('{_esc(dem_p)}') WHERE date IS NOT NULL").df()
            p_all = con.execute(f"SELECT date, total, telangana FROM read_parquet('{_esc(pk_p)}') WHERE date IS NOT NULL").df()
            d_raw = d_all.drop_duplicates()
            p_raw = p_all.drop_duplicates()
            d_counts = d_raw.groupby("date").size()
            p_counts = p_raw.groupby("date").size()
            conflict_dates = sorted(set(d_counts[d_counts > 1].index) | set(p_counts[p_counts > 1].index))
            conflicting_rows_quarantined = 0
            if conflict_dates:
                quar_p = config.quarantine_dir / "gold_demand_daily_conflicts.parquet"
                quar_p.parent.mkdir(parents=True, exist_ok=True)
                d_conf = d_raw[d_raw["date"].isin(conflict_dates)].copy()
                d_conf["source_table"] = "daily_demand"
                d_conf["quarantine_reason"] = "conflicting_duplicate_date"
                p_conf = p_raw[p_raw["date"].isin(conflict_dates)].copy()
                p_conf["source_table"] = "daily_peak"
                p_conf["quarantine_reason"] = "conflicting_duplicate_date"
                both_conf = pd.concat([d_conf, p_conf], ignore_index=True, sort=False)
                conflicting_rows_quarantined = _write_df(both_conf, quar_p)
            d_clean = d_raw[~d_raw["date"].isin(conflict_dates)]
            p_clean = p_raw[~p_raw["date"].isin(conflict_dates)]
            merged = d_clean.merge(p_clean, on="date", how="left", suffixes=("", "_peak"))
            merged["total_energy_mu"] = merged["total"]
            merged["total_energy_mwh"] = merged["total_mwh"]
            merged["peak_demand_mw"] = merged["total_peak"]
            merged["telangana_energy_mu"] = merged["telangana"]
            merged["telangana_peak_mw"] = merged["telangana_peak"]
            merged["load_factor"] = np.where(merged["peak_demand_mw"] > 0, merged["total_energy_mwh"] / (merged["peak_demand_mw"] * 24.0), np.nan)
            merged["source"] = "india_daily_energy_and_peak"
            merged["dataset_version"] = config.dataset_version
            cols = ["date", "total_energy_mu", "total_energy_mwh", "peak_demand_mw", "telangana_energy_mu", "telangana_peak_mw", "load_factor", "source", "quality_flag", "dataset_version"]
            merged = merged[cols].sort_values("date").reset_index(drop=True)
            rows = _write_df(merged, out_daily)
            res_rep = {
                "generated_at": published_at,
                "dataset_version": config.dataset_version,
                "daily_demand_exact_dups_removed": int(len(d_all) - len(d_raw)),
                "daily_peak_exact_dups_removed": int(len(p_all) - len(p_raw)),
                "conflicting_dates_quarantined": len(conflict_dates),
                "conflicting_rows_quarantined": conflicting_rows_quarantined,
                "conflicting_dates_sample": [str(x) for x in conflict_dates[:20]],
                "clean_unique_dates": rows,
            }
            config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
            (config.quality_reports_dir / "demand_daily_duplicate_resolution.json").write_text(json.dumps(res_rep, indent=2), encoding="utf-8")

        rel = out_daily.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "demand", "gold_path": rel, "row_count": rows, "sources": ["daily_demand.parquet", "daily_peak.parquet"]})
        pg_summaries.append({"domain": "demand", "dataset_id": "gold_india_demand_daily", "gold_parquet_path": rel, "metrics": {"rows": rows}, "published_at": published_at})

    if nldc_p.exists():
        out_hourly = out_dir / "india_demand_hourly.parquet"
        is_v4 = dataset_version_major(config.dataset_version) >= 4
        nldc_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(nldc_p)}')").fetchall()}
        raw_solar_col = "COALESCE(solar_nldc_mw, solar_mw)" if "solar_nldc_mw" in nldc_cols else "solar_mw"
        pref_solar_col = "COALESCE(solar_mw, solar_nldc_mw)" if "solar_nldc_mw" in nldc_cols else "solar_mw"
        if config.dataset_version == "v1":
            solar_select = f"AVG({pref_solar_col}) AS solar_mw,"
        else:
            clean_alias = "" if is_v4 else f"                AVG(GREATEST({pref_solar_col}, 0.0)) AS solar_clean_mw,\n"
            solar_select = (
                f"AVG({raw_solar_col}) AS solar_raw_mw,\n"
                f"{clean_alias}"
                f"                AVG(GREATEST({pref_solar_col}, 0.0)) AS solar_mw,\n"
                f"                (EXTRACT(HOUR FROM DATE_TRUNC('hour', timestamp)) BETWEEN 0 AND 4 AND AVG(GREATEST({pref_solar_col}, 0.0)) > 0.0) AS nighttime_solar_flag,\n"
                f"                (EXTRACT(HOUR FROM DATE_TRUNC('hour', timestamp)) BETWEEN 0 AND 4 AND AVG(GREATEST({pref_solar_col}, 0.0)) > 50.0) AS nighttime_solar_anomaly_flag,\n"
                f"                CASE\n"
                f"                    WHEN EXTRACT(HOUR FROM DATE_TRUNC('hour', timestamp)) BETWEEN 0 AND 4 AND AVG(GREATEST({pref_solar_col}, 0.0)) > 50.0 THEN 'nighttime_positive_anomaly_gt50mw'\n"
                f"                    WHEN MIN({raw_solar_col}) < 0 THEN 'scada_negative_clipped'\n"
                f"                    WHEN EXTRACT(HOUR FROM DATE_TRUNC('hour', timestamp)) BETWEEN 0 AND 4 AND AVG(GREATEST({pref_solar_col}, 0.0)) > 0.0 THEN 'nighttime_low_positive_offset'\n"
                f"                    ELSE 'valid'\n"
                f"                END AS solar_quality_flag,"
            )
        if is_v4 and "source_dataset" in nldc_cols:
            source_expr = (
                "CASE "
                "WHEN COUNT(*) FILTER (WHERE source_dataset = 'nldc_report_hourly') > 0 "
                "AND COUNT(*) FILTER (WHERE source_dataset = 'nldc_scada_10s') = 0 "
                "THEN 'nldc_report_hourly' "
                "WHEN COUNT(*) FILTER (WHERE source_dataset = 'nldc_report_hourly') > 0 "
                "AND COUNT(*) FILTER (WHERE source_dataset = 'nldc_scada_10s') > 0 "
                "THEN 'mixed_nldc_sources' "
                "ELSE 'nldc_scada_hourly_agg' END AS source"
            )
        else:
            source_expr = "'nldc_scada_hourly_agg' AS source"
        extra_v4 = ""
        if is_v4:
            freeze_expr = (
                "BOOL_OR(COALESCE(generation_freeze_flag, FALSE)) AS generation_freeze_flag"
                if "generation_freeze_flag" in nldc_cols
                else "FALSE AS generation_freeze_flag"
            )
            extra_v4 = f",\n                {freeze_expr},\n                'IST_UTC+05:30' AS source_tz"
        q = f"""
            SELECT
                DATE_TRUNC('hour', timestamp) AS timestamp_hour,
                AVG(demand_mw) AS demand_mw,
                AVG(wind_mw) AS wind_mw,
                {solar_select}
                AVG(total_generation_mw) AS total_generation_mw,
                COUNT(*) AS interval_samples,
                {source_expr}{extra_v4}
            FROM read_parquet('{_esc(nldc_p)}')
            WHERE timestamp IS NOT NULL
            GROUP BY DATE_TRUNC('hour', timestamp)
            ORDER BY timestamp_hour
        """
        rows = _copy_query_to_parquet(con, q, out_hourly)
        if is_v4:
            nasa_silver_p = config.silver_dir / "india" / "weather" / "nasa_weather_hourly.parquet"
            rows = _add_v4_hourly_quality_flags(
                out_hourly,
                nasa_silver_path=nasa_silver_p,
                apply_v5_2_solar_remediation=is_version_at_least(config.dataset_version, 5, 2),
            )
        rel = out_hourly.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "demand", "gold_path": rel, "row_count": rows, "sources": ["nldc_generation_hourly.parquet"]})
        pg_summaries.append({"domain": "demand", "dataset_id": "gold_india_demand_hourly", "gold_parquet_path": rel, "metrics": {"rows": rows}, "published_at": published_at})


def _build_gold_weather(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
) -> None:
    nasa_p = config.silver_dir / "india" / "weather" / "nasa_weather_hourly.parquet"
    tel_p = config.silver_dir / "india" / "weather" / "telangana_weather_daily.parquet"
    out_dir = config.gold_dir / "weather"

    if nasa_p.exists():
        cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(nasa_p)}')").fetchall()}
        sel = [
            "timestamp",
            "temperature_2m_c" if "temperature_2m_c" in cols else "NULL::DOUBLE AS temperature_2m_c",
            "specific_humidity_g_kg" if "specific_humidity_g_kg" in cols else "NULL::DOUBLE AS specific_humidity_g_kg",
            "solar_irradiance_wh_m2" if "solar_irradiance_wh_m2" in cols else "NULL::DOUBLE AS solar_irradiance_wh_m2",
            "wind_speed_10m_ms" if "wind_speed_10m_ms" in cols else "NULL::DOUBLE AS wind_speed_10m_ms",
            "'Hyderabad_Telangana_NASA' AS location",
        ]
        if config.dataset_version != "v1":
            for extra_c in ("ts_utc", "ts_ist", "source_tz", "interval_convention"):
                if extra_c in cols:
                    sel.append(extra_c)
            sel.extend([
                "'Hyderabad_Point_0.5x0.625deg' AS weather_spatial_scope",
                "TRUE AS is_proxy_weather",
                "'NASA_POWER_LST' AS weather_source",
                f"'{config.dataset_version}' AS dataset_version",
            ])
        out_h = out_dir / "india_weather_hourly.parquet"
        rows = _copy_query_to_parquet(con, f"SELECT {', '.join(sel)} FROM read_parquet('{_esc(nasa_p)}') ORDER BY timestamp", out_h)
        rel = out_h.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "weather", "gold_path": rel, "row_count": rows, "sources": ["nasa_weather_hourly.parquet"]})
        pg_summaries.append({"domain": "weather", "dataset_id": "gold_india_weather_hourly", "gold_parquet_path": rel, "metrics": {"rows": rows}, "published_at": published_at})

    if tel_p.exists():
        out_d = out_dir / "india_weather_daily.parquet"
        tel_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(tel_p)}')").fetchall()}
        ws_method_col = ", wind_speed_method" if (dataset_version_major(config.dataset_version) >= 4 and "wind_speed_method" in tel_cols) else ""
        v2_wx_cols = (
            f"{ws_method_col}, 'Telangana_Regional_ERA5' AS weather_spatial_scope, FALSE AS is_proxy_weather, 'ERA5_Telangana' AS weather_source, '{config.dataset_version}' AS dataset_version"
            if config.dataset_version != "v1"
            else ""
        )
        q = f"""
            SELECT
                date,
                "2m_temperature_mean_c" AS temp_mean_c,
                "10m_u_component_of_wind_mean" AS wind_u_mean_ms,
                "10m_v_component_of_wind_mean" AS wind_v_mean_ms,
                wind_speed_10m_mean_ms,
                ssrd_mean_wh_m2,
                total_cloud_cover_mean AS cloud_cover_mean,
                'Telangana_ERA5' AS location,
                quality_flag{v2_wx_cols}
            FROM read_parquet('{_esc(tel_p)}')
            ORDER BY date
        """
        rows = _copy_query_to_parquet(con, q, out_d)
        rel = out_d.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "weather", "gold_path": rel, "row_count": rows, "sources": ["telangana_weather_daily.parquet"]})
        pg_summaries.append({"domain": "weather", "dataset_id": "gold_india_weather_daily", "gold_parquet_path": rel, "metrics": {"rows": rows}, "published_at": published_at})

        # v2: Scope-compatible Telangana demand + Telangana regional ERA5 weather product
        dem_daily_p = config.gold_dir / "demand" / "india_demand_daily.parquet"
        if config.dataset_version != "v1" and dem_daily_p.exists():
            out_tg = config.gold_dir / "demand" / "telangana_demand_weather_daily.parquet"
            q_tg = f"""
                SELECT
                    d.date,
                    d.telangana_energy_mu,
                    d.telangana_peak_mw,
                    w.temp_mean_c,
                    w.wind_speed_10m_mean_ms,
                    w.ssrd_mean_wh_m2,
                    w.cloud_cover_mean,
                    'Telangana_State' AS demand_spatial_scope,
                    'Telangana_Regional_ERA5' AS weather_spatial_scope,
                    FALSE AS is_proxy_weather,
                    '{config.dataset_version}' AS dataset_version
                FROM read_parquet('{_esc(dem_daily_p)}') d
                INNER JOIN read_parquet('{_esc(out_d)}') w ON CAST(d.date AS VARCHAR) = CAST(w.date AS VARCHAR)
                ORDER BY d.date
            """
            tg_rows = _copy_query_to_parquet(con, q_tg, out_tg)
            tg_rel = out_tg.relative_to(config.project_root).as_posix()
            lineage.append({"domain": "demand", "gold_path": tg_rel, "row_count": tg_rows, "sources": ["india_demand_daily.parquet", "india_weather_daily.parquet"]})


def _build_gold_renewable(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
    eq_refs: list[dict[str, Any]],
) -> None:
    out_dir = config.gold_dir / "renewable"
    dem_h = out_dir.parent / "demand" / "india_demand_hourly.parquet"
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    if dem_h.exists():
        out_obs = out_dir / "india_renewable_observations_hourly.parquet"
        dem_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(dem_h)}')").fetchall()}
        extra_solar = ""
        if config.dataset_version != "v1" and {"solar_raw_mw", "solar_quality_flag"}.issubset(dem_cols):
            extra_solar = "\n                solar_raw_mw,"
            if "solar_clean_mw" in dem_cols and not is_v4:
                extra_solar += "\n                solar_clean_mw,"
            extra_solar += "\n                solar_quality_flag,"
            if {"nighttime_solar_flag", "nighttime_solar_anomaly_flag"}.issubset(dem_cols):
                extra_solar += "\n                nighttime_solar_flag,\n                nighttime_solar_anomaly_flag,"
            if is_v4 and "generation_freeze_flag" in dem_cols:
                extra_solar += "\n                generation_freeze_flag,"
            for v4_flag in (
                "demand_freeze_flag",
                "solar_freeze_flag",
                "wind_freeze_flag",
                "demand_scada_outage_flag",
                "astronomic_night_flag",
                "solar_night_corrupt_flag",
                "solar_irradiance_missing_flag",
                "solar_twilight_corruption_flag",
                "solar_physical_consistency_flag",
                "solar_mw_raw",
                "solar_mw_corrected",
                "solar_correction_flag",
                "solar_correction_reason",
                "max_india_solar_elevation_deg",
                "astronomic_night_verified",
            ):
                if is_v4 and v4_flag in dem_cols:
                    extra_solar += f"\n                {v4_flag},"
            if is_v4 and "source" in dem_cols:
                extra_solar += "\n                source,"
        q = f"""
            SELECT
                timestamp_hour,
                wind_mw,
                solar_mw,{extra_solar}
                COALESCE(wind_mw, 0.0) + COALESCE(solar_mw, 0.0) AS renewable_total_mw,
                CASE
                    WHEN total_generation_mw > 0
                    THEN ((COALESCE(wind_mw, 0.0) + COALESCE(solar_mw, 0.0)) / total_generation_mw) * 100.0
                    ELSE NULL
                END AS renewable_share_pct,
                'NLDC_observed' AS data_origin
            FROM read_parquet('{_esc(dem_h)}')
            ORDER BY timestamp_hour
        """
        rows = _copy_query_to_parquet(con, q, out_obs)
        rel = out_obs.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "renewable", "gold_path": rel, "row_count": rows, "sources": ["india_demand_hourly.parquet"]})
        pg_summaries.append({"domain": "renewable", "dataset_id": "gold_india_renewable_observed", "gold_parquet_path": rel, "metrics": {"rows": rows}, "published_at": published_at})

    wx_h = out_dir.parent / "weather" / "india_weather_hourly.parquet"
    wt_p = config.silver_dir / "equipment" / "wind_turbine_power_curves.parquet"
    if wx_h.exists():
        wx_df = pq.read_table(wx_h).to_pandas()
        if wt_p.exists():
            wt_df = pq.read_table(wt_p).to_pandas().sort_values("wind_speed_m_s")
            ws_raw = pd.to_numeric(wx_df["wind_speed_10m_ms"], errors="coerce").to_numpy(dtype=float)
            ws_curve = wt_df["wind_speed_m_s"].to_numpy(dtype=float)
            pw_curve = wt_df["power_kw"].to_numpy(dtype=float)
            if is_v4:
                ws_valid = np.isfinite(ws_raw)
                ws_safe = np.where(ws_valid, ws_raw, 0.0)
                wind_raw = np.where((ws_safe < ws_curve.min()) | (ws_safe > ws_curve.max()), 0.0, np.interp(ws_safe, ws_curve, pw_curve))
                wind_3400_kw = np.where(ws_valid, wind_raw, np.nan)
            else:
                ws = np.nan_to_num(ws_raw, nan=0.0)
                wind_3400_kw = np.where((ws < ws_curve.min()) | (ws > ws_curve.max()), 0.0, np.interp(ws, ws_curve, pw_curve))
            wx_df["wind_3400kw_modeled_kw"] = wind_3400_kw
            wx_df["wind_85kw_modeled_kw"] = wind_3400_kw * (85.0 / 3400.0)
            eq_refs.append({
                "reference_id": "iea_reference_3.4mw_130",
                "equipment_type": "wind_turbine",
                "model_name": "IEA Reference 3.4MW 130 (scaled option: 85 kW)",
                "rated_capacity_kw": 3400.0,
                "specs": {"cut_in_ms": float(ws_curve.min()), "cut_out_ms": float(ws_curve.max()), "points": len(wt_df)},
            })

        if is_v4:
            irr_raw = pd.to_numeric(wx_df["solar_irradiance_wh_m2"], errors="coerce")
            temp_raw = pd.to_numeric(wx_df["temperature_2m_c"], errors="coerce")
            pv_valid = irr_raw.notna() & temp_raw.notna()
            pv_cf_calc = ((irr_raw.clip(lower=0.0) / 1000.0) * (1.0 - 0.004 * np.maximum(0.0, temp_raw - 25.0))).clip(0.0, 1.0)
            pv_cf = pv_cf_calc.where(pv_valid, np.nan)
            wx_df["weather_input_complete"] = (
                pd.to_numeric(wx_df["wind_speed_10m_ms"], errors="coerce").notna() & irr_raw.notna() & temp_raw.notna()
            ).astype(bool)
        else:
            irr = wx_df["solar_irradiance_wh_m2"].fillna(0.0).clip(lower=0.0)
            temp = wx_df["temperature_2m_c"].fillna(25.0)
            pv_cf = ((irr / 1000.0) * (1.0 - 0.004 * np.maximum(0.0, temp - 25.0))).clip(0.0, 1.0)
        wx_df["pv_capacity_factor_modeled"] = pv_cf
        wx_df["pv_100kw_modeled_kw"] = pv_cf * 100.0
        wx_df["data_origin"] = "modelled_estimate"

        out_mod = out_dir / "india_renewable_modeled_hourly.parquet"
        rows = _write_df(wx_df, out_mod)
        rel = out_mod.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "renewable", "gold_path": rel, "row_count": rows, "sources": ["india_weather_hourly.parquet", "wind_turbine_power_curves.parquet"]})
        pg_summaries.append({"domain": "renewable", "dataset_id": "gold_india_renewable_modeled", "gold_parquet_path": rel, "metrics": {"rows": rows, "data_origin": "modelled_estimate"}, "published_at": published_at})


def _build_gold_battery(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
    eq_refs: list[dict[str, Any]],
) -> None:
    bat_p = config.silver_dir / "india" / "battery" / "battery_observations.parquet"
    if not bat_p.exists():
        return
    out_dir = config.gold_dir / "battery"
    out_ops = out_dir / "battery_operations.parquet"
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    bat_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(bat_p)}')").fetchall()}
    v2_bat_cols = (
        f", ess_stored_energy_kwh, true_delta_ess_kwh, segment_id, gap_flag"
        + (", instantaneous_dod_pct" if (is_v4 and "instantaneous_dod_pct" in bat_cols) else "")
        + f", '{config.dataset_version}' AS dataset_version"
        if config.dataset_version != "v1"
        else ""
    )
    q_ops = f"""
        SELECT
            timestamp,
            pv_power_kw,
            load_power_kw,
            battery_power_kw,
            grid_power_kw,
            state_of_charge_pct,
            ess_max_kwh,
            ess_max_kwh * (1.0 - state_of_charge_pct / 100.0) AS available_charge_kwh,
            ess_max_kwh * (state_of_charge_pct / 100.0) AS available_discharge_kwh,
            depth_of_discharge_pct,
            quality_flag,
            outlier_flag{v2_bat_cols}
        FROM read_parquet('{_esc(bat_p)}')
        ORDER BY timestamp
    """
    rows = _copy_query_to_parquet(con, q_ops, out_ops)
    rel = out_ops.relative_to(config.project_root).as_posix()
    lineage.append({"domain": "battery", "gold_path": rel, "row_count": rows, "sources": ["battery_observations.parquet"]})
    pg_summaries.append({"domain": "battery", "dataset_id": "gold_battery_operations", "gold_parquet_path": rel, "metrics": {"rows": rows}, "published_at": published_at})

    out_daily = out_dir / "battery_daily_summary.parquet"
    dod_daily_col = ",\n            MAX(depth_of_discharge_pct) AS daily_dod_pct" if is_v4 else ""
    q_daily = f"""
        SELECT
            CAST(timestamp AS DATE) AS date,
            COUNT(*) AS observations,
            MIN(state_of_charge_pct) AS min_soc_pct,
            MAX(state_of_charge_pct) AS max_soc_pct,
            AVG(state_of_charge_pct) AS mean_soc_pct,
            MIN(battery_power_kw) AS min_battery_power_kw,
            MAX(battery_power_kw) AS max_battery_power_kw,
            MAX(ess_max_kwh) AS ess_max_kwh{dod_daily_col}
        FROM read_parquet('{_esc(out_ops)}')
        GROUP BY CAST(timestamp AS DATE)
        ORDER BY date
    """
    d_rows = _copy_query_to_parquet(con, q_daily, out_daily)
    d_rel = out_daily.relative_to(config.project_root).as_posix()
    lineage.append({"domain": "battery", "gold_path": d_rel, "row_count": d_rows, "sources": ["battery_operations.parquet"]})

    eq_refs.append({
        "reference_id": "india_battery_ess_reference",
        "equipment_type": "battery_storage",
        "model_name": "Reference BESS (30.72 kWh nominal)",
        "rated_capacity_kw": 30.72,
        "specs": {"observations": rows, "days": d_rows},
    })


def _build_gold_diesel(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
    eq_refs: list[dict[str, Any]],
) -> None:
    d_daily = config.silver_dir / "india" / "diesel" / "diesel_daily_generation.parquet"
    d_inv = config.silver_dir / "india" / "diesel" / "diesel_plant_inventory.parquet"
    fuel_p = config.silver_dir / "equipment" / "diesel_fuel_curves.parquet"
    fuel_50_p = config.silver_dir / "equipment" / "diesel_50hz_fuel_curves.parquet"
    out_dir = config.gold_dir / "diesel"
    is_v4 = dataset_version_major(config.dataset_version) >= 4

    if d_daily.exists():
        out_fleet = out_dir / "diesel_fleet_daily.parquet"
        inv_join = ""
        inv_cols = "NULL::DOUBLE AS installed_capacity_mw, NULL::DOUBLE AS emission_factor_ton_mwh"
        if d_inv.exists():
            if is_v4:
                inv_join = f"""
                    LEFT JOIN (
                        SELECT plant_name, fiscal_year, unit,
                               MAX(installed_capacity_mw) AS installed_capacity_mw,
                               MAX(emission_factor_ton_mwh) AS emission_factor_ton_mwh
                        FROM read_parquet('{_esc(d_inv)}')
                        GROUP BY plant_name, fiscal_year, unit
                    ) inv ON d.plant_name = inv.plant_name AND d.fiscal_year = inv.fiscal_year AND d.unit = inv.unit
                """
            else:
                inv_join = f"""
                    LEFT JOIN (
                        SELECT plant_name, fiscal_year,
                               MAX(installed_capacity_mw) AS installed_capacity_mw,
                               MAX(emission_factor_ton_mwh) AS emission_factor_ton_mwh
                        FROM read_parquet('{_esc(d_inv)}')
                        GROUP BY plant_name, fiscal_year
                    ) inv ON d.plant_name = inv.plant_name AND d.fiscal_year = inv.fiscal_year
                """
            inv_cols = "inv.installed_capacity_mw, inv.emission_factor_ton_mwh"

        d_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(d_daily)}')").fetchall()}
        if config.dataset_version != "v1":
            flag_cols = (
                "d.vendor_flag_raw, d.is_vendor_flagged, d.diesel_quality_status"
                if {"vendor_flag_raw", "is_vendor_flagged", "diesel_quality_status"}.issubset(d_cols)
                else (
                    "COALESCE(TRIM(CAST(d.prediction_flag AS VARCHAR)), '') AS vendor_flag_raw, "
                    "(COALESCE(TRIM(CAST(d.prediction_flag AS VARCHAR)), '') != '') AS is_vendor_flagged, "
                    "CASE WHEN COALESCE(TRIM(CAST(d.prediction_flag AS VARCHAR)), '') = '' THEN 'unflagged' "
                    "ELSE 'vendor_flagged_' || UPPER(TRIM(CAST(d.prediction_flag AS VARCHAR))) END AS diesel_quality_status"
                )
            )
            extra_v4_dsl = ""
            if is_v4:
                if "state_corrected_flag" in d_cols:
                    extra_v4_dsl += ", d.raw_state_name, d.state_corrected_flag"
                extra_v4_dsl += (
                    ", CASE "
                    "WHEN d.emissions_tonnes IS NOT NULL THEN 'observed_emissions' "
                    "WHEN COALESCE(d.actual_gwh, 0.0) <= 0.0 THEN 'zero_generation_no_emissions' "
                    "ELSE 'missing_emission_factor_or_unreported' END AS emission_status"
                )
            v2_dsl = (
                f", d.value_origin, {flag_cols}, "
                f"d.data_granularity, 'annual_fiscal_year_static' AS capacity_granularity, '{config.dataset_version}' AS dataset_version{extra_v4_dsl}"
            )
        else:
            v2_dsl = ""
        q = f"""
            SELECT
                d.date,
                d.state_name,
                d.plant_name,
                d.unit,
                d.plant_type,
                d.fiscal_year,
                d.actual_gwh,
                d.actual_mwh,
                d.net_generation_gwh,
                d.outage_flag,
                d.emissions_tonnes,
                d.prediction_flag,
                {inv_cols}{v2_dsl}
            FROM read_parquet('{_esc(d_daily)}') d
            {inv_join}
            WHERE d.is_diesel_unit = TRUE
            ORDER BY d.date, d.plant_name, d.unit
        """
        rows = _copy_query_to_parquet(con, q, out_fleet)
        rel = out_fleet.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "diesel", "gold_path": rel, "row_count": rows, "sources": ["diesel_daily_generation.parquet", "diesel_plant_inventory.parquet"]})
        pg_summaries.append({"domain": "diesel", "dataset_id": "gold_diesel_fleet_daily", "gold_parquet_path": rel, "metrics": {"rows": rows, "plant_type": "THER (DG)"}, "published_at": published_at})

    if fuel_p.exists():
        out_params = out_dir / "diesel_generator_parameters.parquet"
        rows = _copy_query_to_parquet(con, f"SELECT * FROM read_parquet('{_esc(fuel_p)}') ORDER BY load_percent", out_params)
        rel = out_params.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "diesel", "gold_path": rel, "row_count": rows, "sources": ["diesel_fuel_curves.parquet"]})
        eq_refs.append({
            "reference_id": "cat_c7_1_200kw",
            "equipment_type": "diesel_generator",
            "model_name": "Caterpillar C7.1 (Standby 200 ekW, 60 Hz)",
            "rated_capacity_kw": 200.0,
            "specs": {"fuel_curve_points": rows, "frequency_hz": 60, "source_datasheet": "LEHE1585-03.pdf"},
        })
        eq_refs.append({
            "reference_id": "cat_3512b_1400kw",
            "equipment_type": "diesel_generator",
            "model_name": "Caterpillar 3512B (Standby 1400 ekW / Prime 1280 ekW, 50 Hz)",
            "rated_capacity_kw": 1400.0,
            "specs": {"frequency_hz": 50, "source_datasheet": "LEHE1245-05.pdf"},
        })
    if is_v4 and fuel_50_p.exists():
        out_50 = out_dir / "diesel_generator_50hz_parameters.parquet"
        r50 = _copy_query_to_parquet(
            con, f"SELECT * FROM read_parquet('{_esc(fuel_50_p)}') ORDER BY duty_rating, load_percent", out_50
        )
        rel50 = out_50.relative_to(config.project_root).as_posix()
        lineage.append({"domain": "diesel", "gold_path": rel50, "row_count": r50, "sources": ["diesel_50hz_fuel_curves.parquet"]})


def _build_gold_grid(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
) -> None:
    sb_dir = config.silver_dir / "simbench"
    if not (sb_dir / "Node.parquet").exists():
        return
    out_dir = config.gold_dir / "grid"

    # Summarize SimBench subnets & asset counts cleanly (kept strictly separate from India data)
    node_p = sb_dir / "Node.parquet"
    load_p = sb_dir / "Load.parquet"
    res_p = sb_dir / "RES.parquet"
    stor_p = sb_dir / "Storage.parquet"

    def _agg_join(path: Path, alias: str, cnt_col: str, sum_expr: str, sum_col: str) -> str:
        if path.exists():
            return f"LEFT JOIN (SELECT subnet, COUNT(*) AS {cnt_col}, {sum_expr} AS {sum_col} FROM read_parquet('{_esc(path)}') GROUP BY subnet) {alias} ON n.subnet = {alias}.subnet"
        return f"LEFT JOIN (SELECT CAST(NULL AS VARCHAR) AS subnet, 0 AS {cnt_col}, 0.0 AS {sum_col} WHERE FALSE) {alias} ON n.subnet = {alias}.subnet"

    load_join = _agg_join(load_p, "l", "load_count", "SUM(pLoad)", "total_load_mw")
    res_join = _agg_join(res_p, "r", "res_count", "SUM(pRES)", "total_res_mw")
    stor_join = _agg_join(stor_p, "s", "storage_count", "SUM(eStore)", "total_storage_mwh")

    q = f"""
        SELECT
            n.subnet,
            MIN(n.voltLvl) AS voltage_level,
            COUNT(*) AS bus_count,
            COALESCE(MAX(l.load_count), 0) AS load_count,
            COALESCE(MAX(l.total_load_mw), 0.0) AS total_load_mw,
            COALESCE(MAX(r.res_count), 0) AS res_count,
            COALESCE(MAX(r.total_res_mw), 0.0) AS total_res_mw,
            COALESCE(MAX(s.storage_count), 0) AS storage_count,
            COALESCE(MAX(s.total_storage_mwh), 0.0) AS total_storage_mwh,
            'SimBench_German_Benchmark' AS benchmark_origin
        FROM read_parquet('{_esc(node_p)}') n
        {load_join}
        {res_join}
        {stor_join}
        GROUP BY n.subnet
        ORDER BY n.subnet
    """
    out_sum = out_dir / "simbench_network_summary.parquet"
    rows = _copy_query_to_parquet(con, q, out_sum)
    rel = out_sum.relative_to(config.project_root).as_posix()
    lineage.append({"domain": "grid", "gold_path": rel, "row_count": rows, "sources": ["simbench/Node.parquet", "Load.parquet", "RES.parquet", "Storage.parquet"]})
    pg_summaries.append({"domain": "grid", "dataset_id": "gold_simbench_network_summary", "gold_parquet_path": rel, "metrics": {"subnets": rows, "benchmark_origin": "SimBench_German_Benchmark"}, "published_at": published_at})


def run_milestone9(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
    pipeline_run_id: str | None = None,
) -> dict[str, object]:
    """Build all 6 Gold energy-domain products and publish summaries to PostgreSQL."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone9", log_file=config.gold_log)

    started_at = _utc_now()
    if config.dataset_version != "v1" and not pipeline_run_id:
        import uuid
        pipeline_run_id = f"gold_{uuid.uuid4().hex[:8]}"
    con = duckdb.connect(database=":memory:")
    lineage: list[dict[str, Any]] = []
    pg_summaries: list[dict[str, Any]] = []
    eq_refs: list[dict[str, Any]] = []

    try:
        _build_gold_demand(con, config, started_at, lineage, pg_summaries)
        _build_gold_weather(con, config, started_at, lineage, pg_summaries)
        _build_gold_renewable(con, config, started_at, lineage, pg_summaries, eq_refs)
        _build_gold_battery(con, config, started_at, lineage, pg_summaries, eq_refs)
        _build_gold_diesel(con, config, started_at, lineage, pg_summaries, eq_refs)
        _build_gold_grid(con, config, started_at, lineage, pg_summaries)
        if is_version_at_least(config.dataset_version, 5, 1):
            from data_platform.transformations.gold_v5_1_extensions import build_v5_1_gold_extensions

            build_v5_1_gold_extensions(con, config, started_at, lineage, pg_summaries)
    finally:
        con.close()

    completed_at = _utc_now()
    total_rows = sum(int(x["row_count"]) for x in lineage)
    domains = sorted({str(x["domain"]) for x in lineage})
    payload = {
        "generated_at": completed_at,
        "dataset_version": config.dataset_version,
        "pipeline_run_id": pipeline_run_id,
        "domains_built": domains,
        "gold_outputs_count": len(lineage),
        "total_gold_rows": total_rows,
        "outputs": lineage,
    }
    config.gold_lineage_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    config.gold_report_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        record_gold_products_pg(pg_summaries, eq_refs, required=pg_required)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone9_gold_products",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={"domains_built": domains, "gold_outputs_count": len(lineage), "total_gold_rows": total_rows},
            required=pg_required,
        )

    logger.info("milestone9_completed pg_run_id=%s outputs=%d rows=%d", pg_run_id, len(lineage), total_rows)
    return {
        "pg_run_id": pg_run_id,
        "domains_built": domains,
        "gold_outputs_count": len(lineage),
        "total_gold_rows": total_rows,
        "outputs": [x["gold_path"] for x in lineage],
    }
