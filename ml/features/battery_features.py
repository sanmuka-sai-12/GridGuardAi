"""Leakage-free physics features for NASA Random Walk Battery SOH (M3)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from data_platform.ml_readiness.nasa_feature_policy import NASA_EXCLUDED_FEATURES


def add_battery_physics_features(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Build purely electrochemical/electrical within-event research features for ``battery_soh_rw``.

    Strictly excludes chronological index/order leakage (``mat_step_index``, ``event_order_type``).
    Note: These derived ratios are reserved for M9 research comparisons because the v5.2
    production policy enforces the strict 21-feature audited ``NASA_APPROVED_FEATURES`` allowlist.
    """
    out = df.copy()
    added: list[str] = []

    def _add(name: str, values: np.ndarray | pd.Series) -> None:
        if name not in out.columns:
            out[name] = np.asarray(values, dtype=float)
            added.append(name)

    if {"voltage_pdf_max", "voltage_pdf_min"} <= set(out.columns):
        _add("voltage_pdf_span", out["voltage_pdf_max"] - out["voltage_pdf_min"])

    if {"voltage_pdf_q90", "voltage_pdf_q75"} <= set(out.columns):
        _add("voltage_pdf_upper_spread", out["voltage_pdf_q90"] - out["voltage_pdf_q75"])

    if {"voltage_delta_signed", "current_abs_mean_a"} <= set(out.columns):
        v_delta = np.abs(pd.to_numeric(out["voltage_delta_signed"], errors="coerce").to_numpy(dtype=float))
        i_abs = np.maximum(pd.to_numeric(out["current_abs_mean_a"], errors="coerce").to_numpy(dtype=float), 0.05)
        _add("effective_internal_resistance_ohm_proxy", np.clip(v_delta / i_abs, 0.0, 20.0))

    if {"energy_magnitude_wh", "throughput_magnitude_ah"} <= set(out.columns):
        e_wh = pd.to_numeric(out["energy_magnitude_wh"], errors="coerce").to_numpy(dtype=float)
        q_ah = np.maximum(pd.to_numeric(out["throughput_magnitude_ah"], errors="coerce").to_numpy(dtype=float), 1e-4)
        _add("mean_operating_voltage_v_proxy", np.clip(e_wh / q_ah, 0.0, 6.0))

    if {"throughput_magnitude_ah", "duration_s"} <= set(out.columns):
        q_ah = pd.to_numeric(out["throughput_magnitude_ah"], errors="coerce").to_numpy(dtype=float)
        hrs = np.maximum(pd.to_numeric(out["duration_s"], errors="coerce").to_numpy(dtype=float) / 3600.0, 1e-4)
        _add("coulombic_rate_a_proxy", np.clip(q_ah / hrs, 0.0, 20.0))

    if {"voltage_delta_signed", "duration_s"} <= set(out.columns):
        v_delta_s = pd.to_numeric(out["voltage_delta_signed"], errors="coerce").to_numpy(dtype=float)
        dur = np.maximum(pd.to_numeric(out["duration_s"], errors="coerce").to_numpy(dtype=float), 1.0)
        _add("voltage_slope_v_per_s", np.clip(v_delta_s / dur, -1.0, 1.0))

    # Double-check zero excluded/leakage columns in experimental derivations
    leaked = set(added) & (NASA_EXCLUDED_FEATURES | {"soh_percent"})
    if leaked:
        raise ValueError(f"Experimental battery physics features violate exclusion policy: {sorted(leaked)}")
    return out, added
