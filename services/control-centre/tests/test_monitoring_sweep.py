"""The monitoring sweep: breaches -> monitoring impact report -> ServiceNow tasks ->
findings -> plain-code assessment of those findings only; a lasting breach is one finding."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import httpx
from cc_support import FakeHub

from control_centre.monitoring_sweep import sweep

AS_OF = date(2026, 12, 1)
BREACH = {"system_id": "SYS-002", "catalog": "example-widgets", "control_id": "WID-6.5.3",
          "measures": ["harmful-output-rate"], "mapping_status": "synthetic"}  # fmt: skip


def _hub(queue: list[dict[str, Any]] | None = None) -> FakeHub:
    hub = FakeHub()
    hub.engine.on("GET", "/monitoring/breaches", {"breaches": [BREACH]})
    hub.desk.on("GET", "/queue", {"findings": queue or []})
    hub.rulebook.on("GET", "/catalogs", [{"name": "example-widgets", "latest": "1.0.0"}])
    report = {"report_id": "r1",
              "systems": [{"system_id": "SYS-002", "tenant": "office-fictional-permits"}],
              "tasks": [{"task_id": "IMP-r1-SYS-002"}]}  # fmt: skip
    hub.rulebook.on("POST", "/impact-reports", report)
    hub.connector.on("POST", "/tasks/sync-impact-report",
                     {"tasks": [{"task_id": "IMP-r1-SYS-002", "number": "GOVTASK0001"}]})  # fmt: skip
    hub.desk.on("POST", "/intake/impact-report", {"created": 1})
    hub.connector.on("POST", "/notifications/events", {"notification": "n1"})
    hub.engine.on("POST", "/systems/SYS-002/assess-open-findings",
                  {"runs": [{"assessments": [{"verdict": "not-met"}]}]})  # fmt: skip
    return hub


def _body(request: httpx.Request) -> Any:
    return json.loads(request.content)


def test_a_breach_becomes_an_assessed_finding() -> None:
    hub = _hub()
    out = sweep(hub.backends(), AS_OF)
    assert out["breaches"] == 1 and out["already_open"] == 0
    assert out["reports"][0] | {} == {
        "catalog": "example-widgets", "catalog_version": "1.0.0", "report_id": "r1",
        "systems": ["SYS-002"], "tasks": 1, "findings_created": 1, "assessed": {"SYS-002": 1},
        "notified": 1,
    }  # fmt: skip
    (event,) = [_body(r) for r in hub.connector.requests if r.url.path == "/notifications/events"]
    assert event == {"tenant": "office-fictional-permits", "event": "monitoring.breach",
                     "params": {"system": "SYS-002", "measures": ["harmful-output-rate"],
                                "checks": ["WID-6.5.3"]},
                     "link_path": "/en/monitoring?system=SYS-002"}  # fmt: skip
    request = _body(hub.rulebook.requests[-1])
    assert request["monitoring"]["breaches"] == [
        {"system_id": "SYS-002", "control_id": "WID-6.5.3", "measures": ["harmful-output-rate"]}
    ]
    assert request["as_of"] == "2026-12-01" and "source" not in request
    intake = _body(hub.desk.requests[-1])
    assert intake["servicenow"] == {"IMP-r1-SYS-002": "GOVTASK0001"}
    assess = _body(hub.engine.requests[-1])
    assert assess == {"as_of": "2026-12-01", "monitoring_only": True}  # never other findings


def test_a_lasting_breach_is_one_finding() -> None:
    open_finding = {"system_id": "SYS-002", "control_id": "WID-6.5.3",
                    "reasons": [{"code": "monitoring-breach"}]}  # fmt: skip
    hub = _hub(queue=[open_finding])
    out = sweep(hub.backends(), AS_OF)
    assert (out["breaches"], out["already_open"], out["reports"]) == (1, 1, [])
    assert not [r for r in hub.rulebook.requests if r.method == "POST"]


def test_a_policy_finding_for_the_same_check_does_not_hide_a_breach() -> None:
    policy = {"system_id": "SYS-002", "control_id": "WID-6.5.3",
              "reasons": [{"code": "clause-changed"}]}  # fmt: skip
    out = sweep(_hub(queue=[policy]).backends(), AS_OF)
    assert out["already_open"] == 0 and out["reports"][0]["findings_created"] == 1
