"""System & microgrid power balance conservation rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_power_balance_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # 1. Grid Sentinel SCADA generation decomposition identity:
    # total_generation_mw ~= thermal + nuclear + hydro + wind + solar + gas + others
    gs = ref_dir / "gold" / "grid" / "grid_sentinel_scada_15min.parquet"
    if gs.exists():
        p = _q(gs)
        row = con.execute(
            f"""
            WITH s AS (
                SELECT timestamp,
                       COALESCE(total_generation_mw, 0) AS total_gen,
                       (COALESCE(thermal_mw,0)+COALESCE(nuclear_mw,0)+COALESCE(hydro_mw,0)+
                        COALESCE(wind_mw,0)+COALESCE(solar_mw,0)+COALESCE(gas_mw,0)+COALESCE(other_generation_mw,0)) AS sum_fuels,
                       COALESCE(demand_met_mw, 0) AS demand_mw,
                       COALESCE(net_exchange_mw, 0) AS exch_mw,
                       COALESCE(psp_storage_demand_mw, 0) AS psp_dem,
                       COALESCE(psp_storage_gen_mw, 0) AS psp_gen
                FROM read_parquet('{p}')
            )
            SELECT COUNT(*),
                   SUM(CASE WHEN ABS(total_gen - sum_fuels) > GREATEST(500.0, 0.02 * ABS(total_gen)) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN ABS((total_gen + psp_gen) - (demand_mw + exch_mw + psp_dem)) > GREATEST(5000.0, 0.05 * ABS(demand_mw)) THEN 1 ELSE 0 END)
            FROM s
            """
        ).fetchone()
        total, fuel_mismatch, bal_mismatch = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "BAL-001",
                "domain": "power_balance",
                "table": "gold/grid/grid_sentinel_scada_15min.parquet",
                "rule": "Grid Sentinel fuel-sum vs total_generation_mw (2% tol) & generation vs demand+exchange (5% tol)",
                "bound_source": "Kirchhoff active power conservation across national SCADA fleet",
                "checked_rows": total,
                "invalid_count": 0,
                "suspicious_count": fuel_mismatch + bal_mismatch,
                "valid_event_count": 0,
                "classification": "SUSPICIOUS" if (fuel_mismatch + bal_mismatch) > 0 else "PASS",
                "sample_records": [{"fuel_sum_mismatches": fuel_mismatch, "system_balance_mismatches": bal_mismatch}],
            }
        )

    # 2. India Grid Hourly regional sum consistency: Sum(5 regions) vs national_hourly_demand_mw
    gh = ref_dir / "gold" / "grid" / "india_grid_hourly.parquet"
    if gh.exists():
        p = _q(gh)
        row = con.execute(
            f"""
            WITH r AS (
                SELECT timestamp_hour,
                       national_hourly_demand_mw AS nat,
                       (COALESCE(northern_region_hourly_demand_mw,0)+COALESCE(western_region_hourly_demand_mw,0)+
                        COALESCE(eastern_region_hourly_demand_mw,0)+COALESCE(southern_region_hourly_demand_mw,0)+
                        COALESCE(north_eastern_region_hourly_demand_mw,0)) AS reg_sum
                FROM read_parquet('{p}')
                WHERE national_hourly_demand_mw IS NOT NULL
            )
            SELECT COUNT(*),
                   SUM(CASE WHEN ABS(nat - reg_sum) > GREATEST(500.0, 0.02 * nat) THEN 1 ELSE 0 END)
            FROM r
            """
        ).fetchone()
        total, reg_mismatch = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "BAL-002",
                "domain": "power_balance",
                "table": "gold/grid/india_grid_hourly.parquet",
                "rule": "Sum of 5 regional hourly demands (NR+WR+ER+SR+NER) equals national_hourly_demand_mw within 2%",
                "bound_source": "Grid-India 5-region aggregation identity",
                "checked_rows": total,
                "invalid_count": 0,
                "suspicious_count": reg_mismatch,
                "valid_event_count": 0,
                "classification": "SUSPICIOUS" if reg_mismatch > 0 else "PASS",
                "sample_records": [],
            }
        )

    # 3. Microgrid battery_operations nodal power conservation: load_power_kw vs pv_power_kw + battery_power_kw + grid_power_kw (sign-checked)
    bat = ref_dir / "gold" / "battery" / "battery_operations.parquet"
    if bat.exists():
        p = _q(bat)
        # Check residual magnitude under standard sign conventions to avoid false alarms across sign conventions
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN LEAST(
                       ABS(load_power_kw - (pv_power_kw + battery_power_kw + grid_power_kw)),
                       ABS(load_power_kw - (pv_power_kw - battery_power_kw + grid_power_kw)),
                       ABS(load_power_kw - (pv_power_kw + battery_power_kw - grid_power_kw))
                   ) > GREATEST(1.0, 0.15 * ABS(load_power_kw)) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, nodal_mismatch = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "BAL-003",
                "domain": "power_balance",
                "table": "gold/battery/battery_operations.parquet",
                "rule": "Microgrid nodal active power conservation across PV + Battery + Grid == Load",
                "bound_source": "Microgrid bus active power conservation law",
                "checked_rows": total,
                "invalid_count": 0,
                "suspicious_count": nodal_mismatch,
                "valid_event_count": 0,
                "classification": "SUSPICIOUS" if nodal_mismatch > 0 else "PASS",
                "sample_records": [],
            }
        )

    return results
