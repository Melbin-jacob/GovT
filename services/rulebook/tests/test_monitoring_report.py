"""Monitoring breaches as an impact report: one system's breach makes only that system's
mapped checks need review, with tasks, due dates and bilingual text like any report."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from test_impact import seed

BREACHES = [
    {"system_id": "SYS-002", "control_id": "WID-6.5.3", "measures": ["harmful-output-rate"]},
    {"system_id": "SYS-002", "control_id": "WID-6.5.1", "measures": ["accuracy"]},
    {"system_id": "SYS-001", "control_id": "WID-6.5.1", "measures": ["accuracy-drop"]},
]
REQUEST: dict[str, Any] = {
    "catalog": "example-widgets",
    "catalog_version": "1.0.0",
    "monitoring": {"breaches": BREACHES},
    "as_of": "2026-12-01",
}


def report(client: TestClient, **overrides: Any) -> dict[str, Any]:
    resp = client.post("/impact-reports", json={**REQUEST, **overrides})
    assert resp.status_code == 200, resp.text
    body: dict[str, Any] = resp.json()
    return body


def test_only_the_breached_systems_and_checks(client: TestClient) -> None:
    seed(client)
    body = report(client)
    affected = {c["id"]: c for c in body["affected_controls"]}
    assert sorted(affected) == ["WID-6.5.1", "WID-6.5.3"]
    reason = affected["WID-6.5.1"]["reasons"][0]
    assert (reason["trigger"], reason["code"]) == ("monitoring", "monitoring-breach")
    assert reason["params"] == {"measures": ["accuracy", "accuracy-drop"]}
    assert reason["text"]["fr"].startswith("Dépassement de seuil en surveillance")
    by_system = {s["system_id"]: s["controls"] for s in body["systems"]}
    assert by_system == {"SYS-001": ["WID-6.5.1"], "SYS-002": ["WID-6.5.1", "WID-6.5.3"]}
    excluded = {e["system_id"]: e["code"] for e in body["excluded_systems"]}
    assert "no-breach" in excluded.values()
    task = next(t for t in body["tasks"] if t["system_id"] == "SYS-002")
    assert task["description"].startswith("Monitoring breach (example-widgets)")
    assert "Dépassement de seuil en surveillance (example-widgets)" in task["description"]
    assert task["due_date"] and task["type"] == "reassessment"
    assert body["triggers"]["monitoring"]["breaches"][0]["system_id"] == "SYS-001"


def test_the_report_id_depends_on_the_breaches_not_the_language(client: TestClient) -> None:
    seed(client)
    first = report(client)["report_id"]
    assert report(client, lang="fr")["report_id"] == first
    fewer = {"breaches": BREACHES[:1]}
    assert report(client, monitoring=fewer)["report_id"] != first


def test_an_unknown_check_is_a_maintenance_item(client: TestClient) -> None:
    seed(client)
    body = report(client, monitoring={"breaches": [
        {"system_id": "SYS-002", "control_id": "WID-9.9.9", "measures": ["accuracy"]},
    ]})  # fmt: skip
    assert body["affected_controls"] == []
    assert [m["code"] for m in body["maintenance"]] == ["monitoring-unknown-control"]


def test_monitoring_is_not_mixed_with_a_policy_change(client: TestClient) -> None:
    seed(client)
    source = {"instrument": "example-widgets", "from": "2023-01-01", "to": "2025-01-01"}
    resp = client.post("/impact-reports", json={**REQUEST, "source": source})
    assert resp.status_code == 422
