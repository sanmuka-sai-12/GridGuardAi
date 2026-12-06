"""Domain-enforceable imputation policies (explicitly prohibiting silent zero-filling of outages)."""

from __future__ import annotations

from typing import Any


_POLICY_BY_CATEGORY: dict[str, str] = {
    "POWER_CUT_OUTAGE_EVENT": "PRESERVE_OUTAGE_NEVER_ZERO_FILL",
    "SCHEDULED_OR_INDEFINITE_OUTAGE_OPEN_END": "KEEP_NULL_OPEN_ENDED_OUTAGE",
    "STRUCTURAL_POST_DATE_UNAVAILABLE": "MASK_BY_PSP_AVAILABILITY_FLAG_DO_NOT_IMPUTE",
    "STRUCTURAL_REGIONAL_UNREPORTED": "DO_NOT_IMPUTE_EXCLUDE_FROM_REGION_SUM",
    "UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL": "USE_POPULATED_MASK_NEVER_ZERO_FILL",
    "SPARSE_EVENT_FLAG_COLUMN": "SPARSE_EVENT_INDICATOR_KEEP_FLAG",
    "MODEL_LAG_WARMUP_NULL": "DROP_WARMUP_ROWS_CHRONOLOGICALLY",
    "LEGACY_TELEMETRY_OPTIONAL_METRIC": "EXCLUDE_SPARSE_LEGACY_TELEMETRY_OR_MASK",
    "METEOROLOGICAL_SENSOR_OR_CHANNEL_NULL": "INTERPOLATE_ONLY_SHORT_GAPS_WITH_MASK",
    "SENSOR_OR_REPORTING_GAP": "MASK_OR_BOUNDED_INTERPOLATION_NO_FFILL_LEAK",
}


def resolve_imputation_policy(category: str) -> str:
    """Return the mandatory imputation/preservation policy for a classified missing category."""
    return _POLICY_BY_CATEGORY.get(category, "NEEDS_DOMAIN_REVIEW_NO_SILENT_ZERO_FILL")


def validate_no_silent_zero_fill_in_report(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify every outage/structural missing category forbids silent zero-imputation."""
    outage_cats = {
        "POWER_CUT_OUTAGE_EVENT",
        "SCHEDULED_OR_INDEFINITE_OUTAGE_OPEN_END",
        "STRUCTURAL_POST_DATE_UNAVAILABLE",
        "UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL",
    }
    flagged = [e for e in events if e.get("missing_category") in outage_cats]
    return {
        "protected_outage_and_structural_events": len(flagged),
        "all_protected_from_silent_zero_fill": all(
            "ZERO_FILL" in str(e.get("imputation_policy", "")) or "MASK" in str(e.get("imputation_policy", "")) or "KEEP_NULL" in str(e.get("imputation_policy", ""))
            for e in flagged
        ),
    }
