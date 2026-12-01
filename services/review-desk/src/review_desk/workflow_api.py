"""Workflow endpoints (workflow.py): governance leads, staged rollout plans, escalation."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from govhub_shared import tenancy
from govhub_shared.auth import GOVERNANCE_OFFICER, REVIEWER, TENANT_ADMIN, Principal
from govhub_shared.auth.web import require, require_in_tenant
from review_desk import forecast, provenance, recheck, workflow
from review_desk.config import get_settings
from review_desk.deps import ReadSession, TenantReader, Tx
from review_desk.identity import PrincipalDep, visible_tenants
from review_desk.models import Finding, GovernanceLead, RecheckItem, RolloutPlan
from review_desk.tasks import (
    HttpNotifier,
    HttpTaskSink,
    Notifier,
    NullNotifier,
    NullTaskSink,
    TaskSink,
)

router = APIRouter(tags=["workflow"])
JobCaller = Annotated[
    Principal, Depends(require(GOVERNANCE_OFFICER, services=("control-centre-service",)))
]


def get_workflow_config() -> workflow.WorkflowConfig:
    return workflow.load_workflow_config(Path(get_settings().workflow_path))


def get_rate_config() -> forecast.RateConfig:
    return forecast.load_rate_config(Path(get_settings().review_rate_path))


def get_sink() -> TaskSink:
    url = get_settings().connector_hub_url
    return HttpTaskSink(url) if url else NullTaskSink()


def get_workflow_notifier() -> Notifier:
    url = get_settings().connector_hub_url
    return HttpNotifier(url) if url else NullNotifier()


Config = Annotated[workflow.WorkflowConfig, Depends(get_workflow_config)]
Rates = Annotated[forecast.RateConfig, Depends(get_rate_config)]
Sink = Annotated[TaskSink, Depends(get_sink)]
NotifierDep = Annotated[Notifier, Depends(get_workflow_notifier)]


def _error(exc: workflow.WorkflowError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "message": str(exc)})


def _member(who: Principal, tenant: str, *roles: str) -> None:
    if who.kind == "user" and tenant not in who.tenants:
        raise HTTPException(404, f"tenant {tenant} not found")
    require_in_tenant(who, tenant, *roles)


@router.get("/governance-leads")
def list_leads(session: ReadSession, who: TenantReader) -> dict[str, Any]:
    rows = session.scalars(select(GovernanceLead).order_by(GovernanceLead.tenant))
    return {"leads": [{"tenant": r.tenant, "person": r.person, "set_by": r.set_by,
                       "set_at": r.set_at.isoformat()} for r in rows]}  # fmt: skip


class LeadBody(BaseModel):
    person: str = Field(min_length=1, max_length=200, pattern=r"^[\w.@+-]+$")


@router.put("/governance-leads/{tenant}")
def put_lead(tenant: str, body: LeadBody, session: Tx, who: PrincipalDep) -> dict[str, Any]:
    """A tenant-admin names the tenant's governance lead (logged in its decision chain)."""
    _member(who, tenant, TENANT_ADMIN)
    row = workflow.set_lead(session, tenant, body.person, who.id)
    return {"tenant": row.tenant, "person": row.person}


@router.get("/rollout/plans")
def list_plans(
    session: ReadSession, who: TenantReader, tenant: Annotated[str | None, Query()] = None
) -> dict[str, Any]:
    query = select(RolloutPlan).order_by(RolloutPlan.created_at.desc())
    if tenant:
        query = query.where(RolloutPlan.tenant == tenant)
    scope = visible_tenants(who)
    if scope is not None:
        query = query.where(RolloutPlan.tenant.in_(sorted(scope)))
    return {"plans": [workflow.plan_view(p) for p in session.scalars(query.limit(50))]}


@router.post("/rollout/plans/{plan_id}/confirm")
def confirm_plan(plan_id: str, session: Tx, who: PrincipalDep, sink: Sink) -> dict[str, Any]:
    """The tenant's governance lead confirms a proposed plan: later waves' due dates move."""
    plan = session.get(RolloutPlan, plan_id)
    if plan is None:
        raise HTTPException(404, "plan not found")
    _member(who, plan.tenant, REVIEWER, TENANT_ADMIN)
    try:
        return workflow.plan_view(workflow.confirm_rollout(session, plan, who.id, sink))
    except workflow.WorkflowError as exc:
        raise _error(exc) from exc


def propose_after_intake(
    session: Session, rates: forecast.RateConfig, config: workflow.WorkflowConfig,
    tenants: list[str], notifier: Notifier,
) -> list[dict[str, Any]]:  # fmt: skip
    """After findings arrive: a staged plan for each tenant now over its weekly capacity
    (session already widened by the caller), and a notification for each plan."""
    plans = []
    for tenant in tenants:
        plan = workflow.propose_rollout(session, rates, config, tenant)
        if plan is not None:
            plans.append((tenant, plan))
    session.commit()
    for tenant, plan in plans:
        params = {"count": plan.basis["findings"], "waves": len(plan.waves)}
        notifier.event(tenant, "rollout.proposed", params, "/en/review")
    return [workflow.plan_view(p) for _, p in plans]


@router.post("/escalations/run")
def run_escalations(
    session: Tx, who: JobCaller, config: Config, sink: Sink, notifier: NotifierDep,
    as_of: Annotated[date, Body(embed=True)],
) -> dict[str, Any]:  # fmt: skip
    """The housekeeping job: escalate past-due open findings of every tenant to each
    tenant's governance lead, and notify each tenant once."""
    with tenancy.widened(session, tenancy.ALL_TENANTS):
        by_tenant = workflow.escalate(session, config, as_of, sink)
        session.commit()
    for tenant, entry in by_tenant.items():
        params = {"count": entry["count"], "oldest": entry["oldest"]}
        notifier.event(tenant, "finding.past-due", params, "/en/review")
    return {"as_of": as_of.isoformat(), "escalated": by_tenant}


# --- weekly blind re-check (TR-2) ------------------------------------------------------


def get_recheck_provenance() -> provenance.ProvenanceSource:
    url = get_settings().assessment_engine_url
    return provenance.HttpProvenance(url) if url else provenance.NoProvenance()


ProvenanceDep = Annotated[provenance.ProvenanceSource, Depends(get_recheck_provenance)]


@router.post("/rechecks/sample")
def sample_rechecks(
    session: Tx, who: JobCaller, config: Config, notifier: NotifierDep,
    week_start: Annotated[date, Body(embed=True)],
) -> dict[str, Any]:  # fmt: skip
    """The weekly job: sample each tenant's accepted findings of that week for a blind
    second review (reproducible), log each, and tell each tenant."""
    with tenancy.widened(session, tenancy.ALL_TENANTS):
        sampled = recheck.sample(session, config, week_start)
        session.commit()
    week = recheck.iso_week(week_start)
    for tenant, items in sampled.items():
        notifier.event(
            tenant, "recheck.assigned", {"count": len(items), "week": week}, "/en/review"
        )
    return {"week": week, "sampled": {t: len(i) for t, i in sampled.items()}}


@router.get("/rechecks")
def list_rechecks(session: ReadSession, who: TenantReader) -> dict[str, Any]:
    """Open re-checks of the caller's tenants, without the first decision; never the
    caller's own decisions."""
    rows = session.scalars(select(RecheckItem).where(RecheckItem.status == "open")
                           .order_by(RecheckItem.created_at))  # fmt: skip
    out = []
    for item in rows:
        finding = session.get(Finding, item.finding_id)
        if finding is not None and item.first_reviewer != who.id:
            out.append(recheck.blind_view(item, finding))
    return {"rechecks": out}


class RecheckBody(BaseModel):
    verdict: Literal["met", "partially-met", "not-met", "not-applicable", "unable-to-determine"]
    annotation: str = Field(default="", max_length=2000)


@router.post("/rechecks/{item_id}")
def decide_recheck(
    item_id: str, body: RecheckBody, session: Tx, who: PrincipalDep, source: ProvenanceDep,
    notifier: NotifierDep,
) -> dict[str, Any]:  # fmt: skip
    """The second reviewer's verdict (a reviewer of the tenant, not the first decider, no
    conflict of interest). Returns whether it agrees, now that it is recorded."""
    item = session.get(RecheckItem, item_id)
    if item is None:
        raise HTTPException(404, "re-check not found")
    _member(who, item.tenant, REVIEWER)
    finding = session.get(Finding, item.finding_id)
    try:
        record = source.of(finding.system_id) if finding is not None else {}
    except provenance.ProvenanceUnavailableError as exc:
        raise HTTPException(503, {"code": "provenance-unavailable", "message": str(exc)}) from exc
    if provenance.conflicts(record, who.id):
        message = f"{who.id} supplied this system's evidence or facts"
        raise HTTPException(409, {"code": "conflict-of-interest", "message": message})
    try:
        done = recheck.decide(session, item, who.id, body.verdict, body.annotation)
    except recheck.RecheckError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    session.commit()
    if not done.agrees:
        notifier.event(done.tenant, "recheck.disagreement", {"week": done.week}, "/en/review")
    return {"id": done.id, "agrees": done.agrees, "first_verdict": done.first_verdict,
            "second_verdict": done.second_verdict}  # fmt: skip


@router.get("/rechecks/pairs")
def recheck_pairs(
    session: ReadSession, who: TenantReader, tenant: Annotated[str | None, Query()] = None
) -> dict[str, Any]:
    """Done re-checks as human-vs-human pairs (IDs and verdicts only) for the accuracy
    harness: ``assessment-engine accuracy recheck``."""
    query = select(RecheckItem).where(RecheckItem.status == "done")
    if tenant:
        query = query.where(RecheckItem.tenant == tenant)
    items = list(session.scalars(query.order_by(RecheckItem.done_at)))
    findings = {f.id: f for f in session.scalars(
        select(Finding).where(Finding.id.in_([i.finding_id for i in items])))}  # fmt: skip
    return {"label_source": "human-recheck", "pairs": recheck.pairs(items, findings)}
