"""Train-only preprocessing transformers and sklearn pipelines (M3)."""

from ml.preprocessing.missing_values import build_median_imputer, summarize_missingness
from ml.preprocessing.outliers import TrainQuantileClipper
from ml.preprocessing.pipelines import build_preprocessing_pipeline
from ml.preprocessing.scaling import build_scaler

__all__ = [
    "TrainQuantileClipper",
    "build_median_imputer",
    "build_preprocessing_pipeline",
    "build_scaler",
    "summarize_missingness",
]
