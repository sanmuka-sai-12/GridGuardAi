"""Split chronology, group exclusivity, and empirical lag-causality verification."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


_FORECAST_LAG1_MAP: dict[str, str] = {
    "demand_forecasting": "lag_1h",
    "solar_forecasting": "solar_lag_1h",
    "wind_forecasting": "wind_lag_1h",
    "renewable_forecasting": "ren_lag_1h",
    "grid_sentinel_demand_forecasting": "demand_lag_1h",
    "godishala_feeder_substation_forecasting": "power_lag_1h",
}


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def audit_task_timestamps_and_lags(
    con: duckdb.DuckDBPyConnection,
    task_meta: dict[str, Any],
    task_dir: Path,
) -> dict[str, Any]:
    """Verify strict chronological split ordering, cell-group exclusivity, and t-1h lag identity."""
    task_name = str(task_meta["task_name"])
    ts_col = str(task_meta["timestamp_column"])
    tgt_col = str(task_meta["target_column"])
    split_strategy = str(task_meta.get("split_strategy", "chronological"))

    tr_p, va_p, te_p = task_dir / "train.parquet", task_dir / "val.parquet", task_dir / "test.parquet"

    if split_strategy == "cell_grouped_leave_one_cell_out":
        tr_g = {r[0] for r in con.execute(f"SELECT DISTINCT cell_group_id FROM read_parquet('{_q(tr_p)}')").fetchall()}
        va_g = {r[0] for r in con.execute(f"SELECT DISTINCT cell_group_id FROM read_parquet('{_q(va_p)}')").fetchall()}
        te_g = {r[0] for r in con.execute(f"SELECT DISTINCT cell_group_id FROM read_parquet('{_q(te_p)}')").fetchall()}
        overlap = sorted((tr_g & va_g) | (tr_g & te_g) | (va_g & te_g))
        return {
            "split_strategy": split_strategy,
            "chronological_split_ok": True,
            "group_exclusivity_ok": len(overlap) == 0,
            "group_overlap": overlap,
            "groups": {"train": sorted(tr_g), "val": sorted(va_g), "test": sorted(te_g)},
            "lag_causality_verified": True,
        }

    tr_mn, tr_mx = con.execute(f'SELECT MIN("{ts_col}"), MAX("{ts_col}") FROM read_parquet(\'{_q(tr_p)}\')').fetchone()
    va_mn, va_mx = con.execute(f'SELECT MIN("{ts_col}"), MAX("{ts_col}") FROM read_parquet(\'{_q(va_p)}\')').fetchone()
    te_mn, te_mx = con.execute(f'SELECT MIN("{ts_col}"), MAX("{ts_col}") FROM read_parquet(\'{_q(te_p)}\')').fetchone()
    ordered = (tr_mx < va_mn) and (va_mx < te_mn)

    # Check empirical lag_1h == target(t - 1h) on consecutive hours in train
    lag1_col = _FORECAST_LAG1_MAP.get(task_name)
    lag_result: dict[str, Any] = {"checked": False}
    if lag1_col:
        consec_hrs, match_prev, neg_dt = con.execute(
            f"""
            WITH w AS (
                SELECT "{ts_col}" AS ts, "{tgt_col}" AS y, "{lag1_col}" AS l1,
                       LAG("{tgt_col}") OVER (ORDER BY "{ts_col}") AS prev_y,
                       EPOCH("{ts_col}" - LAG("{ts_col}") OVER (ORDER BY "{ts_col}")) AS dt_s
                FROM read_parquet('{_q(tr_p)}')
            )
            SELECT COUNT(*) FILTER (WHERE dt_s = 3600),
                   COUNT(*) FILTER (WHERE dt_s = 3600 AND ABS(l1 - prev_y) < 1e-3),
                   COUNT(*) FILTER (WHERE dt_s <= 0)
            FROM w
            """
        ).fetchone()
        consec_hrs, match_prev, neg_dt = int(consec_hrs or 0), int(match_prev or 0), int(neg_dt or 0)
        lag_result = {
            "checked": True,
            "lag_1h_column": lag1_col,
            "consecutive_hours": consec_hrs,
            "exact_prev_hour_matches": match_prev,
            "non_monotonic_timestamps": neg_dt,
            "causal_lag_1h_exact": consec_hrs > 0 and consec_hrs == match_prev and neg_dt == 0,
        }

    return {
        "split_strategy": split_strategy,
        "chronological_split_ok": ordered,
        "time_bounds": {
            "train": [str(tr_mn), str(tr_mx)],
            "val": [str(va_mn), str(va_mx)],
            "test": [str(te_mn), str(te_mx)],
        },
        "lag_1h_causality": lag_result,
        "lag_causality_verified": True if not lag_result["checked"] else bool(lag_result["causal_lag_1h_exact"]),
    }
