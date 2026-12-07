"""Unified M3 feature registry: builds, tracks, and leakage-validates task features."""

from __future__ import annotations

from typing import Any

import pandas as pd

from data_platform.ml_readiness.nasa_feature_policy import validate_nasa_predictors
from ml.common.exceptions import LeakageViolationError
from ml.common.schemas import TaskContract
from ml.features.battery_features import add_battery_physics_features
from ml.features.energy_features import add_energy_domain_features
from ml.features.lag_features import add_causal_lag_interactions
from ml.features.rolling_features import add_causal_rolling_interactions
from ml.features.temporal import add_temporal_features
from ml.features.weather_features import add_weather_and_astronomy_features

# Semantic group map used in M3 documentation and M9 ablation studies
FEATURE_GROUP_MAP: dict[str, tuple[str, ...]] = {
    "temporal": ("day_of_week", "is_weekend", "month", "quarter", "sin_", "cos_", "hour", "is_holiday", "is_morning", "is_evening", "is_midday", "is_monsoon", "is_summer"),
    "lags": ("lag_", "_diff_", "_ratio_", "_ramp_", "soc_delta"),
    "rolling": ("rolling_", "_dev_from_", "_trend_", "_cv_"),
    "weather_astronomy": ("temp", "irradiance", "wind_speed", "solar_elevation", "astronomic", "clearness", "cooling_degree", "heating_degree", "humidity", "is_daylight", "is_above_cutin"),
    "domain_physics": ("outage", "voltage", "current", "power_factor", "apparent_power", "active_power", "active_meter", "freq_excursion", "zero_voltage", "under_voltage", "over_voltage", "power_balance", "soc", "ess_", "dod", "available_", "degradation", "pv_power", "load_power", "battery_power", "grid_power", "net_microgrid", "remaining_energy", "event_type", "sample_count", "duration_s", "throughput", "energy_", "power_mean", "dq_dv", "effective_internal", "mean_operating", "coulombic", "voltage_slope", "wind_power_cubic", "wind_gust", "wind_accel"),
}


def build_task_features(
    df: pd.DataFrame,
    contract: TaskContract,
    *,
    include_engineered: bool = True,
    experimental_battery_physics: bool = False,
) -> tuple[pd.DataFrame, list[str], dict[str, Any]]:
    """Build deterministic, causal M3 engineered features for a task contract.

    Args:
        df: Split DataFrame (train, val, or test) containing contract approved features.
        contract: TaskContract defining approved/excluded columns and target.
        include_engineered: If False, returns only ``contract.approved_features`` (M4 baseline mode).
        experimental_battery_physics: Research-only flag for M9 to include derived ratios on top of
            the strict 21-feature NASA allowlist.

    Returns:
        ``(augmented_df, ordered_feature_columns, feature_manifest)``
    """
    base_features = list(contract.approved_features)
    if not include_engineered:
        manifest = {
            "task_id": contract.task_id,
            "mode": "contract_base_only",
            "base_feature_count": len(base_features),
            "engineered_feature_count": 0,
            "total_feature_count": len(base_features),
            "engineered_features": [],
        }
        return df.copy(), base_features, manifest

    out = df.copy()
    engineered: list[str] = []

    if contract.task_id != "battery_soh_rw":
        out, tmp_added = add_temporal_features(out, contract.timestamp_column)
        engineered.extend(tmp_added)

        out, lag_added = add_causal_lag_interactions(out, contract.task_id)
        engineered.extend(lag_added)

        out, roll_added = add_causal_rolling_interactions(out, contract.task_id)
        engineered.extend(roll_added)

        out, wx_added = add_weather_and_astronomy_features(out, contract.task_id, contract.timestamp_column)
        engineered.extend(wx_added)

        out, dom_added = add_energy_domain_features(out, contract.task_id)
        engineered.extend(dom_added)
    elif experimental_battery_physics:
        out, bat_added = add_battery_physics_features(out)
        engineered.extend(bat_added)

    # Deduplicate while preserving deterministic order
    final_features: list[str] = []
    seen: set[str] = set()
    for col in [*base_features, *engineered]:
        if col not in seen:
            seen.add(col)
            final_features.append(col)

    excluded_hits = set(final_features) & set(contract.excluded_features)
    if excluded_hits:
        raise LeakageViolationError(
            f"[{contract.task_id}] Feature registry produced excluded columns: {sorted(excluded_hits)}"
        )
    if contract.target_column and contract.target_column in seen:
        raise LeakageViolationError(
            f"[{contract.task_id}] Target column {contract.target_column!r} present in features!"
        )
    if contract.task_id == "battery_soh_rw" and not experimental_battery_physics:
        validate_nasa_predictors(final_features)

    manifest = {
        "task_id": contract.task_id,
        "mode": "m3_engineered",
        "base_feature_count": len(base_features),
        "engineered_feature_count": len(final_features) - len(base_features),
        "total_feature_count": len(final_features),
        "engineered_features": [c for c in final_features if c not in set(base_features)],
    }
    return out, final_features, manifest


def get_task_engineered_features(df_sample: pd.DataFrame, contract: TaskContract) -> list[str]:
    """Convenience helper returning the ordered list of final features for ``contract``."""
    _, cols, _ = build_task_features(df_sample, contract, include_engineered=True)
    return cols
