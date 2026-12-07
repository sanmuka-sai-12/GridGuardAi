"""M11 Tests — Strict anti-leakage checks across NASA SOH, scaling, and validation contracts."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data_platform.ml_readiness.nasa_feature_policy import NASA_EXCLUDED_FEATURES, validate_nasa_predictors
from ml.common.exceptions import LeakageViolationError
from ml.inference.input_validator import prepare_inference_dataframe
from ml.preprocessing import build_preprocessing_pipeline


def test_nasa_soh_leakage_columns_are_hard_blocked(task_contracts):
    bat_c = task_contracts["battery_soh_rw"]
    assert "mat_step_index" not in bat_c.approved_features
    assert "event_order_type" not in bat_c.approved_features
    assert {"mat_step_index", "event_order_type"} <= set(bat_c.excluded_features)

    # Policy allowlist rejects poisoned feature list immediately
    with pytest.raises(ValueError):
        validate_nasa_predictors([*bat_c.approved_features, "mat_step_index"])
    with pytest.raises(ValueError):
        validate_nasa_predictors([*bat_c.approved_features, "event_order_type"])

    # Inference preparation rejects poisoned DataFrame containing excluded predictors
    bad_df = pd.DataFrame({col: [1.0, 2.0] for col in bat_c.approved_features})
    bad_df["mat_step_index"] = [10, 20]
    with pytest.raises(LeakageViolationError):
        prepare_inference_dataframe(bad_df, bat_c, list(bat_c.approved_features))


def test_scaler_fits_only_on_train_not_contaminated_by_test_shift():
    X_train = np.array([[10.0], [12.0], [14.0]])
    X_test = np.array([[1000.0], [2000.0]])
    prep = build_preprocessing_pipeline(scale_method="standard", clip_outliers=False)
    prep.fit(X_train)
    tr_scaled = prep.transform(X_train)
    # Train statistics must remain unchanged regardless of massive test shift
    assert np.isclose(np.mean(tr_scaled), 0.0, atol=1e-9)
    te_scaled = prep.transform(X_test)
    assert te_scaled[0, 0] > 100.0


def test_anomaly_task_never_uses_is_anomalous_as_feature(task_contracts):
    anom_c = task_contracts["anomaly_battery_microgrid"]
    assert "is_anomalous" not in anom_c.approved_features
    assert "is_anomalous" in anom_c.excluded_features
    assert not (set(anom_c.approved_features) & NASA_EXCLUDED_FEATURES)
