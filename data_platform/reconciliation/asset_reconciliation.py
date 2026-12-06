"""Cross-layer asset, cell, meter, city, and substation network entity reconciliation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def reconcile_assets(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    """Verify entity preservation from Silver to Gold across meters, cells, cities, and SimBench subnets."""
    checks: list[dict[str, Any]] = []

    # 1. CEEW cities in Silver vs Gold
    sm_s = ref_dir / "silver" / "india" / "smart_meter" / "ceew_smart_meter_daily.parquet"
    sm_g = ref_dir / "gold" / "smart_meter" / "ceew_hourly.parquet"
    if sm_s.exists() and sm_g.exists():
        c_s = sorted(r[0] for r in con.execute(f"SELECT DISTINCT city FROM read_parquet('{_q(sm_s)}')").fetchall())
        c_g = sorted(r[0] for r in con.execute(f"SELECT DISTINCT city FROM read_parquet('{_q(sm_g)}')").fetchall())
        checks.append(
            {
                "check_id": "REC-AST-001",
                "scope": "ceew_smart_meter_cities",
                "metric": f"silver_cities={c_s}, gold_cities={c_g}",
                "status": "PASS" if c_s == c_g else "FAIL",
            }
        )

    # 2. NASA Random Walk batteries in Silver vs Gold & cell-grouped ModelReady
    nasa_s = ref_dir / "silver" / "india" / "battery" / "zenodo_nasa_rw_events.parquet"
    nasa_g = ref_dir / "gold" / "battery" / "zenodo_nasa_rw_clean.parquet"
    if not nasa_s.exists():
        cand = list((ref_dir / "silver").rglob("*nasa*rw*.parquet"))
        nasa_s = cand[0] if cand else nasa_s
    if nasa_s.exists() and nasa_g.exists():
        b_s = int(con.execute(f"SELECT COUNT(DISTINCT battery) FROM read_parquet('{_q(nasa_s)}')").fetchone()[0] or 0)
        b_g = int(con.execute(f"SELECT COUNT(DISTINCT battery) FROM read_parquet('{_q(nasa_g)}')").fetchone()[0] or 0)
        checks.append(
            {
                "check_id": "REC-AST-002",
                "scope": "nasa_rw_batteries",
                "metric": f"silver_cells={b_s}, gold_cells={b_g}",
                "status": "PASS" if b_s == b_g and b_g > 0 else "WARNING",
            }
        )

    # 3. SimBench subnets preserved into gold/grid/simbench_network_summary.parquet
    sb_s = ref_dir / "silver" / "simbench" / "Node.parquet"
    sb_g = ref_dir / "gold" / "grid" / "simbench_network_summary.parquet"
    if sb_s.exists() and sb_g.exists():
        n_s = int(con.execute(f"SELECT COUNT(DISTINCT subnet) FROM read_parquet('{_q(sb_s)}')").fetchone()[0] or 0)
        n_g = int(con.execute(f"SELECT COUNT(DISTINCT subnet) FROM read_parquet('{_q(sb_g)}')").fetchone()[0] or 0)
        checks.append(
            {
                "check_id": "REC-AST-003",
                "scope": "simbench_subnets",
                "metric": f"silver_subnets={n_s}, gold_subnets={n_g}",
                "status": "PASS" if n_s == n_g and n_g > 0 else "WARNING",
            }
        )

    # 4. External weather cities (5 Indian hubs + metadata) preserved
    wx_s = ref_dir / "silver" / "india" / "weather_external" / "open_meteo_era5_hourly.parquet"
    wx_g = ref_dir / "gold" / "weather" / "india_weather_external_hourly.parquet"
    if wx_s.exists() and wx_g.exists():
        c_s = sorted(r[0] for r in con.execute(f"SELECT DISTINCT city FROM read_parquet('{_q(wx_s)}')").fetchall())
        c_g = sorted(r[0] for r in con.execute(f"SELECT DISTINCT city FROM read_parquet('{_q(wx_g)}')").fetchall())
        checks.append(
            {
                "check_id": "REC-AST-004",
                "scope": "weather_external_cities",
                "metric": f"silver_cities={len(c_s)}, gold_cities={len(c_g)}",
                "status": "PASS" if set(c_s) <= set(c_g) and len(c_g) >= len(c_s) else "FAIL",
            }
        )

    return checks
