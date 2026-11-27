"""Stage 7 — Missing-value decision engine (quarantine criticals, preserve & flag optionals)."""

from __future__ import annotations

from typing import Any

import pandas as pd


def apply_missing_value_rules(
    df: pd.DataFrame,
    essential_columns: list[str],
    timestamp_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Quarantine rows missing essential fields or invalid essential timestamps; flag non-critical nulls."""
    if len(df) == 0:
        out = df.copy()
        out["missing_fields_count"] = pd.Series(dtype="int64")
        out["quality_flag"] = pd.Series(dtype="str")
        return out, df.iloc[0:0].copy(), {"quarantined_missing_essential": 0, "rows_with_optional_nulls": 0}

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {}

    for col in essential_columns:
        if col not in df.columns:
            continue
        is_missing = df[col].isna() | (df[col].astype(str).str.strip() == "")
        if is_missing.any():
            quarantine_mask |= is_missing
            for idx in df.index[is_missing]:
                reasons.setdefault(int(idx), []).append(f"missing_essential:{col}")

    for ts_col in timestamp_columns or []:
        if ts_col in essential_columns and ts_col in df.columns:
            s = df[ts_col].astype(str).str.strip()
            non_empty = df[ts_col].notna() & (s != "")
            parsed = pd.to_datetime(s.where(non_empty, None), format="mixed", errors="coerce")
            nums = pd.to_numeric(s, errors="coerce")
            valid_serial = nums.notna() & (nums > 20000) & (nums < 80000)
            bad_ts = non_empty & parsed.isna() & ~valid_serial
            if bad_ts.any():
                quarantine_mask |= bad_ts
                for idx in df.index[bad_ts]:
                    reasons.setdefault(int(idx), []).append(f"invalid_timestamp:{ts_col}")

    quarantined = df.loc[quarantine_mask].copy()
    if len(quarantined) > 0:
        quarantined["quarantine_reason"] = [
            ";".join(reasons.get(int(idx), ["missing_essential"])) for idx in quarantined.index
        ]

    clean_df = df.loc[~quarantine_mask].copy()
    data_cols = [c for c in clean_df.columns if c not in {"missing_fields_count", "quality_flag"}]
    missing_cnt = clean_df[data_cols].isna().sum(axis=1)
    clean_df["missing_fields_count"] = missing_cnt.astype(int)
    clean_df["quality_flag"] = missing_cnt.map(lambda c: "has_optional_nulls" if c > 0 else "clean")

    stats = {
        "quarantined_missing_essential": int(len(quarantined)),
        "rows_with_optional_nulls": int((missing_cnt > 0).sum()),
    }
    return clean_df.reset_index(drop=True), quarantined.reset_index(drop=True), stats
