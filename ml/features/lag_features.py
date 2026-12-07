"""Causal lag interactions and strictly-shifted time-series lag utilities."""

from __future__ import annotations

import numpy as np
import pandas as pd

EPSILON = 1e-6


def build_shifted_lags(
    series: pd.Series,
    lags: tuple[int, ...] | list[int],
    *,
    prefix: str,
) -> pd.DataFrame:
    """Create strictly causal positive-shift lags ``series.shift(k)`` (k >= 1)."""
    out = pd.DataFrame(index=series.index)
    for k in lags:
        if k < 1:
            raise ValueError(f"Lag k must be >= 1 for causality, got {k}")
        out[f"{prefix}_lag_{k}"] = series.shift(k).astype(float)
    return out


def _safe_ratio(num: pd.Series, den: pd.Series, *, floor: float = 1.0) -> np.ndarray:
    num_f = pd.to_numeric(num, errors="coerce").to_numpy(dtype=float)
    den_f = pd.to_numeric(den, errors="coerce").to_numpy(dtype=float)
    denom = np.where(np.abs(den_f) >= floor, den_f, np.where(den_f >= 0, floor, -floor))
    return np.clip(num_f / denom, -10.0, 10.0)


def add_causal_lag_interactions(df: pd.DataFrame, task_id: str) -> tuple[pd.DataFrame, list[str]]:
    """Compute momentum/difference and ratio features strictly from pre-existing lag columns.

    Because every source column here is already lagged at least 1 step before ``t``, these
    transformations preserve exact split-boundary independence and inference parity.
    """
    out = df.copy()
    added: list[str] = []

    def _add(name: str, values: np.ndarray | pd.Series) -> None:
        if name not in out.columns:
            out[name] = np.asarray(values, dtype=float)
            added.append(name)

    if task_id == "demand_daily_energy_mu" and {"lag_1d", "lag_7d", "lag_14d"} <= set(out.columns):
        _add("energy_diff_1d_7d", out["lag_1d"] - out["lag_7d"])
        _add("energy_diff_7d_14d", out["lag_7d"] - out["lag_14d"])
        _add("energy_ratio_1d_7d", _safe_ratio(out["lag_1d"], out["lag_7d"], floor=100.0))

    elif task_id == "demand_daily_peak_mw" and {"peak_lag_1d", "peak_lag_7d", "peak_lag_14d"} <= set(out.columns):
        _add("peak_diff_1d_7d", out["peak_lag_1d"] - out["peak_lag_7d"])
        _add("peak_diff_7d_14d", out["peak_lag_7d"] - out["peak_lag_14d"])
        _add("peak_ratio_1d_7d", _safe_ratio(out["peak_lag_1d"], out["peak_lag_7d"], floor=1000.0))

    elif task_id == "demand_grid_sentinel_hourly":
        if {"demand_lag_1h", "demand_lag_3h"} <= set(out.columns):
            _add("demand_ramp_1h_3h", out["demand_lag_1h"] - out["demand_lag_3h"])
        if {"demand_lag_1h", "demand_lag_24h"} <= set(out.columns):
            _add("demand_diff_1h_24h", out["demand_lag_1h"] - out["demand_lag_24h"])
            _add("demand_ratio_1h_24h", _safe_ratio(out["demand_lag_1h"], out["demand_lag_24h"], floor=1000.0))
        if {"demand_lag_24h", "demand_lag_168h"} <= set(out.columns):
            _add("demand_diff_24h_168h", out["demand_lag_24h"] - out["demand_lag_168h"])

    elif task_id == "demand_nldc_hourly":
        if {"lag_1h", "lag_24h"} <= set(out.columns):
            _add("demand_diff_1h_24h", out["lag_1h"] - out["lag_24h"])
            _add("demand_ratio_1h_24h", _safe_ratio(out["lag_1h"], out["lag_24h"], floor=1000.0))
        if {"lag_24h", "lag_168h"} <= set(out.columns):
            _add("demand_diff_24h_168h", out["lag_24h"] - out["lag_168h"])

    elif task_id == "solar_generation_hourly" and {"solar_lag_1h", "solar_lag_24h"} <= set(out.columns):
        _add("solar_diff_1h_24h", out["solar_lag_1h"] - out["solar_lag_24h"])
        _add("solar_ratio_1h_24h", _safe_ratio(out["solar_lag_1h"], out["solar_lag_24h"], floor=100.0))

    elif task_id == "wind_generation_hourly" and {"wind_lag_1h", "wind_lag_24h"} <= set(out.columns):
        _add("wind_diff_1h_24h", out["wind_lag_1h"] - out["wind_lag_24h"])
        _add("wind_ratio_1h_24h", _safe_ratio(out["wind_lag_1h"], out["wind_lag_24h"], floor=100.0))

    elif task_id == "feeder_godishala_hourly" and {"power_lag_1h", "power_lag_24h"} <= set(out.columns):
        _add("power_diff_1h_24h", out["power_lag_1h"] - out["power_lag_24h"])
        _add("power_ratio_1h_24h", _safe_ratio(out["power_lag_1h"], out["power_lag_24h"], floor=10.0))
        if "power_lag_168h" in out.columns:
            _add("power_diff_24h_168h", out["power_lag_24h"] - out["power_lag_168h"])

    elif task_id == "feeder_ceew_bareilly" and {"energy_lag_1h", "energy_lag_24h"} <= set(out.columns):
        _add("energy_diff_1h_24h", out["energy_lag_1h"] - out["energy_lag_24h"])
        _add("energy_ratio_1h_24h", _safe_ratio(out["energy_lag_1h"], out["energy_lag_24h"], floor=1.0))
        if "energy_lag_168h" in out.columns:
            _add("energy_diff_24h_168h", out["energy_lag_24h"] - out["energy_lag_168h"])

    return out, added
