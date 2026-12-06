"""Fast DuckDB missing-value and outage-indicator detector across Silver and Gold tables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pyarrow.parquet as pq


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def detect_missing_signals(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    """Scan all Gold tables and key v5.1 Silver tables for column NULLs and zero-voltage outages."""
    findings: list[dict[str, Any]] = []

    target_paths: list[tuple[str, Path]] = []
    for p in sorted((ref_dir / "gold").rglob("*.parquet")):
        target_paths.append(("gold", p))
    for rel_silver in (
        "silver/india/smart_meter/ceew_smart_meter_interval.parquet",
        "silver/india/substation_load/godishala_33_11kv_hourly.parquet",
        "silver/india/grid_outage/cea_daily_power_outages.parquet",
        "silver/india/grid_sentinel/grid_sentinel_study1_daily.parquet",
        "silver/india/grid_sentinel/grid_sentinel_study1_hourly.parquet",
        "silver/india/grid_sentinel/grid_sentinel_study3_states.parquet",
        "silver/india/generation/nldc_generation_hourly.parquet",
        "silver/india/weather_external/open_meteo_era5_hourly.parquet",
        "silver/india/weather_external/open_meteo_forecast_archive_hourly.parquet",
    ):
        sp = ref_dir / rel_silver
        if sp.exists():
            target_paths.append(("silver", sp))

    for layer, pq_path in target_paths:
        schema = pq.read_schema(pq_path)
        meta = pq.read_metadata(pq_path)
        total_rows = int(meta.num_rows)
        if total_rows == 0:
            continue
        cols = schema.names
        q_path = _q(pq_path)
        rel_name = pq_path.relative_to(ref_dir).as_posix()

        ts_col = next((c for c in ("timestamp", "timestamp_hour", "timestamp_utc", "date", "event_timestamp") if c in cols), None)
        exprs = ", ".join(f'SUM(CASE WHEN "{c}" IS NULL THEN 1 ELSE 0 END)' for c in cols)
        null_counts = con.execute(f"SELECT {exprs} FROM read_parquet('{q_path}')").fetchone()

        for idx, col in enumerate(cols):
            n_miss = int(null_counts[idx] or 0)
            if n_miss == 0:
                continue
            win_start, win_end = "", ""
            if ts_col and col != ts_col:
                mn, mx = con.execute(
                    f'SELECT CAST(MIN("{ts_col}") AS VARCHAR), CAST(MAX("{ts_col}") AS VARCHAR) '
                    f"FROM read_parquet('{q_path}') WHERE \"{col}\" IS NULL"
                ).fetchone()
                win_start, win_end = str(mn or "")[:32], str(mx or "")[:32]
            findings.append(
                {
                    "layer": layer,
                    "table_name": rel_name,
                    "column_name": col,
                    "signal_type": "sql_null",
                    "missing_count": n_miss,
                    "total_rows": total_rows,
                    "missing_pct": round(100.0 * n_miss / total_rows, 4),
                    "window_start": win_start,
                    "window_end": win_end,
                }
            )

        # Special zero-voltage outage signal on CEEW smart meter intervals (never silent-impute!)
        if "avg_voltage_v" in cols and "ceew_smart_meter_interval" in rel_name:
            zero_v, mn, mx = con.execute(
                f"SELECT COUNT(*), CAST(MIN(timestamp) AS VARCHAR), CAST(MAX(timestamp) AS VARCHAR) "
                f"FROM read_parquet('{q_path}') WHERE avg_voltage_v = 0"
            ).fetchone()
            zv = int(zero_v or 0)
            if zv > 0:
                findings.append(
                    {
                        "layer": layer,
                        "table_name": rel_name,
                        "column_name": "avg_voltage_v==0",
                        "signal_type": "zero_voltage_power_cut",
                        "missing_count": zv,
                        "total_rows": total_rows,
                        "missing_pct": round(100.0 * zv / total_rows, 4),
                        "window_start": str(mn or "")[:32],
                        "window_end": str(mx or "")[:32],
                    }
                )

    return findings
