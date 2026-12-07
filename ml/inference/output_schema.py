"""Standardized inference output schema serializers (M10)."""

from __future__ import annotations

from typing import Any


def build_prediction_response(
    *,
    task_id: str,
    model_name: str,
    model_version: str,
    dataset_version: str,
    units: str,
    predictions: list[dict[str, Any]],
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Create a uniform JSON-serializable inference response across all tasks."""
    return {
        "task_id": task_id,
        "model_name": model_name,
        "model_version": model_version,
        "dataset_version": dataset_version,
        "units": units,
        "n_predictions": len(predictions),
        "warnings": warnings or [],
        "predictions": predictions,
    }
