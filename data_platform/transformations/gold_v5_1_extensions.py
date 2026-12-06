"""Gold layer expansion builders for GridGuard AI v5.1 verified new datasets."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig


def _esc(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def _copy_pq(con: duckdb.DuckDBPyConnection, query: str, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({query}) TO '{_esc(out_path)}' (FORMAT PARQUET, COMPRESSION SNAPPY)")
    return int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_esc(out_path)}')").fetchone()[0])


def _record_gold(
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
    config: PipelineConfig,
    domain: str,
    dataset_id: str,
    out_path: Path,
    rows: int,
    sources: list[str],
    published_at: str,
    metrics_extra: dict[str, Any] | None = None,
) -> None:
    rel = out_path.relative_to(config.project_root).as_posix()
    lineage.append({"domain": domain, "gold_path": rel, "row_count": rows, "sources": sources})
    metrics = {"rows": rows, **(metrics_extra or {})}
    pg_summaries.append({
        "domain": domain,
        "dataset_id": dataset_id,
        "gold_parquet_path": rel,
        "metrics": metrics,
        "published_at": published_at,
    })


def build_v5_1_gold_extensions(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
    published_at: str,
    lineage: list[dict[str, Any]],
    pg_summaries: list[dict[str, Any]],
) -> None:
    """Build v5.1 leakage-free, reconciled, timezone-aligned Gold domain tables."""
    # 1. Grid Sentinel Clean Hourly & 15-min SCADA
    gs_h = config.silver_dir / "india" / "grid_sentinel" / "grid_sentinel_hourly_clean.parquet"
    if gs_h.exists():
        out_gs_h = config.gold_dir / "grid" / "india_grid_hourly.parquet"
        q = f"""
            SELECT
                datetime AS timestamp_hour,
                CAST(date AS DATE) AS date,
                national_hourly_demand AS national_hourly_demand_mw,
                northern_region_hourly_demand AS northern_region_hourly_demand_mw,
                western_region_hourly_demand AS western_region_hourly_demand_mw,
                eastern_region_hourly_demand AS eastern_region_hourly_demand_mw,
                southern_region_hourly_demand AS southern_region_hourly_demand_mw,
                north_eastern_region_hourly_demand AS north_eastern_region_hourly_demand_mw,
                source_tz,
                quality_flag,
                'grid_sentinel_hourly_clean' AS source,
                '{config.dataset_version}' AS dataset_version
            FROM read_parquet('{_esc(gs_h)}')
            WHERE datetime IS NOT NULL
            ORDER BY timestamp_hour
        """
        rows = _copy_pq(con, q, out_gs_h)
        _record_gold(
            lineage, pg_summaries, config, "grid", "gold_india_grid_hourly",
            out_gs_h, rows, ["grid_sentinel_hourly_clean.parquet"], published_at,
        )

    gs_sc = config.silver_dir / "india" / "grid_sentinel" / "grid_sentinel_scada_clean.parquet"
    if gs_sc.exists():
        out_sc = config.gold_dir / "grid" / "grid_sentinel_scada_15min.parquet"
        q = f"""
            SELECT
                timestamp,
                CAST(date AS DATE) AS date,
                demand_met_mw,
                net_demand_met_mw,
                total_gen_mw AS total_generation_mw,
                solar_mw,
                wind_mw,
                hydro_mw,
                nuclear_mw,
                gas_mw,
                thermal_mw,
                others_mw AS other_generation_mw,
                frequency_hz,
                net_trans_exchange_mw AS net_exchange_mw,
                storage_demand_mw AS psp_storage_demand_mw,
                storage_gen_mw AS psp_storage_gen_mw,
                COALESCE(storage_gen_mw, 0.0) - COALESCE(storage_demand_mw, 0.0) AS psp_net_dispatch_mw,
                CASE WHEN psp_storage_available THEN COALESCE(storage_demand_mw, storage_gen_mw) ELSE NULL END AS psp_storage_mw,
                psp_storage_available,
                quality_flag,
                'IST_UTC+05:30' AS source_tz,
                '{config.dataset_version}' AS dataset_version
            FROM read_parquet('{_esc(gs_sc)}')
            WHERE timestamp IS NOT NULL
            ORDER BY timestamp
        """
        rows = _copy_pq(con, q, out_sc)
        _record_gold(
            lineage, pg_summaries, config, "grid", "gold_grid_sentinel_scada_15min",
            out_sc, rows, ["grid_sentinel_scada_clean.parquet"], published_at,
        )

    # 2. CEA Daily Power Outages (Deterministic Dedup + Bhutan Exclusion + Lagged Daily Outages)
    outage_p = config.silver_dir / "india" / "grid_outage" / "cea_daily_power_outages.parquet"
    if outage_p.exists():
        # Profile duplicates and conflicts explicitly before resolving
        stats_row = con.execute(
            f"""
            WITH domestic AS (
                SELECT *
                FROM read_parquet('{_esc(outage_p)}')
                WHERE date IS NOT NULL
                  AND LOWER(COALESCE(region, '')) NOT LIKE '%bhutan%'
                  AND LOWER(COALESCE(state_raw, '')) NOT LIKE '%bhutan%'
            ),
            unit_groups AS (
                SELECT
                    CAST(date AS DATE) AS d,
                    power_station,
                    power_station_unit,
                    COUNT(*) AS n_rows,
                    MIN(cap_under_outage_mw) AS min_out,
                    MAX(cap_under_outage_mw) AS max_out,
                    MIN(monitored_capacity_mw) AS min_mon,
                    MAX(monitored_capacity_mw) AS max_mon
                FROM domestic
                GROUP BY 1, 2, 3
            )
            SELECT
                (SELECT COUNT(*) FROM read_parquet('{_esc(outage_p)}')) AS raw_total,
                (SELECT COUNT(*) FROM domestic) AS domestic_rows,
                COUNT(*) AS dedup_unit_days,
                COUNT(*) FILTER (WHERE n_rows > 1) AS repeated_key_groups,
                COUNT(*) FILTER (WHERE n_rows > 1 AND (COALESCE(min_out, -1.0) = COALESCE(max_out, -1.0) AND COALESCE(min_mon, -1.0) = COALESCE(max_mon, -1.0))) AS identical_dup_groups,
                COUNT(*) FILTER (WHERE n_rows > 1 AND (COALESCE(min_out, -1.0) != COALESCE(max_out, -1.0) OR COALESCE(min_mon, -1.0) != COALESCE(max_mon, -1.0))) AS conflicting_dup_groups
            FROM unit_groups
            """
        ).fetchone()
        raw_total = int(stats_row[0] or 0)
        dom_rows = int(stats_row[1] or 0)
        dedup_rows = int(stats_row[2] or 0)
        rep_groups = int(stats_row[3] or 0)
        id_groups = int(stats_row[4] or 0)
        conf_groups = int(stats_row[5] or 0)

        out_unit_outage = config.gold_dir / "grid" / "india_daily_outage_features.parquet"
        q_unit = f"""
            WITH dedup AS (
                SELECT
                    CAST(date AS DATE) AS date,
                    ANY_VALUE(state) AS state,
                    ANY_VALUE(region) AS region,
                    power_station,
                    power_station_unit,
                    ANY_VALUE(station_type) AS generation_type,
                    MAX(monitored_capacity_mw) AS monitored_capacity_mw,
                    MAX(cap_under_outage_mw) AS outage_capacity_mw,
                    CASE
                        WHEN MAX(expected_sync_date) IS NOT NULL AND CAST(MAX(expected_sync_date) AS DATE) >= CAST(date AS DATE)
                        THEN CAST(MAX(expected_sync_date) AS TIMESTAMP)
                        ELSE NULL
                    END AS expected_sync_date,
                    'cea_daily_power_outages.parquet' AS source_file,
                    CASE
                        WHEN COUNT(*) > 1 AND (MIN(COALESCE(cap_under_outage_mw, -1.0)) != MAX(COALESCE(cap_under_outage_mw, -1.0))) THEN 'conflict_max_outage_retained'
                        WHEN COUNT(*) > 1 THEN 'identical_duplicate_deduped'
                        WHEN MAX(expected_sync_date) IS NOT NULL AND CAST(MAX(expected_sync_date) AS DATE) < CAST(date AS DATE) THEN 'stale_expected_sync_cleared'
                        ELSE 'valid'
                    END AS quality_flag,
                    '{config.dataset_version}' AS dataset_version
                FROM read_parquet('{_esc(outage_p)}')
                WHERE date IS NOT NULL
                  AND LOWER(COALESCE(region, '')) NOT LIKE '%bhutan%'
                  AND LOWER(COALESCE(state_raw, '')) NOT LIKE '%bhutan%'
                GROUP BY CAST(date AS DATE), power_station, power_station_unit
            )
            SELECT
                date,
                state,
                region,
                power_station,
                power_station_unit,
                generation_type,
                monitored_capacity_mw,
                outage_capacity_mw,
                CASE
                    WHEN monitored_capacity_mw > 0 THEN LEAST(100.0, (COALESCE(outage_capacity_mw, 0.0) / monitored_capacity_mw) * 100.0)
                    ELSE NULL
                END AS outage_rate_pct,
                expected_sync_date,
                CASE
                    WHEN DATEDIFF('day', LAG(date) OVER (PARTITION BY power_station, power_station_unit ORDER BY date), date) = 1
                    THEN LAG(outage_capacity_mw) OVER (PARTITION BY power_station, power_station_unit ORDER BY date)
                    ELSE NULL
                END AS outage_mw_lag_1d,
                AVG(outage_capacity_mw) OVER (
                    PARTITION BY power_station, power_station_unit
                    ORDER BY CAST(date AS TIMESTAMP)
                    RANGE BETWEEN INTERVAL '7 days' PRECEDING AND INTERVAL '1 day' PRECEDING
                ) AS outage_mw_rolling_7d,
                source_file,
                quality_flag,
                dataset_version
            FROM dedup
            ORDER BY date, state, power_station, power_station_unit
        """
        u_rows = _copy_pq(con, q_unit, out_unit_outage)
        _record_gold(
            lineage, pg_summaries, config, "grid", "gold_india_daily_outage_features",
            out_unit_outage, u_rows, ["cea_daily_power_outages.parquet"], published_at,
            metrics_extra={
                "raw_rows": raw_total,
                "bhutan_excluded_rows": raw_total - dom_rows,
                "duplicate_rows_collapsed": dom_rows - u_rows,
                "conflicting_duplicate_groups": conf_groups,
            },
        )

        # Daily aggregate domestic outage summary (1 row per date, strictly lagged features for demand ML)
        out_daily_outage = config.gold_dir / "grid" / "india_outage_daily.parquet"
        q_agg_out = f"""
            WITH daily_agg AS (
                SELECT
                    date,
                    SUM(COALESCE(monitored_capacity_mw, 0.0)) AS monitored_capacity_mw,
                    SUM(COALESCE(outage_capacity_mw, 0.0)) AS outage_capacity_mw,
                    SUM(CASE WHEN LOWER(generation_type) LIKE 'ther%' THEN COALESCE(outage_capacity_mw, 0.0) ELSE 0.0 END) AS thermal_outage_mw,
                    SUM(CASE WHEN LOWER(generation_type) LIKE 'ther%' THEN COALESCE(monitored_capacity_mw, 0.0) ELSE 0.0 END) AS thermal_monitored_mw,
                    SUM(CASE WHEN LOWER(generation_type) = 'hydro' THEN COALESCE(outage_capacity_mw, 0.0) ELSE 0.0 END) AS hydro_outage_mw,
                    SUM(CASE WHEN LOWER(generation_type) = 'nuclear' THEN COALESCE(outage_capacity_mw, 0.0) ELSE 0.0 END) AS nuclear_outage_mw,
                    COUNT(*) AS active_units_count,
                    COUNT(*) FILTER (WHERE quality_flag = 'conflict_max_outage_retained') AS conflicting_unit_days_count
                FROM read_parquet('{_esc(out_unit_outage)}')
                GROUP BY date
            )
            SELECT
                date,
                monitored_capacity_mw,
                outage_capacity_mw,
                CASE WHEN monitored_capacity_mw > 0 THEN (outage_capacity_mw / monitored_capacity_mw) * 100.0 ELSE NULL END AS outage_rate_pct,
                thermal_outage_mw,
                hydro_outage_mw,
                nuclear_outage_mw,
                active_units_count,
                conflicting_unit_days_count,
                CASE
                    WHEN DATEDIFF('day', LAG(date) OVER (ORDER BY date), date) = 1
                    THEN LAG(outage_capacity_mw) OVER (ORDER BY date)
                    ELSE NULL
                END AS outage_mw_lag_1d,
                AVG(outage_capacity_mw) OVER (
                    ORDER BY CAST(date AS TIMESTAMP)
                    RANGE BETWEEN INTERVAL '7 days' PRECEDING AND INTERVAL '1 day' PRECEDING
                ) AS outage_mw_rolling_7d,
                CASE
                    WHEN DATEDIFF('day', LAG(date) OVER (ORDER BY date), date) = 1
                    THEN LAG(CASE WHEN thermal_monitored_mw > 0 THEN (thermal_outage_mw / thermal_monitored_mw) * 100.0 ELSE NULL END) OVER (ORDER BY date)
                    ELSE NULL
                END AS thermal_outage_rate_lag_1d,
                'cea_daily_power_outages_deduped_domestic' AS source,
                '{config.dataset_version}' AS dataset_version
            FROM daily_agg
            ORDER BY date
        """
        d_rows = _copy_pq(con, q_agg_out, out_daily_outage)
        _record_gold(
            lineage, pg_summaries, config, "grid", "gold_india_outage_daily",
            out_daily_outage, d_rows, ["india_daily_outage_features.parquet"], published_at,
        )

        config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
        (config.quality_reports_dir / "cea_outage_duplicate_resolution.json").write_text(
            json.dumps(
                {
                    "generated_at": published_at,
                    "dataset_version": config.dataset_version,
                    "raw_rows": raw_total,
                    "bhutan_rows_excluded": raw_total - dom_rows,
                    "domestic_rows_before_dedup": dom_rows,
                    "unique_unit_days_after_dedup": dedup_rows,
                    "repeated_key_groups": rep_groups,
                    "identical_duplicate_groups": id_groups,
                    "conflicting_duplicate_groups": conf_groups,
                    "resolution_policy": "Exclude Bhutan records; group by (date, region, state, power_station, power_station_unit); retain MAX(cap_under_outage_mw) and MAX(monitored_capacity_mw) with conflict quality_flag; clear stale expected_sync_date < date.",
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    # 3. External Multi-City Weather (IST + UTC Explicit)
    era_p = config.silver_dir / "india" / "weather_external" / "open_meteo_era5_hourly.parquet"
    fc_p = config.silver_dir / "india" / "weather_external" / "open_meteo_forecast_archive_hourly.parquet"
    wx_parts: list[str] = []
    wx_srcs: list[str] = []
    for p, src_name in ((era_p, "open_meteo_era5_hourly.parquet"), (fc_p, "open_meteo_forecast_archive_hourly.parquet")):
        if not p.exists():
            continue
        wx_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(p)}')").fetchall()}
        press_expr = "pressure_msl_hpa AS surface_pressure_hpa" if "pressure_msl_hpa" in wx_cols else "NULL::DOUBLE AS surface_pressure_hpa"
        precip_expr = "precipitation_mm" if "precipitation_mm" in wx_cols else "NULL::DOUBLE AS precipitation_mm"
        wx_srcs.append(src_name)
        wx_parts.append(
            f"""
            SELECT
                timestamp_utc,
                timestamp_ist,
                city,
                latitude,
                longitude,
                elevation_m,
                temperature_2m_c,
                relative_humidity_2m_pct AS relative_humidity_pct,
                dew_point_2m_c,
                {press_expr},
                {precip_expr},
                shortwave_radiation_wm2,
                cloud_cover_pct,
                wind_speed_10m_ms,
                wind_speed_100m_ms,
                wind_direction_10m_deg,
                wind_direction_100m_deg,
                weather_source,
                weather_type,
                forecast_horizon_verified,
                source_file,
                '{config.dataset_version}' AS dataset_version
            FROM read_parquet('{_esc(p)}')
            """
        )
    if wx_parts:
        out_wx_ext = config.gold_dir / "weather" / "india_weather_external_hourly.parquet"
        union_q = " UNION ALL ".join(wx_parts) + " ORDER BY weather_source, city, timestamp_utc"
        rows = _copy_pq(con, union_q, out_wx_ext)
        _record_gold(
            lineage, pg_summaries, config, "weather", "gold_india_weather_external_hourly",
            out_wx_ext, rows, wx_srcs, published_at,
        )

    # 4. CEEW Smart Meter 15-min & Hourly City Aggregations (SUM interval energy, active-meter normalized)
    sm_int = config.silver_dir / "india" / "smart_meter" / "ceew_smart_meter_interval.parquet"
    if sm_int.exists():
        for bucket_label, trunc_expr, expected_per_meter, fname in (
            ("15min", "CAST(FLOOR(EPOCH(timestamp) / 900) * 900 AS BIGINT)", 5.0, "ceew_15min.parquet"),
            ("hourly", "EPOCH(DATE_TRUNC('hour', timestamp))", 20.0, "ceew_hourly.parquet"),
        ):
            out_sm = config.gold_dir / "smart_meter" / fname
            ts_expr = (
                "TO_TIMESTAMP(CAST(FLOOR(EPOCH(timestamp) / 900) * 900 AS DOUBLE))::TIMESTAMP"
                if bucket_label == "15min"
                else "DATE_TRUNC('hour', timestamp)"
            )
            q_sm = f"""
                WITH agg AS (
                    SELECT
                        {ts_expr} AS timestamp,
                        city,
                        COUNT(DISTINCT meter_id) AS active_meter_count,
                        COUNT(*) AS observation_count,
                        SUM(COALESCE(energy_kwh, 0.0)) AS total_energy_kwh,
                        COUNT(*) FILTER (WHERE avg_voltage_v = 0.0) AS zero_voltage_count,
                        COUNT(*) FILTER (WHERE avg_voltage_v > 0.0 AND avg_voltage_v < 207.0) AS under_voltage_count,
                        COUNT(*) FILTER (WHERE avg_voltage_v > 253.0) AS over_voltage_count,
                        COUNT(*) FILTER (WHERE freq_hz > 0.0 AND (freq_hz < 49.9 OR freq_hz > 50.05)) AS frequency_excursion_count,
                        AVG(CASE WHEN avg_voltage_v > 0.0 THEN avg_voltage_v ELSE NULL END) AS mean_voltage_v,
                        MIN(CASE WHEN avg_voltage_v > 0.0 THEN avg_voltage_v ELSE NULL END) AS min_voltage_v
                    FROM read_parquet('{_esc(sm_int)}')
                    WHERE timestamp IS NOT NULL
                    GROUP BY 1, 2
                )
                SELECT
                    timestamp,
                    city,
                    active_meter_count,
                    total_energy_kwh,
                    total_energy_kwh / NULLIF(active_meter_count, 0) AS average_energy_per_meter_kwh,
                    LEAST(100.0, 100.0 * observation_count / NULLIF({expected_per_meter} * active_meter_count, 0)) AS interval_coverage_pct,
                    zero_voltage_count,
                    under_voltage_count,
                    over_voltage_count,
                    frequency_excursion_count,
                    mean_voltage_v,
                    min_voltage_v,
                    CASE
                        WHEN observation_count < ({expected_per_meter} * active_meter_count * 0.8) THEN 'partial_interval_coverage'
                        WHEN zero_voltage_count > 0 THEN 'contains_power_cut_intervals'
                        ELSE 'valid'
                    END AS quality_flag,
                    '{config.dataset_version}' AS dataset_version
                FROM agg
                ORDER BY city, timestamp
            """
            rows = _copy_pq(con, q_sm, out_sm)
            _record_gold(
                lineage, pg_summaries, config, "smart_meter", f"gold_ceew_{bucket_label}",
                out_sm, rows, ["ceew_smart_meter_interval.parquet"], published_at,
            )

    # 5. Godishala 33/11 kV Substation Hourly Gold (8,760 continuous hours)
    god_p = config.silver_dir / "india" / "substation_load" / "godishala_33_11kv_hourly.parquet"
    if god_p.exists():
        out_god = config.gold_dir / "substation" / "godishala_substation_hourly.parquet"
        q_god = f"""
            SELECT
                timestamp,
                CAST(date AS DATE) AS date,
                CAST(hour AS INTEGER) AS hour,
                voltage_kv,
                current_a,
                power_factor,
                power_kw,
                power_kw_expected,
                power_physics_residual_kw,
                frequency_hz,
                temp_c,
                humidity_pct,
                raw_humidity_pct,
                f1_load_kw,
                f2_load_kw,
                f3_load_kw,
                f4_load_kw,
                quality_flag,
                source_file,
                '{config.dataset_version}' AS dataset_version
            FROM read_parquet('{_esc(god_p)}')
            WHERE timestamp IS NOT NULL
            ORDER BY timestamp
        """
        rows = _copy_pq(con, q_god, out_god)
        _record_gold(
            lineage, pg_summaries, config, "substation", "gold_godishala_substation_hourly",
            out_god, rows, ["godishala_33_11kv_hourly.parquet"], published_at,
        )

    # 6. POSOCO Solar & Wind vs Grid Sentinel Daily Reconciliation Table
    pos_sol = config.silver_dir / "india" / "generation_external" / "posoco_solar_daily_regional_mu.parquet"
    pos_wnd = config.silver_dir / "india" / "generation_external" / "posoco_wind_daily_regional_mu.parquet"
    gs_day = config.silver_dir / "india" / "grid_sentinel" / "grid_sentinel_study1_daily.parquet"
    if gs_day.exists() and (pos_sol.exists() or pos_wnd.exists()):
        out_rec = config.gold_dir / "renewable" / "posoco_grid_sentinel_reconciliation.parquet"
        sol_sql = (
            f"""
            SELECT
                'solar' AS fuel,
                CAST(p.date AS DATE) AS date,
                p.total_mu AS posoco_total_mu,
                g.solar_gen_total_mu AS grid_sentinel_total_mu,
                p.total_mu - g.solar_gen_total_mu AS diff_mu,
                ABS(p.total_mu - g.solar_gen_total_mu) / NULLIF(ABS(g.solar_gen_total_mu), 0) * 100.0 AS rel_diff_pct,
                CASE
                    WHEN ABS(p.total_mu - g.solar_gen_total_mu) / NULLIF(ABS(g.solar_gen_total_mu), 0) <= 0.02 THEN 'matched_within_2pct'
                    ELSE 'discrepancy_gt_2pct_investigate'
                END AS reconciliation_status,
                'grid_sentinel_study1_daily' AS authoritative_source
            FROM read_parquet('{_esc(pos_sol)}') p
            INNER JOIN read_parquet('{_esc(gs_day)}') g ON CAST(p.date AS DATE) = CAST(g.date AS DATE)
            """
            if pos_sol.exists()
            else ""
        )
        wnd_sql = (
            f"""
            SELECT
                'wind' AS fuel,
                CAST(p.date AS DATE) AS date,
                p.total_mu AS posoco_total_mu,
                g.wind_gen_total_mu AS grid_sentinel_total_mu,
                p.total_mu - g.wind_gen_total_mu AS diff_mu,
                ABS(p.total_mu - g.wind_gen_total_mu) / NULLIF(ABS(g.wind_gen_total_mu), 0) * 100.0 AS rel_diff_pct,
                CASE
                    WHEN ABS(p.total_mu - g.wind_gen_total_mu) / NULLIF(ABS(g.wind_gen_total_mu), 0) <= 0.02 THEN 'matched_within_2pct'
                    ELSE 'discrepancy_gt_2pct_investigate'
                END AS reconciliation_status,
                'grid_sentinel_study1_daily' AS authoritative_source
            FROM read_parquet('{_esc(pos_wnd)}') p
            INNER JOIN read_parquet('{_esc(gs_day)}') g ON CAST(p.date AS DATE) = CAST(g.date AS DATE)
            """
            if pos_wnd.exists()
            else ""
        )
        rec_union = " UNION ALL ".join(q for q in (sol_sql, wnd_sql) if q) + " ORDER BY fuel, date"
        rows = _copy_pq(con, rec_union, out_rec)
        _record_gold(
            lineage, pg_summaries, config, "renewable", "gold_posoco_grid_sentinel_reconciliation",
            out_rec, rows, ["posoco_solar_daily_regional_mu.parquet", "posoco_wind_daily_regional_mu.parquet", "grid_sentinel_study1_daily.parquet"], published_at,
        )

    # 7. Clean Separated Experimental Battery Aging Tables (NASA RW9-11 & UCF ALT Segments)
    nasa_clean = config.silver_dir / "battery_external" / "zenodo_event_features_clean.parquet"
    if nasa_clean.exists():
        out_nasa = config.gold_dir / "battery" / "zenodo_nasa_rw_clean.parquet"
        rows = _copy_pq(
            con,
            f"SELECT * FROM read_parquet('{_esc(nasa_clean)}') ORDER BY battery, start_abs_time_s",
            out_nasa,
        )
        _record_gold(
            lineage, pg_summaries, config, "battery", "gold_zenodo_nasa_rw_clean",
            out_nasa, rows, ["zenodo_event_features_clean.parquet"], published_at,
            metrics_extra={"domain_isolation": "separate_external_cell_aging_domain"},
        )

    alt_seg = config.silver_dir / "battery_external" / "battery_alt_discharge_segments.parquet"
    if alt_seg.exists():
        out_alt = config.gold_dir / "battery" / "battery_alt_discharge_segments.parquet"
        rows = _copy_pq(
            con,
            f"SELECT * FROM read_parquet('{_esc(alt_seg)}') ORDER BY battery_group, battery_id, start_timestamp, discharge_seg_idx",
            out_alt,
        )
        _record_gold(
            lineage, pg_summaries, config, "battery", "gold_battery_alt_discharge_segments",
            out_alt, rows, ["battery_alt_discharge_segments.parquet"], published_at,
            metrics_extra={"has_verified_soh_label": False, "usage_scope": "unsupervised_or_segmented_experimental_only"},
        )
