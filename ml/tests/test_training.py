"""M11 Tests — Artifact existence, training summaries, and statistical validity."""

from __future__ import annotations

import json


def test_m4_m5_m6_m7_m8_reports_present_and_populated(ml_cfg):
    expected_reports = [
        ml_cfg.reports_dir / "m4_baseline_summary.json",
        ml_cfg.reports_dir / "m5_advanced_summary.json",
        ml_cfg.metrics_dir / "anomaly" / "anomaly_summary.json",
        ml_cfg.metrics_dir / "uncertainty" / "uncertainty_summary.json",
        ml_cfg.metrics_dir / "evaluation" / "m8_evaluation_summary.json",
        ml_cfg.metrics_dir / "research" / "m9_research_summary.json",
        ml_cfg.metadata_dir / "model_registry.json",
    ]
    for p in expected_reports:
        assert p.exists(), f"Missing milestone report/artifact: {p}"
        data = json.loads(p.read_text(encoding="utf-8"))
        assert isinstance(data, dict) and len(data) > 0


def test_registry_covers_all_11_active_tasks(ml_cfg, task_contracts):
    reg = json.loads((ml_cfg.metadata_dir / "model_registry.json").read_text(encoding="utf-8"))
    active = {tid for tid, c in task_contracts.items() if c.readiness_status != "RESEARCH_ONLY"}
    assert active <= set(reg["models"].keys())
    assert "diesel_and_simbench_research_only" not in reg["models"]
