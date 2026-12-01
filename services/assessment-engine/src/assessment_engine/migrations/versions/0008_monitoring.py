"""Monitoring: per-department thresholds (versioned) and measured results (append-only).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import drop_policy_sql, policy_sql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("monitoring_thresholds", "monitoring_results")
APPEND_ONLY = """CREATE OR REPLACE FUNCTION govhub_monitoring_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'monitoring history is append-only (% refused)', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql"""


def upgrade() -> None:
    op.create_table(
        "monitoring_thresholds",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("system_id", sa.String(64), nullable=False),
        sa.Column("measure", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("threshold", sa.Float, nullable=False),
        sa.Column("baseline", sa.Float, nullable=True),
        sa.Column("note", sa.String(500), nullable=False, server_default=""),
        sa.Column("set_by", sa.String(128), nullable=False),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant", "system_id", "measure", "version"),
    )
    op.create_table(
        "monitoring_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant", sa.String(100), nullable=False, index=True),
        sa.Column("system_id", sa.String(64), nullable=False, index=True),
        sa.Column("measure", sa.String(64), nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(255), nullable=False),
        sa.Column("model_version", sa.String(100), nullable=True),
        sa.Column("recorded_by", sa.String(128), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("threshold", JSONB, nullable=False),
        sa.Column("outcome", sa.String(10), nullable=False),
    )
    op.create_index(
        "ix_monitoring_results_latest",
        "monitoring_results",
        ["system_id", "measure", "observed_at"],
    )
    op.execute(APPEND_ONLY)
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION govhub_monitoring_append_only()"
        )
        for statement in policy_sql(table):
            op.execute(statement)
    # "monitoring" is a method too (it did not fit in 8 characters).
    op.alter_column("assessments", "method", type_=sa.String(16), existing_type=sa.String(8))
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    # Older code knows rule and model only; monitoring rows keep a truncated method.
    op.alter_column("assessments", "method", type_=sa.String(8), existing_type=sa.String(16),
                    postgresql_using="left(method, 8)")  # fmt: skip
    for table in TABLES:
        for statement in drop_policy_sql(table):
            op.execute(statement)
    op.drop_table("monitoring_results")
    op.drop_table("monitoring_thresholds")
    op.execute("DROP FUNCTION IF EXISTS govhub_monitoring_append_only()")
