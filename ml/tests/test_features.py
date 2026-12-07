"""M11 Tests — Causal feature engineering, preprocessing pipeline parity, and astronomical solar geometry."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.data_access.modelready_reader import load_task_splits
from ml.features import build_shifted_lags, build_shifted_rolling_stats, build_task_features
from ml.preprocessing import build_preprocessing_pipeline


def test_shifted_lags_and_rolling_are_strictly_causal():
    s = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])
    lags = build_shifted_lags(s, [1, 2], prefix="x")
    assert np.isnan(lags["x_lag_1"].iloc[0])
    assert lags["x_lag_1"].iloc[2] == 20.0
    assert lags["x_lag_2"].iloc[2] == 10.0

    roll = build_shifted_rolling_stats(s, window=2, prefix="x", min_periods=1)
    assert np.isnan(roll["x_rolling_2_mean"].iloc[0])
    # At idx=2 (target=30), shifted window sees [10, 20] -> mean=15.0 (NEVER 30!)
    assert roll["x_rolling_2_mean"].iloc[2] == 15.0


def test_solar_elevation_identifies_night_and_noon_correctly():
    from data_platform.validation.energy_physics.solar_root_cause_analyzer import compute_india_max_solar_elevation_deg

    ts = pd.Series(["2023-06-15 01:00:00", "2023-06-15 12:30:00"])
    elev = compute_india_max_solar_elevation_deg(ts)
    assert elev[0] < 0.0
    assert elev[1] > 60.0


def test_m3_features_consistent_across_splits_and_no_nans_after_prep(ml_cfg, task_contracts):
    for tid in ("demand_grid_sentinel_hourly", "solar_generation_hourly", "feeder_ceew_bareilly", "battery_soh_rw"):
        c = task_contracts[tid]
        tr, va, te = load_task_splits(ml_cfg, c)
        tr_s, va_s, te_s = tr.iloc[:200], va.iloc[:100], te.iloc[:100]
        tr_f, cols_tr, _ = build_task_features(tr_s, c, include_engineered=True)
        va_f, cols_va, _ = build_task_features(va_s, c, include_engineered=True)
        te_f, cols_te, _ = build_task_features(te_s, c, include_engineered=True)
        assert cols_tr == cols_va == cols_te
        assert c.target_column not in cols_tr

        prep = build_preprocessing_pipeline(scale_method="standard", clip_outliers=False)
        X_tr = prep.fit_transform(tr_f[cols_tr].to_numpy(dtype=float))
        X_te = prep.transform(te_f[cols_te].to_numpy(dtype=float))
        assert not np.isnan(X_tr).any() and not np.isnan(X_te).any()
