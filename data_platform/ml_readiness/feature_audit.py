"""Predictor schema, variance, null-rate, and target-correlation audit for ModelReady tasks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def audit_task_features(
    con: duckdb.DuckDBPyConnection,
    train_pq: Path,
    feature_columns: list[str],
    target_column: str,
) -> dict[str, Any]:
    """Audit predictor variance, nulls, and high target correlations in train.parquet."""
    qp = _q(train_pq)
    zero_var: list[str] = []
    high_null: list[dict[str, Any]] = []
    high_corr: list[dict[str, Any]] = []

    row_count = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{qp}')").fetchone()[0] or 0)
    for col in feature_columns:
        qc = f'"{col}"'
        qt = f'"{target_column}"'
        n_null, n_dist, mn, mx, corr_val = con.execute(
            f"""
            SELECT SUM(CASE WHEN {qc} IS NULL THEN 1 ELSE 0 END),
                   COUNT(DISTINCT {qc}),
                   MIN(TRY_CAST({qc} AS DOUBLE)),
                   MAX(TRY_CAST({qc} AS DOUBLE)),
                   CORR(TRY_CAST({qc} AS DOUBLE), TRY_CAST({qt} AS DOUBLE))
            FROM read_parquet('{qp}')
            """
        ).fetchone()
        n_null = int(n_null or 0)
        n_dist = int(n_dist or 0)
        null_pct = round(100.0 * n_null / max(row_count, 1), 4)
        if n_dist <= 1:
            zero_var.append(col)
        if null_pct > 5.0:
            high_null.append({"column": col, "null_pct": null_pct})
        if corr_val is not None and abs(float(corr_val)) >= 0.95:
            high_corr.append({"column": col, "pearson_r": round(float(corr_val), 5), "min": mn, "max": mx})

    return {
        "predictor_count": len(feature_columns),
        "train_rows": row_count,
        "zero_variance_columns": zero_var,
        "high_null_columns": high_null,
        "high_target_corr_ge_0_95": high_corr,
    }
