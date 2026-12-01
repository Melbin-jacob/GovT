"""Screen 10: monitoring, in English and French; who sees which form; the forms call the
right engine and connector endpoints."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from cc_support import FakeHub, sign_in, stub_inventory
from fastapi.testclient import TestClient

CONFIG = {
    "status": "PLACEHOLDER", "window_days": 30,
    "measures": {
        "accuracy": {"kind": "accuracy", "en": "Accuracy on the team's evaluation set",
                     "fr": "Exactitude sur le jeu d'évaluation de l'équipe", "unit": "ratio",
                     "direction": "min", "threshold": 0.9, "baseline": None},
        "harmful-output-rate": {"kind": "safety", "en": "Share of reviewed outputs found harmful",
                                "fr": "Proportion des résultats examinés jugés préjudiciables",
                                "unit": "ratio", "direction": "max", "threshold": 0.01,
                                "baseline": None},
    },
    "mappings": [],
}  # fmt: skip
THRESHOLD = {"direction": "max", "threshold": 0.01, "baseline": None, "scope": "default",
             "version": 0, "id": None, "status": "PLACEHOLDER"}  # fmt: skip
LATEST = {"id": "r1", "system_id": "SYS-002", "measure": "harmful-output-rate", "value": 0.03,
          "observed_at": "2026-11-20T12:00:00+00:00", "source": "mlflow:example/v2/run-2",
          "model_version": "2", "recorded_by": "connector-hub", "recorded_at": "2026-11-30",
          "threshold": THRESHOLD, "outcome": "breach"}  # fmt: skip
MONITORING = {
    "system_id": "SYS-002", "tenant": "office-fictional-permits", "as_of": "2026-12-01",
    "window_days": 30,
    "measures": [
        {"measure": "accuracy", "threshold": {**THRESHOLD, "direction": "min", "threshold": 0.9},
         "latest": None},
        {"measure": "harmful-output-rate", "threshold": THRESHOLD, "latest": LATEST},
    ],
    "checks": [
        {"control_id": "DADM-6.3.2-B", "catalog": "dadm-section6", "verdict": "not-met",
         "reason": "breach", "mapping_status": "proposed-unverified", "measures": [],
         "rationale": {"en": "Monitoring results (plain code): breach.",
                       "fr": "Résultats de surveillance (code simple) : dépassement."}},
    ],
}  # fmt: skip


def stub(hub: FakeHub) -> None:
    stub_inventory(hub)
    hub.engine.on("GET", "/monitoring/config", CONFIG)
    hub.engine.on("GET", "/systems/SYS-002/monitoring", MONITORING)
    hub.engine.on("GET", "/systems/SYS-002/monitoring/history", {"results": [LATEST]})


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_page_shows_checks_measures_and_history(ui: TestClient, hub: FakeHub,
                                                    lang: str) -> None:  # fmt: skip
    stub(hub)
    html = ui.get(f"/{lang}/monitoring?system=SYS-002").text
    assert 'data-check="DADM-6.3.2-B" data-verdict="not-met"' in html
    assert 'data-measure="harmful-output-rate" data-outcome="breach"' in html
    assert 'data-measure="accuracy" data-outcome="no-recent-result"' in html
    assert 'data-result="r1"' in html
    assert 'data-note="placeholder-monitoring"' in html and "badge-placeholder" in html
    assert "badge-mapping-proposed-unverified" in html
    if lang == "fr":
        assert "Proportion des résultats examinés jugés préjudiciables" in html
        assert "Résultats de surveillance (code simple)" in html
    # A reviewer sees no form to change thresholds or upload results.
    assert 'action="/' + lang + '/monitoring/SYS-002/threshold"' not in html
    assert "/upload" not in html


def test_each_role_sees_its_own_form(ui: TestClient, hub: FakeHub) -> None:
    stub(hub)
    sign_in(ui, "demo-tenant-admin-01")
    assert (
        'action="/en/monitoring/SYS-002/threshold"' in ui.get("/en/monitoring?system=SYS-002").text
    )
    sign_in(ui, "demo-owner-01")
    html = ui.get("/en/monitoring?system=SYS-002").text
    assert 'action="/en/monitoring/SYS-002/upload"' in html and "/threshold" not in html
    sign_in(ui, "demo-officer-01")
    assert 'action="/en/monitoring/mlflow-sync"' in ui.get("/en/monitoring").text


def test_forms_call_the_engine_and_the_connector(ui: TestClient, hub: FakeHub) -> None:
    stub(hub)
    hub.engine.on("PUT", "/systems/SYS-002/monitoring/thresholds/accuracy", THRESHOLD)
    resp = ui.post("/en/monitoring/SYS-002/threshold",
                   data={"measure": "accuracy", "threshold": "0.85", "baseline": "",
                         "note": "agreed"}, follow_redirects=False)  # fmt: skip
    assert resp.status_code == 303 and "notice=threshold-saved" in resp.headers["location"]
    sent: dict[str, Any] = json.loads(hub.engine.requests[-1].content)
    assert sent == {"threshold": 0.85, "note": "agreed"}
    bad = ui.post("/en/monitoring/SYS-002/threshold",
                  data={"measure": "accuracy", "threshold": "high"}, follow_redirects=False)  # fmt: skip
    assert "notice=threshold-failed" in bad.headers["location"]
    hub.engine.on("POST", "/systems/SYS-002/measurements/csv", {"recorded": 1})
    up = ui.post("/en/monitoring/SYS-002/upload",
                 files={"file": ("r.csv", b"measure,value,observed_at\naccuracy,0.9,2026-11-20\n")},
                 follow_redirects=False)  # fmt: skip
    assert "notice=uploaded" in up.headers["location"]
    hub.connector.on("POST", "/mlflow/sync", lambda r: httpx.Response(503, json={"detail": "x"}))
    sync = ui.post("/en/monitoring/mlflow-sync", data={"system": "SYS-002"},
                   follow_redirects=False)  # fmt: skip
    assert "notice=sync-failed" in sync.headers["location"]


def test_a_system_the_caller_cannot_read(ui: TestClient, hub: FakeHub) -> None:
    stub(hub)
    hub.engine.on("GET", "/systems/SYS-001/monitoring",
                  lambda r: httpx.Response(404, json={"detail": "not found"}))  # fmt: skip
    assert "monitoring.unavailable" not in ui.get("/en/monitoring?system=SYS-001").text
    assert "is not available to you" in ui.get("/en/monitoring?system=SYS-001").text
