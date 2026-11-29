"""Tenant data settings (residency label, retention period) under row-level security; the
access log of control-centre's admin actions.

The residency label moves from the platform-wide tenants list into ``tenant_settings``
(each tenant's own row: its tenant-admins edit it, its auditors read it). A trigger keeps
the rule that only a synthetic tenant may carry the synthetic-only label.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from govhub_shared import accesslog
from govhub_shared.dbroles import grant_app_role_sql
from govhub_shared.tenancy import FUNCTION_SQL, drop_policy_sql, policy_sql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LABELS = "('ca-only', 'ca-protected-b', 'unrestricted-synthetic')"


def upgrade() -> None:
    op.create_table(
        "tenant_settings",
        sa.Column("tenant", sa.String(100), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("residency", sa.String(40), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(200), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(f"residency IN {LABELS}", name="tenant_settings_residency_label"),
        sa.CheckConstraint(
            "retention_days BETWEEN 30 AND 3650", name="tenant_settings_retention_range"
        ),
    )
    # The owner (this migration) copies every tenant's label; 730 days = 2 years PLACEHOLDER.
    op.execute("INSERT INTO tenant_settings (tenant, residency, retention_days, updated_by) "
               "SELECT id, residency, 730, 'migration 0004' FROM tenants")  # fmt: skip
    op.drop_constraint("tenants_synthetic_label", "tenants")
    op.drop_constraint("tenants_residency_label", "tenants")
    op.drop_column("tenants", "residency")
    op.execute(
        """
        CREATE FUNCTION control_centre_synthetic_label() RETURNS trigger AS $$
        BEGIN
            IF NEW.residency = 'unrestricted-synthetic' AND NOT EXISTS (
                SELECT 1 FROM tenants WHERE id = NEW.tenant AND synthetic) THEN
                RAISE EXCEPTION 'only a synthetic tenant may use the label unrestricted-synthetic'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER tenant_settings_synthetic_label BEFORE INSERT OR UPDATE ON "
        "tenant_settings FOR EACH ROW EXECUTE FUNCTION control_centre_synthetic_label()"
    )
    op.execute(FUNCTION_SQL)
    for statement in policy_sql("tenant_settings"):
        op.execute(statement)
    for statement in accesslog.create_sql():
        op.execute(statement)
    op.execute(grant_app_role_sql())


def downgrade() -> None:
    for statement in accesslog.drop_sql():
        op.execute(statement)
    op.add_column("tenants", sa.Column("residency", sa.String(40), nullable=True))
    op.execute("UPDATE tenants SET residency = s.residency FROM tenant_settings s "
               "WHERE s.tenant = tenants.id")  # fmt: skip
    op.execute("UPDATE tenants SET residency = 'ca-only' WHERE residency IS NULL")
    op.alter_column("tenants", "residency", nullable=False)
    for statement in drop_policy_sql("tenant_settings"):
        op.execute(statement)
    op.drop_table("tenant_settings")
    op.execute("DROP FUNCTION IF EXISTS control_centre_synthetic_label()")
    op.create_check_constraint("tenants_residency_label", "tenants", f"residency IN {LABELS}")
    op.create_check_constraint("tenants_synthetic_label", "tenants",
                               "residency <> 'unrestricted-synthetic' OR synthetic")  # fmt: skip
