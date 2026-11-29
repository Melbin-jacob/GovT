"""Retention runs: one row per tenant per run of the retention job (row-level security).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import drop_policy_sql, policy_sql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "retention_runs",
        sa.Column("run", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column("cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("deleted", sa.Integer(), nullable=False),
        sa.Column("kept", sa.Integer(), nullable=True),
        sa.Column("detail", sa.String(300), nullable=True),
        sa.CheckConstraint("status IN ('done', 'failed')", name="retention_run_status"),
    )
    for statement in policy_sql("retention_runs"):
        op.execute(statement)
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    for statement in drop_policy_sql("retention_runs"):
        op.execute(statement)
    op.drop_table("retention_runs")
