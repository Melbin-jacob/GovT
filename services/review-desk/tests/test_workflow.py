"""Staged rollout (proposed by code over capacity, confirmed only by the governance lead,
logged) and escalation of past-due findings (once, to the lead, logged, notified)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from review_desk_support import OFFICER, load_report

from govhub_shared.auth.testing import headers, service, user
from review_desk.app import app
from review_desk.config import get_settings
from review_desk.workflow_api import get_sink, get_workflow_notifier

PERMITS = "office-fictional-permits"
ADMIN = headers(user("ta-permits", tenant_admin=[PERMITS]), "review-desk")
LEAD = headers(user("lead-permits", reviewer=[PERMITS]), "review-desk")
OTHER = headers(user("rv-permits", reviewer=[PERMITS]), "review-desk")
JOB = headers(service("control-centre-service", all_tenants=True), "review-desk")


class Recorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []
        self.notes: list[tuple[str, str]] = []

    def event(self, tenant: str, event: str, params: dict[str, Any], link_path: str) -> str:
        self.events.append((tenant, event, params))
        return "posted"

    def note(self, correlation_id: str, text: str) -> dict[str, Any]:
        self.notes.append((correlation_id, text))
        return {"status": "sent"}


@pytest.fixture
def low_capacity(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rates = tmp_path / "rates.toml"
    rates.write_text('[rate]\nminutes_per_finding = 20\n[capacity.default]\nhours_per_week = 1\n',
                     "utf-8")  # fmt: skip
    monkeypatch.setattr(get_settings(), "review_rate_path", str(rates))
    rec = Recorder()
    from review_desk.app import get_notifier

    for dep in (get_notifier, get_workflow_notifier, get_sink):
        app.dependency_overrides[dep] = lambda: rec
    yield rec
    for dep in (get_notifier, get_workflow_notifier, get_sink):
        app.dependency_overrides.pop(dep, None)


def _plan(desk: TestClient) -> dict[str, Any]:
    plans = desk.get("/rollout/plans", params={"tenant": PERMITS}, headers=OFFICER).json()
    (plan,) = [p for p in plans["plans"] if p["status"] == "proposed"]
    return plan


def test_over_capacity_a_plan_is_proposed_highest_impact_first(
    desk: TestClient, impact_report: dict[str, Any], low_capacity: Recorder
) -> None:
    findings = load_report(desk, impact_report)
    plan = _plan(desk)
    assert plan["basis"]["per_week"] == 3 and plan["basis"]["capacity_hours_per_week"] == 1
    assert [w["extend_days"] for w in plan["waves"]] == [14 * i for i in range(len(plan["waves"]))]
    level = {f["id"]: f["impact_level"] for f in findings}
    order = [level[fid] for w in plan["waves"] for fid in w["findings"]]
    rank = {"IV": 4, "III": 3, "II": 2, "I": 1}
    assert order == sorted(order, key=lambda lv: -rank[lv])
    assert (PERMITS, "rollout.proposed") in {(t, e) for t, e, _ in low_capacity.events}


def test_only_the_lead_confirms_and_due_dates_move(
    desk: TestClient, impact_report: dict[str, Any], low_capacity: Recorder
) -> None:
    before = {f["id"]: f["due_date"] for f in load_report(desk, impact_report)}
    plan = _plan(desk)
    path = f"/rollout/plans/{plan['id']}/confirm"
    assert desk.post(path, headers=LEAD).json()["detail"]["code"] == "not-lead"  # none named
    assert desk.put(f"/governance-leads/{PERMITS}", json={"person": "lead-permits"},
                    headers=OTHER).status_code == 403  # fmt: skip
    assert desk.put(f"/governance-leads/{PERMITS}", json={"person": "lead-permits"},
                    headers=ADMIN).status_code == 200  # fmt: skip
    assert desk.post(path, headers=OTHER).json()["detail"]["code"] == "not-lead"
    done = desk.post(path, headers=LEAD)
    assert done.status_code == 200 and done.json()["status"] == "confirmed"
    second = plan["waves"][1]
    queue = {f["id"]: f for f in desk.get("/queue", params={"limit": 1000},
                                          headers=OFFICER).json()["findings"]}  # fmt: skip
    for fid in second["findings"]:
        old, new = date.fromisoformat(before[fid]), date.fromisoformat(queue[fid]["due_date"])
        assert (new - old).days == 14
    for fid in plan["waves"][0]["findings"]:
        assert queue[fid]["due_date"] == before[fid]
    assert low_capacity.notes and "Staged rollout" in low_capacity.notes[0][1]
    assert desk.post(path, headers=LEAD).json()["detail"]["code"] == "plan-closed"
    log = desk.get("/decision-log/export", params={"tenant": PERMITS}, headers=OTHER).text
    actions = [json.loads(json.loads(line)["record"])["action"] for line in log.splitlines()]
    assert {"rollout-proposed", "governance-lead-set", "rollout-confirmed"} <= set(actions)


def test_past_due_findings_are_escalated_once(
    desk: TestClient, impact_report: dict[str, Any], low_capacity: Recorder
) -> None:
    load_report(desk, impact_report)
    desk.put(f"/governance-leads/{PERMITS}", json={"person": "lead-permits"}, headers=ADMIN)
    assert desk.post("/escalations/run", json={"as_of": "2027-12-31"},
                     headers=OTHER).status_code == 403  # fmt: skip
    out = desk.post("/escalations/run", json={"as_of": "2027-12-31"}, headers=JOB).json()
    assert out["escalated"][PERMITS]["lead"] == "lead-permits"
    assert sum(e["count"] for e in out["escalated"].values()) == 20
    past_due = [e for e in low_capacity.events if e[1] == "finding.past-due"]
    assert {t for t, _, _ in past_due} == set(out["escalated"])
    again = desk.post("/escalations/run", json={"as_of": "2028-01-31"}, headers=JOB).json()
    assert again["escalated"] == {}
    nothing = desk.post("/escalations/run", json={"as_of": "2026-12-01"}, headers=JOB).json()
    assert nothing["escalated"] == {}
