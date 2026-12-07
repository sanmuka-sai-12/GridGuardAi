"""Causal feature engineering package for GridGuardAI classical ML (M3)."""

from ml.features.battery_features import add_battery_physics_features
from ml.features.energy_features import add_energy_domain_features
from ml.features.feature_registry import (
    FEATURE_GROUP_MAP,
    build_task_features,
    get_task_engineered_features,
)
from ml.features.lag_features import add_causal_lag_interactions, build_shifted_lags
from ml.features.rolling_features import add_causal_rolling_interactions, build_shifted_rolling_stats
from ml.features.temporal import add_temporal_features
from ml.features.weather_features import add_weather_and_astronomy_features

__all__ = [
    "FEATURE_GROUP_MAP",
    "add_battery_physics_features",
    "add_causal_lag_interactions",
    "add_causal_rolling_interactions",
    "add_energy_domain_features",
    "add_temporal_features",
    "add_weather_and_astronomy_features",
    "build_shifted_lags",
    "build_shifted_rolling_stats",
    "build_task_features",
    "get_task_engineered_features",
]
