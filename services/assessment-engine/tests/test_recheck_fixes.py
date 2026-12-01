"""Re-check after a fix (HW-1): the engine re-assesses the findings waiting for a fix and
sends each draft to review-desk; it never closes anything."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from assessment_engine.app import app, get_review_desk
from govhub_shared.auth.testing import headers, user


class FixDesk:
    def __init__(self, findings: list[dict[str, Any]]) -> None:
        self.findings = findings
        self.rechecks: dict[str, dict[str, Any]] = {}

    def awaiting_fix(self, system_id: str) -> list[dict[str, Any]]:
        return [f for f in self.findings if f["system_id"] == system_id]

    def push_recheck(self, finding_id: str, draft: dict[str, Any]) -> dict[str, Any]:
        self.rechecks[finding_id] = draft
        return {"status": "sent", "closure_proposed": draft["verdict"] == "met"}


def test_waiting_findings_are_rechecked_and_drafts_sent(engine_api: TestClient) -> None:
    desk = FixDesk([{"id": "f-mon", "system_id": "SYS-002", "control_id": "WID-6.5.3",
                     "catalog": "example-widgets", "catalog_version": "1.0.0",
                     "state": "accepted-with-remediation",
                     "reasons": [{"code": "monitoring-breach"}]}])  # fmt: skip
    app.dependency_overrides[get_review_desk] = lambda: desk
    try:
        fixed = {"results": [{"measure": "harmful-output-rate", "value": 0.004,
                              "observed_at": "2026-11-28"}]}  # fmt: skip
        assert engine_api.post("/systems/SYS-002/measurements", json=fixed).status_code == 201
        out = engine_api.post("/systems/SYS-002/recheck-fixes", json={"as_of": "2026-12-01"})
        assert out.status_code == 200, out.text
        auditor = headers(user("u-au", auditor=["office-fictional-permits"]), "assessment-engine")
        refused = engine_api.post("/systems/SYS-002/recheck-fixes",
                                  json={"as_of": "2026-12-01"}, headers=auditor)  # fmt: skip
    finally:
        app.dependency_overrides.pop(get_review_desk, None)
    (row,) = out.json()["rechecked"]
    assert (row["finding_id"], row["verdict"], row["closure_proposed"]) == ("f-mon", "met", True)
    assert desk.rechecks["f-mon"]["method"] == "monitoring"
    assert refused.status_code == 403
