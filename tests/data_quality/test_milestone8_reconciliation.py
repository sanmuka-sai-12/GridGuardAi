"""Tests for Milestone 8 cross-dataset & SimBench reconciliation."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.reconciliation.reconciler import run_milestone8


def test_reconciliation_checks_pass_and_detect_broken_profile(tmp_path: Path) -> None:
    (tmp_path / "config" / "sources").mkdir(parents=True)
    (tmp_path / "config" / "sources" / "dataset_classification.yaml").write_text("rules: []\n", encoding="utf-8")
    cfg = {
        "project": {"name": "GridGuardTest", "version": "0.1.0"},
        "paths": {
            "source_roots": ["data/raw"],
            "silver_dir": "data/silver",
            "reconciliation_report_json": "data/quality_reports/reconciliation_report.json",
            "reconciliation_summary_md": "data/quality_reports/reconciliation_summary.md",
            "reconciliation_log": "logs/reconciliation.log",
        },
        "platform_directories": ["data/silver", "data/quality_reports", "logs"],
        "discovery": {"classification_config": "config/sources/dataset_classification.yaml"},
    }
    (tmp_path / "config" / "pipeline.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    # Silver demand & peak
    dem_dir = tmp_path / "data" / "silver" / "india" / "demand"
    dem_dir.mkdir(parents=True)
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({"date": ["2024-01-01"], "telangana": [200.0], "total": [200.0], "total_mwh": [200000.0]}), preserve_index=False),
        dem_dir / "daily_demand.parquet",
    )
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({"date": ["2024-01-01"], "telangana": [10000.0], "total": [10000.0]}), preserve_index=False),
        dem_dir / "daily_peak.parquet",
    )

    # Silver SimBench with 1 missing profile column
    sb_dir = tmp_path / "data" / "silver" / "simbench"
    prof_dir = sb_dir / "profiles"
    prof_dir.mkdir(parents=True)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"id": ["B1"]}), preserve_index=False), sb_dir / "Node.parquet")
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({"id": ["L1", "L2"], "node": ["B1", "B1"], "profile": ["H0-A", "MISSING_PROF"]}), preserve_index=False),
        sb_dir / "Load.parquet",
    )
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({"timestamp": pd.to_datetime(["2016-01-01 00:00"]), "H0-A_pload": [0.1]}), preserve_index=False),
        prof_dir / "LoadProfile.parquet",
    )

    summary = run_milestone8(project_root=tmp_path)
    assert summary["total_checks"] == 4
    assert summary["passed"] == 3
    assert summary["failed"] == 1
    by_id = {c["check_id"]: c for c in summary["checks"]}
    assert by_id["demand_energy_vs_peak_load_factor"]["status"] == "passed"
    assert by_id["demand_state_sum_vs_total"]["status"] == "passed"
    assert by_id["simbench_load_profile_mapping"]["status"] == "failed"
