"""Weekly blind re-check (TR-2): a reproducible sample of the week's accepted findings goes
to a second reviewer, who records a verdict without seeing the first decision. Agreement
is human-vs-human: reported on its own, never mixed with model or synthetic scores.

- Sampling (``share`` of each tenant's accepted findings that week, at least ``minimum``;
  PLACEHOLDER, data/config/workflow.toml) is seeded by tenant and week, so the same week
  gives the same sample. Each sampled finding is a record in the tenant's decision log.
- The second reviewer is anyone reviewing in that tenant except the first decider (and the
  conflict-of-interest rule applies). The view shows the system, the check and the
  evidence asked for: not the first verdict, the decision, the draft or the confidence.
- A disagreement is flagged (in the log, and notified for the governance lead). The first
  decision is never changed by a re-check.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from review_desk import decision_log
from review_desk.models import Finding, RecheckItem, TenantDecisionRecord
from review_desk.workflow import WorkflowConfig

ACCEPTS = ("accept", "accept-with-remediation")


def iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def sample(
    session: Session, config: WorkflowConfig, week_start: date, now: datetime | None = None
) -> dict[str, list[RecheckItem]]:
    """Sample each tenant's findings accepted in the week starting ``week_start``."""
    now = now or datetime.now(UTC)
    start = datetime.combine(week_start, time.min, tzinfo=UTC)
    end = start + timedelta(days=7)
    week = iso_week(week_start)
    rows = session.scalars(
        select(TenantDecisionRecord)
        .where(
            TenantDecisionRecord.action.in_(ACCEPTS),
            TenantDecisionRecord.created_at >= start,
            TenantDecisionRecord.created_at < end,
        )
        .order_by(TenantDecisionRecord.tenant, TenantDecisionRecord.seq)
    )
    by_tenant: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        record = json.loads(row.record_text)
        finding = session.get(Finding, row.finding_id)
        if finding is None or finding.state not in ("accepted", "accepted-with-remediation"):
            continue
        by_tenant.setdefault(row.tenant, []).append(
            {
                "finding": finding.id,
                "reviewer": record["reviewer"]["id"],
                "verdict": record["verdict-after"],
            }
        )
    out: dict[str, list[RecheckItem]] = {}
    for tenant, accepted in sorted(by_tenant.items()):
        already = session.scalar(
            select(RecheckItem.id)
            .where(RecheckItem.tenant == tenant, RecheckItem.week == week)
            .limit(1)
        )
        if already is not None or not accepted:  # sampled once per tenant and week
            continue
        n = max(config.recheck_minimum, math.ceil(config.recheck_share * len(accepted)))
        seed = int(hashlib.sha256(f"{tenant}/{week}".encode()).hexdigest()[:16], 16)
        chosen = random.Random(seed).sample(accepted, min(n, len(accepted)))  # noqa: S311 - a sample, not a secret
        items = []
        for a in chosen:
            item = RecheckItem(
                id=str(uuid.uuid4()),
                tenant=tenant,
                finding_id=a["finding"],
                week=week,
                first_reviewer=a["reviewer"],
                first_verdict=a["verdict"],
                status="open",
                created_at=now,
            )
            session.add(item)
            decision_log.append(
                session,
                {
                    "uuid": str(uuid.uuid4()),
                    "finding-uuid": a["finding"],
                    "tenant": tenant,
                    "action": "recheck-sampled",
                    "timestamp": now.isoformat(),
                    "week": week,
                    "recheck-id": item.id,
                    "share": config.recheck_share,
                },
            )
            items.append(item)
        out[tenant] = items
    session.flush()
    return out


def blind_view(item: RecheckItem, finding: Finding) -> dict[str, Any]:
    """What the second reviewer sees: no first decision, verdict, draft or confidence."""
    return {
        "id": item.id,
        "week": item.week,
        "tenant": item.tenant,
        "system_id": finding.system_id,
        "system_name": finding.system_name,
        "catalog": finding.catalog,
        "catalog_version": finding.catalog_version,
        "control_id": finding.control_id,
        "statement": finding.statement,
        "evidence_requested": finding.evidence_requested,
        "status": item.status,
    }


class RecheckError(ValueError):
    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def decide(
    session: Session,
    item: RecheckItem,
    person: str,
    verdict: str,
    annotation: str,
    now: datetime | None = None,
) -> RecheckItem:
    now = now or datetime.now(UTC)
    if item.status != "open":
        raise RecheckError(409, "this re-check is already done", "recheck-done")
    if person == item.first_reviewer:
        raise RecheckError(
            409, "the first decider cannot re-check their own decision", "same-reviewer"
        )
    item.status, item.second_reviewer, item.second_verdict = "done", person, verdict
    item.agrees, item.done_at = verdict == item.first_verdict, now
    decision_log.append(
        session,
        {
            "uuid": str(uuid.uuid4()),
            "finding-uuid": item.finding_id,
            "tenant": item.tenant,
            "action": "recheck-decided",
            "timestamp": now.isoformat(),
            "week": item.week,
            "recheck-id": item.id,
            "first-verdict": item.first_verdict,
            "second-verdict": verdict,
            "agrees": item.agrees,
            "annotation": annotation,
            "second-reviewer": person,
            **({"flag": "disagreement: for the governance lead"} if not item.agrees else {}),
        },
    )
    session.flush()
    return item


def pairs(items: list[RecheckItem], findings: dict[str, Finding]) -> list[dict[str, Any]]:
    """Human-vs-human pairs for the accuracy harness: IDs and verdicts only."""
    return [
        {
            "recheck_id": i.id,
            "tenant": i.tenant,
            "week": i.week,
            "catalog": findings[i.finding_id].catalog if i.finding_id in findings else None,
            "control_id": findings[i.finding_id].control_id if i.finding_id in findings else None,
            "first_verdict": i.first_verdict,
            "second_verdict": i.second_verdict,
        }
        for i in items
        if i.status == "done"
    ]
