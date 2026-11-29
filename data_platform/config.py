"""Configuration loader for the GridGuard data engineering platform."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ClassificationRule:
    """Rule mapping a relative source path pattern to a logical dataset."""

    pattern: str
    dataset_id: str
    dataset_family: str
    description: str = ""


@dataclass(frozen=True)
class IngestionConfig:
    """Settings controlling Milestone 2 connectors and chunked reading."""

    chunk_size_rows: int = 100_000
    large_file_threshold_bytes: int = 26_214_400
    max_retries: int = 2
    encoding_fallbacks: tuple[str, ...] = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    candidate_delimiters: tuple[str, ...] = (",", ";", "\t", "|")


@dataclass(frozen=True)
class PipelineConfig:
    """Resolved pipeline configuration rooted at ``project_root``."""

    project_root: Path
    source_roots: tuple[Path, ...]
    bronze_dir: Path
    cleaned_dir: Path
    silver_dir: Path
    gold_dir: Path
    features_dir: Path
    model_ready_dir: Path
    simulation_ready_dir: Path
    quarantine_dir: Path
    cleaning_rules_dir: Path
    cleaning_report_json: Path
    cleaning_summary_md: Path
    cleaning_log: Path
    unit_mappings_yaml: Path
    geography_dict_yaml: Path
    silver_lineage_json: Path
    silver_report_json: Path
    silver_log: Path
    reconciliation_report_json: Path
    reconciliation_summary_md: Path
    reconciliation_log: Path
    gold_lineage_json: Path
    gold_report_json: Path
    gold_log: Path
    features_lineage_json: Path
    features_report_json: Path
    features_log: Path
    model_ready_report_json: Path
    model_ready_log: Path
    simulation_report_json: Path
    simulation_log: Path
    master_quality_report_json: Path
    master_quality_report_md: Path
    master_lineage_json: Path
    orchestration_log: Path
    manifest_csv: Path
    manifest_json: Path
    discovery_report_json: Path
    ingestion_report_json: Path
    registry_db: Path
    discovery_log: Path
    ingestion_log: Path
    catalog_schemas_dir: Path
    quality_reports_dir: Path
    profiles_dir: Path
    consolidated_profile_json: Path
    consolidated_profile_md: Path
    profiling_log: Path
    quality_rules_dir: Path
    catalog_contracts_dir: Path
    validation_report_json: Path
    validation_summary_md: Path
    validation_log: Path
    platform_directories: tuple[Path, ...]
    supported_extensions: tuple[str, ...]
    extension_to_format: dict[str, str]
    checksum_chunk_size_bytes: int
    classification_rules: tuple[ClassificationRule, ...]
    ingestion: IngestionConfig = IngestionConfig()


def _resolve(project_root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else project_root / path


def load_classification_rules(rules_path: Path) -> tuple[ClassificationRule, ...]:
    """Load dataset classification rules from YAML."""
    if not rules_path.exists():
        raise FileNotFoundError(f"Classification config not found: {rules_path}")
    with rules_path.open("r", encoding="utf-8") as fh:
        payload: dict[str, Any] = yaml.safe_load(fh) or {}
    rules: list[ClassificationRule] = []
    for item in payload.get("rules", []):
        rules.append(
            ClassificationRule(
                pattern=str(item["pattern"]),
                dataset_id=str(item["dataset_id"]),
                dataset_family=str(item["dataset_family"]),
                description=str(item.get("description", "")),
            )
        )
    return tuple(rules)


def load_pipeline_config(
    project_root: Path | None = None,
    config_path: Path | None = None,
) -> PipelineConfig:
    """Load and validate ``config/pipeline.yaml`` into a ``PipelineConfig``."""
    root = (project_root or Path(__file__).resolve().parents[1]).resolve()
    cfg_file = config_path or (root / "config" / "pipeline.yaml")
    if not cfg_file.exists():
        raise FileNotFoundError(f"Pipeline config not found: {cfg_file}")

    with cfg_file.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    paths = raw.get("paths", {})
    discovery = raw.get("discovery", {})
    ing = raw.get("ingestion", {})

    rules_path = _resolve(
        root,
        str(discovery.get("classification_config", "config/sources/dataset_classification.yaml")),
    )
    rules = load_classification_rules(rules_path)

    extensions = tuple(
        ext.lower() if ext.startswith(".") else f".{ext.lower()}"
        for ext in discovery.get("supported_extensions", [".csv", ".xlsx", ".xls", ".pdf"])
    )
    ext_map = {
        (k.lower() if k.startswith(".") else f".{k.lower()}"): str(v)
        for k, v in discovery.get("extension_to_format", {}).items()
    }

    return PipelineConfig(
        project_root=root,
        source_roots=tuple(_resolve(root, p) for p in paths.get("source_roots", ["data/raw"])),
        bronze_dir=_resolve(root, paths.get("bronze_dir", "data/bronze")),
        cleaned_dir=_resolve(root, paths.get("cleaned_dir", "data/cleaned")),
        silver_dir=_resolve(root, paths.get("silver_dir", "data/silver")),
        gold_dir=_resolve(root, paths.get("gold_dir", "data/gold")),
        features_dir=_resolve(root, paths.get("features_dir", "data/features")),
        model_ready_dir=_resolve(root, paths.get("model_ready_dir", "data/model_ready")),
        simulation_ready_dir=_resolve(root, paths.get("simulation_ready_dir", "data/simulation_ready")),
        quarantine_dir=_resolve(root, paths.get("quarantine_dir", "data/quarantine")),
        cleaning_rules_dir=_resolve(root, paths.get("cleaning_rules_dir", "config/cleaning_rules")),
        cleaning_report_json=_resolve(
            root, paths.get("cleaning_report_json", "data/quality_reports/cleaning_report.json")
        ),
        cleaning_summary_md=_resolve(
            root, paths.get("cleaning_summary_md", "data/quality_reports/cleaning_summary.md")
        ),
        cleaning_log=_resolve(root, paths.get("cleaning_log", "logs/cleaning.log")),
        unit_mappings_yaml=_resolve(root, paths.get("unit_mappings_yaml", "config/unit_mappings/units.yaml")),
        geography_dict_yaml=_resolve(
            root, paths.get("geography_dict_yaml", "catalog/dictionaries/geography_and_assets.yaml")
        ),
        silver_lineage_json=_resolve(root, paths.get("silver_lineage_json", "metadata/silver_lineage.json")),
        silver_report_json=_resolve(root, paths.get("silver_report_json", "data/quality_reports/silver_report.json")),
        silver_log=_resolve(root, paths.get("silver_log", "logs/silver.log")),
        reconciliation_report_json=_resolve(
            root, paths.get("reconciliation_report_json", "data/quality_reports/reconciliation_report.json")
        ),
        reconciliation_summary_md=_resolve(
            root, paths.get("reconciliation_summary_md", "data/quality_reports/reconciliation_summary.md")
        ),
        reconciliation_log=_resolve(root, paths.get("reconciliation_log", "logs/reconciliation.log")),
        gold_lineage_json=_resolve(root, paths.get("gold_lineage_json", "metadata/gold_lineage.json")),
        gold_report_json=_resolve(root, paths.get("gold_report_json", "data/quality_reports/gold_report.json")),
        gold_log=_resolve(root, paths.get("gold_log", "logs/gold.log")),
        features_lineage_json=_resolve(root, paths.get("features_lineage_json", "metadata/features_lineage.json")),
        features_report_json=_resolve(root, paths.get("features_report_json", "data/quality_reports/features_report.json")),
        features_log=_resolve(root, paths.get("features_log", "logs/features.log")),
        model_ready_report_json=_resolve(
            root, paths.get("model_ready_report_json", "data/quality_reports/model_ready_report.json")
        ),
        model_ready_log=_resolve(root, paths.get("model_ready_log", "logs/model_ready.log")),
        simulation_report_json=_resolve(
            root, paths.get("simulation_report_json", "data/quality_reports/simulation_prep_report.json")
        ),
        simulation_log=_resolve(root, paths.get("simulation_log", "logs/simulation_prep.log")),
        master_quality_report_json=_resolve(
            root, paths.get("master_quality_report_json", "data/quality_reports/pipeline_quality_report.json")
        ),
        master_quality_report_md=_resolve(
            root, paths.get("master_quality_report_md", "data/quality_reports/pipeline_quality_report.md")
        ),
        master_lineage_json=_resolve(root, paths.get("master_lineage_json", "metadata/pipeline_lineage.json")),
        orchestration_log=_resolve(root, paths.get("orchestration_log", "logs/pipeline.log")),
        manifest_csv=_resolve(root, paths.get("source_manifest_csv", "metadata/manifests/source_manifest.csv")),
        manifest_json=_resolve(root, paths.get("source_manifest_json", "metadata/manifests/source_manifest.json")),
        discovery_report_json=_resolve(root, paths.get("discovery_report_json", "metadata/discovery_report.json")),
        ingestion_report_json=_resolve(root, paths.get("ingestion_report_json", "metadata/ingestion_report.json")),
        registry_db=_resolve(root, paths.get("registry_db", "metadata/dataset_registry.db")),
        discovery_log=_resolve(root, paths.get("discovery_log", "logs/source_discovery.log")),
        ingestion_log=_resolve(root, paths.get("ingestion_log", "logs/ingestion.log")),
        catalog_schemas_dir=_resolve(root, paths.get("catalog_schemas_dir", "catalog/schemas")),
        quality_reports_dir=_resolve(root, paths.get("quality_reports_dir", "data/quality_reports")),
        profiles_dir=_resolve(root, paths.get("profiles_dir", "data/quality_reports/profiles")),
        consolidated_profile_json=_resolve(
            root, paths.get("consolidated_profile_json", "data/quality_reports/consolidated_profiling_report.json")
        ),
        consolidated_profile_md=_resolve(
            root, paths.get("consolidated_profile_md", "data/quality_reports/consolidated_profiling_summary.md")
        ),
        profiling_log=_resolve(root, paths.get("profiling_log", "logs/profiling.log")),
        quality_rules_dir=_resolve(root, paths.get("quality_rules_dir", "config/quality_rules")),
        catalog_contracts_dir=_resolve(root, paths.get("catalog_contracts_dir", "catalog/contracts")),
        validation_report_json=_resolve(
            root, paths.get("validation_report_json", "data/quality_reports/validation_report.json")
        ),
        validation_summary_md=_resolve(
            root, paths.get("validation_summary_md", "data/quality_reports/validation_summary.md")
        ),
        validation_log=_resolve(root, paths.get("validation_log", "logs/validation.log")),
        platform_directories=tuple(_resolve(root, p) for p in raw.get("platform_directories", [])),
        supported_extensions=extensions,
        extension_to_format=ext_map,
        checksum_chunk_size_bytes=int(discovery.get("checksum_chunk_size_bytes", 1_048_576)),
        classification_rules=rules,
        ingestion=IngestionConfig(
            chunk_size_rows=int(ing.get("chunk_size_rows", 100_000)),
            large_file_threshold_bytes=int(ing.get("large_file_threshold_bytes", 26_214_400)),
            max_retries=int(ing.get("max_retries", 2)),
            encoding_fallbacks=tuple(ing.get("encoding_fallbacks", ["utf-8-sig", "utf-8", "cp1252", "latin-1"])),
            candidate_delimiters=tuple(ing.get("candidate_delimiters", [",", ";", "\t", "|"])),
        ),
    )


def ensure_platform_directories(config: PipelineConfig) -> list[Path]:
    """Create all configured platform directories idempotently."""
    created: list[Path] = []
    required_parents = [
        config.bronze_dir,
        config.cleaned_dir,
        config.silver_dir,
        config.gold_dir,
        config.features_dir,
        config.model_ready_dir,
        config.simulation_ready_dir,
        config.quarantine_dir,
        config.silver_log.parent,
        config.reconciliation_log.parent,
        config.gold_log.parent,
        config.features_log.parent,
        config.model_ready_log.parent,
        config.simulation_log.parent,
        config.orchestration_log.parent,
        config.cleaning_rules_dir,
        config.cleaning_log.parent,
        config.manifest_csv.parent,
        config.manifest_json.parent,
        config.discovery_report_json.parent,
        config.ingestion_report_json.parent,
        config.registry_db.parent,
        config.discovery_log.parent,
        config.ingestion_log.parent,
        config.catalog_schemas_dir,
        config.profiles_dir,
        config.profiling_log.parent,
        config.quality_rules_dir,
        config.catalog_contracts_dir,
        config.validation_log.parent,
    ]
    for directory in [*config.platform_directories, *required_parents]:
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            created.append(directory)
    return created
