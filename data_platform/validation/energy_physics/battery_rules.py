"""Battery physics rules (SOC/DOD bounds, stored energy consistency, NASA SOH/capacity conservation)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_battery_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    bat_ops = ref_dir / "gold" / "battery" / "battery_operations.parquet"
    if bat_ops.exists():
        p = _q(bat_ops)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN state_of_charge_pct < 0 OR state_of_charge_pct > 100.001 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN ess_max_kwh <= 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN ABS(COALESCE(ess_stored_energy_kwh, 0) - (ess_max_kwh * state_of_charge_pct / 100.0)) > 0.05 * ess_max_kwh THEN 1 ELSE 0 END),
                   SUM(CASE WHEN depth_of_discharge_pct IS NOT NULL AND (depth_of_discharge_pct < 0 OR depth_of_discharge_pct > 100.001) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN ABS(COALESCE(state_of_charge_pct + instantaneous_dod_pct - 100.0, 0)) > 0.5 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN COALESCE(gap_flag, FALSE) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, soc_bad, ess_bad, stored_bad, dod_range_bad, inst_dod_bad, gap_n = [int(x or 0) for x in row]
        inv_bat = soc_bad + ess_bad + stored_bad + dod_range_bad + inst_dod_bad
        samples = [
            {"timestamp": str(r[0]), "soc_pct": float(r[1] or 0), "dod_pct": float(r[2] or 0), "ess_kwh": float(r[3] or 0)}
            for r in con.execute(
                f"SELECT timestamp, state_of_charge_pct, depth_of_discharge_pct, ess_stored_energy_kwh FROM read_parquet('{p}') WHERE COALESCE(gap_flag, FALSE) LIMIT 5"
            ).fetchall()
        ]
        results.append(
            {
                "rule_id": "BAT-001",
                "domain": "battery",
                "table": "gold/battery/battery_operations.parquet",
                "rule": "SOC in [0, 100]%, daily DoD in [0, 100]%, SOC + instantaneous_dod == 100%, E_stored == ESS_max * SOC / 100, and calendar gaps",
                "bound_source": "Battery energy storage identity + published ess_max_kwh column",
                "checked_rows": total,
                "invalid_count": inv_bat,
                "suspicious_count": 0,
                "valid_event_count": gap_n,
                "classification": "INVALID" if inv_bat > 0 else ("VALID_EVENT" if gap_n > 0 else "PASS"),
                "sample_records": samples,
            }
        )

    nasa_rw = ref_dir / "gold" / "battery" / "zenodo_nasa_rw_clean.parquet"
    if nasa_rw.exists():
        p = _q(nasa_rw)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN capacity_ah IS NOT NULL AND capacity_ah <= 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN soh_percent IS NOT NULL AND (soh_percent <= 0 OR soh_percent > 115.0) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN capacity_ah IS NOT NULL AND initial_capacity_ah IS NOT NULL AND initial_capacity_ah > 0
                            AND ABS(soh_percent - (100.0 * capacity_ah / initial_capacity_ah)) > 0.5 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, cap_bad, soh_bad, rel_bad = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "BAT-002",
                "domain": "battery",
                "table": "gold/battery/zenodo_nasa_rw_clean.parquet",
                "rule": "NASA Li-ion reference capacity > 0 Ah, SOH% in (0, 115]%, and SOH == 100 * capacity / initial_capacity",
                "bound_source": "NASA Random Walk cell initial_capacity_ah reference",
                "checked_rows": total,
                "invalid_count": cap_bad + soh_bad + rel_bad,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (cap_bad + soh_bad + rel_bad) > 0 else "PASS",
                "sample_records": [],
            }
        )

    return results
