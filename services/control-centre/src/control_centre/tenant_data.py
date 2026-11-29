"""Each tenant's data settings: residency label and retention period (PLACEHOLDER values).

The settings live in control-centre's database under row-level security: a request's
session sees only the tenants where the signed-in person is tenant-admin or auditor
(``tenant_db``). Tenant-admins change their tenant's settings; auditors read them. Every
change is recorded, with the values before and after, in the tenant's access log.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy.orm import Session

from control_centre.db import get_session
from control_centre.models import (
    ACCESS_LOG,
    RESIDENCY_LABELS,
    RETENTION_MAX_DAYS,
    RETENTION_MIN_DAYS,
    Tenant,
    TenantSettings,
)
from control_centre.web import PrincipalDep
from govhub_shared import accesslog, tenancy
from govhub_shared.auth import AUDITOR, TENANT_ADMIN, Principal

SERVICE = "control-centre"
TENANT_DATA_ROLES = (TENANT_ADMIN, AUDITOR)


def visible_tenants(who: Principal | None) -> tenancy.Scope:
    """The tenants whose control-centre rows a person's session sees."""
    return tenancy.visible(who, *TENANT_DATA_ROLES)


def tenant_db(who: PrincipalDep, db: Annotated[Session, Depends(get_session)]) -> Session:
    """The request's control-centre session, bound to the signed-in person's tenants."""
    tenancy.bind(db, visible_tenants(who), actor=who.id)
    return db


TenantDb = Annotated[Session, Depends(tenant_db)]


class SettingsError(ValueError):
    """A refused change; ``code`` is translated by the screen."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


@dataclass(frozen=True)
class SettingsView:
    tenant: str
    residency: str
    retention_days: int
    updated_by: str
    updated_at: str
    synthetic: bool
    editable: bool


def visible_settings(db: Session, who: Principal) -> list[SettingsView]:
    """The settings of the caller's tenants (row-level security filters the rest)."""
    rows = db.query(TenantSettings, Tenant).join(Tenant, Tenant.id == TenantSettings.tenant)
    out = []
    for settings, tenant in rows.order_by(TenantSettings.tenant):
        if settings.tenant not in who.tenants_with(*TENANT_DATA_ROLES):
            continue  # defence in depth: the policy already hides other tenants
        out.append(SettingsView(
            settings.tenant, settings.residency, settings.retention_days, settings.updated_by,
            settings.updated_at.isoformat(), tenant.synthetic,
            who.has(TENANT_ADMIN, settings.tenant),
        ))  # fmt: skip
    return out


def change(
    db: Session, who: Principal, tenant: str, *, residency: str, retention_days: int
) -> dict[str, Any]:
    """A tenant-admin changes the tenant's settings; recorded in its access log."""
    if not who.has(TENANT_ADMIN, tenant):
        raise SettingsError("not-tenant-admin")
    row = db.get(TenantSettings, tenant)
    if row is None:
        raise SettingsError("unknown-tenant")
    if residency not in RESIDENCY_LABELS:
        raise SettingsError("residency")
    if not RETENTION_MIN_DAYS <= retention_days <= RETENTION_MAX_DAYS:
        raise SettingsError("retention", min=RETENTION_MIN_DAYS, max=RETENTION_MAX_DAYS)
    synthetic = db.get(Tenant, tenant)
    if residency == "unrestricted-synthetic" and not (synthetic and synthetic.synthetic):
        raise SettingsError("synthetic-label")
    before = {"residency": row.residency, "retention_days": row.retention_days}
    after = {"residency": residency, "retention_days": retention_days}
    if before == after:
        return {"changed": False, **after}
    row.residency, row.retention_days = residency, retention_days
    row.updated_by, row.updated_at = who.id, datetime.now(UTC)
    target = {"before": before, "after": after}
    accesslog.record(db, ACCESS_LOG, service=SERVICE, tenant=tenant, who=who,
                     action="settings.change", target=target)  # fmt: skip
    db.commit()
    return {"changed": True, **after}
