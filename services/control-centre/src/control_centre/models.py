"""control-centre's own database: tenants (platform-wide), each tenant's data settings
(row-level security), sign-in sessions and the access log of admin actions.

Tenants live here (not in a sixth service) so the architecture keeps the proposal's five
services (project owner's answer 5).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from govhub_shared import accesslog

# PLACEHOLDER residency labels (project owner's answer 8), language-neutral codes.
RESIDENCY_LABELS: Final = ("ca-only", "ca-protected-b", "unrestricted-synthetic")
# PLACEHOLDER retention: 2 years by default, settable per tenant within these bounds.
RETENTION_DEFAULT_DAYS: Final = 730
RETENTION_MIN_DAYS: Final = 30
RETENTION_MAX_DAYS: Final = 3650


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    """The platform-wide tenants list (no row-level security): IDs, names, synthetic."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name_en: Mapped[str] = mapped_column(String(300))
    name_fr: Mapped[str] = mapped_column(String(300))
    # Synthetic (fictional) data only: required of every tenant in demo mode.
    synthetic: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[str] = mapped_column(String(200))


class TenantSettings(Base):
    """One tenant's data settings (row-level security: its own tenant-admins and auditors).
    Every change is recorded in the tenant's access log."""

    __tablename__ = "tenant_settings"
    __table_args__ = (
        CheckConstraint(
            "residency IN ('ca-only', 'ca-protected-b', 'unrestricted-synthetic')",
            name="tenant_settings_residency_label",
        ),
        CheckConstraint(
            "retention_days BETWEEN 30 AND 3650", name="tenant_settings_retention_range"
        ),
    )

    tenant: Mapped[str] = mapped_column(String(100), ForeignKey("tenants.id"), primary_key=True)
    residency: Mapped[str] = mapped_column(String(40))
    retention_days: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebSession(Base):
    """A signed-in browser. The cookie holds a random token; only its hash is stored."""

    __tablename__ = "web_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    mode: Mapped[str] = mapped_column(String(10))  # oidc | demo
    principal: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OidcLogin(Base):
    """A sign-in in progress (state, nonce, PKCE verifier), used once, within 10 minutes."""

    __tablename__ = "oidc_logins"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64))
    verifier: Mapped[str] = mapped_column(String(128))
    next_path: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Admin actions on tenants (settings, break-glass grants, retention), one chain per tenant.
ACCESS_LOG = accesslog.table(Base.metadata)


class BreakGlassGrant(Base):
    """A platform-admin's time-limited, read-only access to one tenant, approved by one of
    its tenant-admins (never the requester). Row-level security: the tenant's tenant-admins
    and auditors, and the requesting platform-admin. Every step is in the tenant's
    access log (breakglass.py)."""

    __tablename__ = "break_glass_grants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), ForeignKey("tenants.id"))
    requested_by: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(String(500))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RetentionRun(Base):
    """One tenant's part of one retention-job run (row-level security by tenant)."""

    __tablename__ = "retention_runs"

    run: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(100), ForeignKey("tenants.id"), primary_key=True)
    retention_days: Mapped[int] = mapped_column(Integer)
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    deleted: Mapped[int] = mapped_column(Integer)
    kept: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
