"""Screens 8 (break-glass access) and 9 (access log), and the tenant-admin's evidence
deletion: who sees and does what, in EN and FR."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from cc_support import FakeHub, sign_in, stub_access_log, stub_engine, stub_review
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from control_centre.models import ACCESS_LOG
from control_centre.tenants import seed
from govhub_shared import accesslog, tenancy

ROOT = Path(__file__).resolve().parents[3]
PERMITS, BENEFITS = "office-fictional-permits", "agency-sample-benefits"


@pytest.fixture
def seeded(cc_db: Session) -> Session:
    seed(cc_db, ROOT / "data/demo/tenants.toml")
    return cc_db


def _rows(html: str) -> list[tuple[str, str]]:
    return re.findall(r'<tr data-grant="([^"]+)" data-state="([^"]+)"', html)


def test_break_glass_walkthrough_in_the_ui(ui: TestClient, seeded: Session) -> None:
    sign_in(ui, "demo-platform-admin-01")
    page = ui.get("/en/break-glass").text
    assert 'action="/en/break-glass"' in page and _rows(page) == []
    done = ui.post("/en/break-glass", data={"tenant": PERMITS, "reason": "Incident INC-7"},
                   follow_redirects=False)  # fmt: skip
    assert done.status_code == 303
    ((grant, state),) = _rows(ui.get("/en/break-glass").text)
    assert state == "requested"
    again = ui.post("/en/break-glass", data={"tenant": BENEFITS, "reason": "Another"})
    assert again.status_code == 409 and "already have a request waiting" in again.text

    sign_in(ui, "demo-tenant-admin-02")  # the other tenant's admin: sees nothing
    assert _rows(ui.get("/en/break-glass").text) == []
    refused = ui.post(f"/en/break-glass/{grant}/decide", data={"decision": "approve"})
    assert refused.status_code == 404

    sign_in(ui, "demo-tenant-admin-01")  # this tenant's admin approves
    page = ui.get("/en/break-glass").text
    assert _rows(page) == [(grant, "requested")] and "Incident INC-7" in page
    ok = ui.post(f"/en/break-glass/{grant}/decide", data={"decision": "approve", "note": "OK"},
                 follow_redirects=False)  # fmt: skip
    assert ok.status_code == 303

    sign_in(ui, "demo-platform-admin-01")  # now reading PERMITS, read-only, with a banner
    page = ui.get("/en/break-glass").text
    assert _rows(page) == [(grant, "active")]
    assert f'id="break-glass-banner" data-grant="{grant}"' in page
    settings = ui.get("/en/settings").text
    assert f'id="tenant-{PERMITS}"' in settings and 'action="/en/settings/' not in settings
    ended = ui.post(f"/en/break-glass/{grant}/revoke", follow_redirects=False)
    assert ended.status_code == 303
    assert 'id="break-glass-banner"' not in ui.get("/en/break-glass").text

    tenancy.bind(seeded, tenancy.ALL_TENANTS)
    actions = [r["action"] for r in reversed(accesslog.records(seeded, ACCESS_LOG, PERMITS))]
    assert actions == ["break-glass.request", "break-glass.approve", "break-glass.revoke"]


def test_auditors_see_grants_without_forms(ui: TestClient, seeded: Session) -> None:
    sign_in(ui, "demo-platform-admin-01")
    ui.post("/en/break-glass", data={"tenant": PERMITS, "reason": "Check"})
    sign_in(ui, "demo-auditor-01")
    page = ui.get("/fr/break-glass").text
    assert [s for _, s in _rows(page)] == ["requested"]
    assert "/decide" not in page and 'action="/fr/break-glass"' not in page


def test_access_log_merges_every_service_and_marks_break_glass_reads(
    ui: TestClient, hub: FakeHub, seeded: Session
) -> None:
    stub_access_log(hub)
    sign_in(ui, "demo-tenant-admin-01")
    ui.post(f"/en/settings/{PERMITS}", data={"residency": "ca-only", "retention_days": "400"})
    html = ui.get("/en/access-log").text
    actions = re.findall(r'<tr data-action="([^"]+)" data-service="([^"]+)"', html)
    assert actions[0] == ("settings.change", "control-centre")  # newest first
    assert ("evidence.read", "assessment-engine") in actions
    assert ("profiles.assign", "rulebook") in actions
    assert 'data-grant="g-1" class="highlight"' in html and "break-glass" in html
    chains = re.findall(r'<tr data-service="([^"]+)" data-ok="([^"]+)"', html)
    assert chains == [("control-centre", "true"), ("assessment-engine", "true"),
                      ("rulebook", "true")]  # fmt: skip
    calls = [r for r in hub.engine.requests if r.url.path.startswith("/access-log")]
    assert {r.url.params["tenant"] for r in calls} == {PERMITS}


@pytest.mark.parametrize("who", ["demo-reviewer-01", "demo-officer-01", "demo-platform-admin-01"])
def test_no_access_log_without_a_tenant_data_role(
    ui: TestClient, hub: FakeHub, seeded: Session, who: str
) -> None:
    sign_in(ui, who)
    html = ui.get(f"/en/access-log?tenant={PERMITS}").text
    assert "You are not tenant administrator or auditor" in html
    assert not [r for r in hub.engine.requests if r.url.path.startswith("/access-log")]


def test_retention_runs_are_shown(ui: TestClient, hub: FakeHub, seeded: Session) -> None:
    from datetime import UTC, datetime

    from control_centre.retention import run_retention

    class Engine:
        def apply(self, tenant: str, cutoff: datetime, run: str) -> dict[str, object]:
            return {"deleted": [{"document": "d"}] if tenant == PERMITS else [], "kept": 3}

    tenancy.bind(seeded, tenancy.ALL_TENANTS)
    run_retention(seeded, Engine(), datetime(2026, 12, 1, tzinfo=UTC))
    stub_access_log(hub)
    sign_in(ui, "demo-auditor-01")
    html = ui.get(f"/fr/access-log?tenant={PERMITS}").text
    (row,) = re.findall(r'<tr data-run="[^"]+" data-status="([^"]+)">(.*?)</tr>', html, re.S)
    assert row[0] == "done" and "730 jours" in row[1]
    assert 'data-action="retention.run"' in html


def test_only_tenant_admins_get_the_delete_button(ui: TestClient, hub: FakeHub,
                                                 seeded: Session) -> None:  # fmt: skip
    finding = stub_review(hub)
    stub_engine(hub, finding["system_id"])
    hub.engine.on("DELETE", "/evidence/doc-1", {"document": "doc-1", "file-deleted": True})
    page = ui.get(f"/en/review/{finding['id']}").text  # the reviewer
    assert "/evidence/doc-1/delete" not in page
    sign_in(ui, "demo-tenant-admin-01")
    page = ui.get(f"/en/review/{finding['id']}").text
    assert f'action="/en/review/{finding["id"]}/evidence/doc-1/delete"' in page
    done = ui.post(f"/en/review/{finding['id']}/evidence/doc-1/delete", follow_redirects=False)
    assert done.status_code == 303 and "notice=deleted" in done.headers["location"]
    assert [r.method for r in hub.engine.requests if r.url.path == "/evidence/doc-1"] == ["DELETE"]
