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
    assert by_id["demand_state_sum_vs_total"]["metrics"]["entity_coverage_pct"] == 100.0
    assert by_id["demand_state_sum_vs_total"]["metrics"]["mean_rel_diff_pct"] == 0.0
    assert by_id["simbench_load_profile_mapping"]["status"] == "failed"


def test_demand_state_sum_reports_coverage_and_flags_large_discrepancy(tmp_path: Path) -> None:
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

    dem_dir = tmp_path / "data" / "silver" / "india" / "demand"
    dem_dir.mkdir(parents=True)
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({
            "date": ["2024-01-01", "2024-01-01", "2024-01-02"],
            "state_a": [100.0, 100.0, 100.0],
            "state_b": [50.0, None, 50.0],
            "total": [200.0, 200.0, 250.0],
            "total_mwh": [200000.0, 200000.0, 250000.0],
        }), preserve_index=False),
        dem_dir / "daily_demand.parquet",
    )
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({"date": ["2024-01-01", "2024-01-02"], "total": [10000.0, 12000.0]}), preserve_index=False),
        dem_dir / "daily_peak.parquet",
    )

    summary = run_milestone8(project_root=tmp_path)
    chk = {c["check_id"]: c for c in summary["checks"]}["demand_state_sum_vs_total"]
    assert chk["status"] == "uncertain"
    assert chk["metrics"]["duplicate_date_rows"] == 1
    assert chk["metrics"]["missing_entity_cells"] == 1
    assert chk["metrics"]["mean_rel_diff_pct"] > 1.0


def test_nldc_solar_reconciliation_separates_nighttime_negative_vs_positive_mismatch(tmp_path: Path) -> None:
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

    gen_dir = tmp_path / "data" / "silver" / "india" / "generation"
    gen_dir.mkdir(parents=True)

    # Case 1: Only nighttime SCADA negative offset vs clipped Solar -> should pass after clipping
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({
            "timestamp": pd.to_datetime(["2024-01-01 00:00:00", "2024-01-01 12:00:00"]),
            "solar_nldc_mw": [-120.0, 20000.0],
            "solar_mw": [0.0, 20000.0],
        }), preserve_index=False),
        gen_dir / "nldc_generation_hourly.parquet",
    )
    rep_ok = run_milestone8(project_root=tmp_path)
    s_ok = {c["check_id"]: c for c in rep_ok["checks"]}["nldc_solar_vs_all_ind_solar"]
    assert s_ok["status"] == "passed"
    assert s_ok["metrics"]["negative_solar_nldc_rows"] == 1
    assert s_ok["metrics"]["clipped_rows_diff_gt_50mw"] == 0

    # Case 2: Genuine positive daytime mismatch > 50 MW -> must still flag uncertain
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame({
            "timestamp": pd.to_datetime(["2024-01-01 00:00:00", "2024-01-01 12:00:00"]),
            "solar_nldc_mw": [-120.0, 20000.0],
            "solar_mw": [0.0, 20500.0],
        }), preserve_index=False),
        gen_dir / "nldc_generation_hourly.parquet",
    )
    rep_bad = run_milestone8(project_root=tmp_path)
    s_bad = {c["check_id"]: c for c in rep_bad["checks"]}["nldc_solar_vs_all_ind_solar"]
    assert s_bad["status"] == "uncertain"
    assert s_bad["metrics"]["clipped_rows_diff_gt_50mw"] == 1
