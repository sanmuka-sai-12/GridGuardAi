"""Cross-layer physical unit conversion verification (MU/MWh, km/h -> m/s, degF -> degC, GWh -> MWh)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def reconcile_unit_conversions(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    """Verify exact SI & energy unit conversion identities across Silver and Gold."""
    checks: list[dict[str, Any]] = []

    # 1. MU <-> MWh (1 MU == 1000 MWh) in india_demand_daily
    dem_d = ref_dir / "gold" / "demand" / "india_demand_daily.parquet"
    if dem_d.exists():
        bad = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{_q(dem_d)}') WHERE ABS(total_energy_mwh - total_energy_mu * 1000.0) > 1e-2"
            ).fetchone()[0]
            or 0
        )
        checks.append(
            {
                "check_id": "REC-UNT-001",
                "scope": "india_demand_daily_mu_to_mwh",
                "metric": f"mismatches_gt_0.01_mwh={bad}",
                "status": "PASS" if bad == 0 else "FAIL",
            }
        )

    # 2. Wind speed km/h -> m/s (v_ms == v_kmh / 3.6) in Open-Meteo Silver
    era5 = ref_dir / "silver" / "india" / "weather_external" / "open_meteo_era5_hourly.parquet"
    if era5.exists():
        bad = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{_q(era5)}') WHERE ABS(wind_speed_10m_ms - wind_speed_10m_kmh / 3.6) > 0.05"
            ).fetchone()[0]
            or 0
        )
        checks.append(
            {
                "check_id": "REC-UNT-002",
                "scope": "open_meteo_era5_kmh_to_ms",
                "metric": f"mismatches_gt_0.05_ms={bad}",
                "status": "PASS" if bad == 0 else "FAIL",
            }
        )

    # 3. Godishala degF -> degC (temp_c == (temp_f - 32) * 5 / 9)
    godi = ref_dir / "silver" / "india" / "substation_load" / "godishala_33_11kv_hourly.parquet"
    if godi.exists():
        bad = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{_q(godi)}') WHERE temp_f IS NOT NULL AND ABS(temp_c - ((temp_f - 32.0) * 5.0 / 9.0)) > 0.1"
            ).fetchone()[0]
            or 0
        )
        checks.append(
            {
                "check_id": "REC-UNT-003",
                "scope": "godishala_degF_to_degC",
                "metric": f"mismatches_gt_0.1_C={bad}",
                "status": "PASS" if bad == 0 else "FAIL",
            }
        )

    # 4. Diesel GWh -> MWh (actual_mwh == actual_gwh * 1000)
    dsl = ref_dir / "gold" / "diesel" / "diesel_fleet_daily.parquet"
    if dsl.exists():
        bad = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{_q(dsl)}') WHERE actual_gwh IS NOT NULL AND ABS(actual_mwh - actual_gwh * 1000.0) > 1e-2"
            ).fetchone()[0]
            or 0
        )
        checks.append(
            {
                "check_id": "REC-UNT-004",
                "scope": "diesel_fleet_gwh_to_mwh",
                "metric": f"mismatches_gt_0.01_mwh={bad}",
                "status": "PASS" if bad == 0 else "FAIL",
            }
        )

    return checks
