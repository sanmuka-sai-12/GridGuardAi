"""Demand physics & consistency rules (India NLDC/Grid-India, Telangana, Grid Sentinel, CEEW, Godishala)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_demand_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # 1. Non-negative demand & freeze/SCADA outage classification on india_demand_hourly
    demand_hr = ref_dir / "gold" / "demand" / "india_demand_hourly.parquet"
    if demand_hr.exists():
        p = _q(demand_hr)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN demand_mw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN demand_mw = 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN COALESCE(demand_freeze_flag, FALSE) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN COALESCE(demand_scada_outage_flag, FALSE) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, zero_n, freeze_n, outage_n = [int(x or 0) for x in row]
        samples = [
            {"timestamp_hour": str(r[0]), "demand_mw": float(r[1] or 0), "freeze": bool(r[2]), "outage": bool(r[3])}
            for r in con.execute(
                f"SELECT timestamp_hour, demand_mw, demand_freeze_flag, demand_scada_outage_flag FROM read_parquet('{p}') WHERE demand_mw <= 0 OR COALESCE(demand_freeze_flag, FALSE) LIMIT 5"
            ).fetchall()
        ]
        results.append(
            {
                "rule_id": "DEM-001",
                "domain": "demand",
                "table": "gold/demand/india_demand_hourly.parquet",
                "rule": "Non-negative hourly demand and documented SCADA freeze/outage events",
                "bound_source": "Physical non-negativity + NLDC SCADA telemetry flags",
                "checked_rows": total,
                "invalid_count": neg_n,
                "suspicious_count": freeze_n + max(0, zero_n - outage_n),
                "valid_event_count": outage_n,
                "classification": "INVALID" if neg_n > 0 else ("VALID_EVENT" if (freeze_n + zero_n) > 0 else "PASS"),
                "sample_records": samples,
            }
        )

    # 2. Load factor consistency (daily mean power <= peak demand => load_factor in (0, 1.0])
    demand_dy = ref_dir / "gold" / "demand" / "india_demand_daily.parquet"
    if demand_dy.exists():
        p = _q(demand_dy)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN total_energy_mu < 0 OR peak_demand_mw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN load_factor IS NOT NULL AND (load_factor <= 0 OR load_factor > 1.05) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, lf_bad = [int(x or 0) for x in row]
        samples = [
            {"date": str(r[0]), "total_energy_mu": float(r[1] or 0), "peak_demand_mw": float(r[2] or 0), "load_factor": float(r[3] or 0)}
            for r in con.execute(
                f"SELECT date, total_energy_mu, peak_demand_mw, load_factor FROM read_parquet('{p}') WHERE load_factor <= 0 OR load_factor > 1.05 LIMIT 5"
            ).fetchall()
        ]
        results.append(
            {
                "rule_id": "DEM-002",
                "domain": "demand",
                "table": "gold/demand/india_demand_daily.parquet",
                "rule": "Daily load factor consistency: (E_MWh / 24h) / P_peak_MW in (0, 1.05]",
                "bound_source": "Energy-to-peak physical identity (avg power <= peak power)",
                "checked_rows": total,
                "invalid_count": neg_n,
                "suspicious_count": lf_bad,
                "valid_event_count": 0,
                "classification": "INVALID" if neg_n > 0 else ("SUSPICIOUS" if lf_bad > 0 else "PASS"),
                "sample_records": samples,
            }
        )

    # 3. Substation 3-phase apparent/active power law & feeder sum consistency
    godi = ref_dir / "gold" / "substation" / "godishala_substation_hourly.parquet"
    if godi.exists():
        p = _q(godi)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN power_kw < 0 OR voltage_kv < 0 OR current_a < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN power_factor IS NOT NULL AND (power_factor < 0 OR power_factor > 1.0) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN voltage_kv = 0 AND power_kw = 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN ABS(COALESCE(power_physics_residual_kw, 0)) > 150.0 AND voltage_kv > 0 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, pf_bad, zero_evt, res_n = [int(x or 0) for x in row]
        samples = [
            {"timestamp": str(r[0]), "voltage_kv": float(r[1] or 0), "power_kw": float(r[2] or 0), "residual_kw": float(r[3] or 0)}
            for r in con.execute(
                f"SELECT timestamp, voltage_kv, power_kw, power_physics_residual_kw FROM read_parquet('{p}') WHERE ABS(COALESCE(power_physics_residual_kw, 0)) > 150.0 OR voltage_kv = 0 LIMIT 5"
            ).fetchall()
        ]
        results.append(
            {
                "rule_id": "DEM-003",
                "domain": "demand",
                "table": "gold/substation/godishala_substation_hourly.parquet",
                "rule": "3-phase active power identity sqrt(3)*V_kV*I_A*PF vs measured power_kw & shutdown 0V events",
                "bound_source": "3-phase AC electrical power law + Godishala 33/11kV shutdown logs",
                "checked_rows": total,
                "invalid_count": neg_n + pf_bad,
                "suspicious_count": res_n,
                "valid_event_count": zero_evt,
                "classification": "INVALID" if (neg_n + pf_bad) > 0 else ("SUSPICIOUS" if res_n > 0 else ("VALID_EVENT" if zero_evt > 0 else "PASS")),
                "sample_records": samples,
            }
        )

    # 4. Smart meter zero-voltage power cuts vs active energy readings
    ceew = ref_dir / "gold" / "smart_meter" / "ceew_hourly.parquet"
    if ceew.exists():
        p = _q(ceew)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN total_energy_kwh < 0 OR active_meter_count < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN zero_voltage_count > 0 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, zero_v_hrs = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "DEM-004",
                "domain": "demand",
                "table": "gold/smart_meter/ceew_hourly.parquet",
                "rule": "Non-negative CEEW smart meter consumption and 0V power-cut preservation",
                "bound_source": "Meter register monotonicity & CEEW zero-voltage outage flag",
                "checked_rows": total,
                "invalid_count": neg_n,
                "suspicious_count": 0,
                "valid_event_count": zero_v_hrs,
                "classification": "INVALID" if neg_n > 0 else ("VALID_EVENT" if zero_v_hrs > 0 else "PASS"),
                "sample_records": [],
            }
        )

    return results
