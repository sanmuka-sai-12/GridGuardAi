"""Typed schemas for ML task contracts and standardized inference outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TaskContract:
    task_id: str
    task_name: str
    task_type: str  # regression | binary_unsupervised | derived_aggregation | research_only
    readiness_status: str  # READY | READY_WITH_CAVEATS | BLOCKED | RESEARCH_ONLY
    business_objective: str
    source_type: str  # model_ready_splits | feature_parquet
    physical_source_table: str
    target_column: str | None
    approved_features: tuple[str, ...]
    excluded_features: tuple[str, ...]
    timestamp_column: str | None
    group_split_column: str | None
    geographic_identity: str
    units: str
    forecast_horizon: str
    input_frequency: str
    target_frequency: str
    split_strategy: str  # chronological | cell_group | city_chronological | derived
    train_ratio: float = 0.70
    val_ratio: float = 0.15
    data_coverage: str = ""
    evaluation_metrics: tuple[str, ...] = ("mae", "rmse", "r2")
    known_limitations: tuple[str, ...] = ()
    acceptance_criteria: dict[str, Any] = field(default_factory=dict)
    subgroups: tuple[str, ...] = ()


@dataclass(frozen=True)
class MLConfig:
    project_root: Any
    dataset_version: str
    random_seed: int
    n_jobs: int
    data_root: Any
    model_ready_dir: Any
    features_dir: Any
    gold_dir: Any
    tasks_dir: Any
    artifacts_dir: Any
    models_dir: Any
    metrics_dir: Any
    predictions_dir: Any
    reports_dir: Any
    metadata_dir: Any
    docs_dir: Any
    training_limits: dict[str, Any]
