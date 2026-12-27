"""Add analyst_runs and analyst_run_events (saved runs of the Explain page; additive).

Revision ID: 022_analyst_runs
Revises: 021_critique_conflicts_with
Create Date: 2026-12-27

Steps are rows of their own, written as they happen, so a restart keeps what a run had done so far.
Nothing here is linked to a user or holds anything a visitor typed.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "022_analyst_runs"
down_revision: Union[str, None] = "021_critique_conflicts_with"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "analyst_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset", sa.String(length=64), nullable=False),
        sa.Column("target", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("headline", sa.Text(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analyst_runs_shown", "analyst_runs", ["dataset", "target", "status", "created_at"])
    op.create_table(
        "analyst_run_events",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["analyst_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("run_id", "seq"),
    )


def downgrade() -> None:
    op.drop_table("analyst_run_events")
    op.drop_index("ix_analyst_runs_shown", table_name="analyst_runs")
    op.drop_table("analyst_runs")
