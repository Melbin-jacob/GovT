"""Screen 3: review queue, finding detail and the five human decisions.

Opening a finding for review is an explicit button (a POST): review-desk starts the timed
review session on its own clock, and the decision form carries that session's ID, so the
time is measured from the open, not reported by the browser.
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from control_centre.backends import BackendError, Backends
from control_centre.i18n import Translator
from control_centre.web import BackendsDep, LangDep, SettingsDep, render
from govhub_shared.auth import TENANT_ADMIN

router = APIRouter()

ACTIONS: Final = (
    "accept",
    "accept-with-remediation",
    "reject",
    "request-more-evidence",
    "override-verdict",
)
# After a fix, the engine's re-check can propose closure; a person confirms or rejects it.
CLOSURE_ACTIONS: Final = ("confirm-closure", "reject-closure")
VERDICTS: Final = ("met", "partially-met", "not-met", "not-applicable", "unable-to-determine")
OPEN_STATES: Final = ("open", "awaiting-evidence")
AWAITING_FIX: Final = ("awaiting-evidence", "accepted-with-remediation")
NEEDS_ANNOTATION: Final = ("reject", "request-more-evidence", "override-verdict", "reject-closure")


@router.get("/{lang}/review", response_class=HTMLResponse)
def review_queue(
    request: Request, lang: LangDep, backends: BackendsDep, notice: str | None = None,
    accepted: int = 0, skipped: int = 0,
) -> HTMLResponse:  # fmt: skip
    queue = backends.desk.get("/queue", limit=1000)
    try:  # staged rollout plans waiting for a governance lead (reviewers' tenants)
        plans = [p for p in backends.desk.get("/rollout/plans")["plans"]
                 if p["status"] == "proposed"]  # fmt: skip
    except BackendError:
        plans = []
    try:  # blind re-checks waiting for a second reviewer (never the caller's own decisions)
        rechecks = backends.desk.get("/rechecks")["rechecks"]
    except BackendError:
        rechecks = []
    try:  # met, high-confidence, low-impact findings a reviewer may accept together
        eligible = backends.desk.get("/batch-accept/eligible")
    except BackendError:
        eligible = {"findings": [], "rule": None}
    return render(
        request, lang, "review-queue.html", title_key="review.title", screen="review",
        queue=queue, plans=plans, notice=notice if notice in QUEUE_NOTICES else None,
        eligible=set(eligible["findings"]), batch_rule=eligible.get("rule"),
        accepted=accepted, skipped=skipped, rechecks=rechecks, verdicts=VERDICTS,
    )  # fmt: skip


QUEUE_NOTICES: Final = ("plan-confirmed", "plan-refused", "batch-accepted", "batch-failed",
                         "recheck-agrees", "recheck-differs", "recheck-refused")  # fmt: skip


@router.post("/{lang}/review/recheck/{item_id}")
def decide_recheck(
    lang: LangDep, backends: BackendsDep, item_id: str,
    verdict: Annotated[str, Form()] = "", annotation: Annotated[str, Form()] = "",
) -> RedirectResponse:  # fmt: skip
    """The second, blind verdict (review-desk refuses the first decider and conflicts)."""
    try:
        out = backends.desk.post(f"/rechecks/{item_id}",
                                 {"verdict": verdict, "annotation": annotation[:2000]})  # fmt: skip
        notice = "recheck-agrees" if out["agrees"] else "recheck-differs"
    except BackendError:
        notice = "recheck-refused"
    return RedirectResponse(f"/{lang}/review?notice={notice}#recheck", status_code=303)


@router.post("/{lang}/review/batch-accept")
def batch_accept(
    lang: LangDep,
    backends: BackendsDep,
    finding_id: Annotated[list[str] | None, Form()] = None,
    annotation: Annotated[str, Form()] = "",
) -> RedirectResponse:
    """Accept the ticked findings in one action (review-desk checks each one: eligibility,
    the reviewer's role, conflict of interest; one log record per finding)."""
    if not finding_id:
        return RedirectResponse(f"/{lang}/review?notice=batch-failed#batch", status_code=303)
    try:
        body = {"finding_ids": finding_id, "annotation": annotation[:2000]}
        out = backends.desk.post("/batch-accept", body)
    except BackendError:
        return RedirectResponse(f"/{lang}/review?notice=batch-failed#batch", status_code=303)
    return RedirectResponse(
        f"/{lang}/review?notice=batch-accepted&accepted={len(out['accepted'])}"
        f"&skipped={len(out['skipped'])}#batch", status_code=303,
    )  # fmt: skip


@router.post("/{lang}/review/rollout/{plan_id}/confirm")
def confirm_plan(lang: LangDep, backends: BackendsDep, plan_id: str) -> RedirectResponse:
    """The tenant's governance lead confirms a staged rollout (review-desk checks it is the
    lead, moves the due dates and logs it)."""
    try:
        backends.desk.post(f"/rollout/plans/{plan_id}/confirm", {})
        notice = "plan-confirmed"
    except BackendError:
        notice = "plan-refused"
    return RedirectResponse(f"/{lang}/review?notice={notice}#rollout", status_code=303)


def control_text(backends: Backends, control_id: str, lang: str) -> dict[str, str]:
    """Statement and assessment objective from the catalog in the page's language."""
    try:
        control = backends.rulebook.get(f"/controls/{control_id}", lang=lang)
    except BackendError:
        return {}
    return {
        str(part["name"]): str(part["prose"])
        for part in control.get("control", {}).get("parts", [])
        if part.get("name") in ("statement", "assessment-objective") and part.get("prose")
    }


def engine_evidence(backends: Backends, finding: dict[str, Any]) -> dict[str, Any]:
    """The system's evidence documents and the flagged passages the draft relied on.
    The page still renders when the assessment engine is unavailable."""
    out: dict[str, Any] = {"available": True, "documents": [], "flagged": []}
    try:
        out["documents"] = backends.engine.get(f"/systems/{finding['system_id']}/evidence")
        flagged = set((finding.get("assessment") or {}).get("flagged_passage_ids") or [])
        for doc_id in sorted({p.split(":", 1)[0] for p in flagged}):
            passages = backends.engine.get(f"/evidence/{doc_id}/passages")
            out["flagged"] += [p for p in passages if p["id"] in flagged]
    except BackendError:
        out["available"] = False
    return out


def _detail(
    request: Request,
    lang: str,
    backends: Backends,
    finding_id: str,
    *,
    session_id: int | None = None,
    decided: int | None = None,
    errors: list[str] | None = None,
    form: dict[str, str] | None = None,
    status_code: int = 200,
    notice: str | None = None,
) -> HTMLResponse:
    finding = backends.desk.get(f"/findings/{finding_id}")
    history = backends.desk.get(f"/findings/{finding_id}/decisions")
    return render(
        request,
        lang,
        "finding.html",
        title_key="finding.title",
        screen="review",
        status_code=status_code,
        finding=finding,
        catalog_text=control_text(backends, finding["control_id"], lang),
        history=history,
        decidable=finding["state"] in (*OPEN_STATES, "closure-proposed"),
        takes_evidence=finding["state"] in (*OPEN_STATES, *AWAITING_FIX),
        session_id=session_id,
        decided=decided,
        errors=errors or [],
        form=form or {},
        actions=CLOSURE_ACTIONS if finding["state"] == "closure-proposed" else ACTIONS,
        verdicts=VERDICTS,
        evidence=engine_evidence(backends, finding),
        notice=notice,
        can_delete=_can_delete(request, finding),
    )


NOTICES: Final = ("uploaded", "assessed", "assess-failed", "upload-failed", "deleted",
                  "delete-failed", "rechecked", "recheck-failed")  # fmt: skip


def _can_delete(request: Request, finding: dict[str, Any]) -> bool:
    """Tenant-admins of the finding's tenant delete evidence (the engine checks again)."""
    who = getattr(request.state, "principal", None)
    return bool(who is not None and who.has(TENANT_ADMIN, finding["tenant"]))


@router.get("/{lang}/review/{finding_id}", response_class=HTMLResponse)
def finding_detail(
    request: Request,
    lang: LangDep,
    backends: BackendsDep,
    finding_id: str,
    session: int | None = None,
    decided: int | None = None,
    notice: str | None = None,
) -> HTMLResponse:
    return _detail(
        request,
        lang,
        backends,
        finding_id,
        session_id=session,
        decided=decided,
        notice=notice if notice in NOTICES else None,
    )


@router.post("/{lang}/review/{finding_id}/evidence")
async def upload_evidence(
    lang: LangDep,
    backends: BackendsDep,
    settings: SettingsDep,
    finding_id: str,
    file: Annotated[UploadFile, File()],
) -> RedirectResponse:
    """Forward an evidence file to the assessment engine for the finding's system. For a
    finding waiting for a fix, the engine re-checks it at once (it may propose closure;
    a person confirms)."""
    finding = backends.desk.get(f"/findings/{finding_id}")
    data = await file.read()
    try:
        backends.engine.upload(
            f"/systems/{finding['system_id']}/evidence", file.filename or "upload", data
        )
        notice = "uploaded"
    except BackendError:
        notice = "upload-failed"
    if notice == "uploaded" and finding["state"] in AWAITING_FIX:
        try:
            backends.engine.post(f"/systems/{finding['system_id']}/recheck-fixes",
                                 {"as_of": settings.default_as_of})  # fmt: skip
            notice = "rechecked"
        except BackendError:
            notice = "recheck-failed"
    return RedirectResponse(
        f"/{lang}/review/{finding_id}?notice={notice}#evidence", status_code=303
    )


@router.post("/{lang}/review/{finding_id}/evidence/{document_id}/delete")
def delete_evidence(
    lang: LangDep, backends: BackendsDep, finding_id: str, document_id: str
) -> RedirectResponse:
    """A tenant-admin deletes one evidence document (recorded in the tenant's access log
    by the assessment engine)."""
    try:
        backends.engine.delete(f"/evidence/{document_id}")
        notice = "deleted"
    except BackendError:
        notice = "delete-failed"
    return RedirectResponse(
        f"/{lang}/review/{finding_id}?notice={notice}#evidence", status_code=303
    )


@router.post("/{lang}/review/{finding_id}/assess")
def assess_finding(
    lang: LangDep, backends: BackendsDep, settings: SettingsDep, finding_id: str
) -> RedirectResponse:
    """Ask the assessment engine for a draft of this finding (it stays open)."""
    finding = backends.desk.get(f"/findings/{finding_id}")
    try:
        backends.engine.post(
            f"/systems/{finding['system_id']}/assess-open-findings",
            {"as_of": settings.default_as_of, "control_ids": [finding["control_id"]]},
        )
        notice = "assessed"
    except BackendError:
        notice = "assess-failed"
    return RedirectResponse(
        f"/{lang}/review/{finding_id}?notice={notice}#assessment", status_code=303
    )


@router.post("/{lang}/review/{finding_id}/open")
def open_for_review(lang: LangDep, backends: BackendsDep, finding_id: str) -> RedirectResponse:
    opened = backends.desk.post(f"/findings/{finding_id}/open", {})
    return RedirectResponse(
        f"/{lang}/review/{finding_id}?session={opened['session_id']}#decision", status_code=303
    )


CONFLICT_REASONS = ("uploaded-evidence", "wrote-facts")


def refusal_messages(exc: BackendError, t: Translator) -> list[str] | None:
    """review-desk's refusal in the page language: conflict of interest (with its reasons),
    provenance unavailable, or the generic refusal; None for an outage (error page)."""
    if "'code': 'conflict-of-interest'" in exc.detail:
        reasons = [r for r in CONFLICT_REASONS if f"'{r}'" in exc.detail]
        return [t("decide.error_conflict")] + [t(f"decide.conflict.{r}") for r in reasons]
    if "'code': 'provenance-unavailable'" in exc.detail:
        return [t("decide.error_provenance")]
    if exc.status is None or exc.status >= 500:
        return None
    return [t("decide.error_refused", detail=exc.detail)]


def decision_body(form: dict[str, str], t: Translator) -> tuple[dict[str, Any], list[str]]:
    """The review-desk request for the submitted form, or translated problems."""
    action = form.get("action", "")
    annotation = form.get("annotation", "").strip()
    errors: list[str] = []
    if action not in (*ACTIONS, *CLOSURE_ACTIONS):
        return {}, [t("decide.error_action")]
    body: dict[str, Any] = {"action": action, "annotation": annotation}
    if form.get("session_id", "").isdigit():
        body["session_id"] = int(form["session_id"])
    if action in NEEDS_ANNOTATION and not annotation:
        errors.append(t("decide.error_annotation"))
    if action == "override-verdict":
        if form.get("verdict") not in VERDICTS:
            errors.append(t("decide.error_verdict"))
        else:
            body["verdict"] = form["verdict"]
    if action == "accept-with-remediation":
        description = form.get("remediation_description", "").strip()
        due = form.get("remediation_due", "").strip()
        if not description or not due:
            errors.append(t("decide.error_remediation"))
        body["remediation"] = {"description": description, "due_date": due}
    return body, errors


@router.post("/{lang}/review/{finding_id}/decide", response_model=None)
def decide(
    request: Request,
    lang: LangDep,
    backends: BackendsDep,
    finding_id: str,
    action: Annotated[str, Form()] = "",
    annotation: Annotated[str, Form()] = "",
    verdict: Annotated[str, Form()] = "",
    remediation_description: Annotated[str, Form()] = "",
    remediation_due: Annotated[str, Form()] = "",
    session_id: Annotated[str, Form()] = "",
) -> HTMLResponse | RedirectResponse:
    form = {
        "action": action,
        "annotation": annotation,
        "verdict": verdict,
        "remediation_description": remediation_description,
        "remediation_due": remediation_due,
        "session_id": session_id,
    }
    body, errors = decision_body(form, Translator(lang))
    if not errors:
        try:
            result = backends.desk.post(f"/findings/{finding_id}/decisions", body)
        except BackendError as exc:
            refused = refusal_messages(exc, Translator(lang))
            if refused is None:
                raise
            errors = refused
        else:
            seq = result["log"]["seq"]
            return RedirectResponse(
                f"/{lang}/review/{finding_id}?decided={seq}#result", status_code=303
            )
    sid = int(session_id) if session_id.isdigit() else None
    return _detail(
        request,
        lang,
        backends,
        finding_id,
        session_id=sid,
        errors=errors,
        form=form,
        status_code=422,
    )
