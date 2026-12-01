"""Screen 7: each tenant's data settings (residency label, retention period).

The page shows only the tenants where the signed-in person is tenant-admin or auditor
(row-level security on control-centre's database); tenant-admins change them. Values
are PLACEHOLDERS until the organization sets them.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from control_centre.backends import BackendError, Backends
from control_centre.i18n import Translator
from control_centre.models import RESIDENCY_LABELS, RETENTION_MAX_DAYS, RETENTION_MIN_DAYS
from control_centre.tenant_data import SettingsError, TenantDb, change, visible_settings
from control_centre.tenants import tenant_names
from control_centre.web import BackendsDep, LangDep, PrincipalDep, render

router = APIRouter()


def _leads(backends: Backends) -> dict[str, str]:
    """Each tenant's governance lead (kept by review-desk); none if it is unavailable."""
    try:
        return {r["tenant"]: r["person"] for r in backends.desk.get("/governance-leads")["leads"]}
    except BackendError:
        return {}


def _page(request: Request, lang: str, db: TenantDb, who: PrincipalDep, *,
          saved: str | None = None, error: dict[str, str] | None = None,
          status_code: int = 200, leads: dict[str, str] | None = None) -> HTMLResponse:  # fmt: skip
    return render(
        request, lang, "settings.html", title_key="settings.title", screen="settings",
        status_code=status_code, rows=visible_settings(db, who), names=tenant_names(db, lang),
        labels=RESIDENCY_LABELS, min_days=RETENTION_MIN_DAYS, max_days=RETENTION_MAX_DAYS,
        saved=saved, error=error, leads=leads or {},
    )  # fmt: skip


@router.get("/{lang}/settings", response_class=HTMLResponse)
def settings_page(
    request: Request, lang: LangDep, db: TenantDb, who: PrincipalDep, backends: BackendsDep,
    saved: str | None = None,
) -> HTMLResponse:  # fmt: skip
    rows = {r.tenant for r in visible_settings(db, who)}
    return _page(request, lang, db, who, saved=saved if saved in rows else None,
                 leads=_leads(backends))  # fmt: skip


@router.post("/{lang}/settings/{tenant}/lead")
def save_lead(
    lang: LangDep, backends: BackendsDep, tenant: str, person: Annotated[str, Form()] = ""
) -> RedirectResponse:
    """A tenant-admin names the governance lead (review-desk checks the role and logs it)."""
    try:
        backends.desk.put(f"/governance-leads/{tenant}", {"person": person.strip()})
    except BackendError:
        return RedirectResponse(f"/{lang}/settings#tenant-{tenant}", status_code=303)
    return RedirectResponse(f"/{lang}/settings?saved={tenant}#tenant-{tenant}", status_code=303)


@router.post("/{lang}/settings/{tenant}", response_model=None)
def save_settings(
    request: Request,
    lang: LangDep,
    db: TenantDb,
    who: PrincipalDep,
    tenant: str,
    residency: Annotated[str, Form()] = "",
    retention_days: Annotated[str, Form()] = "",
) -> HTMLResponse | RedirectResponse:
    t = Translator(lang)
    try:
        if not retention_days.strip().isdigit():
            raise SettingsError("retention", min=RETENTION_MIN_DAYS, max=RETENTION_MAX_DAYS)
        change(db, who, tenant, residency=residency, retention_days=int(retention_days))
    except SettingsError as exc:
        db.rollback()
        message = t(f"settings.error.{exc.code}", **{k: str(v) for k, v in exc.params.items()})
        status = 403 if exc.code in ("not-tenant-admin", "unknown-tenant") else 422
        return _page(request, lang, db, who, error={"tenant": tenant, "message": message},
                     status_code=status)  # fmt: skip
    return RedirectResponse(f"/{lang}/settings?saved={tenant}#tenant-{tenant}", status_code=303)
