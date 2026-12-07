"""Robustness stress tests: missing weather, sensor noise, and spike resilience (M9)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ml.common.schemas import TaskContract
from ml.evaluation.metrics import compute_regression_metrics
from ml.features import build_task_features


def run_robustness_stress_tests(
    model,
    train_raw: pd.DataFrame,
    test_raw: pd.DataFrame,
    contract: TaskContract,
    *,
    random_state: int = 42,
) -> dict[str, Any]:
    """Stress-test packaged champion model under missing weather, Gaussian noise, and spikes."""
    rng = np.random.default_rng(random_state)
    train_df, cols, _ = build_task_features(train_raw, contract, include_engineered=True)
    test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)
    y_test = pd.to_numeric(test_df[contract.target_column], errors="coerce").to_numpy(dtype=float)

    clean_pred = np.asarray(model.predict(test_df), dtype=float)
    clean_metrics = compute_regression_metrics(y_test, clean_pred)

    # 1. Missing 25% of meteorological/secondary telemetry columns
    miss_df = test_df.copy()
    weather_cols = [c for c in cols if any(k in c for k in ("temp", "irradiance", "wind_speed", "humidity", "voltage", "outage"))]
    target_miss_cols = weather_cols if weather_cols else cols[: min(4, len(cols))]
    for c in target_miss_cols:
        miss_df[c] = pd.to_numeric(miss_df[c], errors="coerce").astype(float)
        mask = rng.random(len(miss_df)) < 0.25
        miss_df.loc[mask, c] = np.nan
    miss_pred = np.asarray(model.predict(miss_df), dtype=float)
    miss_metrics = compute_regression_metrics(y_test, miss_pred)

    # 2. Additive Gaussian noise (sigma = 0.25 * train std on dynamic numeric features)
    noise_df = test_df.copy()
    dyn_cols = [c for c in cols if not any(k in c for k in ("day_of_week", "is_", "month", "quarter", "hour", "sin_", "cos_"))]
    for c in dyn_cols:
        std_c = float(np.nanstd(pd.to_numeric(train_df[c], errors="coerce").to_numpy(dtype=float)))
        if std_c > 1e-6:
            noise_df[c] = pd.to_numeric(noise_df[c], errors="coerce").to_numpy(dtype=float) + rng.normal(0.0, 0.25 * std_c, size=len(noise_df))
    noise_pred = np.asarray(model.predict(noise_df), dtype=float)
    noise_metrics = compute_regression_metrics(y_test, noise_pred)

    # 3. Single-feature 2% outlier spike injection on primary dynamic/lag sensor
    spike_df = test_df.copy()
    primary_col = next((c for c in dyn_cols if "lag" in c or "throughput" in c or "power" in c), dyn_cols[0] if dyn_cols else cols[0])
    spike_df[primary_col] = pd.to_numeric(spike_df[primary_col], errors="coerce").astype(float)
    std_p = float(np.nanstd(pd.to_numeric(train_df[primary_col], errors="coerce").to_numpy(dtype=float)))
    spike_mask = rng.random(len(spike_df)) < 0.02
    spike_df.loc[spike_mask, primary_col] = spike_df.loc[spike_mask, primary_col] + 4.0 * max(std_p, 1.0)
    spike_pred = np.asarray(model.predict(spike_df), dtype=float)
    spike_metrics = compute_regression_metrics(y_test, spike_pred)

    return {
        "task_id": contract.task_id,
        "clean_test": clean_metrics,
        "missing_25pct_weather_or_aux": miss_metrics,
        "gaussian_noise_0_25_std": noise_metrics,
        "outlier_spike_2pct_4sigma": spike_metrics,
    }
