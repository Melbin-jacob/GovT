"""Review workflow (Milestone 9): each tenant's governance lead, staged rollouts when the
review effort exceeds a tenant's weekly capacity, and escalation of past-due findings.

Plain code proposes; people decide. A rollout plan changes due dates only when the
tenant's governance lead confirms it. Every proposal, confirmation and escalation is a
record in the tenant's hash-chained decision log (``finding-uuid`` names the finding, or
the plan for plan records). Values in ``data/config/workflow.toml`` are PLACEHOLDERS.
"""

from __future__ import annotations

import math
import tomllib
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from review_desk import decision_log, forecast
from review_desk.models import Finding, GovernanceLead, RolloutPlan
from review_desk.queue import OPEN_STATES, rank_key
from review_desk.tasks import TaskSink


class WorkflowError(ValueError):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class WorkflowConfig:
    extension_weeks: int
    escalation_days: int
    batch_min_confidence: float
    batch_levels: tuple[str, ...]
    recheck_share: float
    recheck_minimum: int
    status: str
    closure_min_confidence: float = 0.8


def load_workflow_config(path: Path) -> WorkflowConfig:
    data = tomllib.loads(path.read_text("utf-8"))
    return WorkflowConfig(
        extension_weeks=int(data["rollout"]["extension_weeks"]),
        escalation_days=int(data["escalation"]["days_after_due"]),
        batch_min_confidence=float(data["batch_approve"]["min_confidence"]),
        batch_levels=tuple(data["batch_approve"]["impact_levels"]),
        recheck_share=float(data["recheck"]["share"]),
        recheck_minimum=int(data["recheck"]["minimum"]),
        status=str(data["rollout"].get("status", "UNSPECIFIED")),
        closure_min_confidence=float(data.get("closure", {}).get("min_confidence", 0.8)),
    )


def _log(session: Session, tenant: str, subject: str, action: str, now: datetime,
         **details: Any) -> None:  # fmt: skip
    decision_log.append(session, {
        "uuid": str(uuid.uuid4()), "finding-uuid": subject, "tenant": tenant,
        "action": action, "timestamp": now.isoformat(), **details,
    })  # fmt: skip


# --- governance leads ------------------------------------------------------------------


def lead_of(session: Session, tenant: str) -> str | None:
    row = session.get(GovernanceLead, tenant)
    return row.person if row else None


def set_lead(session: Session, tenant: str, person: str, by: str,
             now: datetime | None = None) -> GovernanceLead:  # fmt: skip
    now = now or datetime.now(UTC)
    row = session.get(GovernanceLead, tenant)
    if row is None:
        row = GovernanceLead(tenant=tenant, person=person, set_by=by, set_at=now)
        session.add(row)
    else:
        row.person, row.set_by, row.set_at = person, by, now
    _log(session, tenant, tenant, "governance-lead-set", now, person=person, by=by)
    session.flush()
    return row


# --- staged rollout --------------------------------------------------------------------


def open_findings(session: Session, tenant: str) -> list[Finding]:
    rows = session.scalars(
        select(Finding).where(Finding.tenant == tenant, Finding.state.in_(OPEN_STATES))
    )
    return sorted(rows, key=rank_key)


def plan_view(plan: RolloutPlan) -> dict[str, Any]:
    return {"id": plan.id, "tenant": plan.tenant, "status": plan.status, "basis": plan.basis,
            "waves": plan.waves, "created_at": plan.created_at.isoformat(),
            "decided_by": plan.decided_by,
            "decided_at": plan.decided_at.isoformat() if plan.decided_at else None}  # fmt: skip


def propose_rollout(
    session: Session, rates: forecast.RateConfig, config: WorkflowConfig, tenant: str,
    now: datetime | None = None,
) -> RolloutPlan | None:  # fmt: skip
    """A plan when the tenant's open findings need more hours than its weekly capacity:
    waves of what fits in a week, highest impact first; wave n's due dates move n x
    extension_weeks. Earlier proposals of the tenant are superseded. None if it fits."""
    now = now or datetime.now(UTC)
    findings = open_findings(session, tenant)
    minutes = float(forecast.current_rate(session, rates)["minutes_per_finding"])
    capacity = rates.capacity_tenants.get(tenant, rates.capacity_default)
    hours = round(len(findings) * minutes / 60, 1)
    if not findings or not capacity or hours <= capacity:
        return None
    per_week = max(1, math.floor(capacity * 60 / minutes))
    waves: list[dict[str, Any]] = [
        {"wave": i + 1, "extend_days": i * 7 * config.extension_weeks,
         "findings": [f.id for f in findings[start:start + per_week]],
         "impact_levels": sorted({f.impact_level for f in findings[start:start + per_week]})}
        for i, start in enumerate(range(0, len(findings), per_week))
    ]  # fmt: skip
    for old in session.scalars(select(RolloutPlan).where(
            RolloutPlan.tenant == tenant, RolloutPlan.status == "proposed")):  # fmt: skip
        old.status = "superseded"
    basis: dict[str, Any] = {
        "findings": len(findings), "reviewer_hours": hours, "capacity_hours_per_week": capacity,
        "minutes_per_finding": minutes, "per_week": per_week,
        "extension_weeks": config.extension_weeks, "values": config.status,
    }  # fmt: skip
    plan = RolloutPlan(id=str(uuid.uuid4()), tenant=tenant, status="proposed", basis=basis,
                       waves=waves, created_at=now)  # fmt: skip
    session.add(plan)
    _log(session, tenant, plan.id, "rollout-proposed", now, basis=basis,
         waves=[{"wave": w["wave"], "findings": len(list(w["findings"])),
                 "extend-days": w["extend_days"]} for w in waves])  # fmt: skip
    session.flush()
    return plan


def confirm_rollout(
    session: Session, plan: RolloutPlan, person: str, sink: TaskSink,
    now: datetime | None = None,
) -> RolloutPlan:  # fmt: skip
    """The governance lead confirms: later waves' due dates move (still-open findings
    only), each ServiceNow task gets a work note, and the confirmation is logged."""
    now = now or datetime.now(UTC)
    if plan.status != "proposed":
        raise WorkflowError(409, f"the plan is {plan.status}", "plan-closed")
    if lead_of(session, plan.tenant) != person:
        raise WorkflowError(403, "only the tenant's governance lead confirms a rollout", "not-lead")
    moved = []
    for wave in plan.waves:
        if not wave["extend_days"]:
            continue
        for fid in wave["findings"]:
            finding = session.get(Finding, fid)
            if finding is None or finding.state not in OPEN_STATES or finding.due_date is None:
                continue
            before = finding.due_date
            finding.due_date = before + timedelta(days=int(wave["extend_days"]))
            moved.append({"finding": fid, "from": before.isoformat(),
                          "to": finding.due_date.isoformat(), "wave": wave["wave"]})  # fmt: skip
            if finding.task_id:
                sink.note(finding.task_id, f"Staged rollout (wave {wave['wave']}): due date "
                          f"{before.isoformat()} -> {finding.due_date.isoformat()} / "
                          f"Déploiement échelonné (vague {wave['wave']}) : échéance "
                          f"{before.isoformat()} -> {finding.due_date.isoformat()}")  # fmt: skip
    plan.status, plan.decided_by, plan.decided_at = "confirmed", person, now
    _log(session, plan.tenant, plan.id, "rollout-confirmed", now, by=person, moved=moved)
    session.flush()
    return plan


# --- escalation ------------------------------------------------------------------------


def escalate(
    session: Session, config: WorkflowConfig, as_of: date, sink: TaskSink,
    now: datetime | None = None,
) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Open findings past their due date (by ``days_after_due``) and not escalated yet:
    each is escalated once to its tenant's governance lead (logged; a ServiceNow work
    note). Returns per tenant: count, oldest due date, lead."""
    now = now or datetime.now(UTC)
    cutoff = as_of - timedelta(days=config.escalation_days)
    rows = session.scalars(select(Finding).where(
        Finding.state.in_(OPEN_STATES), Finding.due_date.is_not(None),
        Finding.due_date <= cutoff, Finding.escalated_at.is_(None),
    ))  # fmt: skip
    out: dict[str, dict[str, Any]] = {}
    for f in sorted(rows, key=rank_key):
        lead = lead_of(session, f.tenant)
        f.escalated_at, f.escalated_to = now, lead
        assert f.due_date is not None  # noqa: S101 - filtered above
        _log(session, f.tenant, f.id, "escalated", now, lead=lead,
             **{"due-date": f.due_date.isoformat(), "as-of": as_of.isoformat(),
                "system-id": f.system_id, "control-id": f.control_id})  # fmt: skip
        if f.task_id:
            sink.note(f.task_id, f"Past due since {f.due_date.isoformat()}: escalated to the "
                      f"governance lead / En retard depuis le {f.due_date.isoformat()} : "
                      "signalé au responsable de la gouvernance")  # fmt: skip
        entry = out.setdefault(f.tenant, {"count": 0, "oldest": f.due_date.isoformat(),
                                          "lead": lead})  # fmt: skip
        entry["count"] += 1
        entry["oldest"] = min(entry["oldest"], f.due_date.isoformat())
    session.flush()
    return out
