"""Missing value imputation and reporting utilities (fit-on-train only)."""

from __future__ import annotations

import pandas as pd
from sklearn.impute import SimpleImputer


def build_median_imputer() -> SimpleImputer:
    """Return a deterministic median imputer fitted strictly on training partitions."""
    return SimpleImputer(strategy="median", keep_empty_features=True)


def summarize_missingness(df: pd.DataFrame, columns: list[str] | tuple[str, ...]) -> dict[str, float]:
    """Return per-column missing percentage across ``columns``."""
    n = max(len(df), 1)
    return {c: round(float(df[c].isna().sum()) * 100.0 / n, 4) for c in columns if c in df.columns}
