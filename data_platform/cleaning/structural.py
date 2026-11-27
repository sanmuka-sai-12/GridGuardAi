"""Stage 6 — Structural cleaning (column names, renames, blank & repeated headers, sentinels)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def apply_structural_cleaning(
    df: pd.DataFrame,
    rules: dict[str, Any],
    is_simbench: bool = False,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Apply Stage 6 structural cleaning rules without mutating raw files."""
    stats = {
        "renamed_columns": 0,
        "dropped_empty_unnamed_columns": 0,
        "removed_blank_rows": 0,
        "removed_repeated_header_rows": 0,
        "sentinels_normalized": 0,
        "values_clamped": 0,
    }
    out = df.copy()

    # 1. Trim column names
    if rules.get("trim_column_names", True):
        out.columns = [str(c).strip() for c in out.columns]

    # 2. Source-specific column renames (e.g. battery '9' -> 'TIME')
    renames: dict[str, str] = dict(rules.get("column_renames", {}))
    applied_renames: dict[str, str] = {}
    for old_col, new_col in renames.items():
        if old_col in out.columns and new_col not in out.columns:
            applied_renames[old_col] = new_col
    if applied_renames:
        out = out.rename(columns=applied_renames)
        stats["renamed_columns"] = len(applied_renames)

    # 3. Trim string values
    if rules.get("trim_string_values", True):
        for col in out.columns:
            out[col] = out[col].astype(str).str.strip()

    # 4. Normalize sentinel strings to empty/NaN (preserving 'NULL' for SimBench if configured)
    sentinels = {str(s) for s in rules.get("sentinel_values", ["", "NULL", "null", "None"])}
    preserve_null = bool(rules.get("preserve_null_literals", False)) and is_simbench
    for col in out.columns:
        s = out[col].astype(str)
        if preserve_null:
            mask = s.isin(["", "nan", "NaN"])
        else:
            mask = s.isin(sentinels | {"nan", "NaN"})
        if mask.any():
            non_blank_sentinels = mask & ~s.isin(["", "nan", "NaN"])
            stats["sentinels_normalized"] += int(non_blank_sentinels.sum())
            out[col] = s.where(~mask, np.nan)

    # 5. Drop completely empty Unnamed or __empty_col columns ONLY if 100% null
    if rules.get("drop_empty_unnamed_columns", False):
        drop_cols = [
            col
            for col in out.columns
            if (col.startswith("Unnamed:") or col.startswith("__empty_col_")) and out[col].isna().all()
        ]
        if drop_cols:
            out = out.drop(columns=drop_cols)
            stats["dropped_empty_unnamed_columns"] = len(drop_cols)

    # 6. Remove completely blank rows
    if rules.get("remove_blank_rows", True) and len(out) > 0:
        all_blank = out.isna().all(axis=1)
        removed = int(all_blank.sum())
        if removed:
            out = out.loc[~all_blank].copy()
            stats["removed_blank_rows"] = removed

    # 7. Remove repeated header rows embedded inside data (e.g., Timestamp == 'Timestamp')
    if rules.get("remove_repeated_header_rows", True) and len(out) > 0:
        first_col = out.columns[0]
        is_rep = out[first_col].astype(str).str.strip() == str(first_col)
        rep_cnt = int(is_rep.sum())
        if rep_cnt:
            out = out.loc[~is_rep].copy()
            stats["removed_repeated_header_rows"] = rep_cnt

    # 8. Clamp tiny documented numerical noise (e.g. ERA5 nighttime SSRD_min -1.75..0 -> 0.0)
    for col, clamp_cfg in dict(rules.get("clamp_rules", {})).items():
        if col in out.columns:
            min_allowed = float(clamp_cfg["min_allowed"])
            clamp_to = float(clamp_cfg["clamp_to"])
            nums = pd.to_numeric(out[col], errors="coerce")
            clamp_mask = nums.notna() & (nums < clamp_to) & (nums >= min_allowed)
            cnt = int(clamp_mask.sum())
            if cnt:
                out.loc[clamp_mask, col] = str(clamp_to)
                stats["values_clamped"] += cnt

    return out.reset_index(drop=True), stats
