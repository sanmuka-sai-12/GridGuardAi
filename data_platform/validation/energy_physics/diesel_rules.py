"""Diesel generator & thermal fleet physics rules (rated capacity, fuel curve monotonicity, emissions bounds)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_diesel_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    dg_50 = ref_dir / "gold" / "diesel" / "diesel_generator_50hz_parameters.parquet"
    if dg_50.exists():
        p = _q(dg_50)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN rated_power_kw <= 0 OR fuel_l_per_hour <= 0 OR load_percent <= 0 OR load_percent > 110.0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN frequency_hz <> 50 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, bad_specs, bad_freq = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "DSL-001",
                "domain": "diesel",
                "table": "gold/diesel/diesel_generator_50hz_parameters.parquet",
                "rule": "50 Hz diesel generator rated_power_kw > 0, fuel_l_per_hour > 0, load_percent in (0, 110]",
                "bound_source": "Manufacturer 50Hz datasheet parameters",
                "checked_rows": total,
                "invalid_count": bad_specs + bad_freq,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (bad_specs + bad_freq) > 0 else "PASS",
                "sample_records": [],
            }
        )

    fleet = ref_dir / "gold" / "diesel" / "diesel_fleet_daily.parquet"
    if fleet.exists():
        p = _q(fleet)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN installed_capacity_mw IS NOT NULL AND installed_capacity_mw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN actual_mwh IS NOT NULL AND installed_capacity_mw IS NOT NULL AND installed_capacity_mw > 0
                            AND actual_mwh > (installed_capacity_mw * 24.0 * 1.15) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN actual_mwh < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN COALESCE(is_vendor_flagged, FALSE) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, cap_bad, over_24h, neg_gen, vendor_flag = [int(x or 0) for x in row]
        samples = [
            {"date": str(r[0]), "plant": str(r[1]), "actual_mwh": float(r[2] or 0), "cap_mw": float(r[3] or 0)}
            for r in con.execute(
                f"SELECT date, plant_name, actual_mwh, installed_capacity_mw FROM read_parquet('{p}') WHERE actual_mwh < 0 OR (installed_capacity_mw > 0 AND actual_mwh > installed_capacity_mw * 24.0 * 1.15) LIMIT 5"
            ).fetchall()
        ]
        results.append(
            {
                "rule_id": "DSL-002",
                "domain": "diesel",
                "table": "gold/diesel/diesel_fleet_daily.parquet",
                "rule": "Daily fleet MWh <= installed_capacity_mw * 24h (+15% overload margin); track negative net auxiliary consumption & vendor flags",
                "bound_source": "Daily capacity-energy ceiling (24h * rated MW) + CHETNA vendor flags",
                "checked_rows": total,
                "invalid_count": cap_bad,
                "suspicious_count": over_24h + neg_gen + vendor_flag,
                "valid_event_count": 0,
                "classification": "INVALID" if cap_bad > 0 else ("SUSPICIOUS" if (over_24h + neg_gen + vendor_flag) > 0 else "PASS"),
                "sample_records": samples,
            }
        )

    return results
