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
