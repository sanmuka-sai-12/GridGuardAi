"""Target distribution, validity, missingness, and semantic caveat audit for ModelReady tasks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def audit_task_target(
    con: duckdb.DuckDBPyConnection,
    task_meta: dict[str, Any],
    task_dir: Path,
) -> dict[str, Any]:
    """Audit target variable across train/val/test splits."""
    tgt = str(task_meta["target_column"])
    task_type = str(task_meta.get("task_type", "regression"))
    split_stats: dict[str, dict[str, Any]] = {}
    null_targets = 0
    neg_targets = 0

    for split in ("train", "val", "test"):
        pq_path = task_dir / f"{split}.parquet"
        qp = _q(pq_path)
        n, nulls, mn, mean_v, mx = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN "{tgt}" IS NULL THEN 1 ELSE 0 END),
                   MIN(TRY_CAST("{tgt}" AS DOUBLE)),
                   AVG(TRY_CAST("{tgt}" AS DOUBLE)),
                   MAX(TRY_CAST("{tgt}" AS DOUBLE))
            FROM read_parquet('{qp}')
            """
        ).fetchone()
        nulls = int(nulls or 0)
        null_targets += nulls
        if mn is not None and float(mn) < 0:
            neg_targets += 1
        split_stats[split] = {
            "rows": int(n or 0),
            "nulls": nulls,
            "min": round(float(mn), 4) if mn is not None else None,
            "mean": round(float(mean_v), 4) if mean_v is not None else None,
            "max": round(float(mx), 4) if mx is not None else None,
        }

    warnings: list[str] = []
    if task_meta.get("has_confirmed_fault_labels") is False:
        warnings.append("Target is statistical_outlier_only (has_confirmed_fault_labels=False; 0 hardware faults)")
    if task_meta.get("weather_proxy_metadata", {}).get("is_proxy_weather"):
        warnings.append("National target paired with single-cell weather proxy (Hyderabad MERRA-2)")
    if task_meta.get("task_name") == "solar_forecasting":
        warnings.append("Upstream SOL-001 finding: nighttime residual solar > 0 present in Gold observations")

    return {
        "target_column": tgt,
        "task_type": task_type,
        "total_target_nulls": null_targets,
        "negative_target_splits": neg_targets,
        "split_distributions": split_stats,
        "semantic_warnings": warnings,
    }
