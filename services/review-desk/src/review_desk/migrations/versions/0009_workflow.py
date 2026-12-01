"""Workflow (Milestone 9): each tenant's governance lead, staged rollout plans, escalation
of past-due findings. Row-level security on the new tables.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import drop_policy_sql, policy_sql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("governance_leads", "rollout_plans")


def upgrade() -> None:
    op.create_table(
        "governance_leads",
        sa.Column("tenant", sa.String(100), primary_key=True),
        sa.Column("person", sa.String(200), nullable=False),
        sa.Column("set_by", sa.String(200), nullable=False),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "rollout_plans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("basis", JSONB, nullable=False),
        sa.Column("waves", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_by", sa.String(200), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("findings", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("findings", sa.Column("escalated_to", sa.String(200), nullable=True))
    for table in TABLES:
        for statement in policy_sql(table):
            op.execute(statement)
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    for table in TABLES:
        for statement in drop_policy_sql(table):
            op.execute(statement)
    op.drop_column("findings", "escalated_to")
    op.drop_column("findings", "escalated_at")
    op.drop_table("rollout_plans")
    op.drop_table("governance_leads")
