"""Screen 8: break-glass access (breakglass.py).

A platform-admin requests read-only access to one tenant and sees only their own
requests; a tenant-admin of that tenant approves, denies or ends it; auditors see the
tenant's grants. Every step is recorded in the tenant's access log.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from control_centre import breakglass
from control_centre.breakglass import DURATION, GrantError
from control_centre.i18n import Translator
from control_centre.tenant_data import TenantDb
from control_centre.tenants import all_tenants, tenant_names
from control_centre.web import LangDep, PrincipalDep, render
from govhub_shared.auth import PLATFORM_ADMIN, TENANT_ADMIN

router = APIRouter()
NOTICES = ("requested", "approved", "denied", "revoked")


def _page(request: Request, lang: str, db: TenantDb, who: PrincipalDep, *,
          notice: str | None = None, error: str | None = None,
          status_code: int = 200) -> HTMLResponse:  # fmt: skip
    grants = breakglass.visible(db, who)
    return render(
        request, lang, "break-glass.html", title_key="breakglass.title", screen="break-glass",
        status_code=status_code, grants=grants, names=tenant_names(db, lang),
        tenants=[t.id for t in all_tenants(db)], can_request=who.has(PLATFORM_ADMIN),
        admin_of=who.tenants_with(TENANT_ADMIN), me=who.id,
        hours=int(DURATION.total_seconds() // 3600), notice=notice, error=error,
    )  # fmt: skip


@router.get("/{lang}/break-glass", response_class=HTMLResponse)
def break_glass_page(
    request: Request, lang: LangDep, db: TenantDb, who: PrincipalDep, notice: str | None = None
) -> HTMLResponse:
    return _page(request, lang, db, who, notice=notice if notice in NOTICES else None)


def _refused(request: Request, lang: str, db: TenantDb, who: PrincipalDep,
             exc: GrantError) -> HTMLResponse:  # fmt: skip
    db.rollback()
    message = Translator(lang)(f"breakglass.error.{exc.code}")
    return _page(request, lang, db, who, error=message, status_code=exc.status)


@router.post("/{lang}/break-glass", response_model=None)
def request_access(
    request: Request, lang: LangDep, db: TenantDb, who: PrincipalDep,
    tenant: Annotated[str, Form()] = "", reason: Annotated[str, Form()] = "",
) -> HTMLResponse | RedirectResponse:  # fmt: skip
    try:
        breakglass.request(db, who, tenant, reason)
    except GrantError as exc:
        return _refused(request, lang, db, who, exc)
    return RedirectResponse(f"/{lang}/break-glass?notice=requested", status_code=303)


@router.post("/{lang}/break-glass/{grant_id}/decide", response_model=None)
def decide_access(
    request: Request, lang: LangDep, db: TenantDb, who: PrincipalDep, grant_id: str,
    decision: Annotated[str, Form()] = "", note: Annotated[str, Form()] = "",
) -> HTMLResponse | RedirectResponse:  # fmt: skip
    if decision not in ("approve", "deny"):
        return _refused(request, lang, db, who, GrantError("decision"))
    try:
        breakglass.decide(db, who, grant_id, approve=decision == "approve", note=note)
    except GrantError as exc:
        return _refused(request, lang, db, who, exc)
    notice = "approved" if decision == "approve" else "denied"
    return RedirectResponse(f"/{lang}/break-glass?notice={notice}", status_code=303)


@router.post("/{lang}/break-glass/{grant_id}/revoke", response_model=None)
def revoke_access(
    request: Request, lang: LangDep, db: TenantDb, who: PrincipalDep, grant_id: str
) -> HTMLResponse | RedirectResponse:
    try:
        breakglass.revoke(db, who, grant_id)
    except GrantError as exc:
        return _refused(request, lang, db, who, exc)
    return RedirectResponse(f"/{lang}/break-glass?notice=revoked", status_code=303)
