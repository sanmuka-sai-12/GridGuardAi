"""SQLAlchemy ORM models across GridGuard's 6 PostgreSQL schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base with naming conventions for Alembic migrations."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


# ---------------------------------------------------------------------------
# 1. metadata schema: Dataset registry, source files, checksums
# ---------------------------------------------------------------------------
class LogicalDataset(Base):
    __tablename__ = "logical_datasets"
    __table_args__ = {"schema": "metadata"}

    dataset_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    dataset_family: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class SourceFile(Base):
    __tablename__ = "source_files"
    __table_args__ = (
        UniqueConstraint("relative_path", name="uq_source_files_relative_path"),
        Index("ix_metadata_source_files_sha256", "sha256"),
        Index("ix_metadata_source_files_dataset_id", "dataset_id"),
        {"schema": "metadata"},
    )

    source_file_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("metadata.logical_datasets.dataset_id"), nullable=False
    )
    relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    modified_time: Mapped[str] = mapped_column(String(64), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_format: Mapped[str] = mapped_column(String(32), nullable=False)
    dataset_family: Mapped[str] = mapped_column(String(64), nullable=False)
    classification_status: Mapped[str] = mapped_column(String(64), nullable=False)
    ingestion_status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_duplicate_content: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duplicate_group_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    first_discovered_at: Mapped[str] = mapped_column(String(64), nullable=False)
    last_seen_at: Mapped[str] = mapped_column(String(64), nullable=False)


# ---------------------------------------------------------------------------
# 2. pipeline schema: Pipeline runs, task runs, execution logs
# ---------------------------------------------------------------------------
class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = {"schema": "pipeline"}

    run_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stage_name: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[str] = mapped_column(String(64), nullable=False)
    completed_at: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class TaskRun(Base):
    __tablename__ = "task_runs"
    __table_args__ = {"schema": "pipeline"}

    task_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("pipeline.pipeline_runs.run_id"), nullable=False
    )
    source_file_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    task_name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ExecutionLog(Base):
    __tablename__ = "execution_logs"
    __table_args__ = {"schema": "pipeline"}

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("pipeline.pipeline_runs.run_id"), nullable=True
    )
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    logger_name: Mapped[str] = mapped_column(String(128), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# ---------------------------------------------------------------------------
# 3. quality schema: Validation results, duplicates, quarantine, profiling
# ---------------------------------------------------------------------------
class ValidationResult(Base):
    __tablename__ = "validation_results"
    __table_args__ = {"schema": "quality"}

    validation_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    table_key: Mapped[str] = mapped_column(String(255), nullable=False)
    contract_name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    passed_checks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_checks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    checked_at: Mapped[str] = mapped_column(String(64), nullable=False)


class DuplicateGroup(Base):
    __tablename__ = "duplicate_groups"
    __table_args__ = {"schema": "quality"}

    duplicate_group_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    relative_paths_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    detected_at: Mapped[str] = mapped_column(String(64), nullable=False)


class QuarantineSummary(Base):
    __tablename__ = "quarantine_summaries"
    __table_args__ = {"schema": "quality"}

    quarantine_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    table_key: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    quarantined_rows: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    quarantine_path: Mapped[str] = mapped_column(Text, nullable=False, default="")
    recorded_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ProfilingSummary(Base):
    __tablename__ = "profiling_summaries"
    __table_args__ = (
        UniqueConstraint("table_key", "file_hash", name="uq_profiling_table_hash"),
        {"schema": "quality"},
    )

    profile_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_family: Mapped[str] = mapped_column(String(64), nullable=False)
    table_key: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    row_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_row_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    null_cells_total: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    report_path: Mapped[str] = mapped_column(Text, nullable=False)
    profiled_at: Mapped[str] = mapped_column(String(64), nullable=False)


# ---------------------------------------------------------------------------
# 4. catalog schema: Dataset schemas, column dictionaries, units
# ---------------------------------------------------------------------------
class DatasetSchema(Base):
    __tablename__ = "dataset_schemas"
    __table_args__ = (
        UniqueConstraint("table_key", "schema_fingerprint", name="uq_catalog_table_fingerprint"),
        {"schema": "catalog"},
    )

    schema_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_family: Mapped[str] = mapped_column(String(64), nullable=False)
    table_key: Mapped[str] = mapped_column(String(255), nullable=False)
    schema_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)
    evolution_status: Mapped[str] = mapped_column(String(32), nullable=False)
    columns_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    captured_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ColumnDictionary(Base):
    __tablename__ = "column_dictionaries"
    __table_args__ = (
        UniqueConstraint("dataset_id", "table_key", "column_name", name="uq_catalog_col_dict"),
        {"schema": "catalog"},
    )

    column_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    table_key: Mapped[str] = mapped_column(String(255), nullable=False)
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    inferred_type: Mapped[str] = mapped_column(String(32), nullable=False)
    semantic_role: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    nullable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_pk_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fk_target: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class UnitDefinition(Base):
    __tablename__ = "units"
    __table_args__ = {"schema": "catalog"}

    unit_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    domain: Mapped[str] = mapped_column(String(64), nullable=False)
    standard_unit: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


# ---------------------------------------------------------------------------
# 5. energy schema: Published operational summaries & reference metadata
# ---------------------------------------------------------------------------
class PublishedOperationalSummary(Base):
    __tablename__ = "published_operational_summaries"
    __table_args__ = {"schema": "energy"}

    summary_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_id: Mapped[str] = mapped_column(String(128), nullable=False)
    gold_parquet_path: Mapped[str] = mapped_column(Text, nullable=False, default="")
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    published_at: Mapped[str] = mapped_column(String(64), nullable=False)


class EquipmentReference(Base):
    __tablename__ = "equipment_references"
    __table_args__ = {"schema": "energy"}

    reference_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    equipment_type: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    rated_capacity_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    specs_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


# ---------------------------------------------------------------------------
# 6. gridguard schema: Scenarios, optimization results, simulation records
# ---------------------------------------------------------------------------
class ScenarioRecord(Base):
    __tablename__ = "scenarios"
    __table_args__ = {"schema": "gridguard"}

    scenario_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    scenario_type: Mapped[str] = mapped_column(String(64), nullable=False)
    network_name: Mapped[str] = mapped_column(String(128), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class OptimizationResult(Base):
    __tablename__ = "optimization_results"
    __table_args__ = {"schema": "gridguard"}

    optimization_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("gridguard.scenarios.scenario_id"), nullable=False
    )
    solver_name: Mapped[str] = mapped_column(String(64), nullable=False)
    objective_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    solve_time_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    feasible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    schedule_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class SimulationRecord(Base):
    __tablename__ = "simulation_records"
    __table_args__ = {"schema": "gridguard"}

    simulation_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("gridguard.scenarios.scenario_id"), nullable=False
    )
    converged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_line_loading_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_bus_voltage_pu: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_bus_voltage_pu: Mapped[float | None] = mapped_column(Float, nullable=True)
    results_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    simulated_at: Mapped[str] = mapped_column(String(64), nullable=False)
