"""Release A tests for Missing-Data Intelligence (Imp 4) and Cross-Layer Reconciliation (Imp 5)."""

from __future__ import annotations

from pathlib import Path

from data_platform.config import load_pipeline_config
from data_platform.quality.missing_data import run_missing_data_intelligence
from data_platform.quality.missing_data.imputation_policy import resolve_imputation_policy
from data_platform.quality.missing_data.missing_classifier import classify_missing_finding
from data_platform.reconciliation.reconciliation_engine import run_cross_layer_reconciliation


def test_missing_classifier_never_zero_fills_outages() -> None:
    cat = classify_missing_finding(
        {
            "table_name": "silver/india/smart_meter/ceew_smart_meter_interval.parquet",
            "column_name": "avg_voltage_v==0",
            "signal_type": "zero_voltage_power_cut",
        }
    )
    assert cat == "POWER_CUT_OUTAGE_EVENT"
    policy = resolve_imputation_policy(cat)
    assert "NEVER_ZERO_FILL" in policy


def test_v51_missing_data_and_reconciliation_reports(tmp_path: Path) -> None:
    cfg = load_pipeline_config(dataset_version="v5.2")

    mis = run_missing_data_intelligence(cfg, reference_version="v5.1", report_dir=tmp_path, sync_postgres=False)
    assert mis["status"] == "PASS"
    assert mis["policy_audit"]["all_protected_from_silent_zero_fill"] is True
    assert mis["total_missing_signals"] > 100

    rec = run_cross_layer_reconciliation(cfg, reference_version="v5.1", report_dir=tmp_path)
    assert rec["overall_status"] == "PASS"
    assert rec["counts"]["FAIL"] == 0
    assert rec["total_checks"] == 33
