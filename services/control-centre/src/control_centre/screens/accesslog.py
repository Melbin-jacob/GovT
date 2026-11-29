"""Screen 9: a tenant's access log (who read evidence or performed an admin action).

The tenant's tenant-admins and auditors (and a platform-admin during an approved
break-glass grant, read-only) see the records of the three services that keep one:
control-centre (settings, break-glass grants, retention runs), the assessment engine
(evidence and facts reads, uploads, deletions) and the rulebook (profile assignments),
newest first, each chain verified, and the tenant's retention runs.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from control_centre.backends import BackendError
from control_centre.models import ACCESS_LOG, RetentionRun
from control_centre.tenant_data import TENANT_DATA_ROLES, TenantDb
from control_centre.tenants import tenant_names
from control_centre.web import BackendsDep, LangDep, PrincipalDep, render
from govhub_shared import accesslog

router = APIRouter()
SHOWN = 200


def target_text(target: dict[str, Any]) -> str:
    """The record's target as compact JSON (IDs and codes, language-neutral)."""
    return json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(", ", ": "))


@router.get("/{lang}/access-log", response_class=HTMLResponse)
def access_log_page(
    request: Request,
    lang: LangDep,
    db: TenantDb,
    who: PrincipalDep,
    backends: BackendsDep,
    tenant: str | None = None,
) -> HTMLResponse:
    tenants = sorted(who.tenants_with(*TENANT_DATA_ROLES))
    chosen = tenant if tenant in tenants else (tenants[0] if tenants else None)
    records: list[dict[str, Any]] = []
    chains: list[dict[str, Any]] = []
    runs: list[RetentionRun] = []
    if chosen is not None:
        own = accesslog.verify(db, ACCESS_LOG, chosen)
        records += accesslog.records(db, ACCESS_LOG, chosen, limit=SHOWN)
        chains.append({"service": "control-centre", "available": True, "ok": own.ok,
                       "records": own.records})  # fmt: skip
        for name, service in (("assessment-engine", backends.engine),
                              ("rulebook", backends.rulebook)):  # fmt: skip
            try:
                found = service.get("/access-log", tenant=chosen, limit=SHOWN)
                verified = service.get("/access-log/verify", tenant=chosen)
            except BackendError:
                chains.append({"service": name, "available": False})
                continue
            records += found["records"]
            chains.append({"service": name, "available": True, "ok": verified["ok"],
                           "records": verified["records"]})  # fmt: skip
        runs = list(db.scalars(
            select(RetentionRun).where(RetentionRun.tenant == chosen)
            .order_by(RetentionRun.started_at.desc()).limit(20)
        ))  # fmt: skip
    records.sort(key=lambda r: str(r.get("timestamp", "")), reverse=True)
    return render(
        request, lang, "access-log.html", title_key="accesslog.title", screen="access-log",
        tenants=tenants, chosen=chosen, names=tenant_names(db, lang), chains=chains,
        records=records[:SHOWN], total=len(records), runs=runs, target_text=target_text,
    )  # fmt: skip
