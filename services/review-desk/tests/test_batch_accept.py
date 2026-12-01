"""Batch accept (TR-8): only met, high-confidence, low-impact, open findings; one log
record per finding with the batch ID; conflict of interest checked per finding; batch
decisions never feed the measured review rate."""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
from review_desk_support import ENGINE, OFFICER, load_report

from review_desk.app import app, get_provenance


class Uploaded:
    """Provenance where one person uploaded every system's evidence."""

    def __init__(self, person: str) -> None:
        self.person = person

    def of(self, system_id: str) -> dict[str, Any]:
        return {"system_id": system_id, "evidence_uploaders": [self.person], "fact_writers": []}


def _met(desk: TestClient, finding: dict[str, Any], confidence: float = 0.95) -> None:
    draft = {"assessment_id": f"a-{finding['id'][:8]}", "run_id": "r-1", "method": "rule",
             "verdict": "met", "confidence": confidence,
             "rationale": {"en": "Met.", "fr": "Respecté."}}  # fmt: skip
    resp = desk.put(f"/findings/{finding['id']}/assessment", json=draft, headers=ENGINE)
    assert resp.status_code == 200, resp.text


def test_only_eligible_findings_are_accepted_each_with_its_own_record(
    desk: TestClient, impact_report: dict[str, Any]
) -> None:
    findings = load_report(desk, impact_report)
    low = [f for f in findings if f["impact_level"] in ("I", "II")]
    high = next(f for f in findings if f["impact_level"] == "IV")
    for f in low[:3]:
        _met(desk, f)
    _met(desk, low[3], confidence=0.6)  # below the 0.90 PLACEHOLDER
    _met(desk, high)  # impact level IV: never in a batch
    eligible = desk.get("/batch-accept/eligible", headers=OFFICER).json()
    assert set(eligible["findings"]) == {f["id"] for f in low[:3]}
    assert eligible["rule"]["status"] == "PLACEHOLDER"
    ids = [f["id"] for f in low[:4]] + [high["id"], low[4]["id"]]
    out = desk.post("/batch-accept", json={"finding_ids": ids, "annotation": "spot-checked"},
                    headers=OFFICER).json()  # fmt: skip
    assert out["accepted"] == [f["id"] for f in low[:3]]
    assert {s["id"]: s["reason"] for s in out["skipped"]} == {
        low[3]["id"]: "low-confidence", high["id"]: "impact-level", low[4]["id"]: "not-met",
    }  # fmt: skip
    for f in low[:3]:
        (record,) = desk.get(f"/findings/{f['id']}/decisions", headers=OFFICER).json()
        assert record["action"] == "accept" and record["batch-id"] == out["batch_id"]
        assert record["review-seconds"] is None  # not timed: never in the measured rate
        assert record["annotation"].endswith("spot-checked")
    again = desk.post("/batch-accept", json={"finding_ids": [low[0]["id"]]}, headers=OFFICER)
    assert again.json()["skipped"] == [{"id": low[0]["id"], "reason": "not-open"}]


def test_conflict_of_interest_is_checked_per_finding(
    desk: TestClient, impact_report: dict[str, Any]
) -> None:
    findings = load_report(desk, impact_report)
    low = [f for f in findings if f["impact_level"] in ("I", "II")][:2]
    for f in low:
        _met(desk, f)
    app.dependency_overrides[get_provenance] = lambda: Uploaded("governance-officer-01")
    try:
        out = desk.post("/batch-accept", json={"finding_ids": [f["id"] for f in low]},
                        headers=OFFICER).json()  # fmt: skip
    finally:
        app.dependency_overrides.pop(get_provenance, None)
    assert out["accepted"] == []
    assert {s["reason"] for s in out["skipped"]} == {"conflict-of-interest"}
    assert json.dumps(out).count("conflict-of-interest") == 2
