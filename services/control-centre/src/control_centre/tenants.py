"""Tenants: seeding from a file, listing, and the internal endpoint services read.

Services call ``GET /internal/tenants`` with their own service token, e.g. to check at
startup that every tenant is synthetic before running in demo mode.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from control_centre.db import get_session
from control_centre.models import (
    RESIDENCY_LABELS,
    RETENTION_DEFAULT_DAYS,
    Tenant,
    TenantSettings,
)
from govhub_shared.auth import Principal
from govhub_shared.auth.web import require

router = APIRouter()
SessionDep = Annotated[Session, Depends(get_session)]
HUB_SERVICES = ("rulebook", "review-desk", "assessment-engine", "connector-hub")


class TenantFileError(ValueError):
    pass


def tenant_view(t: Tenant) -> dict[str, Any]:
    return {
        "id": t.id,
        "name": {"en": t.name_en, "fr": t.name_fr},
        "synthetic": t.synthetic,
    }


def tenant_names(session: Session, lang: str) -> dict[str, str]:
    """Tenant ID -> display name in ``lang`` (the tenants list is platform-wide)."""
    return {t.id: t.name_fr if lang == "fr" else t.name_en for t in all_tenants(session)}


def all_tenants(session: Session) -> list[Tenant]:
    return list(session.scalars(select(Tenant).order_by(Tenant.id)))


def seed(
    session: Session, path: Path, created_by: str = "seed", *, include_demo_only: bool = False
) -> list[str]:
    """Create the file's tenants that do not exist yet, with their initial data settings
    (residency label from the file, retention PLACEHOLDER default); existing tenants and
    their settings are left alone. The caller's session must see every tenant.
    Tenants marked ``demo_only`` (the live ServiceNow demo's DEMO groups) are created only
    with ``include_demo_only`` (demo mode); otherwise they are skipped."""
    data = tomllib.loads(path.read_text("utf-8"))
    added = []
    for entry in data.get("tenants", []):
        if entry.get("demo_only") is True and not include_demo_only:
            continue
        missing = [
            k for k in ("id", "name_en", "name_fr", "synthetic", "residency") if k not in entry
        ]
        if missing:
            raise TenantFileError(f"{entry.get('id', '?')}: missing {missing}")
        if entry["residency"] not in RESIDENCY_LABELS:
            raise TenantFileError(f"{entry['id']}: residency must be one of {RESIDENCY_LABELS}")
        if session.get(Tenant, entry["id"]) is None:
            session.add(Tenant(
                id=entry["id"], name_en=entry["name_en"], name_fr=entry["name_fr"],
                synthetic=bool(entry["synthetic"]), created_by=created_by,
            ))  # fmt: skip
            session.flush()
            session.add(TenantSettings(
                tenant=entry["id"], residency=entry["residency"],
                retention_days=int(entry.get("retention_days", RETENTION_DEFAULT_DAYS)),
                updated_by=created_by,
            ))  # fmt: skip
            added.append(entry["id"])
    session.commit()
    return added


@router.get("/internal/tenants")
def internal_tenants(
    session: SessionDep,
    who: Annotated[Principal, Depends(require(services=HUB_SERVICES))],
) -> list[dict[str, Any]]:
    """Every tenant (IDs, names, synthetic flag) for hub services. Data settings are
    per tenant (row-level security), not in this list."""
    return [tenant_view(t) for t in all_tenants(session)]
