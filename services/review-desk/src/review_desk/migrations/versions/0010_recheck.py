"""Weekly blind re-check (Milestone 9): a sample of accepted findings for a second
reviewer who does not see the first decision. Row-level security.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import drop_policy_sql, policy_sql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recheck_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("finding_id", sa.String(36), nullable=False, index=True),
        sa.Column("week", sa.String(10), nullable=False),
        sa.Column("first_reviewer", sa.String(200), nullable=False),
        sa.Column("first_verdict", sa.String(30), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("second_reviewer", sa.String(200), nullable=True),
        sa.Column("second_verdict", sa.String(30), nullable=True),
        sa.Column("agrees", sa.Boolean, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("finding_id", "week"),
    )
    for statement in policy_sql("recheck_items"):
        op.execute(statement)
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    for statement in drop_policy_sql("recheck_items"):
        op.execute(statement)
    op.drop_table("recheck_items")
