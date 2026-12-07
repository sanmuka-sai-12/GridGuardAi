"""Domain-specific electrical feeder, grid outage, and microgrid ESS features."""

from __future__ import annotations

import numpy as np
import pandas as pd


def add_energy_domain_features(df: pd.DataFrame, task_id: str) -> tuple[pd.DataFrame, list[str]]:
    """Add causal electrical feeder, outage, or microgrid power-balance features."""
    out = df.copy()
    added: list[str] = []

    def _add(name: str, values: np.ndarray | pd.Series) -> None:
        if name not in out.columns:
            out[name] = np.asarray(values, dtype=float)
            added.append(name)

    if task_id == "feeder_godishala_hourly":
        if {"voltage_kv_lag_1h", "current_a_lag_1h"} <= set(out.columns):
            v = pd.to_numeric(out["voltage_kv_lag_1h"], errors="coerce").to_numpy(dtype=float)
            i = pd.to_numeric(out["current_a_lag_1h"], errors="coerce").to_numpy(dtype=float)
            _add("apparent_power_3ph_proxy_kva", np.sqrt(3.0) * v * i)
            if "power_factor_lag_1h" in out.columns:
                pf = np.clip(pd.to_numeric(out["power_factor_lag_1h"], errors="coerce").to_numpy(dtype=float), -1.0, 1.0)
                _add("active_power_3ph_proxy_kw", np.sqrt(3.0) * v * i * np.abs(pf))
            _add("voltage_deviation_from_11kv", v - 11.0)

    elif task_id == "feeder_ceew_bareilly":
        if "active_meter_count" in out.columns:
            mc_raw = pd.to_numeric(out["active_meter_count"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            for src, dst in (
                ("energy_lag_1h", "est_feeder_energy_lag_1h_kwh"),
                ("energy_lag_24h", "est_feeder_energy_lag_24h_kwh"),
                ("energy_lag_168h", "est_feeder_energy_lag_168h_kwh"),
                ("energy_rolling_mean_24h", "est_feeder_energy_rolling_24h_kwh"),
            ):
                if src in out.columns:
                    _add(dst, pd.to_numeric(out[src], errors="coerce").fillna(0.0).to_numpy(dtype=float) * mc_raw)
        if {"under_voltage_count_lag_1h", "over_voltage_count_lag_1h"} <= set(out.columns):
            uv = pd.to_numeric(out["under_voltage_count_lag_1h"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            ov = pd.to_numeric(out["over_voltage_count_lag_1h"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            _add("voltage_violation_count_lag_1h", uv + ov)
            if "active_meter_count" in out.columns:
                mc = np.maximum(pd.to_numeric(out["active_meter_count"], errors="coerce").fillna(1.0).to_numpy(dtype=float), 1.0)
                _add("voltage_violation_rate_lag_1h", (uv + ov) / mc)
                if "zero_voltage_count_lag_1h" in out.columns:
                    zv = pd.to_numeric(out["zero_voltage_count_lag_1h"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
                    _add("zero_voltage_rate_lag_1h", zv / mc)
        if "mean_voltage_v_lag_1h" in out.columns:
            mv = pd.to_numeric(out["mean_voltage_v_lag_1h"], errors="coerce").to_numpy(dtype=float)
            _add("abs_voltage_dev_230v_lag_1h", np.abs(mv - 230.0))

    elif task_id == "demand_grid_sentinel_hourly":
        if {"outage_mw_lag_1d", "outage_mw_rolling_7d"} <= set(out.columns):
            o1 = pd.to_numeric(out["outage_mw_lag_1d"], errors="coerce").to_numpy(dtype=float)
            o7 = pd.to_numeric(out["outage_mw_rolling_7d"], errors="coerce").to_numpy(dtype=float)
            _add("outage_surge_1d_vs_7d", o1 - o7)

    elif task_id == "anomaly_battery_microgrid":
        req = {"load_power_kw", "pv_power_kw", "grid_power_kw", "battery_power_kw"}
        if req <= set(out.columns):
            residual = (
                pd.to_numeric(out["load_power_kw"], errors="coerce")
                - pd.to_numeric(out["pv_power_kw"], errors="coerce")
                - pd.to_numeric(out["grid_power_kw"], errors="coerce")
                - pd.to_numeric(out["battery_power_kw"], errors="coerce")
            )
            _add("power_balance_residual_kw", residual)
            _add("abs_power_balance_residual_kw", np.abs(residual))
        if {"state_of_charge_pct", "soc_lag_1"} <= set(out.columns):
            _add("soc_delta_1min_pct", out["state_of_charge_pct"] - out["soc_lag_1"])
        if {"load_power_kw", "load_lag_1"} <= set(out.columns):
            _add("load_ramp_1min_kw", out["load_power_kw"] - out["load_lag_1"])
        if {"pv_power_kw", "pv_lag_1"} <= set(out.columns):
            _add("pv_ramp_1min_kw", out["pv_power_kw"] - out["pv_lag_1"])

    return out, added
