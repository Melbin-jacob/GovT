"""Notifications: subscriptions, notifications, deliveries (outbox) and the append-only
attempt log; the access log; row-level security on every table.

Revision ID: 0001
Revises:
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from govhub_shared import accesslog
from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import FUNCTION_SQL, drop_policy_sql, policy_sql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "notification_subscriptions",
    "notifications",
    "notification_deliveries",
    "notification_attempts",
)
APPEND_ONLY = """CREATE OR REPLACE FUNCTION govhub_notification_log_append_only()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'the notification log is append-only (% refused)', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql"""


def upgrade() -> None:
    op.create_table(
        "notification_subscriptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("target", sa.String(500), nullable=False),
        sa.Column("events", JSONB, nullable=False),
        sa.Column("secret_name", sa.String(64), nullable=True),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("params", JSONB, nullable=False),
        sa.Column("link", sa.String(300), nullable=False),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column(
            "notification_id",
            sa.String(36),
            sa.ForeignKey("notifications.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("subscription_id", sa.String(36), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_result", sa.String(60), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "notification_attempts",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("delivery_id", sa.String(36), nullable=False, index=True),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("destination", sa.String(255), nullable=False),
        sa.Column("result", sa.String(60), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute(APPEND_ONLY)
    for table in ("notifications", "notification_attempts"):
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION govhub_notification_log_append_only()"
        )
    op.execute(FUNCTION_SQL)
    for table in TABLES:
        for statement in policy_sql(table):
            op.execute(statement)
    for statement in accesslog.create_sql():
        op.execute(statement)
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    for statement in accesslog.drop_sql():
        op.execute(statement)
    for table in TABLES:
        for statement in drop_policy_sql(table):
            op.execute(statement)
    for table in reversed(TABLES):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS govhub_notification_log_append_only()")
