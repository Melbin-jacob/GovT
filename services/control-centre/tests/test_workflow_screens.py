"""Staged rollout plans on the review queue (the lead confirms), the escalated badge, and
the governance lead on the data settings screen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from cc_support import FakeHub, sign_in, stub_review
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from control_centre.tenants import seed

ROOT = Path(__file__).resolve().parents[3]

PLAN = {"id": "plan-1", "tenant": "office-fictional-permits", "status": "proposed",
        "basis": {"findings": 7, "reviewer_hours": 2.3, "capacity_hours_per_week": 1,
                  "per_week": 3},
        "waves": [{"wave": 1, "extend_days": 0, "findings": ["a", "b", "c"], "impact_levels": ["III"]},
                  {"wave": 2, "extend_days": 14, "findings": ["d"], "impact_levels": ["II"]}],
        "created_at": "2026-12-01T00:00:00+00:00", "decided_by": None, "decided_at": None}  # fmt: skip


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_a_proposed_plan_shows_and_the_lead_confirms(ui: TestClient, hub: FakeHub,
                                                     lang: str) -> None:  # fmt: skip
    stub_review(hub)
    hub.desk.on("GET", "/rollout/plans", {"plans": [PLAN]})
    html = ui.get(f"/{lang}/review").text
    assert (
        'data-plan="plan-1"' in html
        and 'action="/' + lang + '/review/rollout/plan-1/confirm"' in html
    )
    hub.desk.on("POST", "/rollout/plans/plan-1/confirm", {**PLAN, "status": "confirmed"})
    done = ui.post(f"/{lang}/review/rollout/plan-1/confirm", follow_redirects=False)
    assert "notice=plan-confirmed" in done.headers["location"]
    hub.desk.on("POST", "/rollout/plans/plan-1/confirm",
                lambda r: httpx.Response(403, json={"detail": {"code": "not-lead"}}))  # fmt: skip
    refused = ui.post(f"/{lang}/review/rollout/plan-1/confirm", follow_redirects=False)
    assert "notice=plan-refused" in refused.headers["location"]


def test_the_lead_is_named_by_the_tenant_admin(
    ui: TestClient, hub: FakeHub, cc_db: Session
) -> None:
    seed(cc_db, ROOT / "data/demo/tenants.toml")
    hub.desk.on("GET", "/governance-leads", {"leads": [
        {"tenant": "office-fictional-permits", "person": "demo-reviewer-01", "set_by": "x",
         "set_at": "2026-12-01"}]})  # fmt: skip
    sign_in(ui, "demo-tenant-admin-01")
    html = ui.get("/en/settings").text
    assert 'data-lead="demo-reviewer-01"' in html
    assert 'action="/en/settings/office-fictional-permits/lead"' in html
    hub.desk.on("PUT", "/governance-leads/office-fictional-permits",
                {"tenant": "office-fictional-permits", "person": "demo-reviewer-02"})  # fmt: skip
    resp = ui.post("/en/settings/office-fictional-permits/lead",
                   data={"person": "demo-reviewer-02"}, follow_redirects=False)  # fmt: skip
    assert "saved=office-fictional-permits" in resp.headers["location"]
    sent: dict[str, Any] = json.loads(hub.desk.requests[-1].content)
    assert sent == {"person": "demo-reviewer-02"}


def test_eligible_findings_get_a_checkbox_and_one_button(ui: TestClient, hub: FakeHub) -> None:
    stub_review(hub)
    queue = hub.desk.routes[("GET", "/queue")]
    first = queue["findings"][0]["id"]
    hub.desk.on("GET", "/batch-accept/eligible", {
        "findings": [first], "rule": {"min_confidence": 0.9, "impact_levels": ["I", "II"],
                                      "status": "PLACEHOLDER"}})  # fmt: skip
    html = ui.get("/fr/review").text
    assert f'name="finding_id" value="{first}"' in html and html.count('name="finding_id"') == 1
    hub.desk.on("POST", "/batch-accept", {"batch_id": "b1", "accepted": [first], "skipped": []})
    resp = ui.post("/en/review/batch-accept", data={"finding_id": [first], "annotation": "ok"},
                   follow_redirects=False)  # fmt: skip
    assert "notice=batch-accepted&accepted=1&skipped=0" in resp.headers["location"]
    sent = json.loads(hub.desk.requests[-1].content)
    assert sent == {"finding_ids": [first], "annotation": "ok"}
    nothing = ui.post("/en/review/batch-accept", data={}, follow_redirects=False)
    assert "notice=batch-failed" in nothing.headers["location"]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_a_blind_recheck_hides_the_first_decision(ui: TestClient, hub: FakeHub, lang: str) -> None:
    stub_review(hub)
    item = {"id": "rc-1", "week": "2026-W48", "tenant": "office-fictional-permits",
            "system_id": "SYS-002", "system_name": "Example Permit Eligibility Screener",
            "catalog": "example-widgets", "catalog_version": "1.0.0", "control_id": "WID-6.1.2",
            "statement": "s", "evidence_requested": "Register fields populated",
            "status": "open"}  # fmt: skip
    hub.desk.on("GET", "/rechecks", {"rechecks": [item]})
    html = ui.get(f"/{lang}/review").text
    section = html.split('id="recheck"')[1].split("</section>")[0]
    assert 'data-recheck="rc-1"' in section and "first_verdict" not in section
    hub.desk.on("POST", "/rechecks/rc-1", {"id": "rc-1", "agrees": False})
    resp = ui.post(f"/{lang}/review/recheck/rc-1", data={"verdict": "not-met"},
                   follow_redirects=False)  # fmt: skip
    assert "notice=recheck-differs" in resp.headers["location"]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_a_proposed_closure_needs_a_person(ui: TestClient, hub: FakeHub, lang: str) -> None:
    finding = stub_review(hub)
    proposed = {**finding, "state": "closure-proposed", "recheck": {
        "proposes_closure": True, "at": "2026-12-01T00:00:00+00:00",
        "state_before": "accepted-with-remediation",
        "draft": {"verdict": "met", "confidence": 0.95, "method": "rule",
                  "rationale": {"en": "Re-checked: met.", "fr": "Revérifié : respecté."}}}}  # fmt: skip
    hub.desk.on("GET", f"/findings/{finding['id']}", proposed)
    hub.desk.on("POST", f"/findings/{finding['id']}/open", {"session_id": 7})
    html = ui.get(f"/{lang}/review/{finding['id']}?session=7").text
    assert 'data-closure-proposed="yes"' in html
    assert 'value="confirm-closure"' in html and 'value="reject-closure"' in html
    assert 'value="accept"' not in html  # only closure actions now


def test_uploading_a_fix_rechecks_the_finding(ui: TestClient, hub: FakeHub) -> None:
    finding = stub_review(hub)
    waiting = {**finding, "state": "accepted-with-remediation"}
    hub.desk.on("GET", f"/findings/{finding['id']}", waiting)
    hub.engine.on("POST", f"/systems/{finding['system_id']}/evidence", {"id": "d1"})
    hub.engine.on("POST", f"/systems/{finding['system_id']}/recheck-fixes", {"rechecked": []})
    resp = ui.post(f"/en/review/{finding['id']}/evidence",
                   files={"file": ("fix.txt", b"The register now has every field.")},
                   follow_redirects=False)  # fmt: skip
    assert "notice=rechecked" in resp.headers["location"]
    (call,) = [r for r in hub.engine.requests if r.url.path.endswith("/recheck-fixes")]
    assert json.loads(call.content) == {"as_of": "2026-12-01"}
