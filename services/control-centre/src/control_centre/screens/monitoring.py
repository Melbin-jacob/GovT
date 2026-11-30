"""Screen 10: monitoring of data, models and outputs, per system.

Each mapped check with its verdict (plain code from monitoring results), each measure's
threshold in force (PLACEHOLDER defaults until the department sets its own) and latest
result, and the history. Tenant-admins set a system's thresholds (a new version each
time); system owners upload results as CSV; governance officers pull MLflow results.
Breaches become findings in the nightly housekeeping job (the monitoring sweep).
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from control_centre.backends import BackendError
from control_centre.web import BackendsDep, LangDep, PrincipalDep, SettingsDep, render
from govhub_shared.auth import GOVERNANCE_OFFICER, SYSTEM_OWNER, TENANT_ADMIN

router = APIRouter()
NOTICES: Final = ("threshold-saved", "threshold-failed", "uploaded", "upload-failed",
                  "synced", "sync-failed")  # fmt: skip


@router.get("/{lang}/monitoring", response_class=HTMLResponse)
def monitoring_page(
    request: Request,
    lang: LangDep,
    backends: BackendsDep,
    settings: SettingsDep,
    who: PrincipalDep,
    system: str | None = None,
    as_of: str | None = None,
    notice: str | None = None,
) -> HTMLResponse:
    systems = sorted(backends.rulebook.get("/inventory")["systems"], key=lambda s: s["system_id"])
    ids = [s["system_id"] for s in systems]
    chosen = system if system in ids else (ids[0] if ids else None)
    date = as_of or settings.default_as_of
    context: dict[str, Any] = {
        "systems": systems, "system": chosen, "as_of": date, "data": None, "history": [],
        "config": None, "unavailable": False,
    }  # fmt: skip
    if chosen is not None:
        try:
            context["config"] = backends.engine.get("/monitoring/config")
            context["data"] = backends.engine.get(f"/systems/{chosen}/monitoring", as_of=date)
            context["history"] = backends.engine.get(
                f"/systems/{chosen}/monitoring/history", limit=20
            )["results"]
        except BackendError:
            context["unavailable"] = True
    tenant = next((s["tenant"] for s in systems if s["system_id"] == chosen), None)
    return render(
        request, lang, "monitoring.html", title_key="monitoring.title", screen="monitoring",
        can_set=bool(tenant and who.has(TENANT_ADMIN, tenant)),
        can_upload=bool(tenant and who.has(SYSTEM_OWNER, tenant)),
        can_sync=who.has(GOVERNANCE_OFFICER),
        notice=notice if notice in NOTICES else None, **context,
    )  # fmt: skip


def _back(lang: str, system: str, notice: str) -> RedirectResponse:
    return RedirectResponse(f"/{lang}/monitoring?system={system}&notice={notice}#notice",
                            status_code=303)  # fmt: skip


@router.post("/{lang}/monitoring/{system}/threshold")
def set_threshold(
    lang: LangDep,
    backends: BackendsDep,
    system: str,
    measure: Annotated[str, Form()],
    threshold: Annotated[str, Form()],
    baseline: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
) -> RedirectResponse:
    """A tenant-admin sets a new threshold version for one system (the engine checks the
    role again and records it in the tenant's access log)."""
    try:
        body: dict[str, Any] = {"threshold": float(threshold), "note": note[:500]}
        if baseline.strip():
            body["baseline"] = float(baseline)
        backends.engine.put(f"/systems/{system}/monitoring/thresholds/{measure}", body)
        return _back(lang, system, "threshold-saved")
    except (ValueError, BackendError):
        return _back(lang, system, "threshold-failed")


@router.post("/{lang}/monitoring/{system}/upload")
async def upload_results(
    lang: LangDep, backends: BackendsDep, system: str, file: Annotated[UploadFile, File()]
) -> RedirectResponse:
    """A system owner uploads measured values as CSV (teams without MLflow)."""
    data = await file.read(1024 * 1024 + 1)
    try:
        backends.engine.upload(
            f"/systems/{system}/measurements/csv", file.filename or "results.csv", data
        )
        return _back(lang, system, "uploaded")
    except BackendError:
        return _back(lang, system, "upload-failed")


@router.post("/{lang}/monitoring/mlflow-sync")
def mlflow_sync(
    lang: LangDep, backends: BackendsDep, system: Annotated[str, Form()] = ""
) -> RedirectResponse:
    """A governance officer pulls the mapped models' latest results from MLflow now."""
    try:
        backends.connector.post("/mlflow/sync", {})
        notice = "synced"
    except BackendError:
        notice = "sync-failed"
    return _back(lang, system, notice)
