"""Add gridguard dashboard auth, preferences, background jobs, and audit logs tables (UI-14).

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("password_hash", sa.String(length=256), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("username", name="uq_gridguard_users_username"),
        schema="gridguard",
    )

    op.create_table(
        "dashboard_preferences",
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("theme", sa.String(length=16), nullable=False, server_default="dark"),
        sa.Column("default_subnet", sa.String(length=32), nullable=False, server_default="LV1.101"),
        sa.Column("default_horizon_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("prefs_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["username"], ["gridguard.users.username"]),
        sa.PrimaryKeyConstraint("username"),
        schema="gridguard",
    )

    op.create_table(
        "optimization_jobs",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column("scenario_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("params_json", sa.JSON(), nullable=False),
        sa.Column("result_id", sa.String(length=128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("runtime_seconds", sa.Float(), nullable=True),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.Column("completed_at", sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint("job_id"),
        schema="gridguard",
    )
    op.create_index("ix_gridguard_opt_jobs_status", "optimization_jobs", ["status"], schema="gridguard")

    op.create_table(
        "audit_logs",
        sa.Column("audit_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("resource", sa.String(length=128), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("audit_id"),
        schema="gridguard",
    )
    op.create_index("ix_gridguard_audit_logs_created_at", "audit_logs", ["created_at"], schema="gridguard")

    # Safely grant DML permissions to least-privilege runtime role if present
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gridguard_runtime') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA gridguard TO gridguard_runtime;
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA gridguard TO gridguard_runtime;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_gridguard_audit_logs_created_at", table_name="audit_logs", schema="gridguard")
    op.drop_table("audit_logs", schema="gridguard")
    op.drop_index("ix_gridguard_opt_jobs_status", table_name="optimization_jobs", schema="gridguard")
    op.drop_table("optimization_jobs", schema="gridguard")
    op.drop_table("dashboard_preferences", schema="gridguard")
    op.drop_table("users", schema="gridguard")
