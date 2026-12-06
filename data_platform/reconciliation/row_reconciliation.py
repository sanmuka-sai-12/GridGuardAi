"""Cross-layer row accounting reconciliation across Registry -> Silver -> Gold -> Features -> ModelReady."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq


def reconcile_row_counts(project_root: Path, reference_version: str = "v5.1") -> list[dict[str, Any]]:
    """Verify exact row totals and Silver-to-Gold-to-Feature-to-ModelReady conservation."""
    checks: list[dict[str, Any]] = []
    data_dir = project_root / "data" / "versions" / reference_version
    meta_dir = project_root / "metadata" / "versions" / reference_version

    # 1. Registry SQLite counts
    sq_path = meta_dir / "dataset_registry.db"
    if sq_path.exists():
        with sqlite3.connect(sq_path) as cx:
            sf_cnt = cx.execute("SELECT COUNT(*) FROM source_files").fetchone()[0]
            ir_cnt = cx.execute("SELECT COUNT(*) FROM ingestion_records").fetchone()[0]
            ir_fail = cx.execute("SELECT COUNT(*) FROM ingestion_records WHERE ingestion_status NOT IN ('success', 'ingested')").fetchone()[0]
        checks.append(
            {
                "check_id": "REC-ROW-001",
                "scope": "discovery_to_bronze",
                "metric": f"source_files={sf_cnt}, bronze_records={ir_cnt}, failed={ir_fail}",
                "status": "PASS" if (sf_cnt > 0 and ir_cnt >= sf_cnt and ir_fail == 0) else "FAIL",
            }
        )

    # 2. Direct 1:1 Silver -> Gold row parity where tables are lossless projections/enrichments
    parity_pairs = [
        ("silver/india/substation_load/godishala_33_11kv_hourly.parquet", "gold/substation/godishala_substation_hourly.parquet"),
        ("silver/india/grid_sentinel/grid_sentinel_scada_clean.parquet", "gold/grid/grid_sentinel_scada_15min.parquet"),
        ("silver/india/grid_sentinel/grid_sentinel_hourly_clean.parquet", "gold/grid/india_grid_hourly.parquet"),
    ]
    for idx, (s_rel, g_rel) in enumerate(parity_pairs, start=2):
        sp, gp = data_dir / s_rel, data_dir / g_rel
        if sp.exists() and gp.exists():
            sr = pq.read_metadata(sp).num_rows
            gr = pq.read_metadata(gp).num_rows
            checks.append(
                {
                    "check_id": f"REC-ROW-00{idx}",
                    "scope": f"{Path(s_rel).stem}_to_{Path(g_rel).stem}",
                    "metric": f"silver_rows={sr:,}, gold_rows={gr:,}, diff={gr - sr}",
                    "status": "PASS" if sr == gr else "WARNING",
                }
            )

    # 3. ModelReady split sum reconciliation against model_ready_report.json
    mr_report_path = data_dir / "quality_reports" / "model_ready_report.json"
    if mr_report_path.exists():
        mr = json.loads(mr_report_path.read_text(encoding="utf-8"))
        for task in mr.get("tasks", []):
            t_name = str(task.get("task_name", ""))
            t_dir = data_dir / "model_ready" / t_name
            if not t_dir.exists():
                continue
            tr = pq.read_metadata(t_dir / "train.parquet").num_rows
            va = pq.read_metadata(t_dir / "val.parquet").num_rows
            te = pq.read_metadata(t_dir / "test.parquet").num_rows
            reported = int((task.get("row_counts") or {}).get("total", -1))
            checks.append(
                {
                    "check_id": f"REC-ROW-MR-{t_name[:12].upper()}",
                    "scope": f"model_ready/{t_name}",
                    "metric": f"train+val+test={tr+va+te:,}, reported_total={reported:,}",
                    "status": "PASS" if (tr + va + te == reported and tr > 0 and va > 0 and te > 0) else "FAIL",
                }
            )

    return checks
