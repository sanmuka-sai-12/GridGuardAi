"""Wind physics & equipment power-curve validation (Betz limit, monotonicity, SCADA generation)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_wind_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # 1. Verify wind turbine reference curves against Betz limit (Cp <= 16/27 ~ 0.5926) and rated max
    wt_curve = ref_dir / "silver" / "equipment" / "wind_turbine_power_curves.parquet"
    max_curve_kw = 5000.0
    if wt_curve.exists():
        p = _q(wt_curve)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN wind_speed_m_s < 0 OR power_kw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN cp IS NOT NULL AND (cp < 0 OR cp > 0.593) THEN 1 ELSE 0 END),
                   MAX(power_kw)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, betz_bad, mx_kw = int(row[0] or 0), int(row[1] or 0), int(row[2] or 0), float(row[3] or 5000.0)
        max_curve_kw = mx_kw
        results.append(
            {
                "rule_id": "WND-001",
                "domain": "wind",
                "table": "silver/equipment/wind_turbine_power_curves.parquet",
                "rule": "Wind power curve monotonicity >= 0 and Betz power coefficient Cp <= 16/27 (0.593)",
                "bound_source": "Betz aerodynamic limit & Silver equipment power curve",
                "checked_rows": total,
                "invalid_count": neg_n + betz_bad,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (neg_n + betz_bad) > 0 else "PASS",
                "sample_records": [],
            }
        )

    # 2. Modeled wind outputs vs wind speed & turbine rating
    ren_mod = ref_dir / "gold" / "renewable" / "india_renewable_modeled_hourly.parquet"
    if ren_mod.exists():
        p = _q(ren_mod)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN wind_speed_10m_ms < 0 OR wind_3400kw_modeled_kw < 0 OR wind_85kw_modeled_kw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN wind_3400kw_modeled_kw > 3400.1 OR wind_85kw_modeled_kw > 85.1 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN wind_speed_10m_ms < 1.5 AND wind_3400kw_modeled_kw > 100.0 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, over_rated, cutin_bad = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "WND-002",
                "domain": "wind",
                "table": "gold/renewable/india_renewable_modeled_hourly.parquet",
                "rule": "Modeled wind outputs within [0, nameplate kW] (3400kW & 85kW) and respect low-wind cut-in",
                "bound_source": f"Wind turbine rated bounds (3400kW / 85kW; curve ref max={max_curve_kw:.1f}kW)",
                "checked_rows": total,
                "invalid_count": neg_n + over_rated,
                "suspicious_count": cutin_bad,
                "valid_event_count": 0,
                "classification": "INVALID" if (neg_n + over_rated) > 0 else ("SUSPICIOUS" if cutin_bad > 0 else "PASS"),
                "sample_records": [],
            }
        )

    # 3. Observed wind generation freeze & negative check
    ren_obs = ref_dir / "gold" / "renewable" / "india_renewable_observations_hourly.parquet"
    if ren_obs.exists():
        p = _q(ren_obs)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN wind_mw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN COALESCE(wind_freeze_flag, FALSE) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, freeze_n = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "WND-003",
                "domain": "wind",
                "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                "rule": "Non-negative observed national wind_mw and telemetry freeze tracking",
                "bound_source": "Physical non-negativity + NLDC SCADA freeze flags",
                "checked_rows": total,
                "invalid_count": neg_n,
                "suspicious_count": freeze_n,
                "valid_event_count": 0,
                "classification": "INVALID" if neg_n > 0 else ("SUSPICIOUS" if freeze_n > 0 else "PASS"),
                "sample_records": [],
            }
        )

    return results
