"""Break-glass grants: time-limited, read-only access for a platform-admin to one tenant.

1. A platform-admin requests access to one tenant, with a reason (at most one pending or
   active grant per platform-admin).
2. A tenant-admin of that tenant approves or denies it; never the requester (two people,
   also a database constraint).
3. While the grant is active (PLACEHOLDER: 4 hours from approval), the platform-admin's
   session carries the ``auditor`` role in that tenant and the grant's ID: every token
   minted for them names the grant, and every read is recorded with it in the tenant's
   access logs. Tenant-admins (or the platform-admin) can end it early (revoke).
4. After the time, it ends on its own: no token names it any more, and the housekeeping
   job records the expiry.

The tenant's tenant-admins and auditors see all its grants; a platform-admin sees only the
grants they requested (row-level security on ``govhub.actor``). Every step is recorded in
the tenant's access log.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from control_centre.models import ACCESS_LOG, BreakGlassGrant, Tenant
from govhub_shared import accesslog, tenancy
from govhub_shared.auth import AUDITOR, PLATFORM_ADMIN, TENANT_ADMIN, Principal

SERVICE = "control-centre"
DURATION: Final = timedelta(hours=4)  # PLACEHOLDER (project owner's answer 8)
REASON_MAX = 500


class GrantError(ValueError):
    """A refused step; ``code`` is translated by the screen; ``status`` is the HTTP code."""

    def __init__(self, code: str, status: int = 422) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class GrantView:
    id: str
    tenant: str
    requested_by: str
    reason: str
    requested_at: datetime
    state: str  # requested, active, denied, revoked, expired
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None
    expires_at: datetime | None
    ended_by: str | None
    ended_at: datetime | None


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


def state_of(grant: BreakGlassGrant, now: datetime | None = None) -> str:
    """The grant's state now: an approved grant past its time is expired even before the
    housekeeping job records it."""
    if grant.status == "approved":
        expires = grant.expires_at
        return "active" if expires is not None and _now(now) < expires else "expired"
    return grant.status


def view(grant: BreakGlassGrant, now: datetime | None = None) -> GrantView:
    return GrantView(
        grant.id, grant.tenant, grant.requested_by, grant.reason, grant.requested_at,
        state_of(grant, now), grant.decided_by, grant.decided_at, grant.decision_note,
        grant.expires_at, grant.ended_by, grant.ended_at,
    )  # fmt: skip


def _log(db: Session, grant: BreakGlassGrant, who: Principal | None, action: str,
         now: datetime, **extra: Any) -> None:  # fmt: skip
    target = {"grant": grant.id, "requested-by": grant.requested_by, **extra}
    accesslog.record(db, ACCESS_LOG, service=SERVICE, tenant=grant.tenant, who=who,
                     action=action, target=target, grant=None, now=now)  # fmt: skip


def request(db: Session, who: Principal, tenant: str, reason: str,
            now: datetime | None = None) -> GrantView:  # fmt: skip
    """A platform-admin asks for read-only access to ``tenant``."""
    now = _now(now)
    if not who.has(PLATFORM_ADMIN) or who.kind != "user":
        raise GrantError("not-platform-admin", 403)
    reason = reason.strip()
    if not reason or len(reason) > REASON_MAX:
        raise GrantError("reason")
    if db.get(Tenant, tenant) is None:
        raise GrantError("unknown-tenant", 404)
    open_grants = [g for g in mine(db, who) if g.state in ("requested", "active")]
    if open_grants:
        raise GrantError("already-open", 409)
    grant = BreakGlassGrant(id=str(uuid.uuid4()), tenant=tenant, requested_by=who.id,
                            reason=reason, requested_at=now, status="requested")  # fmt: skip
    db.add(grant)
    db.flush()
    _log(db, grant, who, "break-glass.request", now, reason=reason)
    db.commit()
    return view(grant, now)


def _for_tenant_admin(db: Session, who: Principal, grant_id: str) -> BreakGlassGrant:
    grant = db.get(BreakGlassGrant, grant_id)
    if grant is None or grant.tenant not in who.tenants_with(TENANT_ADMIN, AUDITOR):
        raise GrantError("not-found", 404)
    if not who.has(TENANT_ADMIN, grant.tenant):
        raise GrantError("not-tenant-admin", 403)
    if grant.requested_by == who.id:
        raise GrantError("own-request", 403)
    return grant


def decide(db: Session, who: Principal, grant_id: str, *, approve: bool, note: str = "",
           now: datetime | None = None) -> GrantView:  # fmt: skip
    """A tenant-admin of the grant's tenant (not the requester) approves or denies it."""
    now = _now(now)
    grant = _for_tenant_admin(db, who, grant_id)
    if grant.status != "requested":
        raise GrantError("not-pending", 409)
    grant.status = "approved" if approve else "denied"
    grant.decided_by, grant.decided_at = who.id, now
    grant.decision_note = note.strip()[:REASON_MAX] or None
    if approve:
        grant.expires_at = now + DURATION
    action = "break-glass.approve" if approve else "break-glass.deny"
    extra = {"expires-at": grant.expires_at.isoformat()} if grant.expires_at else {}
    _log(db, grant, who, action, now, **extra)
    db.commit()
    return view(grant, now)


def revoke(db: Session, who: Principal, grant_id: str, now: datetime | None = None) -> GrantView:
    """End an active grant early: a tenant-admin of its tenant, or its requester."""
    now = _now(now)
    grant = db.get(BreakGlassGrant, grant_id)
    if grant is None:
        raise GrantError("not-found", 404)
    own = grant.requested_by == who.id
    if not own and not who.has(TENANT_ADMIN, grant.tenant):
        raise GrantError("not-found" if grant.tenant not in who.tenants else "not-tenant-admin",
                         404 if grant.tenant not in who.tenants else 403)  # fmt: skip
    if state_of(grant, now) != "active":
        raise GrantError("not-active", 409)
    grant.status, grant.ended_by, grant.ended_at = "revoked", who.id, now
    _log(db, grant, who, "break-glass.revoke", now)
    db.commit()
    return view(grant, now)


def visible(db: Session, who: Principal, now: datetime | None = None) -> list[GrantView]:
    """Grants of the caller's tenants (tenant-admins, auditors) and the caller's own
    requests (row-level security; the code filter repeats it)."""
    tenants = who.tenants_with(TENANT_ADMIN, AUDITOR)
    own = BreakGlassGrant.requested_by == who.id
    theirs = or_(BreakGlassGrant.tenant.in_(sorted(tenants)), own)
    rows = db.scalars(
        select(BreakGlassGrant).where(theirs).order_by(BreakGlassGrant.requested_at.desc())
    )
    return [view(g, now) for g in rows]


def mine(db: Session, who: Principal, now: datetime | None = None) -> list[GrantView]:
    return [g for g in visible(db, who, now) if g.requested_by == who.id]


def active_grant(db: Session, who: Principal, now: datetime | None = None) -> GrantView | None:
    """The platform-admin's active grant, if any (at most one)."""
    if who.kind != "user" or not who.has(PLATFORM_ADMIN):
        return None
    tenancy.bind(db, tenancy.scope_of(db), actor=who.id)
    active = [g for g in mine(db, who, now) if g.state == "active"]
    return active[0] if active else None


def with_grant(who: Principal, grant: GrantView | None) -> Principal:
    """The platform-admin as their tokens carry them: read-only (auditor) in the grant's
    tenant, naming the grant; unchanged without an active grant."""
    if grant is None:
        return who
    return who.model_copy(update={"tenant_roles": {grant.tenant: frozenset({AUDITOR})},
                                  "grant": grant.id})  # fmt: skip


def expire_due(db: Session, now: datetime | None = None) -> list[str]:
    """Housekeeping: mark approved grants past their time as expired and record it in each
    tenant's access log. The caller's session must see every tenant."""
    now = _now(now)
    due = db.scalars(
        select(BreakGlassGrant).where(
            BreakGlassGrant.status == "approved", BreakGlassGrant.expires_at <= now
        )
    ).all()
    for grant in due:
        grant.status, grant.ended_at = "expired", grant.expires_at
        _log(db, grant, None, "break-glass.expire", now)
    db.commit()
    return [g.id for g in due]
