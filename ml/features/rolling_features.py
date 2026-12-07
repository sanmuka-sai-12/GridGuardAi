"""Causal rolling trend & volatility features (strictly pre-t windows)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def build_shifted_rolling_stats(
    series: pd.Series,
    window: int,
    *,
    prefix: str,
    min_periods: int = 1,
) -> pd.DataFrame:
    """Compute causal rolling mean/std strictly shifted by 1 step before ``t``."""
    shifted = series.shift(1).astype(float)
    rolled = shifted.rolling(window=window, min_periods=min_periods)
    return pd.DataFrame(
        {
            f"{prefix}_rolling_{window}_mean": rolled.mean(),
            f"{prefix}_rolling_{window}_std": rolled.std(ddof=0),
        },
        index=series.index,
    )


def add_causal_rolling_interactions(df: pd.DataFrame, task_id: str) -> tuple[pd.DataFrame, list[str]]:
    """Build causal regime-deviation & coefficient-of-variation features from past rolling windows."""
    out = df.copy()
    added: list[str] = []

    def _add(name: str, values: np.ndarray | pd.Series) -> None:
        if name not in out.columns:
            out[name] = np.asarray(values, dtype=float)
            added.append(name)

    if task_id == "demand_daily_energy_mu":
        if {"lag_1d", "rolling_30d_mean_30"} <= set(out.columns):
            _add("energy_dev_from_30d_mean", out["lag_1d"] - out["rolling_30d_mean_30"])
        if {"rolling_7d_mean_7", "rolling_30d_mean_30"} <= set(out.columns):
            _add("energy_trend_7d_vs_30d", out["rolling_7d_mean_7"] - out["rolling_30d_mean_30"])
        if {"rolling_7d_std_7", "rolling_7d_mean_7"} <= set(out.columns):
            _add(
                "energy_cv_7d",
                out["rolling_7d_std_7"] / np.maximum(np.abs(out["rolling_7d_mean_7"]), 100.0),
            )

    elif task_id == "demand_daily_peak_mw":
        if {"peak_lag_1d", "peak_rolling_30d_mean"} <= set(out.columns):
            _add("peak_dev_from_30d_mean", out["peak_lag_1d"] - out["peak_rolling_30d_mean"])
        if {"peak_rolling_7d_mean", "peak_rolling_30d_mean"} <= set(out.columns):
            _add("peak_trend_7d_vs_30d", out["peak_rolling_7d_mean"] - out["peak_rolling_30d_mean"])
        if {"peak_rolling_7d_std", "peak_rolling_7d_mean"} <= set(out.columns):
            _add(
                "peak_cv_7d",
                out["peak_rolling_7d_std"] / np.maximum(np.abs(out["peak_rolling_7d_mean"]), 1000.0),
            )

    elif task_id == "demand_grid_sentinel_hourly":
        if {"demand_lag_1h", "demand_rolling_mean_24h"} <= set(out.columns):
            _add("demand_dev_from_24h_mean", out["demand_lag_1h"] - out["demand_rolling_mean_24h"])
        if {"demand_rolling_mean_6h", "demand_rolling_mean_168h"} <= set(out.columns):
            _add("demand_trend_6h_vs_168h", out["demand_rolling_mean_6h"] - out["demand_rolling_mean_168h"])
        if {"demand_rolling_std_24h", "demand_rolling_mean_24h"} <= set(out.columns):
            _add(
                "demand_cv_24h",
                out["demand_rolling_std_24h"] / np.maximum(np.abs(out["demand_rolling_mean_24h"]), 1000.0),
            )

    elif task_id == "demand_nldc_hourly":
        if {"lag_1h", "rolling_24h_mean_24"} <= set(out.columns):
            _add("demand_dev_from_24h_mean", out["lag_1h"] - out["rolling_24h_mean_24"])
        if {"rolling_24h_mean_24", "rolling_168h_mean_168"} <= set(out.columns):
            _add("demand_trend_24h_vs_168h", out["rolling_24h_mean_24"] - out["rolling_168h_mean_168"])

    elif task_id == "solar_generation_hourly":
        if {"solar_lag_1h", "solar_rolling_24h_mean_24"} <= set(out.columns):
            _add("solar_dev_from_24h_mean", out["solar_lag_1h"] - out["solar_rolling_24h_mean_24"])

    elif task_id == "wind_generation_hourly":
        if {"wind_lag_1h", "wind_rolling_24h_mean_24"} <= set(out.columns):
            _add("wind_dev_from_24h_mean", out["wind_lag_1h"] - out["wind_rolling_24h_mean_24"])

    elif task_id == "feeder_godishala_hourly":
        if {"power_lag_1h", "power_rolling_mean_24h"} <= set(out.columns):
            _add("power_dev_from_24h_mean", out["power_lag_1h"] - out["power_rolling_mean_24h"])
        if {"power_rolling_std_24h", "power_rolling_mean_24h"} <= set(out.columns):
            _add(
                "power_cv_24h",
                out["power_rolling_std_24h"] / np.maximum(np.abs(out["power_rolling_mean_24h"]), 10.0),
            )

    elif task_id == "feeder_ceew_bareilly":
        if {"energy_lag_1h", "energy_rolling_mean_24h"} <= set(out.columns):
            _add("energy_dev_from_24h_mean", out["energy_lag_1h"] - out["energy_rolling_mean_24h"])

    return out, added
