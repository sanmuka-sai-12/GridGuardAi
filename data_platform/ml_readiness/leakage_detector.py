"""Temporal, proxy-index, contemporaneous-target, and semantic leakage detector."""

from __future__ import annotations

from typing import Any


_BANNED_COLUMN_TOKENS: tuple[str, ...] = (
    "future",
    "lead_",
    "_t_plus_",
    "initial_capacity",
    "is_statistical_anomaly",
    "is_confirmed_fault",
    "quality_flag",
    "outlier_flag",
    "capacity_ah",
)

_PROTOCOL_INDEX_LEAK_COLS: set[str] = {
    "mat_step_index",
    "event_order_type",
    "event_order_chronological",
}


def detect_task_leakage(
    task_meta: dict[str, Any],
    feature_audit: dict[str, Any],
    target_audit: dict[str, Any],
    temporal_audit: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate all leakage vectors and classify task readiness honestly."""
    task_name = str(task_meta["task_name"])
    features = [str(c) for c in task_meta.get("feature_columns", [])]
    horizon = str(task_meta.get("prediction_horizon", ""))

    banned_present = [c for c in features if any(tok in c.lower() for tok in _BANNED_COLUMN_TOKENS)]
    protocol_index_cols = [c for c in features if c in _PROTOCOL_INDEX_LEAK_COLS]

    findings: list[dict[str, str]] = []
    if banned_present:
        findings.append(
            {
                "severity": "FAIL",
                "type": "BANNED_LEAKAGE_COLUMN",
                "detail": f"Forbidden columns present in predictors: {banned_present}",
            }
        )
    if not temporal_audit.get("chronological_split_ok", True):
        findings.append(
            {
                "severity": "FAIL",
                "type": "SPLIT_CHRONOLOGY_OVERLAP",
                "detail": "Train/val/test timestamps overlap or violate strict ordering.",
            }
        )
    if not temporal_audit.get("group_exclusivity_ok", True):
        findings.append(
            {
                "severity": "FAIL",
                "type": "GROUP_LEAKAGE",
                "detail": f"Shared entity groups across splits: {temporal_audit.get('group_overlap')}",
            }
        )
    if not temporal_audit.get("lag_causality_verified", True):
        findings.append(
            {
                "severity": "FAIL",
                "type": "LAG_NON_CAUSAL",
                "detail": "lag_1h predictor failed exact y(t - 1h) causality verification.",
            }
        )
    if protocol_index_cols:
        findings.append(
            {
                "severity": "FAIL",
                "type": "PROTOCOL_INDEX_PROXY_LEAKAGE",
                "detail": (
                    f"Cumulative lab protocol counters {protocol_index_cols} remain in predictors with "
                    f"high target correlation {feature_audit.get('high_target_corr_ge_0_95')}; predicts test progress rather than pure physics."
                ),
            }
        )
    if task_name == "anomaly_detection" and task_meta.get("has_confirmed_fault_labels") is False:
        findings.append(
            {
                "severity": "WARNING",
                "type": "SYNTHETIC_OUTLIER_LABEL_NO_CONFIRMED_FAULTS",
                "detail": "Current-step predictors detect synthetic statistical outliers only (0 physical hardware fault labels).",
            }
        )
    for w in target_audit.get("semantic_warnings", []):
        if "statistical_outlier_only" not in w:
            findings.append({"severity": "WARNING", "type": "DOCUMENTED_PROXY_OR_UPSTREAM_CAVEAT", "detail": w})

    # Same-step weather leakage check for forecasting tasks
    if "ahead" in horizon:
        unlagged_wx = [
            c
            for c in features
            if any(k in c.lower() for k in ("temp", "irradiance", "ghi", "wind_speed", "humidity"))
            and "_lag_" not in c.lower()
            and "_rolling_" not in c.lower()
        ]
        if unlagged_wx:
            findings.append(
                {
                    "severity": "FAIL",
                    "type": "FUTURE_WEATHER_OR_EXOGENOUS_LEAK",
                    "detail": f"Forecasting task has unlagged contemporaneous exogenous columns: {unlagged_wx}",
                }
            )

    has_fail = any(f["severity"] == "FAIL" for f in findings)
    has_warn = any(f["severity"] == "WARNING" for f in findings)
    verdict = "FAIL_LEAKAGE_DETECTED" if has_fail else ("PASS_WITH_CAVEATS" if has_warn else "PASS_CLEAN")

    return {
        "task_name": task_name,
        "verdict": verdict,
        "findings_count": len(findings),
        "fail_count": sum(1 for f in findings if f["severity"] == "FAIL"),
        "warning_count": sum(1 for f in findings if f["severity"] == "WARNING"),
        "findings": findings,
    }
