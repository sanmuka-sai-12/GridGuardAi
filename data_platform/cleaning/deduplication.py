"""Stage 8 — Exact and business-key duplicate detection and handling."""

from __future__ import annotations

import pandas as pd


def apply_deduplication(
    df: pd.DataFrame,
    drop_exact_duplicates: bool = True,
    business_key_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Remove confirmed exact duplicates and flag business-key duplicates without blind deletion."""
    if len(df) == 0:
        out = df.copy()
        out["is_business_key_duplicate"] = pd.Series(dtype="bool")
        return out, {"exact_duplicates_removed": 0, "business_key_duplicates_flagged": 0}

    out = df.copy()
    feature_cols = [c for c in out.columns if c not in {"missing_fields_count", "quality_flag", "is_business_key_duplicate"}]
    exact_removed = 0
    if drop_exact_duplicates and feature_cols:
        dup_mask = out.duplicated(subset=feature_cols, keep="first")
        exact_removed = int(dup_mask.sum())
        if exact_removed:
            out = out.loc[~dup_mask].copy()

    bk_flagged = 0
    valid_bk = [c for c in (business_key_columns or []) if c in out.columns]
    if valid_bk:
        bk_dup = out.duplicated(subset=valid_bk, keep=False)
        bk_flagged = int(bk_dup.sum())
        out["is_business_key_duplicate"] = bk_dup
    else:
        out["is_business_key_duplicate"] = False

    return out.reset_index(drop=True), {
        "exact_duplicates_removed": exact_removed,
        "business_key_duplicates_flagged": bk_flagged,
    }
