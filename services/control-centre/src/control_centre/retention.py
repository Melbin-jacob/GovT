"""The retention job: each tenant's evidence older than its retention period (data
settings, PLACEHOLDER 2 years) is deleted by the assessment engine.

Run by ``control-centre housekeeping`` (a scheduled job) as control-centre's service
identity with the all-tenants scope. For each tenant: one call to the engine
(``POST /retention/apply``), which deletes the documents and records each deletion in the
tenant's engine access log; then one ``retention_runs`` row and one ``retention.run``
record in the tenant's control-centre access log (cutoff, period, how many deleted and
kept, or why it failed). A failure in one tenant never stops the others. Logs and
decisions are never deleted, so every hash chain stays whole.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from control_centre.models import ACCESS_LOG, RetentionRun, TenantSettings
from govhub_shared import accesslog
from govhub_shared.auth import Principal

SERVICE = "control-centre"
JOB = Principal(kind="service", id="control-centre-service", all_tenants=True)


class EvidenceRetention(Protocol):
    def apply(self, tenant: str, cutoff: datetime, run: str) -> dict[str, Any]: ...


class HttpEvidenceRetention:
    """The assessment engine, called with control-centre's service key (all tenants)."""

    def __init__(self, base_url: str, http: httpx.Client | None = None) -> None:
        from govhub_shared.auth.client import ServiceAuth, signing_key

        self.http = http or httpx.Client(
            base_url=base_url, timeout=120.0,
            auth=ServiceAuth(signing_key("control-centre-service"), "assessment-engine",
                             all_tenants=True),
        )  # fmt: skip

    def apply(self, tenant: str, cutoff: datetime, run: str) -> dict[str, Any]:
        body = {"tenant": tenant, "cutoff": cutoff.isoformat(), "run": run}
        resp = self.http.post("/retention/apply", json=body)
        resp.raise_for_status()
        out: dict[str, Any] = resp.json()
        return out


def run_retention(
    db: Session, engine: EvidenceRetention, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Apply every tenant's retention period. The session must see every tenant."""
    now = now or datetime.now(UTC)
    run = str(uuid.uuid4())
    out = []
    for settings in db.scalars(select(TenantSettings).order_by(TenantSettings.tenant)).all():
        cutoff = now - timedelta(days=settings.retention_days)
        row = RetentionRun(run=run, tenant=settings.tenant, retention_days=settings.retention_days,
                           cutoff=cutoff, started_at=now, status="done", deleted=0)  # fmt: skip
        try:
            result = engine.apply(settings.tenant, cutoff, run)
            row.deleted, row.kept = len(result.get("deleted", [])), int(result.get("kept", 0))
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            row.status, row.detail = "failed", f"{exc.__class__.__name__}: {exc}"[:300]
        db.add(row)
        target = {"run": run, "cutoff": cutoff.isoformat(), "retention-days": row.retention_days,
                  "status": row.status, "deleted": row.deleted, "kept": row.kept}  # fmt: skip
        accesslog.record(db, ACCESS_LOG, service=SERVICE, tenant=settings.tenant, who=JOB,
                         action="retention.run", target=target, now=now)  # fmt: skip
        db.commit()
        out.append({"tenant": settings.tenant, **target, "detail": row.detail})
    return out
