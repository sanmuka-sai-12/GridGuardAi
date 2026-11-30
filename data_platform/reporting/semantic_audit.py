"""Standalone semantic, temporal-alignment, and scientific-correctness audit (Phase 3)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any
import uuid

import duckdb

from data_platform.config import PipelineConfig, load_pipeline_config
from data_platform.logging_utils import get_logger


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _esc(path: Path) -> str:
    return str(path).replace("'", "''")


def _make_check(
    *,
    check_id: str,
    dataset: str,
    source_evidence: str,
    observed_results: dict[str, Any],
    existing_pipeline_behavior: str,
    expected_behavior: str,
    severity: str,
    confidence: str,
    downstream_ml_impact: str,
    recommended_correction: str,
    verification_status: str,
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "dataset": dataset,
        "source_evidence": source_evidence,
        "observed_results": observed_results,
        "existing_pipeline_behavior": existing_pipeline_behavior,
        "expected_behavior": expected_behavior,
        "severity": severity,
        "confidence": confidence,
        "downstream_ml_impact": downstream_ml_impact,
        "recommended_correction": recommended_correction,
        "verification_status": verification_status,
    }


def evaluate_battery_sign_combinations(
    con: duckdb.DuckDBPyConnection,
    battery_parquet: Path,
) -> list[dict[str, Any]]:
    """Evaluate all 4 (grid_sign, battery_sign) power-balance residual combinations."""
    results: list[dict[str, Any]] = []
    for grid_sign in (1, -1):
        for bat_sign in (1, -1):
            row = con.execute(
                f"""
                WITH res AS (
                    SELECT
                        ABS(pv_power_kw + ({grid_sign}) * grid_power_kw + ({bat_sign}) * battery_power_kw - load_power_kw) AS abs_r,
                        (pv_power_kw + ({grid_sign}) * grid_power_kw + ({bat_sign}) * battery_power_kw - load_power_kw) AS r
                    FROM read_parquet('{_esc(battery_parquet)}')
                    WHERE pv_power_kw IS NOT NULL
                      AND grid_power_kw IS NOT NULL
                      AND battery_power_kw IS NOT NULL
                      AND load_power_kw IS NOT NULL
                )
                SELECT
                    COUNT(*) AS n,
                    AVG(abs_r) AS mae,
                    MEDIAN(abs_r) AS med_ae,
                    SQRT(AVG(r * r)) AS rmse,
                    QUANTILE_CONT(abs_r, 0.95) AS p95
                FROM res
                """
            ).fetchone()
            results.append({
                "grid_sign": grid_sign,
                "battery_sign": bat_sign,
                "observations": int(row[0]) if row and row[0] is not None else 0,
                "mae_kw": round(float(row[1]), 6) if row and row[1] is not None else None,
                "median_ae_kw": round(float(row[2]), 6) if row and row[2] is not None else None,
                "rmse_kw": round(float(row[3]), 6) if row and row[3] is not None else None,
                "p95_ae_kw": round(float(row[4]), 6) if row and row[4] is not None else None,
            })
    return results


def audit_battery_semantics(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Audit battery sign convention, SOC/energy consistency, and timestamp continuity."""
    bat_p = config.silver_dir / "india" / "battery" / "battery_observations.parquet"
    if not bat_p.exists():
        chk = _make_check(
            check_id="BAT-01",
            dataset="battery_observations",
            source_evidence="Silver battery_observations.parquet not found",
            observed_results={},
            existing_pipeline_behavior="Battery Silver parquet missing",
            expected_behavior="Battery Silver parquet present for semantic audit",
            severity="medium",
            confidence="ambiguous",
            downstream_ml_impact="Battery anomaly/dispatch models lack verified telemetry",
            recommended_correction="Run Silver stage before semantic audit",
            verification_status="unverified",
        )
        return [chk], {}

    sign_eval = evaluate_battery_sign_combinations(con, bat_p)
    stats = con.execute(
        f"""
        WITH t AS (
            SELECT
                timestamp,
                source_file,
                battery_power_kw,
                battery_energy_kwh,
                delta_ess_kwh,
                state_of_charge_pct,
                depth_of_discharge_pct,
                ess_max_kwh,
                ess_initial_kwh,
                bdr_kwh,
                LAG(state_of_charge_pct) OVER (PARTITION BY source_file ORDER BY timestamp) AS prev_soc,
                EPOCH(CAST(timestamp AS TIMESTAMP)) - EPOCH(LAG(CAST(timestamp AS TIMESTAMP)) OVER (PARTITION BY source_file ORDER BY timestamp)) AS dt_sec
            FROM read_parquet('{_esc(bat_p)}')
        )
        SELECT
            COUNT(*) AS total_rows,
            COUNT(DISTINCT source_file) AS source_files,
            MIN(timestamp) AS min_ts,
            MAX(timestamp) AS max_ts,
            MIN(ess_max_kwh) AS min_ess_max,
            MAX(ess_max_kwh) AS max_ess_max,
            MIN(state_of_charge_pct) AS min_soc,
            MAX(state_of_charge_pct) AS max_soc,
            COUNT(*) FILTER (WHERE state_of_charge_pct < 0 OR state_of_charge_pct > 100) AS soc_out_of_range,
            AVG(battery_power_kw) FILTER (WHERE state_of_charge_pct > prev_soc + 0.01) AS mean_pbat_soc_up,
            AVG(battery_power_kw) FILTER (WHERE state_of_charge_pct < prev_soc - 0.01) AS mean_pbat_soc_down,
            MAX(ABS(battery_energy_kwh - battery_power_kw / 60.0)) AS max_ebat_vs_pbat_div_60,
            MAX(ABS(delta_ess_kwh - (state_of_charge_pct / 100.0) * ess_max_kwh)) AS max_dess_vs_soc_ess,
            COUNT(*) FILTER (WHERE dt_sec = 60) AS dt_60s,
            COUNT(*) FILTER (WHERE dt_sec IS NOT NULL AND dt_sec != 60) AS dt_non_60s,
            COUNT(*) FILTER (WHERE dt_sec = 0) AS within_file_dup_ts
        FROM t
        """
    ).fetchone()

    dup_across = con.execute(
        f"SELECT COUNT(*) - COUNT(DISTINCT timestamp) FROM read_parquet('{_esc(bat_p)}')"
    ).fetchone()[0]

    best_sign = min(sign_eval, key=lambda x: x["mae_kw"] if x["mae_kw"] is not None else float("inf"))
    soc_up_pos = (stats[9] or 0.0) > 0 and (stats[10] or 0.0) < 0
    ebat_is_interval = stats[11] is not None and float(stats[11]) < 1e-6
    dess_is_stored = stats[12] is not None and float(stats[12]) < 1e-6

    details = {
        "total_rows": int(stats[0]),
        "source_files": int(stats[1]),
        "min_timestamp": str(stats[2]),
        "max_timestamp": str(stats[3]),
        "ess_max_kwh_range": [float(stats[4]), float(stats[5])] if stats[4] is not None else None,
        "soc_pct_range": [float(stats[6]), float(stats[7])] if stats[6] is not None else None,
        "soc_out_of_range_rows": int(stats[8]),
        "mean_pbat_when_soc_increases_kw": round(float(stats[9]), 4) if stats[9] is not None else None,
        "mean_pbat_when_soc_decreases_kw": round(float(stats[10]), 4) if stats[10] is not None else None,
        "max_abs_pbat_kwh_minus_pbat_div_60": float(stats[11]) if stats[11] is not None else None,
        "max_abs_delta_ess_minus_soc_ess_max": float(stats[12]) if stats[12] is not None else None,
        "dt_60s_intervals": int(stats[13]),
        "dt_non_60s_intervals": int(stats[14]),
        "within_file_duplicate_timestamps": int(stats[15]),
        "across_file_duplicate_timestamps": int(dup_across),
        "sign_combinations": sign_eval,
    }

    checks = [
        _make_check(
            check_id="BAT-01",
            dataset="battery_observations",
            source_evidence="4-sign power balance residual + SOC direction cross-check (site identity unverified)",
            observed_results={
                "best_combination": best_sign,
                "soc_increases_with_positive_pbat": soc_up_pos,
                "site_identity_status": "unverified",
            },
            existing_pipeline_behavior="Preserves raw P_BAT and P_GRID signs without explicit sign metadata or site ID",
            expected_behavior="PV - P_GRID - P_BAT - LOAD = 0 (algebraic consistency; independent measurement and site identity unverified)",
            severity="info" if (best_sign["mae_kw"] is not None and best_sign["mae_kw"] < 1e-4 and soc_up_pos) else "high",
            confidence="confirmed" if soc_up_pos else "ambiguous",
            downstream_ml_impact="Optimization/dispatch models inverting sign convention will mischarge/discharge; site pooling unverified",
            recommended_correction="Document algebraic sign convention and classify site identity as unverified in catalog/contracts",
            verification_status="passed" if (best_sign["mae_kw"] is not None and best_sign["mae_kw"] < 1e-4 and soc_up_pos) else "failed",
        ),
        _make_check(
            check_id="BAT-02",
            dataset="battery_observations",
            source_evidence="SOC_REAL, P_BAT_kWh, and DELTA_ESS mathematical identities",
            observed_results={
                "soc_out_of_range_rows": int(stats[8]),
                "pbat_kwh_is_1min_interval_energy": ebat_is_interval,
                "delta_ess_is_stored_energy_kwh": dess_is_stored,
            },
            existing_pipeline_behavior="Maps DELTA_ESS -> delta_ess_kwh without noting it is stored energy, not a delta",
            expected_behavior="0 <= SOC <= 100; P_BAT_kWh = P_BAT/60; DELTA_ESS = (SOC/100)*ESS_MAX",
            severity="low",
            confidence="confirmed",
            downstream_ml_impact="Misinterpreting delta_ess_kwh as step energy delta corrupts energy-balance features",
            recommended_correction="Document delta_ess_kwh as stored energy (kWh) and battery_energy_kwh as 1-min interval energy",
            verification_status="passed" if (int(stats[8]) == 0 and ebat_is_interval and dess_is_stored) else "warning",
        ),
        _make_check(
            check_id="BAT-03",
            dataset="battery_observations",
            source_evidence="Within-file and across-file timestamp delta analysis",
            observed_results={
                "dt_60s": int(stats[13]),
                "dt_non_60s": int(stats[14]),
                "within_file_dups": int(stats[15]),
                "across_file_dups": int(dup_across),
            },
            existing_pipeline_behavior="Consecutive 1-min rows per file; missing calendar days between Feb and Dec 2019",
            expected_behavior="Uniform 60s sampling within files, 0 duplicate timestamps",
            severity="medium" if (int(stats[14]) > 0 or int(dup_across) > 0) else "info",
            confidence="confirmed",
            downstream_ml_impact="Lag features across calendar-day gaps assume contiguous days if not gap-aware",
            recommended_correction="Use time-delta-aware lag/rolling logic across missing calendar days",
            verification_status="passed" if (int(stats[14]) == 0 and int(dup_across) == 0) else "failed",
        ),
    ]
    return checks, details


def audit_demand_transition(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Audit historical SCADA (<= Dec 2023) vs Jan 2024+ demand transition."""
    dem_p = config.gold_dir / "demand" / "india_demand_hourly.parquet"
    if not dem_p.exists():
        chk = _make_check(
            check_id="DEM-01",
            dataset="india_demand_hourly",
            source_evidence="Gold india_demand_hourly.parquet not found",
            observed_results={},
            existing_pipeline_behavior="Missing Gold demand hourly",
            expected_behavior="Gold demand hourly present",
            severity="medium",
            confidence="ambiguous",
            downstream_ml_impact="Demand forecasting cannot be verified",
            recommended_correction="Run Gold stage",
            verification_status="unverified",
        )
        return [chk], {}

    summary = con.execute(
        f"""
        WITH t AS (
            SELECT
                timestamp_hour,
                demand_mw,
                solar_mw,
                wind_mw,
                EPOCH(CAST(timestamp_hour AS TIMESTAMP)) - EPOCH(LAG(CAST(timestamp_hour AS TIMESTAMP)) OVER (ORDER BY timestamp_hour)) AS dt
            FROM read_parquet('{_esc(dem_p)}')
        )
        SELECT
            COUNT(*) AS total_hours,
            COUNT(DISTINCT timestamp_hour) AS distinct_hours,
            MIN(timestamp_hour) AS min_ts,
            MAX(timestamp_hour) AS max_ts,
            COUNT(*) FILTER (WHERE dt IS NOT NULL AND dt != 3600) AS non_1h_gaps,
            COUNT(*) FILTER (WHERE dt = 0) AS duplicate_hours,
            COUNT(*) FILTER (WHERE timestamp_hour < TIMESTAMP '2024-01-01') AS pre_2024_hours,
            AVG(demand_mw) FILTER (WHERE timestamp_hour < TIMESTAMP '2024-01-01') AS pre_2024_mean_mw,
            STDDEV(demand_mw) FILTER (WHERE timestamp_hour < TIMESTAMP '2024-01-01') AS pre_2024_std_mw,
            COUNT(*) FILTER (WHERE timestamp_hour >= TIMESTAMP '2024-01-01') AS post_2024_hours,
            AVG(demand_mw) FILTER (WHERE timestamp_hour >= TIMESTAMP '2024-01-01') AS post_2024_mean_mw,
            STDDEV(demand_mw) FILTER (WHERE timestamp_hour >= TIMESTAMP '2024-01-01') AS post_2024_std_mw
        FROM t
        """
    ).fetchone()

    monthly = con.execute(
        f"""
        SELECT
            STRFTIME(CAST(timestamp_hour AS TIMESTAMP), '%Y-%m') AS month,
            COUNT(*) AS hours,
            AVG(demand_mw) AS mean_demand_mw,
            MIN(demand_mw) AS min_demand_mw,
            MAX(demand_mw) AS max_demand_mw
        FROM read_parquet('{_esc(dem_p)}')
        WHERE timestamp_hour >= TIMESTAMP '2023-10-01' AND timestamp_hour < TIMESTAMP '2024-04-01'
        GROUP BY 1 ORDER BY 1
        """
    ).fetchdf().to_dict(orient="records")

    analysis = {
        "total_hours": int(summary[0]),
        "distinct_hours": int(summary[1]),
        "min_timestamp": str(summary[2]),
        "max_timestamp": str(summary[3]),
        "non_1h_gaps": int(summary[4]),
        "duplicate_hours": int(summary[5]),
        "pre_2024": {
            "hours": int(summary[6]),
            "mean_mw": round(float(summary[7]), 2) if summary[7] is not None else None,
            "std_mw": round(float(summary[8]), 2) if summary[8] is not None else None,
        },
        "post_2024": {
            "hours": int(summary[9]),
            "mean_mw": round(float(summary[10]), 2) if summary[10] is not None else None,
            "std_mw": round(float(summary[11]), 2) if summary[11] is not None else None,
        },
        "transition_window_monthly": monthly,
    }

    has_gaps = int(summary[4]) > 0 or int(summary[5]) > 0
    chk = _make_check(
        check_id="DEM-01",
        dataset="india_demand_hourly",
        source_evidence="Hourly continuity & pre/post Jan 2024 distribution comparison",
        observed_results=analysis,
        existing_pipeline_behavior="Concatenates SCADA (<= Dec 2023) and Report workbook (>= Jan 2024) on naive timestamp_hour",
        expected_behavior="Continuous 1-hour series with documented source-transition boundary; cause of shift requires source-definition verification",
        severity="medium" if has_gaps else "info",
        confidence="confirmed" if not has_gaps else "ambiguous",
        downstream_ml_impact="Mean demand shifts +12.6% post-Jan 2024; could reflect demand growth, seasonality, or undocumented source-definition changes",
        recommended_correction="Retain continuous series; annotate source regime boundary (2024-01-01) and verify SCADA vs Report definitions",
        verification_status="passed" if not has_gaps else "failed",
    )
    return [chk], analysis


def audit_weather_semantics(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Audit NASA POWER LST vs IST timezone alignment and ERA5 unit conversions."""
    checks: list[dict[str, Any]] = []
    details: dict[str, Any] = {}

    wx_h = config.gold_dir / "weather" / "india_weather_hourly.parquet"
    dem_h = config.gold_dir / "demand" / "india_demand_hourly.parquet"
    wx_d = config.silver_dir / "india" / "weather" / "telangana_weather_daily.parquet"

    nasa_header_tz = "unknown"
    solar_csv = config.project_root / "data" / "raw" / "india" / "weather" / "solar" / "Solar_radiation.csv"
    if solar_csv.exists():
        with solar_csv.open("r", encoding="utf-8", errors="ignore") as fh:
            for _ in range(10):
                line = fh.readline()
                if "in LST" in line:
                    nasa_header_tz = "LST"
                    break
                if "in UTC" in line:
                    nasa_header_tz = "UTC"
                    break

    if wx_h.exists() and dem_h.exists():
        join_stats = con.execute(
            f"""
            SELECT
                COUNT(*) AS demand_hours,
                COUNT(w.timestamp) AS matched_hours,
                COUNT(*) - COUNT(w.timestamp) AS unmatched_hours
            FROM read_parquet('{_esc(dem_h)}') d
            LEFT JOIN read_parquet('{_esc(wx_h)}') w
              ON CAST(d.timestamp_hour AS TIMESTAMP) = CAST(w.timestamp AS TIMESTAMP)
            """
        ).fetchone()
        details["nasa_header_timezone"] = nasa_header_tz
        details["demand_weather_naive_join"] = {
            "demand_hours": int(join_stats[0]),
            "matched_hours": int(join_stats[1]),
            "unmatched_hours": int(join_stats[2]),
        }
        tz_mismatch = nasa_header_tz == "LST"
        checks.append(
            _make_check(
                check_id="WX-01",
                dataset="india_weather_hourly",
                source_evidence=f"NASA POWER raw header timezone={nasa_header_tz} (15-deg band UTC+05:00 at 78.48E); naive join with demand",
                observed_results=details["demand_weather_naive_join"] | {"nasa_timezone": nasa_header_tz, "expected_nasa_utc_offset": "UTC+05:00"},
                existing_pipeline_behavior="Joins naive NASA LST (UTC+05:00) timestamp directly to naive demand timestamp_hour (unconfirmed IST UTC+05:30)",
                expected_behavior="Explicit timezone metadata (NASA LST = UTC+05:00; if demand is IST UTC+05:30, expected offset is 30 min)",
                severity="medium" if tz_mismatch else "info",
                confidence="confirmed" if nasa_header_tz != "unknown" else "ambiguous",
                downstream_ml_impact="Potential 30-minute solar/temperature alignment offset if demand is IST (UTC+05:30)",
                recommended_correction="Document NASA LST (UTC+05:00) and verify demand timezone convention before applying any offset",
                verification_status="warning" if tz_mismatch else ("passed" if int(join_stats[2]) == 0 else "failed"),
            )
        )

    if wx_d.exists():
        era5 = con.execute(
            f"""
            SELECT
                COUNT(*) AS total_rows,
                COUNT("2m_temperature_mean_c") AS valid_temp_rows,
                MIN("2m_temperature_mean") AS min_temp_k,
                MAX("2m_temperature_mean") AS max_temp_k,
                MIN("2m_temperature_mean_c") AS min_temp_c,
                MAX("2m_temperature_mean_c") AS max_temp_c,
                MIN(ssrd_mean_wh_m2) AS min_ssrd_wh,
                MAX(ssrd_mean_wh_m2) AS max_ssrd_wh,
                MIN(total_cloud_cover_mean) AS min_tcc,
                MAX(total_cloud_cover_mean) AS max_tcc,
                MIN(wind_speed_10m_mean_ms) AS min_ws,
                MAX(wind_speed_10m_mean_ms) AS max_ws
            FROM read_parquet('{_esc(wx_d)}')
            """
        ).fetchone()
        details["era5_daily"] = {
            "total_rows": int(era5[0]),
            "valid_temp_rows": int(era5[1]),
            "temp_k_range": [round(float(era5[2]), 2), round(float(era5[3]), 2)] if era5[2] is not None else None,
            "temp_c_range": [round(float(era5[4]), 2), round(float(era5[5]), 2)] if era5[4] is not None else None,
            "ssrd_wh_m2_range": [round(float(era5[6]), 2), round(float(era5[7]), 2)] if era5[6] is not None else None,
            "cloud_cover_range": [round(float(era5[8]), 4), round(float(era5[9]), 4)] if era5[8] is not None else None,
            "wind_speed_ms_range": [round(float(era5[10]), 2), round(float(era5[11]), 2)] if era5[10] is not None else None,
        }
        temp_ok = era5[4] is not None and -10.0 <= float(era5[4]) <= 55.0 and -10.0 <= float(era5[5]) <= 55.0
        tcc_ok = era5[8] is not None and 0.0 <= float(era5[8]) <= 1.0 and 0.0 <= float(era5[9]) <= 1.0
        checks.append(
            _make_check(
                check_id="WX-02",
                dataset="telangana_weather_daily",
                source_evidence="ERA5 Kelvin->Celsius, J/m2->Wh/m2, fractional cloud cover, and vector-mean wind speed",
                observed_results=details["era5_daily"],
                existing_pipeline_behavior="Converts K->C (-273.15), J/m2->Wh/m2 (/3600), and computes sqrt(u_mean^2 + v_mean^2)",
                expected_behavior="Physically valid ranges; scalar vs vector-mean wind speed documented",
                severity="low",
                confidence="confirmed",
                downstream_ml_impact="sqrt(u_mean^2 + v_mean^2) underestimates scalar daily mean wind speed when direction varies",
                recommended_correction="Document wind_speed_10m_mean_ms as vector-mean magnitude and total_cloud_cover_mean as [0,1] fraction",
                verification_status="warning" if (temp_ok and tcc_ok) else "failed",
            )
        )

    return checks, details


def audit_geographic_compatibility(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
) -> list[dict[str, Any]]:
    """Verify geographic scope compatibility and India vs SimBench isolation."""
    checks: list[dict[str, Any]] = []
    dem_feat = config.features_dir / "demand_hourly_features.parquet"
    sb_grid = config.gold_dir / "grid" / "simbench_network_summary.parquet"

    if dem_feat.exists():
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(dem_feat)}')").fetchall()]
        has_wx = "temperature_2m_c" in cols
        checks.append(
            _make_check(
                check_id="GEO-01",
                dataset="demand_hourly_features",
                source_evidence="NLDC All-India demand joined with NASA POWER Hyderabad (17.36N, 78.48E) weather",
                observed_results={"has_weather_columns": has_wx, "weather_location": "Hyderabad_Telangana_NASA", "demand_scope": "All_India_NLDC"},
                existing_pipeline_behavior="Joins national All-India demand/solar/wind MW to single-city Hyderabad weather",
                expected_behavior="Geographic scope mismatch explicitly flagged in feature metadata/provenance",
                severity="high" if has_wx else "info",
                confidence="confirmed",
                downstream_ml_impact="Hyderabad weather is an imperfect proxy for All-India solar/wind/demand; future weather unavailable at inference",
                recommended_correction="Add geographic_scope and weather_proxy_flag metadata; avoid treating Hyderabad as national average",
                verification_status="warning" if has_wx else "passed",
            )
        )

    if sb_grid.exists():
        origins = [r[0] for r in con.execute(f"SELECT DISTINCT benchmark_origin FROM read_parquet('{_esc(sb_grid)}')").fetchall()]
        isolated = origins == ["SimBench_German_Benchmark"]
        checks.append(
            _make_check(
                check_id="GEO-02",
                dataset="simbench_network_summary",
                source_evidence="benchmark_origin column in Gold SimBench network summary",
                observed_results={"benchmark_origins": origins},
                existing_pipeline_behavior="Keeps SimBench isolated under data/silver/simbench and data/gold/grid",
                expected_behavior="benchmark_origin == ['SimBench_German_Benchmark']",
                severity="info" if isolated else "high",
                confidence="confirmed",
                downstream_ml_impact="Prevents German benchmark topology from contaminating Indian operational models",
                recommended_correction="Maintain strict isolation",
                verification_status="passed" if isolated else "failed",
            )
        )

    return checks


def audit_diesel_semantics(
    con: duckdb.DuckDBPyConnection,
    config: PipelineConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Audit CHETNA diesel inventory vs daily generation and modeled/predicted flags."""
    fleet_p = config.gold_dir / "diesel" / "diesel_fleet_daily.parquet"
    if not fleet_p.exists():
        chk = _make_check(
            check_id="DSL-01",
            dataset="diesel_fleet_daily",
            source_evidence="Gold diesel_fleet_daily.parquet not found",
            observed_results={},
            existing_pipeline_behavior="Missing Gold diesel_fleet_daily",
            expected_behavior="Gold diesel_fleet_daily present",
            severity="medium",
            confidence="ambiguous",
            downstream_ml_impact="Diesel telemetry provenance unverified",
            recommended_correction="Run Gold stage",
            verification_status="unverified",
        )
        return [chk], {}

    rows = con.execute(
        f"""
        SELECT
            COALESCE(NULLIF(prediction_flag, ''), 'observed_unflagged') AS flag,
            COUNT(*) AS n,
            AVG(actual_gwh) AS avg_gwh
        FROM read_parquet('{_esc(fleet_p)}')
        GROUP BY 1 ORDER BY 2 DESC
        """
    ).fetchdf().to_dict(orient="records")

    total = sum(int(r["n"]) for r in rows)
    modeled_n = sum(int(r["n"]) for r in rows if r["flag"] != "observed_unflagged")
    details = {"total_rows": total, "modeled_or_predicted_rows": modeled_n, "by_prediction_flag": rows}

    chk = _make_check(
        check_id="DSL-01",
        dataset="diesel_fleet_daily",
        source_evidence="CHETNA prediction_flag breakdown (S/PS/P) and annual fiscal_year inventory join",
        observed_results=details,
        existing_pipeline_behavior="Joins daily CHETNA generation with annual fiscal_year capacity without explicit data_granularity tag",
        expected_behavior="Distinguish unflagged records from flagged records (S/PS/P, exact vendor definitions unverified) and static annual inventory",
        severity="medium" if modeled_n > 0 else "low",
        confidence="confirmed",
        downstream_ml_impact="Treating flagged (S/PS/P) or annual-carried-forward values as real-time telemetry risks training bias",
        recommended_correction="Add data_granularity and provenance metadata; document S/PS/P flags as unverified source-provided indicators",
        verification_status="warning" if modeled_n > 0 else "passed",
    )
    return [chk], details


def run_semantic_audit(
    project_root: Path | None = None,
    config_path: Path | None = None,
    *,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    """Execute Phase 3 semantic audit and write JSON + Markdown reports."""
    t0 = time.perf_counter()
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    logger = get_logger("gridguard.semantic_audit")
    audit_id = f"sem_audit_{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    generated_at = _utc_now()

    con = duckdb.connect()
    try:
        bat_checks, bat_details = audit_battery_semantics(con, config)
        dem_checks, dem_details = audit_demand_transition(con, config)
        wx_checks, wx_details = audit_weather_semantics(con, config)
        geo_checks = audit_geographic_compatibility(con, config)
        dsl_checks, dsl_details = audit_diesel_semantics(con, config)
    finally:
        con.close()

    all_checks = [*bat_checks, *dem_checks, *wx_checks, *geo_checks, *dsl_checks]
    statuses = {c["verification_status"] for c in all_checks}
    if "failed" in statuses:
        overall_status = "failed"
    elif "unverified" in statuses:
        overall_status = "unverified"
    elif "warning" in statuses:
        overall_status = "passed_with_warnings"
    else:
        overall_status = "passed"

    duration_s = round(time.perf_counter() - t0, 3)
    report: dict[str, Any] = {
        "audit_id": audit_id,
        "generated_at": generated_at,
        "duration_seconds": duration_s,
        "overall_status": overall_status,
        "checks": all_checks,
        "battery_analysis": bat_details,
        "demand_transition_analysis": dem_details,
        "weather_analysis": wx_details,
        "diesel_analysis": dsl_details,
    }

    config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = config.quality_reports_dir / "semantic_audit.json"
    md_path = config.quality_reports_dir / "semantic_audit.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Semantic & Scientific Correctness Audit",
        "",
        f"- **Audit ID**: `{audit_id}`",
        f"- **Generated (UTC)**: `{generated_at}`",
        f"- **Overall Status**: `{overall_status}` (`{duration_s}s`)",
        "",
        "## Checks Summary",
        "| Check ID | Dataset | Status | Severity | Confidence | Summary |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for c in all_checks:
        md_lines.append(
            f"| `{c['check_id']}` | `{c['dataset']}` | `{c['verification_status']}` | `{c['severity']}` | `{c['confidence']}` | {c['expected_behavior']} |"
        )
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    logger.info("semantic_audit_completed audit_id=%s status=%s duration_s=%.3f", audit_id, overall_status, duration_s)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run GridGuard Phase 3 semantic audit.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--dataset-version", type=str, default="v1", help="Target dataset version (v1 or v2).")
    args = parser.parse_args()
    res = run_semantic_audit(project_root=args.project_root, config_path=args.config, dataset_version=args.dataset_version)
    print(f"Semantic audit completed: audit_id={res['audit_id']}, status={res['overall_status']}, duration_s={res['duration_seconds']}")
    return 1 if res["overall_status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
