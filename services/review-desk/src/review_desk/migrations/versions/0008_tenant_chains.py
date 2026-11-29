"""Per-tenant decision chains; the single legacy log is closed and kept.

``tenant_decision_log`` holds one hash chain per tenant (primary key tenant + seq), with
the same append-only triggers and row-level security. ``decision_log`` (one chain for
every tenant, Milestones 3-7) now also refuses INSERT; its final head is recorded in
``log_closures`` (itself append-only), and each tenant chain's first record names that
head, so the old and new chains stay linked and verifiable.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import drop_policy_sql, policy_sql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GENESIS = "sha256:" + "0" * 64


def upgrade() -> None:
    op.create_table(
        "tenant_decision_log",
        sa.Column("tenant", sa.String(100), primary_key=True),
        sa.Column("seq", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("uuid", sa.String(36), nullable=False, unique=True),
        sa.Column("finding_id", sa.String(36), nullable=False, index=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("record_text", sa.Text(), nullable=False),
        sa.Column("previous_hash", sa.String(71), nullable=False),
        sa.Column("record_hash", sa.String(71), nullable=False, unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.execute(
        "CREATE TRIGGER tenant_decision_log_no_update_delete BEFORE UPDATE OR DELETE "
        "ON tenant_decision_log FOR EACH ROW EXECUTE FUNCTION review_desk_append_only()"
    )
    op.execute(
        "CREATE TRIGGER tenant_decision_log_no_truncate BEFORE TRUNCATE ON tenant_decision_log "
        "FOR EACH STATEMENT EXECUTE FUNCTION review_desk_append_only()"
    )
    for statement in policy_sql("tenant_decision_log"):
        op.execute(statement)

    op.create_table(
        "log_closures",
        sa.Column("log", sa.String(40), primary_key=True),
        sa.Column("head_seq", sa.BigInteger(), nullable=False),
        sa.Column("head_hash", sa.String(71), nullable=False),
        sa.Column("records", sa.BigInteger(), nullable=False),
        sa.Column(
            "closed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # The migration runs as the owner, which row-level security does not bind: it sees
    # every record of the legacy log.
    op.execute(
        sa.text(
            """
        INSERT INTO log_closures (log, head_seq, head_hash, records)
        SELECT 'decision_log', coalesce(max(seq), 0),
               coalesce((SELECT record_hash FROM decision_log ORDER BY seq DESC LIMIT 1),
                        :genesis),
               count(*)
        FROM decision_log
        """
        ).bindparams(genesis=GENESIS)
    )
    op.execute("CREATE TRIGGER log_closures_append_only BEFORE UPDATE OR DELETE ON log_closures "
               "FOR EACH ROW EXECUTE FUNCTION review_desk_append_only()")  # fmt: skip
    op.execute(
        """
        CREATE FUNCTION review_desk_log_closed() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION
                'the legacy decision log is closed: decisions go to their tenant''s chain'
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute("CREATE TRIGGER decision_log_closed BEFORE INSERT ON decision_log "
               "FOR EACH ROW EXECUTE FUNCTION review_desk_log_closed()")  # fmt: skip
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS decision_log_closed ON decision_log")
    op.execute("DROP FUNCTION IF EXISTS review_desk_log_closed()")
    op.drop_table("log_closures")
    for statement in drop_policy_sql("tenant_decision_log"):
        op.execute(statement)
    op.drop_table("tenant_decision_log")
