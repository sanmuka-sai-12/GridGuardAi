"""Stage 9 — Physical constraint quarantine & statistical outlier flagging (preserves spikes)."""

from __future__ import annotations

import pandas as pd


def apply_anomaly_and_outlier_rules(
    df: pd.DataFrame,
    physical_bounds: dict[str, list[float]] | None = None,
    outlier_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Quarantine physically impossible values and flag statistical outliers (preserving extreme events)."""
    if len(df) == 0:
        out = df.copy()
        out["outlier_flag"] = pd.Series(dtype="str")
        return out, df.iloc[0:0].copy(), {"quarantined_physical_violations": 0, "statistical_outliers_flagged": 0}

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {}

    for col, bounds in (physical_bounds or {}).items():
        if col not in df.columns:
            continue
        lo, hi = float(bounds[0]), float(bounds[1])
        nums = pd.to_numeric(df[col], errors="coerce")
        bad = nums.notna() & ((nums < lo) | (nums > hi))
        if bad.any():
            quarantine_mask |= bad
            for idx in df.index[bad]:
                reasons.setdefault(int(idx), []).append(f"physical_bounds:{col}<{lo}_or_>{hi}")

    quarantined = df.loc[quarantine_mask].copy()
    if len(quarantined) > 0:
        quarantined["quarantine_reason"] = [
            ";".join(reasons.get(int(idx), ["physical_violation"])) for idx in quarantined.index
        ]

    clean_df = df.loc[~quarantine_mask].copy()
    outlier_notes: dict[int, list[str]] = {}

    for col in outlier_columns or []:
        if col not in clean_df.columns or len(clean_df) < 8:
            continue
        nums = pd.to_numeric(clean_df[col], errors="coerce")
        valid = nums.dropna()
        if len(valid) < 8:
            continue
        q1 = float(valid.quantile(0.25))
        q3 = float(valid.quantile(0.75))
        iqr = q3 - q1
        med = float(valid.median())
        mad = float((valid - med).abs().median())

        is_outlier = pd.Series(False, index=clean_df.index)
        if iqr > 0:
            is_outlier |= nums.notna() & ((nums < q1 - 3.0 * iqr) | (nums > q3 + 3.0 * iqr))
        elif mad > 0:
            robust_z = 0.6745 * (nums - med).abs() / mad
            is_outlier |= nums.notna() & (robust_z > 5.0)
        else:
            std = float(valid.std())
            if std > 0:
                z_score = (nums - float(valid.mean())).abs() / std
                is_outlier |= nums.notna() & (z_score > 2.5)

        for idx in clean_df.index[is_outlier]:
            outlier_notes.setdefault(int(idx), []).append(col)

    clean_df["outlier_flag"] = [
        ",".join(outlier_notes[int(idx)]) if int(idx) in outlier_notes else ""
        for idx in clean_df.index
    ]

    stats = {
        "quarantined_physical_violations": int(len(quarantined)),
        "statistical_outliers_flagged": int(len(outlier_notes)),
    }
    return clean_df.reset_index(drop=True), quarantined.reset_index(drop=True), stats
