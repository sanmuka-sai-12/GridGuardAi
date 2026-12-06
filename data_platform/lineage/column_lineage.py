"""Column-level provenance and derivation classification."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq


def _classify_derivation(col_name: str, targets: set[str]) -> tuple[str, bool]:
    low = col_name.lower()
    if col_name in targets:
        return "target_variable", True
    if "lag_" in low:
        return "temporal_lag_feature", False
    if "rolling_" in low:
        return "rolling_window_feature", False
    if any(k in low for k in ("_sin", "_cos", "hour", "dayofweek", "is_weekend", "month")):
        return "calendar_cyclical_feature", False
    if low in {"feature_available_at", "target_time", "timestamp_utc", "timestamp_ist", "date", "split"}:
        return "temporal_or_split_metadata", False
    return "direct_or_normalized_column", False


def build_column_lineage(
    project_root: Path,
    reference_version: str = "v5.1",
) -> dict[str, Any]:
    """Trace columns across Silver, Feature Store, and ModelReady splits."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_dir = project_root / "metadata" / "versions" / reference_version
    data_dir = project_root / "data" / "versions" / reference_version
    qual_dir = data_dir / "quality_reports"

    silver_lin = json.loads((meta_dir / "silver_lineage.json").read_text(encoding="utf-8"))
    feat_lin = json.loads((meta_dir / "features_lineage.json").read_text(encoding="utf-8"))
    mr_report = json.loads((qual_dir / "model_ready_report.json").read_text(encoding="utf-8"))

    records: list[dict[str, Any]] = []

    # 1. Raw -> Silver column mappings recorded by silver_lineage.json
    for item in silver_lin.get("outputs", []):
        t_name = Path(str(item["silver_path"])).name
        srcs = [Path(str(s)).name for s in item.get("source_files", [])]
        src_str = srcs[0] if srcs else ""
        for target_col, src_col in (item.get("column_lineage") or {}).items():
            records.append(
                {
                    "target_layer": "silver",
                    "target_table": t_name[:160],
                    "target_column": str(target_col)[:160],
                    "upstream_layer": "raw",
                    "upstream_table": src_str[:160],
                    "upstream_column": str(src_col)[:160],
                    "derivation_rule": "silver_normalization",
                    "is_target_variable": False,
                    "recorded_at": now_iso,
                }
            )

    # 2. Gold -> Feature Store columns
    for item in feat_lin.get("feature_datasets", []):
        feat_path = project_root / str(item["feature_path"])
        if not feat_path.exists():
            continue
        t_name = feat_path.name
        srcs = [Path(str(s)).name for s in item.get("sources", [])]
        src_tbl = srcs[0] if srcs else ""
        for col in pq.read_schema(feat_path).names:
            rule, is_tgt = _classify_derivation(col, set())
            records.append(
                {
                    "target_layer": "feature_store",
                    "target_table": t_name[:160],
                    "target_column": col[:160],
                    "upstream_layer": "gold",
                    "upstream_table": src_tbl[:160],
                    "upstream_column": col[:160] if rule == "direct_or_normalized_column" else "derived_from_upstream_series",
                    "derivation_rule": rule,
                    "is_target_variable": is_tgt,
                    "recorded_at": now_iso,
                }
            )

    # 3. Feature Store -> ModelReady tasks
    for task in mr_report.get("tasks", []):
        t_name = str(task.get("task_name", ""))
        src_tbl = Path(str(task.get("source_feature_file") or task.get("source_feature_table") or "")).name
        tgt_col = str(task.get("target_column", ""))
        train_pq = data_dir / "model_ready" / t_name / "train.parquet"
        if not train_pq.exists():
            continue
        for col in pq.read_schema(train_pq).names:
            rule, is_tgt = _classify_derivation(col, {tgt_col})
            records.append(
                {
                    "target_layer": "model_ready",
                    "target_table": t_name[:160],
                    "target_column": col[:160],
                    "upstream_layer": "feature_store",
                    "upstream_table": src_tbl[:160],
                    "upstream_column": col[:160],
                    "derivation_rule": rule,
                    "is_target_variable": is_tgt,
                    "recorded_at": now_iso,
                }
            )

    return {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "total_column_mappings": len(records),
        "records": records,
    }
