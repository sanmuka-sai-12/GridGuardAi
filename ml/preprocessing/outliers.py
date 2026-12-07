"""Train-fitted quantile winsorization / clipping transformer."""

from __future__ import annotations

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin


class TrainQuantileClipper(BaseEstimator, TransformerMixin):
    """Clip extreme feature values using lower/upper quantiles learned strictly on X_train."""

    def __init__(self, lower_quantile: float = 0.001, upper_quantile: float = 0.999) -> None:
        self.lower_quantile = lower_quantile
        self.upper_quantile = upper_quantile

    def fit(self, X, y=None):  # noqa: N803
        arr = np.asarray(X, dtype=float)
        if arr.ndim != 2:
            raise ValueError("Expected 2D array in TrainQuantileClipper.fit")
        self.lower_bounds_ = np.nanquantile(arr, self.lower_quantile, axis=0)
        self.upper_bounds_ = np.nanquantile(arr, self.upper_quantile, axis=0)
        # Guard degenerate/NaN columns
        self.lower_bounds_ = np.where(np.isnan(self.lower_bounds_), -np.inf, self.lower_bounds_)
        self.upper_bounds_ = np.where(np.isnan(self.upper_bounds_), np.inf, self.upper_bounds_)
        self.n_features_in_ = arr.shape[1]
        return self

    def transform(self, X):  # noqa: N803
        arr = np.asarray(X, dtype=float)
        return np.clip(arr, self.lower_bounds_, self.upper_bounds_)
