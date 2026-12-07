"""High-level batch & single-record prediction entry points for downstream integration (M10)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from ml.common.schemas import MLConfig
from ml.inference.predictor import EnergyPredictor


def predict_single_record(
    task_id: str,
    record: dict[str, Any],
    *,
    include_intervals: bool = True,
    cfg: MLConfig | None = None,
) -> dict[str, Any]:
    """Convenience one-shot single-record prediction."""
    predictor = EnergyPredictor(task_id, cfg=cfg).load_model()
    return predictor.predict_interval(record) if include_intervals else predictor.predict(record)


def batch_predict_task(
    task_id: str,
    df: pd.DataFrame,
    *,
    include_intervals: bool = True,
    cfg: MLConfig | None = None,
) -> pd.DataFrame:
    """Predict a full DataFrame and return aligned prediction columns alongside input index."""
    predictor = EnergyPredictor(task_id, cfg=cfg).load_model()
    res = predictor.predict_interval(df) if include_intervals else predictor.predict(df)
    return pd.DataFrame(res["predictions"], index=df.index)
