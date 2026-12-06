"""Configuration loader for the GridGuard data engineering platform."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import posixpath
import re
import stat
from typing import Any

import yaml

_VERSION_RE = re.compile(r"^v[1-9][0-9]*(?:\.[0-9]+)?$")


def dataset_version_major(dataset_version: str) -> int:
    """Return integer major version from a version string such as 'v1', 'v3.1', or 'v4'."""
    if not _VERSION_RE.match(dataset_version):
        raise ValueError(f"Invalid dataset_version {dataset_version!r}")
    return int(dataset_version.lstrip("v").split(".", 1)[0])


def dataset_version_tuple(dataset_version: str) -> tuple[int, int]:
    """Return ``(major, minor)`` version tuple from strings like 'v5' -> (5, 0), 'v5.1' -> (5, 1)."""
    if not _VERSION_RE.match(dataset_version):
        raise ValueError(f"Invalid dataset_version {dataset_version!r}")
    parts = dataset_version.lstrip("v").split(".", 1)
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0


def is_version_at_least(dataset_version: str, major: int, minor: int = 0) -> bool:
    """Return True when ``dataset_version >= (major, minor)``."""
    return dataset_version_tuple(dataset_version) >= (major, minor)


def bronze_relative_subpath(config: "PipelineConfig", bronze_output_path: str | Path) -> tuple[str, ...]:
    """Return the subpath inside ``bronze_dir`` for any dataset version (v1..v4+)."""
    bronze_rel = Path(str(bronze_output_path))
    bronze_abs = bronze_rel if bronze_rel.is_absolute() else (config.project_root / bronze_rel)
    try:
        return bronze_abs.resolve().relative_to(config.bronze_dir.resolve()).parts
    except ValueError:
        parts = bronze_rel.parts
        if len(parts) >= 4 and parts[0] == "data" and parts[1] == "versions" and parts[3] == "bronze":
            return parts[4:]
        if len(parts) >= 2 and parts[:2] == ("data", "bronze"):
            return parts[2:]
        return parts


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
    exclude_patterns: tuple[str, ...] = ()
    ingestion: IngestionConfig = IngestionConfig()
    dataset_version: str = "v1"


def is_symlink_or_junction(path: Path) -> bool:
    """Return True if ``path`` is a POSIX symlink or Windows junction/reparse point."""
    try:
        if path.is_symlink():
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(path):
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            return True
    except OSError:
        return False
    return False


_is_symlink_or_junction = is_symlink_or_junction


def is_unsafe_source_path(path: Path, approved_root: Path) -> tuple[bool, str]:
    """Check whether ``path`` is a symlink/junction, broken link, or escapes ``approved_root``."""
    if is_symlink_or_junction(approved_root):
        return True, "approved_root_is_symlink_or_junction"
    try:
        root_resolved = approved_root.resolve(strict=True)
    except (OSError, RuntimeError):
        return True, "approved_root_missing_or_unresolvable"

    # Reject reparse points/symlinks anywhere between approved_root and path
    cur = path
    root_abs = approved_root.absolute()
    while True:
        if is_symlink_or_junction(cur):
            return True, "symlink_or_junction_rejected"
        if cur.absolute() == root_abs or cur.parent == cur:
            break
        cur = cur.parent

    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root_resolved)
    except ValueError:
        return True, "path_outside_approved_root"
    except (OSError, RuntimeError):
        return True, "missing_or_broken_path"
    return False, ""


def _assert_no_symlinks_in_hierarchy(base: Path, target: Path) -> None:
    """Reject symlinks or Windows junctions on ``target`` or any ancestor up to ``base``."""
    cur = target
    base_abs = base.absolute()
    while True:
        if _is_symlink_or_junction(cur):
            raise ValueError(f"Symlink or junction not permitted in versioned path: {cur}")
        if cur.absolute() == base_abs or cur.parent == cur:
            break
        cur = cur.parent


def _resolve(
    project_root: Path,
    raw_path: str,
    *,
    required_base: Path | None = None,
    frozen_dirs: tuple[Path, ...] = (),
) -> Path:
    path = Path(raw_path)
    resolved = path if path.is_absolute() else (project_root / path)
    if required_base is not None:
        _assert_no_symlinks_in_hierarchy(project_root, required_base)
        _assert_no_symlinks_in_hierarchy(project_root, resolved)
    resolved_real = resolved.resolve()
    root_real = project_root.resolve()
    if not resolved_real.is_relative_to(root_real):
        raise ValueError(f"Configured path escapes project_root: {raw_path!r}")
    if required_base is not None:
        req_real = required_base.resolve()
        if not resolved_real.is_relative_to(req_real):
            raise ValueError(f"Configured path {raw_path!r} escapes versioned directory {required_base}")
        for fdir in frozen_dirs:
            f_real = fdir.resolve()
            if resolved_real == f_real or resolved_real.is_relative_to(f_real) or f_real.is_relative_to(resolved_real):
                raise ValueError(f"Versioned path {raw_path!r} overlaps protected frozen/shared path {fdir}")
    return resolved


def _versioned_rel(raw_path: str, dataset_version: str) -> str:
    raw_posix = raw_path.replace("\\", "/")
    if raw_posix.startswith("/") or (len(raw_posix) >= 2 and raw_posix[1] == ":"):
        raise ValueError(f"Absolute path not permitted for versioned path: {raw_path!r}")
    norm = posixpath.normpath(raw_posix)
    if norm == ".." or norm.startswith("../") or norm == ".":
        raise ValueError(f"Path traversal escapes versioned root: {raw_path!r}")
    if dataset_version == "v1":
        return norm
    for prefix in ("data/", "metadata/", "logs/"):
        if norm.startswith(prefix):
            rest = norm[len(prefix):]
            return f"{prefix}versions/{dataset_version}/{rest}"
    raise ValueError(f"Versioned path {raw_path!r} must reside under data/, metadata/, or logs/")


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
    dataset_version: str = "v1",
) -> PipelineConfig:
    """Load and validate ``config/pipeline.yaml`` into a ``PipelineConfig``."""
    if not _VERSION_RE.match(dataset_version):
        raise ValueError(f"Invalid dataset_version {dataset_version!r}; expected format like 'v1' or 'v2'.")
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

    frozen_protected_dirs = tuple(
        root / rel
        for rel in (
            "data/raw", "data/bronze", "data/cleaned", "data/silver", "data/gold",
            "data/features", "data/model_ready", "data/simulation_ready",
            "data/quarantine", "metadata/dataset_registry.db",
        )
    )

    def _vpath(key: str, default: str) -> Path:
        raw_val = paths.get(key, default)
        v_rel = _versioned_rel(raw_val, dataset_version)
        if dataset_version == "v1":
            return _resolve(root, v_rel)
        top = v_rel.split("/", 1)[0]
        return _resolve(
            root,
            v_rel,
            required_base=root / top / "versions" / dataset_version,
            frozen_dirs=frozen_protected_dirs,
        )

    is_v4_plus = dataset_version_major(dataset_version) >= 4

    return PipelineConfig(
        project_root=root,
        dataset_version=dataset_version,
        source_roots=tuple(_resolve(root, p) for p in paths.get("source_roots", ["data/raw"])),
        bronze_dir=_vpath("bronze_dir", "data/bronze") if is_v4_plus else _resolve(root, paths.get("bronze_dir", "data/bronze")),
        cleaned_dir=_vpath("cleaned_dir", "data/cleaned") if is_v4_plus else _resolve(root, paths.get("cleaned_dir", "data/cleaned")),
        silver_dir=_vpath("silver_dir", "data/silver"),
        gold_dir=_vpath("gold_dir", "data/gold"),
        features_dir=_vpath("features_dir", "data/features"),
        model_ready_dir=_vpath("model_ready_dir", "data/model_ready"),
        simulation_ready_dir=_vpath("simulation_ready_dir", "data/simulation_ready"),
        quarantine_dir=_vpath("quarantine_dir", "data/quarantine"),
        cleaning_rules_dir=_resolve(root, paths.get("cleaning_rules_dir", "config/cleaning_rules")),
        cleaning_report_json=_vpath("cleaning_report_json", "data/quality_reports/cleaning_report.json"),
        cleaning_summary_md=_vpath("cleaning_summary_md", "data/quality_reports/cleaning_summary.md"),
        cleaning_log=_vpath("cleaning_log", "logs/cleaning.log"),
        unit_mappings_yaml=_resolve(root, paths.get("unit_mappings_yaml", "config/unit_mappings/units.yaml")),
        geography_dict_yaml=_resolve(
            root, paths.get("geography_dict_yaml", "catalog/dictionaries/geography_and_assets.yaml")
        ),
        silver_lineage_json=_vpath("silver_lineage_json", "metadata/silver_lineage.json"),
        silver_report_json=_vpath("silver_report_json", "data/quality_reports/silver_report.json"),
        silver_log=_vpath("silver_log", "logs/silver.log"),
        reconciliation_report_json=_vpath("reconciliation_report_json", "data/quality_reports/reconciliation_report.json"),
        reconciliation_summary_md=_vpath("reconciliation_summary_md", "data/quality_reports/reconciliation_summary.md"),
        reconciliation_log=_vpath("reconciliation_log", "logs/reconciliation.log"),
        gold_lineage_json=_vpath("gold_lineage_json", "metadata/gold_lineage.json"),
        gold_report_json=_vpath("gold_report_json", "data/quality_reports/gold_report.json"),
        gold_log=_vpath("gold_log", "logs/gold.log"),
        features_lineage_json=_vpath("features_lineage_json", "metadata/features_lineage.json"),
        features_report_json=_vpath("features_report_json", "data/quality_reports/features_report.json"),
        features_log=_vpath("features_log", "logs/features.log"),
        model_ready_report_json=_vpath("model_ready_report_json", "data/quality_reports/model_ready_report.json"),
        model_ready_log=_vpath("model_ready_log", "logs/model_ready.log"),
        simulation_report_json=_vpath("simulation_report_json", "data/quality_reports/simulation_prep_report.json"),
        simulation_log=_vpath("simulation_log", "logs/simulation_prep.log"),
        master_quality_report_json=_vpath("master_quality_report_json", "data/quality_reports/pipeline_quality_report.json"),
        master_quality_report_md=_vpath("master_quality_report_md", "data/quality_reports/pipeline_quality_report.md"),
        master_lineage_json=_vpath("master_lineage_json", "metadata/pipeline_lineage.json"),
        orchestration_log=_vpath("orchestration_log", "logs/pipeline.log"),
        manifest_csv=_vpath("source_manifest_csv", "metadata/manifests/source_manifest.csv"),
        manifest_json=_vpath("source_manifest_json", "metadata/manifests/source_manifest.json"),
        discovery_report_json=_vpath("discovery_report_json", "metadata/discovery_report.json"),
        ingestion_report_json=_vpath("ingestion_report_json", "metadata/ingestion_report.json"),
        registry_db=_vpath("registry_db", "metadata/dataset_registry.db"),
        discovery_log=_vpath("discovery_log", "logs/source_discovery.log"),
        ingestion_log=_vpath("ingestion_log", "logs/ingestion.log"),
        catalog_schemas_dir=_resolve(root, paths.get("catalog_schemas_dir", "catalog/schemas")),
        quality_reports_dir=_vpath("quality_reports_dir", "data/quality_reports"),
        profiles_dir=_vpath("profiles_dir", "data/quality_reports/profiles"),
        consolidated_profile_json=_vpath("consolidated_profile_json", "data/quality_reports/consolidated_profiling_report.json"),
        consolidated_profile_md=_vpath("consolidated_profile_md", "data/quality_reports/consolidated_profiling_summary.md"),
        profiling_log=_vpath("profiling_log", "logs/profiling.log"),
        quality_rules_dir=_resolve(root, paths.get("quality_rules_dir", "config/quality_rules")),
        catalog_contracts_dir=_resolve(root, paths.get("catalog_contracts_dir", "catalog/contracts")),
        validation_report_json=_vpath("validation_report_json", "data/quality_reports/validation_report.json"),
        validation_summary_md=_vpath("validation_summary_md", "data/quality_reports/validation_summary.md"),
        validation_log=_vpath("validation_log", "logs/validation.log"),
        platform_directories=tuple(
            _resolve(
                root,
                p if (dataset_version == "v1" or not p.replace("\\", "/").startswith(("data/", "metadata/", "logs/")))
                else _versioned_rel(p, dataset_version),
            )
            for p in raw.get("platform_directories", [])
        ),
        supported_extensions=extensions,
        extension_to_format=ext_map,
        checksum_chunk_size_bytes=int(discovery.get("checksum_chunk_size_bytes", 1_048_576)),
        classification_rules=rules,
        exclude_patterns=tuple(str(p) for p in discovery.get("exclude_patterns", [])),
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
