"""Meteorological physics & meteorological consistency rules (NASA POWER, ERA5, Open-Meteo)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import yaml


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_weather_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path, cfg_dir: Path | None = None) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # Load Open-Meteo / NASA POWER ranges from config YAML when available
    temp_bounds = (-20.0, 58.0)
    if cfg_dir is not None:
        w_ext = cfg_dir / "quality_rules" / "weather_external.yaml"
        if w_ext.exists():
            raw = yaml.safe_load(w_ext.read_text(encoding="utf-8")) or {}
            ranges = raw.get("ranges") or {}
            if "temperature_2m_c" in ranges and len(ranges["temperature_2m_c"]) == 2:
                temp_bounds = (float(ranges["temperature_2m_c"][0]), float(ranges["temperature_2m_c"][1]))

    wx_ext = ref_dir / "gold" / "weather" / "india_weather_external_hourly.parquet"
    if wx_ext.exists():
        p = _q(wx_ext)
        t_lo, t_hi = temp_bounds
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN temperature_2m_c < {t_lo} OR temperature_2m_c > {t_hi} THEN 1 ELSE 0 END),
                   SUM(CASE WHEN relative_humidity_pct < 0 OR relative_humidity_pct > 100.01 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN cloud_cover_pct < 0 OR cloud_cover_pct > 100.01 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN wind_speed_10m_ms < 0 OR wind_speed_100m_ms < 0 OR shortwave_radiation_wm2 < 0 OR shortwave_radiation_wm2 > 1361.0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN dew_point_2m_c > temperature_2m_c + 0.5 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, t_bad, rh_bad, cc_bad, rad_wind_bad, dew_bad = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "WTH-001",
                "domain": "weather",
                "table": "gold/weather/india_weather_external_hourly.parquet",
                "rule": f"Temperature in [{t_lo}, {t_hi}] C, RH/cloud in [0,100]%, irradiance in [0,1361] W/m2, dew_point <= temp_c+0.5",
                "bound_source": "quality_rules/weather_external.yaml + atmospheric saturation physics",
                "checked_rows": total,
                "invalid_count": t_bad + rh_bad + cc_bad + rad_wind_bad,
                "suspicious_count": dew_bad,
                "valid_event_count": 0,
                "classification": "INVALID" if (t_bad + rh_bad + cc_bad + rad_wind_bad) > 0 else ("SUSPICIOUS" if dew_bad > 0 else "PASS"),
                "sample_records": [],
            }
        )

    wx_hr = ref_dir / "gold" / "weather" / "india_weather_hourly.parquet"
    if wx_hr.exists():
        p = _q(wx_hr)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN temperature_2m_c < {temp_bounds[0]} OR temperature_2m_c > {temp_bounds[1]} THEN 1 ELSE 0 END),
                   SUM(CASE WHEN solar_irradiance_wh_m2 < 0 OR solar_irradiance_wh_m2 > 1361.0 OR wind_speed_10m_ms < 0 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, t_bad, rw_bad = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "WTH-002",
                "domain": "weather",
                "table": "gold/weather/india_weather_hourly.parquet",
                "rule": "NASA POWER hourly temperature, downward shortwave irradiance, and 10m wind speed bounds",
                "bound_source": "NASA POWER MERRA-2 physical limits & atmospheric constant",
                "checked_rows": total,
                "invalid_count": t_bad + rw_bad,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (t_bad + rw_bad) > 0 else "PASS",
                "sample_records": [],
            }
        )

    return results
