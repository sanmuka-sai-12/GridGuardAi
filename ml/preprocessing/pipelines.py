"""Unified preprocessing pipelines for linear/distance vs tree/boosting models."""

from __future__ import annotations

from sklearn.pipeline import Pipeline

from ml.preprocessing.missing_values import build_median_imputer
from ml.preprocessing.outliers import TrainQuantileClipper
from ml.preprocessing.scaling import build_scaler


def build_preprocessing_pipeline(
    *,
    scale_method: str | None = None,
    clip_outliers: bool = False,
) -> Pipeline:
    """Build an sklearn Pipeline whose parameters are learned strictly on training data.

    - For linear/distance/LOF models: ``scale_method='standard'`` or ``'robust'``, optionally ``clip_outliers=True``.
    - For tree/gradient-boosting models: ``scale_method=None`` (median imputation only).
    """
    steps: list[tuple[str, object]] = [("imputer", build_median_imputer())]
    if clip_outliers:
        steps.append(("clipper", TrainQuantileClipper(lower_quantile=0.001, upper_quantile=0.999)))
    if scale_method is not None:
        steps.append(("scaler", build_scaler(scale_method)))
    return Pipeline(steps=steps)
