"""Break-glass grants: a platform-admin asks for read-only access to one tenant, a
tenant-admin of that tenant approves, the grant ends after a few hours (PLACEHOLDER: 4).

Row-level security shows a grant to the tenant's own people (tenant-admins, auditors) and
to the platform-admin who requested it (``govhub.actor``), never to anyone else.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from govhub_shared.dbroles import grant_app_role_sql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VISIBLE = (
    "(govhub_tenant_visible(tenant) "
    "OR requested_by = coalesce(current_setting('govhub.actor', true), ''))"
)


def upgrade() -> None:
    op.create_table(
        "break_glass_grants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("requested_by", sa.String(200), nullable=False, index=True),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("decided_by", sa.String(200), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.String(500), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by", sa.String(200), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('requested', 'approved', 'denied', 'revoked', 'expired')",
            name="break_glass_status",
        ),
        sa.CheckConstraint(
            "decided_by IS NULL OR decided_by <> requested_by", name="break_glass_two_people"
        ),
    )
    op.create_index("ix_break_glass_tenant_status", "break_glass_grants", ["tenant", "status"])
    op.execute("ALTER TABLE break_glass_grants ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_or_requester ON break_glass_grants "
               f"USING {VISIBLE} WITH CHECK {VISIBLE}")  # fmt: skip
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_or_requester ON break_glass_grants")
    op.drop_table("break_glass_grants")
