"""Access log: who read evidence or facts, one hash chain per tenant (append-only, RLS).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

from govhub_shared import accesslog
from govhub_shared.dbroles import grant_app_role_sql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for statement in accesslog.create_sql():
        op.execute(statement)
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    for statement in accesslog.drop_sql():
        op.execute(statement)
