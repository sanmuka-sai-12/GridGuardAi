"""Central YAML loader for ml_config.yaml and per-task contracts."""

from __future__ import annotations

from pathlib import Path
import yaml

from ml.common.schemas import MLConfig, TaskContract


def load_ml_config(project_root: Path | None = None) -> MLConfig:
    root = (project_root or Path(__file__).resolve().parents[2]).resolve()
    cfg_path = root / "ml" / "config" / "ml_config.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    paths = raw["paths"]
    return MLConfig(
        project_root=root,
        dataset_version=str(raw["dataset_version"]),
        random_seed=int(raw.get("random_seed", 42)),
        n_jobs=int(raw.get("n_jobs", 4)),
        data_root=root / paths["data_root"],
        model_ready_dir=root / paths["model_ready_dir"],
        features_dir=root / paths["features_dir"],
        gold_dir=root / paths["gold_dir"],
        tasks_dir=root / paths["tasks_dir"],
        artifacts_dir=root / paths["artifacts_dir"],
        models_dir=root / paths["models_dir"],
        metrics_dir=root / paths["metrics_dir"],
        predictions_dir=root / paths["predictions_dir"],
        reports_dir=root / paths["reports_dir"],
        metadata_dir=root / paths["metadata_dir"],
        docs_dir=root / paths["docs_dir"],
        training_limits=dict(raw.get("training_limits", {})),
    )


def ensure_ml_artifact_dirs(cfg: MLConfig) -> None:
    for d in (
        cfg.artifacts_dir,
        cfg.models_dir,
        cfg.metrics_dir,
        cfg.predictions_dir,
        cfg.reports_dir,
        cfg.metadata_dir,
        cfg.docs_dir,
        cfg.docs_dir / "research",
    ):
        Path(d).mkdir(parents=True, exist_ok=True)


def load_task_contract(task_yaml: Path) -> TaskContract:
    raw = yaml.safe_load(task_yaml.read_text(encoding="utf-8"))
    return TaskContract(
        task_id=str(raw["task_id"]),
        task_name=str(raw["task_name"]),
        task_type=str(raw["task_type"]),
        readiness_status=str(raw["readiness_status"]),
        business_objective=str(raw["business_objective"]),
        source_type=str(raw["source_type"]),
        physical_source_table=str(raw["physical_source_table"]),
        target_column=raw.get("target_column"),
        approved_features=tuple(raw.get("approved_features") or ()),
        excluded_features=tuple(raw.get("excluded_features") or ()),
        timestamp_column=raw.get("timestamp_column"),
        group_split_column=raw.get("group_split_column"),
        geographic_identity=str(raw["geographic_identity"]),
        units=str(raw["units"]),
        forecast_horizon=str(raw["forecast_horizon"]),
        input_frequency=str(raw["input_frequency"]),
        target_frequency=str(raw["target_frequency"]),
        split_strategy=str(raw["split_strategy"]),
        train_ratio=float(raw.get("train_ratio", 0.70)),
        val_ratio=float(raw.get("val_ratio", 0.15)),
        data_coverage=str(raw.get("data_coverage", "")),
        evaluation_metrics=tuple(raw.get("evaluation_metrics") or ("mae", "rmse", "r2")),
        known_limitations=tuple(raw.get("known_limitations") or ()),
        acceptance_criteria=dict(raw.get("acceptance_criteria") or {}),
        subgroups=tuple(raw.get("subgroups") or ()),
    )


def load_all_task_contracts(cfg: MLConfig) -> dict[str, TaskContract]:
    contracts: dict[str, TaskContract] = {}
    for p in sorted(Path(cfg.tasks_dir).rglob("task*.yaml")):
        tc = load_task_contract(p)
        contracts[tc.task_id] = tc
    return contracts
