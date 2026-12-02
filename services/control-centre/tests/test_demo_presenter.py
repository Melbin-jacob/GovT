"""The live ServiceNow demo's presenter (Milestone 12): in demo mode, "Pat Presenter
(fictional)" signs in, opens the impact report and sees the DEMO systems; the hub asks the
rulebook as Pat, a reviewer of the three demo-only DEMO tenants. Which systems a person may
see is decided by the rulebook (services/rulebook/tests/test_demo_presenter.py)."""

from __future__ import annotations

import json
from typing import Any

import httpx
from cc_support import FakeHub, fixture, sign_in, stub_impact
from fastapi.testclient import TestClient

from govhub_shared.auth import REVIEWER, verify
from govhub_shared.auth.testing import KEYS

DEMO_TENANTS = ("demo-agency-fictional-benefits", "demo-office-fictional-permits",
                "demo-dept-example-services")  # fmt: skip


def _demo_report(request: httpx.Request) -> Any:
    report = fixture(f"impact.{json.loads(request.content)['lang']}.json")
    for n, system in enumerate(report["systems"], start=1):
        system.update(system_id=f"DEMO-SYS-{n:03d}", name=f"DEMO – Fictional system {n}",
                      tenant=DEMO_TENANTS[n % 3])  # fmt: skip
    return report


def test_pat_sees_the_demo_systems_on_the_impact_report(ui: TestClient, hub: FakeHub) -> None:
    stub_impact(hub)
    hub.rulebook.on("POST", "/impact-reports", _demo_report)
    sign_in(ui, "demo-presenter-01")
    resp = ui.get("/en/impact")
    assert resp.status_code == 200
    assert "Pat Presenter (fictional)" in resp.text  # acting as Pat
    for n in range(1, len(fixture("impact.en.json")["systems"]) + 1):
        assert f"DEMO \u2013 Fictional system {n}" in resp.text
    calls = [r for r in hub.rulebook.requests if r.url.path == "/impact-reports"]
    token = calls[-1].headers["Authorization"].removeprefix("Bearer ")
    who = verify(token, KEYS.trust, "rulebook")
    assert who.id == "demo-presenter-01"
    assert all(who.has(REVIEWER, t) for t in DEMO_TENANTS)
    assert not who.has(REVIEWER, "office-fictional-permits")
