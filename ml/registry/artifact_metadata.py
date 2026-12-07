"""Artifact metadata dataclass & serialization helpers for M10 registry."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class ModelMetadata:
    """Complete provenance & contract record for a packaged ML artifact."""

    task_id: str
    task_type: str
    model_name: str
    model_version: str
    dataset_version: str
    target_column: str | None
    units: str
    readiness_status: str
    feature_columns: list[str]
    base_feature_count: int
    artifact_path: str
    artifact_sha256: str
    interval_artifact_path: str | None
    interval_sha256: str | None
    interval_method: str | None
    val_metrics: dict[str, Any]
    test_metrics: dict[str, Any]
    known_limitations: list[str]
    created_at_utc: str
    provenance: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
