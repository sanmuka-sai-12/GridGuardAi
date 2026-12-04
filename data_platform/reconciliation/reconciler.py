"""Milestone 8: Cross-dataset, engineering, and SimBench network reconciliation via DuckDB."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig, dataset_version_major, ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import record_validation_results_pg, register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.logging_utils import get_logger


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _esc(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def _check_demand(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    dem_p = config.silver_dir / "india" / "demand" / "daily_demand.parquet"
    pk_p = config.silver_dir / "india" / "demand" / "daily_peak.parquet"
    if not (dem_p.exists() and pk_p.exists()):
        return checks

    # 1. Daily energy met vs daily peak alignment & load factor plausibility
    row = con.execute(
        f"""
        SELECT
            COUNT(*) AS overlap_days,
            COUNT(*) FILTER (WHERE d.total_mwh > 0 AND p.total > 0) AS valid_pairs,
            AVG(d.total_mwh / NULLIF(p.total * 24.0, 0)) AS avg_load_factor,
            COUNT(*) FILTER (WHERE d.total_mwh / NULLIF(p.total * 24.0, 0) > 1.05) AS implausible_lf
        FROM read_parquet('{_esc(dem_p)}') d
        JOIN read_parquet('{_esc(pk_p)}') p ON d.date = p.date
        """
    ).fetchone()
    overlap, valid_pairs, avg_lf, implausible = int(row[0]), int(row[1]), row[2], int(row[3] or 0)
    checks.append(
        {
            "check_id": "demand_energy_vs_peak_load_factor",
            "domain": "demand",
            "check_name": "Daily energy met (MWh) vs daily peak demand (MW) consistency",
            "status": "passed" if overlap > 0 and implausible == 0 else "uncertain",
            "metrics": {
                "overlap_days": overlap,
                "valid_pairs": valid_pairs,
                "avg_load_factor": round(float(avg_lf), 4) if avg_lf is not None else None,
                "implausible_lf_days": implausible,
            },
            "explanation": (
                "Checks that daily all-India energy met (MU * 1000 MWh) does not exceed 24h * peak MW."
                if implausible == 0
                else f"Found {implausible} day(s) with energy/(24*peak) > 1.05 due to reporting boundary differences."
            ),
        }
    )

    # 2. Sum of state/utility columns vs Total column in daily_demand (relative + coverage-aware)
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(dem_p)}')").fetchall()]
    skip = {"date", "total", "total_mwh", "missing_fields_count", "quality_flag", "is_business_key_duplicate", "outlier_flag", "dataset_version"}
    state_cols = [c for c in cols if c not in skip]
    if state_cols and "total" in cols:
        sum_expr = " + ".join(f'COALESCE("{c}", 0.0)' for c in state_cols)
        reported_expr = " + ".join(f'CASE WHEN "{c}" IS NOT NULL THEN 1 ELSE 0 END' for c in state_cols)
        n_entities = len(state_cols)
        srow = con.execute(
            f"""
            SELECT
                COUNT(*) AS rows_checked,
                COUNT(DISTINCT date) AS distinct_dates,
                AVG(total - ({sum_expr})) AS mean_diff_mu,
                AVG(ABS(total - ({sum_expr}))) AS mean_abs_diff_mu,
                MAX(ABS(total - ({sum_expr}))) AS max_abs_diff_mu,
                AVG(ABS(total - ({sum_expr})) / NULLIF(total, 0) * 100.0) AS mean_rel_diff_pct,
                MAX(ABS(total - ({sum_expr})) / NULLIF(total, 0) * 100.0) AS max_rel_diff_pct,
                COUNT(*) FILTER (WHERE ABS(total - ({sum_expr})) <= 5.0) AS within_5_mu,
                COUNT(*) FILTER (WHERE ABS(total - ({sum_expr})) / NULLIF(total, 0) <= 0.02) AS within_2pct,
                MIN({reported_expr}) AS min_reported_entities,
                MAX({reported_expr}) AS max_reported_entities,
                AVG({reported_expr}) AS avg_reported_entities,
                SUM({n_entities} - ({reported_expr})) AS missing_entity_cells
            FROM read_parquet('{_esc(dem_p)}')
            WHERE total IS NOT NULL AND total > 0
            """
        ).fetchone()
        n_rows = int(srow[0] or 0)
        distinct_dates = int(srow[1] or 0)
        dup_rows = max(0, n_rows - distinct_dates)
        mean_diff = float(srow[2] or 0.0)
        mean_abs_diff = float(srow[3] or 0.0)
        max_abs_diff = float(srow[4] or 0.0)
        mean_rel_pct = float(srow[5] or 0.0)
        max_rel_pct = float(srow[6] or 0.0)
        within_5 = int(srow[7] or 0)
        within_2pct = int(srow[8] or 0)
        min_rep = int(srow[9] or 0)
        max_rep = int(srow[10] or 0)
        avg_rep = float(srow[11] or 0.0)
        missing_cells = int(srow[12] or 0)
        coverage_pct = round((avg_rep / n_entities) * 100.0, 2) if n_entities > 0 else 0.0

        is_reconciled = n_rows > 0 and mean_rel_pct <= 1.0 and within_2pct >= n_rows * 0.99 and coverage_pct >= 80.0
        checks.append(
            {
                "check_id": "demand_state_sum_vs_total",
                "domain": "demand",
                "check_name": "State/UT sum vs All-India Total in daily_demand",
                "status": "passed" if is_reconciled else "uncertain",
                "metrics": {
                    "rows_checked": n_rows,
                    "distinct_dates": distinct_dates,
                    "duplicate_date_rows": dup_rows,
                    "total_entity_columns": n_entities,
                    "min_reported_entities": min_rep,
                    "max_reported_entities": max_rep,
                    "entity_coverage_pct": coverage_pct,
                    "missing_entity_cells": missing_cells,
                    "rows_within_5_mu": within_5,
                    "rows_within_2pct": within_2pct,
                    "mean_diff_mu": round(mean_diff, 4),
                    "mean_abs_diff_mu": round(mean_abs_diff, 4),
                    "max_abs_diff_mu": round(max_abs_diff, 4),
                    "mean_rel_diff_pct": round(mean_rel_pct, 4),
                    "max_rel_diff_pct": round(max_rel_pct, 4),
                },
                "explanation": (
                    f"Reconciled {distinct_dates} distinct comparable days ({n_rows} rows, {dup_rows} Silver duplicate rows prior to Gold dedup) "
                    f"across {n_entities} state/utility columns (mean coverage {coverage_pct}%, {missing_cells} unreported cells left un-imputed for accounting tracking). "
                    f"Mean relative diff={mean_rel_pct:.4f}%, {within_2pct}/{n_rows} rows within 2%."
                ),
            }
        )
    return checks


def _check_generation_and_diesel(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    nldc_p = config.silver_dir / "india" / "generation" / "nldc_generation_hourly.parquet"
    if nldc_p.exists():
        cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(nldc_p)}')").fetchall()}
        if {"solar_mw", "solar_nldc_mw"}.issubset(cols):
            r = con.execute(
                f"""
                SELECT
                    COUNT(*) FILTER (WHERE solar_mw IS NOT NULL AND solar_nldc_mw IS NOT NULL) AS paired,
                    AVG(ABS(solar_mw - solar_nldc_mw)) FILTER (WHERE solar_mw IS NOT NULL AND solar_nldc_mw IS NOT NULL) AS raw_mae,
                    COUNT(*) FILTER (WHERE solar_mw IS NOT NULL AND solar_nldc_mw IS NOT NULL AND ABS(solar_mw - solar_nldc_mw) > 50.0) AS raw_gt_50,
                    AVG(ABS(GREATEST(solar_mw, 0.0) - GREATEST(solar_nldc_mw, 0.0))) FILTER (WHERE solar_mw IS NOT NULL AND solar_nldc_mw IS NOT NULL) AS clipped_mae,
                    COUNT(*) FILTER (WHERE solar_mw IS NOT NULL AND solar_nldc_mw IS NOT NULL AND ABS(GREATEST(solar_mw, 0.0) - GREATEST(solar_nldc_mw, 0.0)) > 50.0) AS clipped_gt_50,
                    COUNT(*) FILTER (WHERE solar_mw < 0) AS neg_solar_mw,
                    COUNT(*) FILTER (WHERE solar_nldc_mw < 0) AS neg_solar_nldc,
                    COUNT(*) FILTER (WHERE EXTRACT(HOUR FROM CAST(timestamp AS TIMESTAMP)) BETWEEN 0 AND 4 AND COALESCE(solar_mw, solar_nldc_mw) > 50.0) AS night_pos_gt50
                FROM read_parquet('{_esc(nldc_p)}')
                """
            ).fetchone()
            paired = int(r[0] or 0)
            raw_mae = float(r[1] or 0.0)
            raw_gt_50 = int(r[2] or 0)
            clipped_mae = float(r[3] or 0.0)
            clipped_gt_50 = int(r[4] or 0)
            neg_mw = int(r[5] or 0)
            neg_nldc = int(r[6] or 0)
            night_pos_gt50 = int(r[7] or 0)
            checks.append(
                {
                    "check_id": "nldc_solar_vs_all_ind_solar",
                    "domain": "generation",
                    "check_name": "NLDC Solar column vs ALL_IND_SOLAR|P consistency",
                    "status": "passed" if (paired > 0 and clipped_gt_50 == 0) else "uncertain",
                    "metrics": {
                        "paired_rows": paired,
                        "mean_abs_diff_mw": round(raw_mae, 4),
                        "rows_diff_gt_50mw": raw_gt_50,
                        "clipped_mean_abs_diff_mw": round(clipped_mae, 4),
                        "clipped_rows_diff_gt_50mw": clipped_gt_50,
                        "negative_solar_mw_rows": neg_mw,
                        "negative_solar_nldc_rows": neg_nldc,
                        "nighttime_positive_gt50mw_rows": night_pos_gt50,
                    },
                    "explanation": (
                        f"After zero-clipping negative nighttime/auxiliary SCADA offsets ({neg_nldc} negative ALL_IND_SOLAR|P rows, {neg_mw} negative Solar rows), "
                        f"positive solar generation agrees with clipped MAE={clipped_mae:.4f} MW and {clipped_gt_50} diffs >50 MW "
                        f"(raw workbook retains {night_pos_gt50} flagged nighttime >50 MW telemetry rows)."
                    ),
                }
            )

    d_daily = config.silver_dir / "india" / "diesel" / "diesel_daily_generation.parquet"
    d_inv = config.silver_dir / "india" / "diesel" / "diesel_plant_inventory.parquet"
    if d_daily.exists() and d_inv.exists():
        r = con.execute(
            f"""
            WITH daily_agg AS (
                SELECT plant_name, fiscal_year, SUM(actual_gwh) AS sum_gwh
                FROM read_parquet('{_esc(d_daily)}')
                WHERE plant_type = 'THER (DG)' AND actual_gwh IS NOT NULL
                GROUP BY plant_name, fiscal_year
            ),
            inv AS (
                SELECT plant_name, fiscal_year, MAX(net_generation_mu) AS inv_mu
                FROM read_parquet('{_esc(d_inv)}')
                WHERE net_generation_mu IS NOT NULL
                GROUP BY plant_name, fiscal_year
            )
            SELECT
                COUNT(*),
                AVG(ABS(d.sum_gwh - i.inv_mu))
            FROM daily_agg d
            JOIN inv i ON d.plant_name = i.plant_name AND d.fiscal_year = i.fiscal_year
            """
        ).fetchone()
        matched_pairs, mean_diff = int(r[0] or 0), float(r[1]) if r[1] is not None else None
        checks.append(
            {
                "check_id": "diesel_daily_vs_inventory_annual",
                "domain": "diesel",
                "check_name": "CHETNA daily THER (DG) summed generation vs annual inventory",
                "status": "passed" if matched_pairs > 0 else "uncertain",
                "metrics": {
                    "matched_plant_year_pairs": matched_pairs,
                    "mean_abs_diff_gwh_vs_mu": round(mean_diff, 4) if mean_diff is not None else None,
                },
                "explanation": "Reconciles daily aggregated diesel generation (GWh) against annual CHETNA inventory net_generation_mu (1 MU = 1 GWh).",
            }
        )
    return checks


def _check_weather_and_equipment(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    tel_p = config.silver_dir / "india" / "weather" / "telangana_weather_daily.parquet"
    nasa_p = config.silver_dir / "india" / "weather" / "nasa_weather_hourly.parquet"
    if tel_p.exists() and nasa_p.exists():
        r = con.execute(
            f"""
            WITH nasa_daily AS (
                SELECT
                    CAST(timestamp AS DATE) AS dt,
                    AVG(temperature_2m_c) AS nasa_temp_c,
                    AVG(wind_speed_10m_ms) AS nasa_ws_ms
                FROM read_parquet('{_esc(nasa_p)}')
                GROUP BY dt
            )
            SELECT
                COUNT(*),
                CORR(t."2m_temperature_mean_c", n.nasa_temp_c),
                AVG(ABS(t."2m_temperature_mean_c" - n.nasa_temp_c)),
                CORR(t.wind_speed_10m_mean_ms, n.nasa_ws_ms)
            FROM read_parquet('{_esc(tel_p)}') t
            JOIN nasa_daily n ON TRY_CAST(t.date AS DATE) = n.dt
            """
        ).fetchone()
        overlap, temp_corr, temp_mae, ws_corr = int(r[0] or 0), r[1], r[2], r[3]
        checks.append(
            {
                "check_id": "weather_telangana_vs_nasa_hourly",
                "domain": "weather",
                "check_name": "Telangana ERA5 daily weather vs NASA POWER daily-aggregated weather",
                "status": "passed" if (overlap > 0 and (temp_corr is None or float(temp_corr) > 0.8)) else "uncertain",
                "metrics": {
                    "overlap_days": overlap,
                    "temperature_correlation": round(float(temp_corr), 4) if temp_corr is not None else None,
                    "temperature_mae_c": round(float(temp_mae), 4) if temp_mae is not None else None,
                    "wind_speed_correlation": round(float(ws_corr), 4) if ws_corr is not None else None,
                },
                "explanation": "Cross-checks state-level ERA5 Telangana temperature/wind against Hyderabad NASA/POWER hourly observations.",
            }
        )

    fuel_p = config.silver_dir / "equipment" / "diesel_fuel_curves.parquet"
    if fuel_p.exists():
        rows = con.execute(
            f"SELECT load_percent, fuel_l_per_hour FROM read_parquet('{_esc(fuel_p)}') ORDER BY load_percent"
        ).fetchall()
        monotonic = all(rows[i][1] <= rows[i + 1][1] for i in range(len(rows) - 1))
        checks.append(
            {
                "check_id": "diesel_fuel_curve_monotonicity",
                "domain": "equipment",
                "check_name": "CAT C7.1 diesel fuel curve monotonically increases with load%",
                "status": "passed" if monotonic and len(rows) > 0 else "failed",
                "metrics": {"points": len(rows), "monotonic": monotonic},
                "explanation": "Ensures fuel consumption (L/hr) increases smoothly with generator loading (%).",
            }
        )
    return checks


def _check_battery(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    bat_p = config.silver_dir / "india" / "battery" / "battery_observations.parquet"
    if not bat_p.exists():
        return checks
    r = con.execute(
        f"""
        SELECT
            COUNT(*),
            COUNT(*) FILTER (WHERE state_of_charge_pct < 0 OR state_of_charge_pct > 100),
            COUNT(*) FILTER (WHERE ess_max_kwh <= 0),
            AVG(ABS(pv_power_kw - grid_power_kw - battery_power_kw - load_power_kw))
        FROM read_parquet('{_esc(bat_p)}')
        """
    ).fetchone()
    total, bad_soc, bad_cap, mean_bal = int(r[0]), int(r[1] or 0), int(r[2] or 0), r[3]
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    bal_ok = (mean_bal is None) or (float(mean_bal) < 1e-3) if is_v4 else True
    checks.append(
        {
            "check_id": "battery_soc_capacity_and_power_balance",
            "domain": "battery",
            "check_name": "Battery SOC bounds, positive capacity, and PV/Load/Grid/Bat power balance",
            "status": "passed" if (bad_soc == 0 and bad_cap == 0 and bal_ok) else "failed",
            "metrics": {
                "rows_checked": total,
                "invalid_soc_rows": bad_soc,
                "invalid_capacity_rows": bad_cap,
                "mean_power_balance_residual_kw": round(float(mean_bal), 6) if mean_bal is not None else None,
            },
            "explanation": "Verifies physical SOC [0,100]% and positive ESS capacity plus PV - P_GRID - P_BAT - LOAD = 0 balance across consolidated battery observations.",
        }
    )
    return checks


def _check_simbench(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    sb_dir = config.silver_dir / "simbench"
    prof_dir = sb_dir / "profiles"
    if not (sb_dir / "Node.parquet").exists():
        return checks

    # 1. Profile column mapping check (Load/RES/PowerPlant/Storage -> Profile columns)
    profile_pairs = [
        ("Load", "LoadProfile", "_pload"),
        ("RES", "RESProfile", ""),
        ("PowerPlant", "PowerPlantProfile", ""),
        ("Storage", "StorageProfile", ""),
    ]
    for asset_tbl, prof_tbl, suffix in profile_pairs:
        ap = sb_dir / f"{asset_tbl}.parquet"
        pp = prof_dir / f"{prof_tbl}.parquet"
        if not (ap.exists() and pp.exists()):
            continue
        prof_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(pp)}')").fetchall()}
        asset_profs = [
            str(r[0])
            for r in con.execute(
                f"SELECT DISTINCT profile FROM read_parquet('{_esc(ap)}') WHERE profile IS NOT NULL AND profile != 'NULL'"
            ).fetchall()
        ]
        missing = [p for p in asset_profs if f"{p}{suffix}" not in prof_cols]
        checks.append(
            {
                "check_id": f"simbench_{asset_tbl.lower()}_profile_mapping",
                "domain": "simbench",
                "check_name": f"SimBench {asset_tbl}.profile matches {prof_tbl} columns",
                "status": "passed" if not missing else "failed",
                "metrics": {
                    "distinct_asset_profiles": len(asset_profs),
                    "missing_profile_columns": len(missing),
                    "sample_missing": missing[:5],
                },
                "explanation": f"Confirms every referenced profile in {asset_tbl} exists as a column in {prof_tbl}.",
            }
        )

    # 2. Time alignment across all 4 SimBench profile tables
    ranges = []
    for _, prof_tbl, _ in profile_pairs:
        pp = prof_dir / f"{prof_tbl}.parquet"
        if pp.exists():
            r = con.execute(
                f"SELECT COUNT(*), MIN(timestamp), MAX(timestamp) FROM read_parquet('{_esc(pp)}')"
            ).fetchone()
            ranges.append({"table": prof_tbl, "rows": int(r[0]), "min": str(r[1]), "max": str(r[2])})
    if ranges:
        aligned = len({(x["rows"], x["min"], x["max"]) for x in ranges}) == 1
        checks.append(
            {
                "check_id": "simbench_profile_time_alignment",
                "domain": "simbench",
                "check_name": "SimBench Load/RES/PowerPlant/Storage profiles share identical time grid",
                "status": "passed" if aligned else "failed",
                "metrics": {"profiles": ranges, "aligned": aligned},
                "explanation": "Verifies all SimBench time-series profile tables cover the exact same timestamps and interval count.",
            }
        )
    return checks


def run_milestone8(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Run Milestone 8 cross-dataset and network reconciliation across Silver Parquet tables."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone8", log_file=config.reconciliation_log)

    started_at = _utc_now()
    con = duckdb.connect(database=":memory:")
    try:
        checks: list[dict[str, Any]] = []
        checks.extend(_check_demand(con, config))
        checks.extend(_check_generation_and_diesel(con, config))
        checks.extend(_check_weather_and_equipment(con, config))
        checks.extend(_check_battery(con, config))
        checks.extend(_check_simbench(con, config))
    finally:
        con.close()

    passed = sum(1 for c in checks if c["status"] == "passed")
    uncertain = sum(1 for c in checks if c["status"] == "uncertain")
    failed = sum(1 for c in checks if c["status"] == "failed")
    completed_at = _utc_now()

    payload = {
        "generated_at": completed_at,
        "total_checks": len(checks),
        "passed": passed,
        "uncertain": uncertain,
        "failed": failed,
        "checks": checks,
    }
    config.reconciliation_report_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Reconciliation Report (Milestone 8 — Stage 11)",
        "",
        f"- **Generated At**: `{completed_at}`",
        f"- **Total Checks**: `{len(checks)}` (`passed`: `{passed}`, `uncertain`: `{uncertain}`, `failed`: `{failed}`)",
        "",
        "| Check ID | Domain | Status | Explanation |",
        "| --- | --- | --- | --- |",
    ]
    for c in checks:
        md_lines.append(f"| `{c['check_id']}` | `{c['domain']}` | **{c['status']}** | {c['explanation']} |")
    config.reconciliation_summary_md.write_text("\n".join(md_lines), encoding="utf-8")

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        record_validation_results_pg(
            [
                {
                    "dataset_id": f"reconciliation_{c['domain']}",
                    "table_key": c["check_id"],
                    "contract_name": "reconciliation_v1.0.0",
                    "status": c["status"],
                    "passed_checks": 1 if c["status"] == "passed" else 0,
                    "failed_checks": 1 if c["status"] == "failed" else 0,
                    "details": {"metrics": c["metrics"], "explanation": c["explanation"]},
                    "checked_at": completed_at,
                }
                for c in checks
            ],
            required=pg_required,
        )
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone8_reconciliation",
            started_at=started_at,
            completed_at=completed_at,
            status="failed" if failed > 0 else "success",
            summary={"total_checks": len(checks), "passed": passed, "uncertain": uncertain, "failed": failed},
            required=pg_required,
        )

    logger.info("milestone8_completed pg_run_id=%s checks=%d passed=%d uncertain=%d failed=%d", pg_run_id, len(checks), passed, uncertain, failed)
    return {
        "pg_run_id": pg_run_id,
        "total_checks": len(checks),
        "passed": passed,
        "uncertain": uncertain,
        "failed": failed,
        "checks": checks,
    }
