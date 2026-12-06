"""Add v5.2 remediation tables and transformation_registry status columns.

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "c2d3e4f5a6b7"
down_revision = "b1c2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("transformation_registry", sa.Column("status", sa.String(length=32), nullable=False, server_default="ACTIVE"), schema="metadata")
    op.add_column("transformation_registry", sa.Column("dataset_version", sa.String(length=32), nullable=False, server_default="v5.1"), schema="metadata")
    op.add_column("transformation_registry", sa.Column("input_artifact_sha256", sa.String(length=128), nullable=False, server_default=""), schema="metadata")
    op.add_column("transformation_registry", sa.Column("output_artifact_sha256", sa.String(length=128), nullable=False, server_default=""), schema="metadata")
    op.create_index(op.f("ix_metadata_transformation_registry_status"), "transformation_registry", ["status"], schema="metadata")

    op.create_table(
        "solar_correction_events",
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("dataset_version", sa.String(length=32), nullable=False),
        sa.Column("remediation_run_id", sa.String(length=128), nullable=False),
        sa.Column("timestamp_hour", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("solar_mw_raw", sa.Float(), nullable=False),
        sa.Column("solar_mw_corrected", sa.Float(), nullable=False),
        sa.Column("max_india_solar_elevation_deg", sa.Float(), nullable=False),
        sa.Column("astronomic_night_verified", sa.Boolean(), nullable=False),
        sa.Column("solar_correction_flag", sa.Boolean(), nullable=False),
        sa.Column("root_cause_category", sa.String(length=64), nullable=False),
        sa.Column("solar_correction_reason", sa.String(length=128), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
        schema="quality",
    )
    op.create_index(op.f("ix_quality_solar_correction_events_dataset_version"), "solar_correction_events", ["dataset_version"], schema="quality")
    op.create_index(op.f("ix_quality_solar_correction_events_remediation_run_id"), "solar_correction_events", ["remediation_run_id"], schema="quality")
    op.create_index(op.f("ix_quality_solar_correction_events_timestamp_hour"), "solar_correction_events", ["timestamp_hour"], schema="quality")
    op.create_index("ix_solar_corr_ts_reason", "solar_correction_events", ["timestamp_hour", "root_cause_category"], schema="quality")

    op.create_table(
        "solar_investigation_results",
        sa.Column("investigation_id", sa.String(length=128), nullable=False),
        sa.Column("dataset_version", sa.String(length=32), nullable=False),
        sa.Column("remediation_run_id", sa.String(length=128), nullable=False),
        sa.Column("dimension", sa.String(length=64), nullable=False),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("record_count", sa.BigInteger(), nullable=False),
        sa.Column("max_solar_mw", sa.Float(), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("investigation_id"),
        schema="quality",
    )
    op.create_index(op.f("ix_quality_solar_investigation_results_dataset_version"), "solar_investigation_results", ["dataset_version"], schema="quality")
    op.create_index(op.f("ix_quality_solar_investigation_results_remediation_run_id"), "solar_investigation_results", ["remediation_run_id"], schema="quality")
    op.create_index(op.f("ix_quality_solar_investigation_results_dimension"), "solar_investigation_results", ["dimension"], schema="quality")

    op.create_table(
        "feature_exclusion_registry",
        sa.Column("exclusion_id", sa.String(length=128), nullable=False),
        sa.Column("task_id", sa.String(length=128), nullable=False),
        sa.Column("feature_name", sa.String(length=160), nullable=False),
        sa.Column("feature_status", sa.String(length=32), nullable=False),
        sa.Column("exclusion_reason", sa.Text(), nullable=False),
        sa.Column("target_correlation", sa.Float(), nullable=False),
        sa.Column("audit_run_id", sa.String(length=128), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("exclusion_id"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_feature_exclusion_registry_task_id"), "feature_exclusion_registry", ["task_id"], schema="metadata")
    op.create_index(op.f("ix_metadata_feature_exclusion_registry_feature_status"), "feature_exclusion_registry", ["feature_status"], schema="metadata")
    op.create_index(op.f("ix_metadata_feature_exclusion_registry_audit_run_id"), "feature_exclusion_registry", ["audit_run_id"], schema="metadata")
    op.create_index("ix_feat_excl_task_feat", "feature_exclusion_registry", ["task_id", "feature_name"], schema="metadata")

    op.create_table(
        "feature_audit_results",
        sa.Column("audit_id", sa.String(length=128), nullable=False),
        sa.Column("task_id", sa.String(length=128), nullable=False),
        sa.Column("feature_name", sa.String(length=160), nullable=False),
        sa.Column("feature_category", sa.String(length=64), nullable=False),
        sa.Column("feature_status", sa.String(length=32), nullable=False),
        sa.Column("decision", sa.String(length=64), nullable=False),
        sa.Column("target_correlation", sa.Float(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("audit_run_id", sa.String(length=128), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("audit_id"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_feature_audit_results_task_id"), "feature_audit_results", ["task_id"], schema="metadata")
    op.create_index(op.f("ix_metadata_feature_audit_results_feature_status"), "feature_audit_results", ["feature_status"], schema="metadata")
    op.create_index(op.f("ix_metadata_feature_audit_results_audit_run_id"), "feature_audit_results", ["audit_run_id"], schema="metadata")
    op.create_index("ix_feat_audit_task_feat", "feature_audit_results", ["task_id", "feature_name"], schema="metadata")

    op.create_table(
        "remediation_runs",
        sa.Column("remediation_run_id", sa.String(length=128), nullable=False),
        sa.Column("dataset_version", sa.String(length=32), nullable=False),
        sa.Column("target_defect", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.String(length=64), nullable=False),
        sa.Column("completed_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("remediation_run_id"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_remediation_runs_dataset_version"), "remediation_runs", ["dataset_version"], schema="metadata")

    for tbl in (
        "quality.solar_correction_events",
        "quality.solar_investigation_results",
        "metadata.feature_exclusion_registry",
        "metadata.feature_audit_results",
        "metadata.remediation_runs",
    ):
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE {tbl} TO gridguard_runtime")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE {tbl} TO gridguard_ingest")
        op.execute(f"GRANT SELECT ON TABLE {tbl} TO gridguard_readonly")


def downgrade() -> None:
    op.drop_index(op.f("ix_metadata_remediation_runs_dataset_version"), table_name="remediation_runs", schema="metadata")
    op.drop_table("remediation_runs", schema="metadata")

    op.drop_index("ix_feat_audit_task_feat", table_name="feature_audit_results", schema="metadata")
    op.drop_index(op.f("ix_metadata_feature_audit_results_audit_run_id"), table_name="feature_audit_results", schema="metadata")
    op.drop_index(op.f("ix_metadata_feature_audit_results_feature_status"), table_name="feature_audit_results", schema="metadata")
    op.drop_index(op.f("ix_metadata_feature_audit_results_task_id"), table_name="feature_audit_results", schema="metadata")
    op.drop_table("feature_audit_results", schema="metadata")

    op.drop_index("ix_feat_excl_task_feat", table_name="feature_exclusion_registry", schema="metadata")
    op.drop_index(op.f("ix_metadata_feature_exclusion_registry_audit_run_id"), table_name="feature_exclusion_registry", schema="metadata")
    op.drop_index(op.f("ix_metadata_feature_exclusion_registry_feature_status"), table_name="feature_exclusion_registry", schema="metadata")
    op.drop_index(op.f("ix_metadata_feature_exclusion_registry_task_id"), table_name="feature_exclusion_registry", schema="metadata")
    op.drop_table("feature_exclusion_registry", schema="metadata")

    op.drop_index(op.f("ix_quality_solar_investigation_results_dimension"), table_name="solar_investigation_results", schema="quality")
    op.drop_index(op.f("ix_quality_solar_investigation_results_remediation_run_id"), table_name="solar_investigation_results", schema="quality")
    op.drop_index(op.f("ix_quality_solar_investigation_results_dataset_version"), table_name="solar_investigation_results", schema="quality")
    op.drop_table("solar_investigation_results", schema="quality")

    op.drop_index("ix_solar_corr_ts_reason", table_name="solar_correction_events", schema="quality")
    op.drop_index(op.f("ix_quality_solar_correction_events_timestamp_hour"), table_name="solar_correction_events", schema="quality")
    op.drop_index(op.f("ix_quality_solar_correction_events_remediation_run_id"), table_name="solar_correction_events", schema="quality")
    op.drop_index(op.f("ix_quality_solar_correction_events_dataset_version"), table_name="solar_correction_events", schema="quality")
    op.drop_table("solar_correction_events", schema="quality")

    op.drop_index(op.f("ix_metadata_transformation_registry_status"), table_name="transformation_registry", schema="metadata")
    op.drop_column("transformation_registry", "output_artifact_sha256", schema="metadata")
    op.drop_column("transformation_registry", "input_artifact_sha256", schema="metadata")
    op.drop_column("transformation_registry", "dataset_version", schema="metadata")
    op.drop_column("transformation_registry", "status", schema="metadata")
