"""Release A SQLAlchemy ORM models for dataset catalog, lineage, and missing-data intelligence."""

from __future__ import annotations

from typing import Any

from sqlalchemy import BigInteger, Boolean, Float, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from data_platform.db.models import Base


class DatasetCatalogRecord(Base):
    """Unified dataset catalog metadata in ``metadata.dataset_catalog``."""

    __tablename__ = "dataset_catalog"
    __table_args__ = {"schema": "metadata"}

    catalog_key: Mapped[str] = mapped_column(String(192), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(128), index=True)
    dataset_family: Mapped[str] = mapped_column(String(64), index=True)
    layer: Mapped[str] = mapped_column(String(32), index=True)
    table_name: Mapped[str] = mapped_column(String(160))
    source_url: Mapped[str] = mapped_column(Text, default="")
    license_status: Mapped[str] = mapped_column(String(64), default="UNVERIFIED")
    geographic_coverage: Mapped[str] = mapped_column(String(128), default="")
    time_resolution: Mapped[str] = mapped_column(String(64), default="")
    timezone: Mapped[str] = mapped_column(String(64), default="")
    row_count: Mapped[int] = mapped_column(BigInteger, default=0)
    column_count: Mapped[int] = mapped_column(Integer, default=0)
    date_min: Mapped[str] = mapped_column(String(64), default="")
    date_max: Mapped[str] = mapped_column(String(64), default="")
    units_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    quality_grade: Mapped[str] = mapped_column(String(32), default="UNKNOWN")
    ml_readiness: Mapped[str] = mapped_column(String(64), default="NEEDS_INVESTIGATION")
    updated_at: Mapped[str] = mapped_column(String(64))


class SourceLineageRecord(Base):
    """File-to-Bronze-to-Silver lineage record in ``metadata.source_lineage``."""

    __tablename__ = "source_lineage"
    __table_args__ = {"schema": "metadata"}

    lineage_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    source_file_id: Mapped[str] = mapped_column(String(128), index=True)
    dataset_id: Mapped[str] = mapped_column(String(128), index=True)
    relative_path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(128))
    bronze_table: Mapped[str] = mapped_column(String(160))
    silver_table: Mapped[str] = mapped_column(String(160), index=True)
    record_count: Mapped[int] = mapped_column(BigInteger, default=0)
    recorded_at: Mapped[str] = mapped_column(String(64))


class TransformationRegistryRecord(Base):
    """Registered transformation step in ``metadata.transformation_registry``."""

    __tablename__ = "transformation_registry"
    __table_args__ = {"schema": "metadata"}

    transform_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    stage: Mapped[str] = mapped_column(String(32), index=True)
    target_table: Mapped[str] = mapped_column(String(160), index=True)
    source_tables_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    script_path: Mapped[str] = mapped_column(String(256))
    code_sha256: Mapped[str] = mapped_column(String(128))
    config_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", index=True)
    dataset_version: Mapped[str] = mapped_column(String(32), default="v5.1")
    input_artifact_sha256: Mapped[str] = mapped_column(String(128), default="")
    output_artifact_sha256: Mapped[str] = mapped_column(String(128), default="")
    rules_summary: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[str] = mapped_column(String(64))


class ColumnLineageRecord(Base):
    """Column-level upstream dependency in ``metadata.column_lineage``."""

    __tablename__ = "column_lineage"
    __table_args__ = (
        Index("ix_column_lineage_target", "target_layer", "target_table", "target_column"),
        {"schema": "metadata"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_layer: Mapped[str] = mapped_column(String(32))
    target_table: Mapped[str] = mapped_column(String(160))
    target_column: Mapped[str] = mapped_column(String(160))
    upstream_layer: Mapped[str] = mapped_column(String(32))
    upstream_table: Mapped[str] = mapped_column(String(160))
    upstream_column: Mapped[str] = mapped_column(String(160))
    derivation_rule: Mapped[str] = mapped_column(Text, default="")
    is_target_variable: Mapped[bool] = mapped_column(Boolean, default=False)
    recorded_at: Mapped[str] = mapped_column(String(64))


class PipelineRunLineageRecord(Base):
    """Execution provenance summary in ``metadata.pipeline_run_lineage``."""

    __tablename__ = "pipeline_run_lineage"
    __table_args__ = {"schema": "metadata"}

    run_lineage_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    release_tag: Mapped[str] = mapped_column(String(32), index=True)
    dataset_version: Mapped[str] = mapped_column(String(32))
    config_sha256: Mapped[str] = mapped_column(String(128))
    manifest_status: Mapped[str] = mapped_column(String(64))
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    recorded_at: Mapped[str] = mapped_column(String(64))


class MissingDataEventRecord(Base):
    """Classified missing-data event and policy record in ``quality.missing_data_events``."""

    __tablename__ = "missing_data_events"
    __table_args__ = (
        Index("ix_missing_events_table_col", "layer", "table_name", "column_name"),
        {"schema": "quality"},
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    layer: Mapped[str] = mapped_column(String(32))
    table_name: Mapped[str] = mapped_column(String(160))
    column_name: Mapped[str] = mapped_column(String(160))
    missing_category: Mapped[str] = mapped_column(String(64), index=True)
    missing_count: Mapped[int] = mapped_column(BigInteger, default=0)
    total_rows: Mapped[int] = mapped_column(BigInteger, default=0)
    missing_pct: Mapped[float] = mapped_column(Float, default=0.0)
    imputation_policy: Mapped[str] = mapped_column(String(64))
    window_start: Mapped[str] = mapped_column(String(64), default="")
    window_end: Mapped[str] = mapped_column(String(64), default="")
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    recorded_at: Mapped[str] = mapped_column(String(64))


class SolarCorrectionEventRecord(Base):
    """Per-hour SOL-001 root-cause and correction provenance in ``quality.solar_correction_events``."""

    __tablename__ = "solar_correction_events"
    __table_args__ = (
        Index("ix_solar_corr_ts_reason", "timestamp_hour", "root_cause_category"),
        {"schema": "quality"},
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    dataset_version: Mapped[str] = mapped_column(String(32), index=True)
    remediation_run_id: Mapped[str] = mapped_column(String(128), index=True)
    timestamp_hour: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(64))
    solar_mw_raw: Mapped[float] = mapped_column(Float, default=0.0)
    solar_mw_corrected: Mapped[float] = mapped_column(Float, default=0.0)
    max_india_solar_elevation_deg: Mapped[float] = mapped_column(Float, default=0.0)
    astronomic_night_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    solar_correction_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    root_cause_category: Mapped[str] = mapped_column(String(64))
    solar_correction_reason: Mapped[str] = mapped_column(String(128), default="")
    recorded_at: Mapped[str] = mapped_column(String(64))


class SolarInvestigationResultRecord(Base):
    """Aggregated SOL-001 root-cause verification metrics in ``quality.solar_investigation_results``."""

    __tablename__ = "solar_investigation_results"
    __table_args__ = {"schema": "quality"}

    investigation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    dataset_version: Mapped[str] = mapped_column(String(32), index=True)
    remediation_run_id: Mapped[str] = mapped_column(String(128), index=True)
    dimension: Mapped[str] = mapped_column(String(64), index=True)
    finding_key: Mapped[str] = mapped_column(String(128))
    record_count: Mapped[int] = mapped_column(BigInteger, default=0)
    max_solar_mw: Mapped[float] = mapped_column(Float, default=0.0)
    verification_status: Mapped[str] = mapped_column(String(32))
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    recorded_at: Mapped[str] = mapped_column(String(64))


class FeatureExclusionRegistryRecord(Base):
    """Excluded predictor contract registry in ``metadata.feature_exclusion_registry``."""

    __tablename__ = "feature_exclusion_registry"
    __table_args__ = (
        Index("ix_feat_excl_task_feat", "task_id", "feature_name"),
        {"schema": "metadata"},
    )

    exclusion_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(128), index=True)
    feature_name: Mapped[str] = mapped_column(String(160))
    feature_status: Mapped[str] = mapped_column(String(32), index=True)
    exclusion_reason: Mapped[str] = mapped_column(Text, default="")
    target_correlation: Mapped[float] = mapped_column(Float, default=0.0)
    audit_run_id: Mapped[str] = mapped_column(String(128), index=True)
    recorded_at: Mapped[str] = mapped_column(String(64))


class FeatureAuditResultRecord(Base):
    """Per-predictor ML feature audit in ``metadata.feature_audit_results``."""

    __tablename__ = "feature_audit_results"
    __table_args__ = (
        Index("ix_feat_audit_task_feat", "task_id", "feature_name"),
        {"schema": "metadata"},
    )

    audit_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(128), index=True)
    feature_name: Mapped[str] = mapped_column(String(160))
    feature_category: Mapped[str] = mapped_column(String(64))
    feature_status: Mapped[str] = mapped_column(String(32), index=True)
    decision: Mapped[str] = mapped_column(String(64))
    target_correlation: Mapped[float] = mapped_column(Float, default=0.0)
    rationale: Mapped[str] = mapped_column(Text, default="")
    audit_run_id: Mapped[str] = mapped_column(String(128), index=True)
    recorded_at: Mapped[str] = mapped_column(String(64))


class RemediationRunRecord(Base):
    """Execution provenance for v5.2 remediation releases in ``metadata.remediation_runs``."""

    __tablename__ = "remediation_runs"
    __table_args__ = {"schema": "metadata"}

    remediation_run_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    dataset_version: Mapped[str] = mapped_column(String(32), index=True)
    target_defect: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32))
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    started_at: Mapped[str] = mapped_column(String(64))
    completed_at: Mapped[str] = mapped_column(String(64))
