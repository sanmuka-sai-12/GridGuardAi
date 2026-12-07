"""Astronomical geometry and meteorological causal physics features."""

from __future__ import annotations

import numpy as np
import pandas as pd

from data_platform.validation.energy_physics.solar_root_cause_analyzer import (
    compute_india_max_solar_elevation_deg,
)


def add_weather_and_astronomy_features(
    df: pd.DataFrame,
    task_id: str,
    timestamp_col: str | None,
) -> tuple[pd.DataFrame, list[str]]:
    """Add deterministic solar geometry, clearness, cubic wind, and degree-day weather proxies."""
    out = df.copy()
    added: list[str] = []

    def _add(name: str, values: np.ndarray | pd.Series) -> None:
        if name not in out.columns:
            out[name] = np.asarray(values, dtype=float)
            added.append(name)

    if task_id == "solar_generation_hourly" and timestamp_col and timestamp_col in out.columns:
        elev_deg = compute_india_max_solar_elevation_deg(out[timestamp_col])
        elev_clipped = np.clip(elev_deg, 0.0, 90.0)
        elev_sin = np.sin(np.deg2rad(elev_clipped))
        _add("solar_elevation_deg", elev_deg)
        _add("solar_elevation_sin", elev_sin)
        _add("is_astronomic_daylight", (elev_deg > 0.0).astype(float))

        if "irradiance_lag_1h" in out.columns:
            irr = pd.to_numeric(out["irradiance_lag_1h"], errors="coerce").to_numpy(dtype=float)
            _add("irradiance_elevation_product", np.maximum(irr, 0.0) * elev_sin)
            _add("clearness_proxy", np.clip(np.maximum(irr, 0.0) / np.maximum(elev_sin * 1000.0, 50.0), 0.0, 2.0))
        if "irradiance_rolling_3h" in out.columns:
            irr3 = pd.to_numeric(out["irradiance_rolling_3h"], errors="coerce").to_numpy(dtype=float)
            _add("irradiance_3h_elevation_product", np.maximum(irr3, 0.0) * elev_sin)
        if "temperature_2m_lag_1h" in out.columns:
            t2m = pd.to_numeric(out["temperature_2m_lag_1h"], errors="coerce").to_numpy(dtype=float)
            _add("pv_temp_derating_c", np.maximum(t2m - 25.0, 0.0))

    elif task_id == "wind_generation_hourly":
        if "wind_speed_lag_1h" in out.columns:
            ws = np.clip(pd.to_numeric(out["wind_speed_lag_1h"], errors="coerce").to_numpy(dtype=float), 0.0, 35.0)
            _add("wind_power_cubic_proxy", ws ** 3)
            _add("wind_speed_sq_proxy", ws ** 2)
            _add("is_above_cutin_wind", (ws >= 3.0).astype(float))
            if "wind_speed_rolling_6h" in out.columns:
                ws6 = pd.to_numeric(out["wind_speed_rolling_6h"], errors="coerce").to_numpy(dtype=float)
                _add("wind_gust_ratio_1h_6h", np.clip(ws / np.maximum(ws6, 0.25), 0.0, 5.0))
                _add("wind_accel_1h_6h", ws - ws6)

    elif task_id == "demand_grid_sentinel_hourly":
        if "era5_4city_mean_temp_lag_1h" in out.columns:
            t = pd.to_numeric(out["era5_4city_mean_temp_lag_1h"], errors="coerce").to_numpy(dtype=float)
            _add("cooling_degree_proxy_24c", np.maximum(t - 24.0, 0.0))
            _add("heating_degree_proxy_18c", np.maximum(18.0 - t, 0.0))
        city_cols = [c for c in ("delhi_temp_lag_1h", "mumbai_temp_lag_1h", "chennai_temp_lag_1h", "kolkata_temp_lag_1h") if c in out.columns]
        if len(city_cols) == 4:
            city_vals = out[city_cols].astype(float)
            _add("city_temp_spread_c", city_vals.max(axis=1) - city_vals.min(axis=1))

    elif task_id == "demand_nldc_hourly" and "temperature_2m_lag_1h" in out.columns:
        t = pd.to_numeric(out["temperature_2m_lag_1h"], errors="coerce").to_numpy(dtype=float)
        _add("cooling_degree_proxy_24c", np.maximum(t - 24.0, 0.0))
        _add("heating_degree_proxy_18c", np.maximum(18.0 - t, 0.0))

    elif task_id == "feeder_godishala_hourly":
        if {"temp_c_lag_1h", "humidity_pct_lag_1h"} <= set(out.columns):
            t = pd.to_numeric(out["temp_c_lag_1h"], errors="coerce").to_numpy(dtype=float)
            rh = pd.to_numeric(out["humidity_pct_lag_1h"], errors="coerce").to_numpy(dtype=float)
            _add("temp_humidity_index_proxy", t + 0.1 * rh)
            _add("cooling_degree_proxy_24c", np.maximum(t - 24.0, 0.0))

    return out, added
