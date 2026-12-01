"""Weekly blind re-check (TR-2): a reproducible sample of the week's accepted findings,
a second reviewer who never sees the first decision, agreement recorded (human-vs-human),
disagreements flagged, the first decision unchanged."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from review_desk_support import DEMO_TENANTS, OFFICER, decide, load_report

from govhub_shared.auth.testing import headers, service, user
from review_desk.app import app
from review_desk.workflow_api import get_workflow_notifier

JOB = headers(service("control-centre-service", all_tenants=True), "review-desk")
SECOND = headers(user("second-reviewer", reviewer=DEMO_TENANTS), "review-desk")
WEEK = (datetime.now(UTC).date() - timedelta(days=datetime.now(UTC).weekday())).isoformat()


class Notes:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    def event(self, tenant: str, event: str, params: dict[str, Any], link_path: str) -> str:
        self.events.append((tenant, event, params))
        return "posted"


def _accept_some(desk: TestClient, impact_report: dict[str, Any]) -> list[dict[str, Any]]:
    findings = load_report(desk, impact_report)
    chosen = findings[:6]
    for f in chosen:
        done = decide(desk, f["id"], {"action": "accept", "annotation": "Looks fine."})
        assert done.status_code == 200, done.text
    return chosen


def test_the_sample_is_reproducible_and_blind(desk: TestClient,
                                              impact_report: dict[str, Any]) -> None:  # fmt: skip
    notes = Notes()
    app.dependency_overrides[get_workflow_notifier] = lambda: notes
    try:
        accepted = _accept_some(desk, impact_report)
        assert desk.post("/rechecks/sample", json={"week_start": WEEK},
                         headers=OFFICER).status_code == 200  # fmt: skip
        out = desk.post("/rechecks/sample", json={"week_start": WEEK}, headers=JOB).json()
    finally:
        app.dependency_overrides.pop(get_workflow_notifier, None)
    # The first call (a governance officer) sampled; the second finds nothing new.
    assert out["sampled"] == {}
    items = desk.get("/rechecks", headers=SECOND).json()["rechecks"]
    tenants = {f["tenant"] for f in accepted}
    assert {i["tenant"] for i in items} == tenants  # at least one per tenant (minimum 1)
    for item in items:
        assert not {"verdict", "first_verdict", "confidence", "state", "assessment",
                    "first_reviewer"} & set(item)  # fmt: skip
    # The first decider never gets their own decisions to re-check.
    assert desk.get("/rechecks", headers=OFFICER).json()["rechecks"] == []
    assert {e for _, e, _ in notes.events} == {"recheck.assigned"}


def test_agreement_is_recorded_and_a_disagreement_flagged(
    desk: TestClient, impact_report: dict[str, Any]
) -> None:
    notes = Notes()
    app.dependency_overrides[get_workflow_notifier] = lambda: notes
    try:
        _accept_some(desk, impact_report)
        desk.post("/rechecks/sample", json={"week_start": WEEK}, headers=JOB)
        items = desk.get("/rechecks", headers=SECOND).json()["rechecks"]
        own = desk.post(f"/rechecks/{items[0]['id']}", json={"verdict": "met"}, headers=OFFICER)
        assert own.json()["detail"]["code"] == "same-reviewer"
        agree = desk.post(f"/rechecks/{items[0]['id']}",
                          json={"verdict": "unable-to-determine"}, headers=SECOND).json()  # fmt: skip
        differ = desk.post(f"/rechecks/{items[1]['id']}", json={"verdict": "not-met"},
                           headers=SECOND).json()  # fmt: skip
    finally:
        app.dependency_overrides.pop(get_workflow_notifier, None)
    assert agree["agrees"] is True and differ["agrees"] is False
    assert "recheck.disagreement" in {e for _, e, _ in notes.events}
    again = desk.post(f"/rechecks/{items[0]['id']}", json={"verdict": "met"}, headers=SECOND)
    assert again.json()["detail"]["code"] == "recheck-done"
    pairs = desk.get("/rechecks/pairs", headers=SECOND).json()
    assert pairs["label_source"] == "human-recheck" and len(pairs["pairs"]) == 2
    assert all(set(p) == {"recheck_id", "tenant", "week", "catalog", "control_id",
                          "first_verdict", "second_verdict"} for p in pairs["pairs"])  # fmt: skip
    tenant = items[1]["tenant"]
    log = desk.get("/decision-log/export", params={"tenant": tenant}, headers=SECOND).text
    records = [json.loads(json.loads(line)["record"]) for line in log.splitlines()]
    flagged = [r for r in records if r["action"] == "recheck-decided" and not r["agrees"]]
    assert flagged and flagged[0]["flag"].startswith("disagreement")
