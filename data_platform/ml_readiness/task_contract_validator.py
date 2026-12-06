"""End-to-end 8-Task ModelReady Contract Validator and Leakage Audit Report Generator (Improvement 6)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig
from data_platform.ml_readiness.feature_audit import audit_task_features
from data_platform.ml_readiness.leakage_detector import detect_task_leakage
from data_platform.ml_readiness.target_audit import audit_task_target
from data_platform.ml_readiness.timestamp_audit import audit_task_timestamps_and_lags


def run_model_ready_audit(
    cfg: PipelineConfig,
    *,
    reference_version: str = "v5.1",
    report_dir: Path | None = None,
) -> dict[str, Any]:
    """Audit all 8 ModelReady tasks for schema hygiene, target validity, lag causality, and leakage."""
    project_root = cfg.project_root
    ref_dir = project_root / "data" / "versions" / reference_version
    out_dir = report_dir or (project_root / "reports" / "release_a")
    contracts_dir = out_dir / "contracts"
    contracts_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    mr_report_path = ref_dir / "quality_reports" / "model_ready_report.json"
    mr_report = json.loads(mr_report_path.read_text(encoding="utf-8"))

    con = duckdb.connect()
    task_results: list[dict[str, Any]] = []
    try:
        for task_meta in mr_report.get("tasks", []):
            t_name = str(task_meta["task_name"])
            t_dir = ref_dir / "model_ready" / t_name
            features = [str(c) for c in task_meta.get("feature_columns", [])]
            tgt = str(task_meta["target_column"])

            feat_res = audit_task_features(con, t_dir / "train.parquet", features, tgt)
            tgt_res = audit_task_target(con, task_meta, t_dir)
            temp_res = audit_task_timestamps_and_lags(con, task_meta, t_dir)
            leak_res = detect_task_leakage(task_meta, feat_res, tgt_res, temp_res)

            contract = {
                "generated_at": now_iso,
                "reference_version": reference_version,
                "task_name": t_name,
                "task_type": task_meta.get("task_type"),
                "prediction_horizon": task_meta.get("prediction_horizon"),
                "prediction_issue_time": task_meta.get("prediction_issue_time"),
                "target_time": task_meta.get("target_time"),
                "source_feature_file": task_meta.get("source_feature_file"),
                "target_column": tgt,
                "timestamp_column": task_meta.get("timestamp_column"),
                "feature_columns": features,
                "removed_leakage_columns": task_meta.get("removed_leakage_columns", []),
                "feature_audit": feat_res,
                "target_audit": tgt_res,
                "temporal_and_lag_audit": temp_res,
                "leakage_audit": leak_res,
            }
            (contracts_dir / f"{t_name}.json").write_text(json.dumps(contract, indent=2), encoding="utf-8")
            task_results.append(contract)
    finally:
        con.close()

    clean_n = sum(1 for t in task_results if t["leakage_audit"]["verdict"] == "PASS_CLEAN")
    warn_n = sum(1 for t in task_results if t["leakage_audit"]["verdict"] == "PASS_WITH_CAVEATS")
    fail_n = sum(1 for t in task_results if t["leakage_audit"]["verdict"] == "FAIL_LEAKAGE_DETECTED")
    overall = "FAIL" if fail_n > 0 else ("WARNING" if warn_n > 0 else "PASS")

    summary = {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "overall_status": overall,
        "tasks_audited": len(task_results),
        "verdict_counts": {"PASS_CLEAN": clean_n, "PASS_WITH_CAVEATS": warn_n, "FAIL_LEAKAGE_DETECTED": fail_n},
        "contracts_dir": str(contracts_dir),
        "tasks": [
            {
                "task_name": t["task_name"],
                "prediction_horizon": t["prediction_horizon"],
                "target_column": t["target_column"],
                "predictors": t["feature_audit"]["predictor_count"],
                "train_rows": t["feature_audit"]["train_rows"],
                "chronological_or_group_ok": bool(
                    t["temporal_and_lag_audit"].get("chronological_split_ok")
                    and t["temporal_and_lag_audit"].get("group_exclusivity_ok", True)
                ),
                "lag_causality_ok": bool(t["temporal_and_lag_audit"].get("lag_causality_verified")),
                "verdict": t["leakage_audit"]["verdict"],
                "findings": t["leakage_audit"]["findings"],
            }
            for t in task_results
        ],
    }

    (out_dir / "model_ready_leakage_audit_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    md_lines = [
        "# 8-Task ModelReady Feature, Target & Leakage Audit Report (Improvement 6)",
        "",
        f"- **Generated:** `{now_iso}`",
        f"- **Reference Version:** `{reference_version}`",
        f"- **Overall Status:** **{overall}** (`PASS_CLEAN={clean_n}`, `PASS_WITH_CAVEATS={warn_n}`, `FAIL_LEAKAGE_DETECTED={fail_n}`)",
        "",
        "| Task Name | Horizon | Target | Predictors | Chronology/Group | Lag-1h Causal | Verdict | Key Finding |",
        "| :--- | :--- | :--- | ---: | :---: | :---: | :--- | :--- |",
    ]
    for t in summary["tasks"]:
        key_msg = "; ".join(f"[{f['severity']}] {f['type']}" for f in t["findings"]) or "No leakage or caveats"
        md_lines.append(
            f"| `{t['task_name']}` | `{t['prediction_horizon']}` | `{t['target_column']}` | {t['predictors']} | "
            f"{'PASS' if t['chronological_or_group_ok'] else 'FAIL'} | {'PASS' if t['lag_causality_ok'] else 'FAIL'} | "
            f"**{t['verdict']}** | {key_msg} |"
        )
    (out_dir / "model_ready_leakage_audit_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return summary
