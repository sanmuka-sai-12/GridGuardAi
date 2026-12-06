"""Release A tests for Improvement 6: 8-Task ModelReady Feature, Target & Leakage Audit."""

from __future__ import annotations

from pathlib import Path

from data_platform.config import load_pipeline_config
from data_platform.ml_readiness import run_model_ready_audit
from data_platform.ml_readiness.leakage_detector import detect_task_leakage


def test_leakage_detector_blocks_future_weather_and_split_overlap() -> None:
    res = detect_task_leakage(
        task_meta={
            "task_name": "synthetic_forecast",
            "prediction_horizon": "1h_ahead",
            "feature_columns": ["temperature_2m_c", "future_demand_mw"],
        },
        feature_audit={"high_target_corr_ge_0_95": []},
        target_audit={"semantic_warnings": []},
        temporal_audit={"chronological_split_ok": False, "group_exclusivity_ok": True, "lag_causality_verified": False},
    )
    assert res["verdict"] == "FAIL_LEAKAGE_DETECTED"
    types = {f["type"] for f in res["findings"]}
    assert "BANNED_LEAKAGE_COLUMN" in types
    assert "SPLIT_CHRONOLOGY_OVERLAP" in types
    assert "LAG_NON_CAUSAL" in types
    assert "FUTURE_WEATHER_OR_EXOGENOUS_LEAK" in types


def test_v51_all_8_model_ready_tasks_audited(tmp_path: Path) -> None:
    cfg = load_pipeline_config(dataset_version="v5.2")
    res = run_model_ready_audit(cfg, reference_version="v5.1", report_dir=tmp_path)

    assert res["tasks_audited"] == 8
    by_task = {t["task_name"]: t for t in res["tasks"]}
    assert by_task["grid_sentinel_demand_forecasting"]["verdict"] == "PASS_CLEAN"
    assert by_task["godishala_feeder_substation_forecasting"]["verdict"] == "PASS_CLEAN"
    assert by_task["anomaly_detection"]["verdict"] == "PASS_WITH_CAVEATS"
    assert by_task["solar_forecasting"]["verdict"] == "PASS_WITH_CAVEATS"
    assert by_task["nasa_battery_soh_cell_grouped"]["verdict"] == "FAIL_LEAKAGE_DETECTED"
    assert by_task["nasa_battery_soh_cell_grouped"]["findings"][0]["type"] == "PROTOCOL_INDEX_PROXY_LEAKAGE"
    assert (tmp_path / "contracts" / "grid_sentinel_demand_forecasting.json").exists()
