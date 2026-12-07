"""Add gridguard.quantum_experiments table for QAOA + QUBO persistence (Q11).

Revision ID: d4e5f6a7b8c9
Revises: c2d3e4f5a6b7
Create Date: 2026-12-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "d4e5f6a7b8c9"
down_revision = "c2d3e4f5a6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quantum_experiments",
        sa.Column("experiment_id", sa.String(length=128), nullable=False),
        sa.Column("scenario_id", sa.String(length=128), nullable=False),
        sa.Column("problem_id", sa.String(length=64), nullable=False),
        sa.Column("num_qubits", sa.Integer(), nullable=False),
        sa.Column("qaoa_reps", sa.Integer(), nullable=False),
        sa.Column("backend_name", sa.String(length=64), nullable=False),
        sa.Column("optimizer_name", sa.String(length=32), nullable=False),
        sa.Column("shots", sa.Integer(), nullable=False),
        sa.Column("source_selected", sa.String(length=64), nullable=False),
        sa.Column("fallback_used", sa.Boolean(), nullable=False),
        sa.Column("best_bitstring", sa.String(length=64), nullable=False),
        sa.Column("best_feasible_cost", sa.Float(), nullable=True),
        sa.Column("milp_reference_cost", sa.Float(), nullable=True),
        sa.Column("approximation_gap_pct", sa.Float(), nullable=True),
        sa.Column("runtime_seconds", sa.Float(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["scenario_id"], ["gridguard.scenarios.scenario_id"]),
        sa.PrimaryKeyConstraint("experiment_id"),
        schema="gridguard",
    )
    op.create_index(
        "ix_gridguard_quantum_experiments_scenario_id",
        "quantum_experiments",
        ["scenario_id"],
        schema="gridguard",
    )


def downgrade() -> None:
    op.drop_index("ix_gridguard_quantum_experiments_scenario_id", table_name="quantum_experiments", schema="gridguard")
    op.drop_table("quantum_experiments", schema="gridguard")
