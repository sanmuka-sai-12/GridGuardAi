"""Deterministic calendar and cyclical temporal features (leakage-free)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def add_temporal_features(df: pd.DataFrame, timestamp_col: str | None) -> tuple[pd.DataFrame, list[str]]:
    """Add deterministic cyclical day-of-week and time-of-day/year encodings.

    Only adds features computable strictly from the timestamp itself. Never inspects target values.
    Returns ``(augmented_df, list_of_added_columns)``.
    """
    out = df.copy()
    added: list[str] = []
    if not timestamp_col or timestamp_col not in out.columns:
        return out, added

    ts = pd.to_datetime(out[timestamp_col], errors="coerce")
    dow = ts.dt.day_of_week.astype(float)

    def _add(name: str, values: pd.Series | np.ndarray) -> None:
        if name not in out.columns:
            out[name] = np.asarray(values, dtype=float)
            added.append(name)

    _add("sin_dow", np.sin(2.0 * np.pi * dow / 7.0))
    _add("cos_dow", np.cos(2.0 * np.pi * dow / 7.0))

    # Sub-daily indicators when hourly/sub-hourly granularity is present
    has_hours = ts.dt.hour.nunique(dropna=True) > 1 or "hour" in out.columns
    if has_hours:
        hr = out["hour"].astype(float) if "hour" in out.columns else ts.dt.hour.astype(float)
        _add("is_morning_peak_ist", ((hr >= 7.0) & (hr <= 10.0)).astype(float))
        _add("is_evening_peak_ist", ((hr >= 18.0) & (hr <= 22.0)).astype(float))
        _add("is_midday_solar_ist", ((hr >= 10.0) & (hr <= 15.0)).astype(float))
        hour_of_week = dow * 24.0 + hr
        _add("sin_hour_of_week", np.sin(2.0 * np.pi * hour_of_week / 168.0))
        _add("cos_hour_of_week", np.cos(2.0 * np.pi * hour_of_week / 168.0))

    return out, added
