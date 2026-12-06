"""Temporal continuity and calendar gap analyzer for core time-series Gold tables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


_TIME_SERIES_TARGETS: tuple[tuple[str, str, int], ...] = (
    ("gold/demand/india_demand_hourly.parquet", "timestamp_hour", 3600),
    ("gold/grid/grid_sentinel_scada_15min.parquet", "timestamp", 900),
    ("gold/battery/battery_operations.parquet", "timestamp", 60),
    ("gold/substation/godishala_substation_hourly.parquet", "timestamp", 3600),
    ("gold/smart_meter/ceew_hourly.parquet", "timestamp", 3600),
)


def analyze_temporal_gaps(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    """Inspect expected cadence vs realized inter-row intervals across Gold time-series tables."""
    results: list[dict[str, Any]] = []
    for rel_path, ts_col, expected_sec in _TIME_SERIES_TARGETS:
        p = ref_dir / rel_path
        if not p.exists():
            continue
        qp = _q(p)
        row = con.execute(
            f"""
            WITH distinct_ts AS (
                SELECT DISTINCT "{ts_col}" AS ts FROM read_parquet('{qp}') WHERE "{ts_col}" IS NOT NULL
            ),
            diffs AS (
                SELECT EPOCH(ts - LAG(ts) OVER (ORDER BY ts)) AS dt_sec
                FROM distinct_ts
            )
            SELECT COUNT(*),
                   SUM(CASE WHEN dt_sec > {expected_sec * 1.5} THEN 1 ELSE 0 END),
                   MAX(dt_sec)
            FROM diffs
            WHERE dt_sec IS NOT NULL
            """
        ).fetchone()
        intervals, gap_count, max_gap_s = int(row[0] or 0), int(row[1] or 0), float(row[2] or 0.0)
        results.append(
            {
                "table_name": rel_path,
                "timestamp_column": ts_col,
                "expected_cadence_seconds": expected_sec,
                "distinct_intervals": intervals,
                "gap_events_count": gap_count,
                "max_gap_seconds": round(max_gap_s, 1),
                "max_gap_hours": round(max_gap_s / 3600.0, 2),
                "continuity_status": "CONTINUOUS" if gap_count == 0 else "HAS_GAPS",
            }
        )
    return results
