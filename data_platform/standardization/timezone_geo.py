"""Reusable timezone alignment, geographic compatibility, and Gold key validation utilities."""

from __future__ import annotations

from typing import Any
from pathlib import Path

import duckdb
import pandas as pd

KNOWN_TIMEZONE_OFFSETS_MINUTES: dict[str, int] = {
    "UTC": 0,
    "IST": 330,          # UTC+05:30
    "NASA_LST_78E": 300, # 15-degree longitude band: round(78.4752 / 15) * 60 = UTC+05:00
}


def normalize_timestamp_to_utc(
    series: pd.Series,
    *,
    source_tz: str,
) -> pd.Series:
    """Normalize naive timestamps from a verified ``source_tz`` into UTC without rounding."""
    if source_tz not in KNOWN_TIMEZONE_OFFSETS_MINUTES:
        raise ValueError(f"Unverified or unknown source timezone: {source_tz!r}")
    ts = pd.to_datetime(series, errors="coerce")
    offset_min = KNOWN_TIMEZONE_OFFSETS_MINUTES[source_tz]
    utc_naive = ts - pd.Timedelta(minutes=offset_min)
    return utc_naive.dt.tz_localize("UTC")


def align_intervals_backward_asof(
    left_df: pd.DataFrame,
    right_df: pd.DataFrame,
    *,
    left_ts: str,
    right_ts: str,
    tolerance_seconds: int = 3600,
) -> pd.DataFrame:
    """Causally align ``right_df`` onto ``left_df`` using backward as-of join (no future leakage)."""
    l_sorted = left_df.sort_values(left_ts).reset_index(drop=True)
    r_sorted = right_df.sort_values(right_ts).reset_index(drop=True)
    return pd.merge_asof(
        l_sorted,
        r_sorted,
        left_on=left_ts,
        right_on=right_ts,
        direction="backward",
        tolerance=pd.Timedelta(seconds=tolerance_seconds),
    )


def validate_geographic_join(left_scope: str, right_scope: str) -> dict[str, Any]:
    """Classify geographic compatibility between two joined datasets."""
    if left_scope == right_scope:
        return {"compatible": True, "is_proxy": False, "status": "passed", "warning": None}
    if ("All_India" in left_scope and "Hyderabad" in right_scope) or (
        "All_India" in right_scope and "Hyderabad" in left_scope
    ):
        return {
            "compatible": False,
            "is_proxy": True,
            "status": "warning",
            "warning": (
                f"Geographic proxy join: {left_scope} joined with {right_scope}. "
                "Single-city weather does not represent nationwide conditions."
            ),
        }
    return {
        "compatible": False,
        "is_proxy": True,
        "status": "warning",
        "warning": f"Cross-geography join between {left_scope} and {right_scope}.",
    }


def validate_gold_table_keys(
    con: duckdb.DuckDBPyConnection,
    path: Path,
    pk_cols: list[str],
    required_cols: list[str],
) -> dict[str, Any]:
    """Validate Gold table primary-key uniqueness, non-null PKs, and required columns."""
    if not path.exists():
        return {"exists": False, "status": "unverified", "row_count": 0}
    escaped = str(path).replace("\\", "/").replace("'", "''")
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{escaped}')").fetchall()]
    missing_cols = [c for c in required_cols if c not in cols]
    missing_pk = [c for c in pk_cols if c not in cols]
    row_count = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{escaped}')").fetchone()[0])

    if missing_pk:
        return {
            "exists": True,
            "status": "failed",
            "row_count": row_count,
            "missing_required_cols": missing_cols,
            "missing_pk_cols": missing_pk,
            "duplicate_pk_count": None,
            "null_pk_count": None,
        }

    null_cond = " OR ".join(f'"{c}" IS NULL' for c in pk_cols)
    null_pks = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{escaped}') WHERE {null_cond}").fetchone()[0])
    pk_expr = ", ".join(f'"{c}"' for c in pk_cols)
    dup_pks = int(
        con.execute(
            f"SELECT COALESCE(SUM(cnt - 1), 0) FROM (SELECT COUNT(*) AS cnt FROM read_parquet('{escaped}') GROUP BY {pk_expr} HAVING COUNT(*) > 1)"
        ).fetchone()[0]
    )
    status = "passed" if (not missing_cols and null_pks == 0 and dup_pks == 0) else "failed"
    return {
        "exists": True,
        "status": status,
        "row_count": row_count,
        "missing_required_cols": missing_cols,
        "missing_pk_cols": [],
        "duplicate_pk_count": dup_pks,
        "null_pk_count": null_pks,
    }
