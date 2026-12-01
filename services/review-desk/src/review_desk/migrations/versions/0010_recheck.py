"""Weekly blind re-check (Milestone 9): a sample of accepted findings for a second
reviewer who does not see the first decision (row-level security); and the engine's
re-check after a fix on each finding (closure proposed, a person confirms).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import drop_policy_sql, policy_sql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATES_BEFORE = ("open", "awaiting-evidence", "accepted", "accepted-with-remediation",
                 "rejected", "overridden")  # fmt: skip
STATES = (*STATES_BEFORE, "closure-proposed", "closed")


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
    # The engine's re-check after a fix (HW-1): its draft and the state before a closure.
    op.add_column("findings", sa.Column("recheck", JSONB, nullable=True))
    op.drop_constraint("ck_findings_state", "findings", type_="check")
    op.create_check_constraint("ck_findings_state", "findings", f"state IN {STATES}")
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    op.drop_constraint("ck_findings_state", "findings", type_="check")
    op.create_check_constraint("ck_findings_state", "findings", f"state IN {STATES_BEFORE}")
    op.drop_column("findings", "recheck")
    for statement in drop_policy_sql("recheck_items"):
        op.execute(statement)
    op.drop_table("recheck_items")
