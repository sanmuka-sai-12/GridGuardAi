"""Add Release A catalog, lineage, and missing-data tables.

Revision ID: b1c2d3e4f5a6
Revises: 0e299d0294a7
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "b1c2d3e4f5a6"
down_revision = "0e299d0294a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dataset_catalog",
        sa.Column("catalog_key", sa.String(length=192), nullable=False),
        sa.Column("dataset_id", sa.String(length=128), nullable=False),
        sa.Column("dataset_family", sa.String(length=64), nullable=False),
        sa.Column("layer", sa.String(length=32), nullable=False),
        sa.Column("table_name", sa.String(length=160), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("license_status", sa.String(length=64), nullable=False),
        sa.Column("geographic_coverage", sa.String(length=128), nullable=False),
        sa.Column("time_resolution", sa.String(length=64), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.BigInteger(), nullable=False),
        sa.Column("column_count", sa.Integer(), nullable=False),
        sa.Column("date_min", sa.String(length=64), nullable=False),
        sa.Column("date_max", sa.String(length=64), nullable=False),
        sa.Column("units_json", sa.JSON(), nullable=False),
        sa.Column("quality_grade", sa.String(length=32), nullable=False),
        sa.Column("ml_readiness", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("catalog_key"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_dataset_catalog_dataset_id"), "dataset_catalog", ["dataset_id"], schema="metadata")
    op.create_index(op.f("ix_metadata_dataset_catalog_dataset_family"), "dataset_catalog", ["dataset_family"], schema="metadata")
    op.create_index(op.f("ix_metadata_dataset_catalog_layer"), "dataset_catalog", ["layer"], schema="metadata")

    op.create_table(
        "source_lineage",
        sa.Column("lineage_id", sa.String(length=128), nullable=False),
        sa.Column("source_file_id", sa.String(length=128), nullable=False),
        sa.Column("dataset_id", sa.String(length=128), nullable=False),
        sa.Column("relative_path", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=128), nullable=False),
        sa.Column("bronze_table", sa.String(length=160), nullable=False),
        sa.Column("silver_table", sa.String(length=160), nullable=False),
        sa.Column("record_count", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("lineage_id"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_source_lineage_source_file_id"), "source_lineage", ["source_file_id"], schema="metadata")
    op.create_index(op.f("ix_metadata_source_lineage_dataset_id"), "source_lineage", ["dataset_id"], schema="metadata")
    op.create_index(op.f("ix_metadata_source_lineage_silver_table"), "source_lineage", ["silver_table"], schema="metadata")

    op.create_table(
        "transformation_registry",
        sa.Column("transform_id", sa.String(length=128), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("target_table", sa.String(length=160), nullable=False),
        sa.Column("source_tables_json", sa.JSON(), nullable=False),
        sa.Column("script_path", sa.String(length=256), nullable=False),
        sa.Column("code_sha256", sa.String(length=128), nullable=False),
        sa.Column("config_version", sa.String(length=32), nullable=False),
        sa.Column("rules_summary", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("transform_id"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_transformation_registry_stage"), "transformation_registry", ["stage"], schema="metadata")
    op.create_index(op.f("ix_metadata_transformation_registry_target_table"), "transformation_registry", ["target_table"], schema="metadata")

    op.create_table(
        "column_lineage",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("target_layer", sa.String(length=32), nullable=False),
        sa.Column("target_table", sa.String(length=160), nullable=False),
        sa.Column("target_column", sa.String(length=160), nullable=False),
        sa.Column("upstream_layer", sa.String(length=32), nullable=False),
        sa.Column("upstream_table", sa.String(length=160), nullable=False),
        sa.Column("upstream_column", sa.String(length=160), nullable=False),
        sa.Column("derivation_rule", sa.Text(), nullable=False),
        sa.Column("is_target_variable", sa.Boolean(), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema="metadata",
    )
    op.create_index("ix_column_lineage_target", "column_lineage", ["target_layer", "target_table", "target_column"], schema="metadata")

    op.create_table(
        "pipeline_run_lineage",
        sa.Column("run_lineage_id", sa.String(length=128), nullable=False),
        sa.Column("release_tag", sa.String(length=32), nullable=False),
        sa.Column("dataset_version", sa.String(length=32), nullable=False),
        sa.Column("config_sha256", sa.String(length=128), nullable=False),
        sa.Column("manifest_status", sa.String(length=64), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("run_lineage_id"),
        schema="metadata",
    )
    op.create_index(op.f("ix_metadata_pipeline_run_lineage_release_tag"), "pipeline_run_lineage", ["release_tag"], schema="metadata")

    op.create_table(
        "missing_data_events",
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("layer", sa.String(length=32), nullable=False),
        sa.Column("table_name", sa.String(length=160), nullable=False),
        sa.Column("column_name", sa.String(length=160), nullable=False),
        sa.Column("missing_category", sa.String(length=64), nullable=False),
        sa.Column("missing_count", sa.BigInteger(), nullable=False),
        sa.Column("total_rows", sa.BigInteger(), nullable=False),
        sa.Column("missing_pct", sa.Float(), nullable=False),
        sa.Column("imputation_policy", sa.String(length=64), nullable=False),
        sa.Column("window_start", sa.String(length=64), nullable=False),
        sa.Column("window_end", sa.String(length=64), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("recorded_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
        schema="quality",
    )
    op.create_index(op.f("ix_quality_missing_data_events_missing_category"), "missing_data_events", ["missing_category"], schema="quality")
    op.create_index("ix_missing_events_table_col", "missing_data_events", ["layer", "table_name", "column_name"], schema="quality")

    # Apply least-privilege RBAC grants cleanly for newly created tables
    for tbl in (
        "metadata.dataset_catalog",
        "metadata.source_lineage",
        "metadata.transformation_registry",
        "metadata.column_lineage",
        "metadata.pipeline_run_lineage",
        "quality.missing_data_events",
    ):
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE {tbl} TO gridguard_runtime")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE {tbl} TO gridguard_ingest")
        op.execute(f"GRANT SELECT ON TABLE {tbl} TO gridguard_readonly")
    op.execute("GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA metadata TO gridguard_runtime")
    op.execute("GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA metadata TO gridguard_ingest")


def downgrade() -> None:
    op.drop_index("ix_missing_events_table_col", table_name="missing_data_events", schema="quality")
    op.drop_index(op.f("ix_quality_missing_data_events_missing_category"), table_name="missing_data_events", schema="quality")
    op.drop_table("missing_data_events", schema="quality")

    op.drop_index(op.f("ix_metadata_pipeline_run_lineage_release_tag"), table_name="pipeline_run_lineage", schema="metadata")
    op.drop_table("pipeline_run_lineage", schema="metadata")

    op.drop_index("ix_column_lineage_target", table_name="column_lineage", schema="metadata")
    op.drop_table("column_lineage", schema="metadata")

    op.drop_index(op.f("ix_metadata_transformation_registry_target_table"), table_name="transformation_registry", schema="metadata")
    op.drop_index(op.f("ix_metadata_transformation_registry_stage"), table_name="transformation_registry", schema="metadata")
    op.drop_table("transformation_registry", schema="metadata")

    op.drop_index(op.f("ix_metadata_source_lineage_silver_table"), table_name="source_lineage", schema="metadata")
    op.drop_index(op.f("ix_metadata_source_lineage_dataset_id"), table_name="source_lineage", schema="metadata")
    op.drop_index(op.f("ix_metadata_source_lineage_source_file_id"), table_name="source_lineage", schema="metadata")
    op.drop_table("source_lineage", schema="metadata")

    op.drop_index(op.f("ix_metadata_dataset_catalog_layer"), table_name="dataset_catalog", schema="metadata")
    op.drop_index(op.f("ix_metadata_dataset_catalog_dataset_family"), table_name="dataset_catalog", schema="metadata")
    op.drop_index(op.f("ix_metadata_dataset_catalog_dataset_id"), table_name="dataset_catalog", schema="metadata")
    op.drop_table("dataset_catalog", schema="metadata")
