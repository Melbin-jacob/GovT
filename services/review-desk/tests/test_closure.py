"""Re-check after a fix (HW-1): a met re-check proposes closure; a person confirms (the
POA&M risk closes) or rejects it (back to the state before). Nothing closes by itself."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from review_desk_support import ENGINE, OFFICER, decide, load_report

REMEDIATE = {"action": "accept-with-remediation", "annotation": "Fix the register.",
             "remediation": {"description": "Add the missing fields.", "due_date": "2027-01-31"}}  # fmt: skip


def _draft(verdict: str, confidence: float) -> dict[str, Any]:
    return {"assessment_id": "a-fix", "run_id": "r-fix", "method": "rule", "verdict": verdict,
            "confidence": confidence, "rationale": {"en": "Re-checked.", "fr": "Revérifié."}}  # fmt: skip


def _remediated(desk: TestClient, impact_report: dict[str, Any]) -> dict[str, Any]:
    finding = load_report(desk, impact_report)[0]
    assert decide(desk, finding["id"], REMEDIATE).status_code == 200
    return finding


def test_a_met_recheck_proposes_closure_and_a_person_confirms(
    desk: TestClient, impact_report: dict[str, Any]
) -> None:
    finding = _remediated(desk, impact_report)
    waiting = desk.get("/fixes/awaiting", params={"system_id": finding["system_id"]},
                       headers=ENGINE).json()["findings"]  # fmt: skip
    assert finding["id"] in {f["id"] for f in waiting}
    weak = desk.put(f"/findings/{finding['id']}/recheck", json=_draft("met", 0.5), headers=ENGINE)
    assert weak.json()["closure_proposed"] is False  # below the 0.80 PLACEHOLDER
    assert weak.json()["finding"]["state"] == "accepted-with-remediation"
    out = desk.put(f"/findings/{finding['id']}/recheck", json=_draft("met", 0.95), headers=ENGINE)
    assert out.json()["closure_proposed"] is True
    assert out.json()["finding"]["state"] == "closure-proposed"  # proposed, not closed
    queue = desk.get("/queue", params={"limit": 1000}, headers=OFFICER).json()["findings"]
    assert finding["id"] in {f["id"] for f in queue}  # waits for a person
    # Only a closure action decides it now; a normal decision is refused.
    assert decide(desk, finding["id"], {"action": "accept"}).status_code == 409
    done = decide(desk, finding["id"], {"action": "confirm-closure", "annotation": "Verified."})
    assert done.status_code == 200, done.text
    assert done.json()["finding"]["state"] == "closed"
    assert done.json()["side_effects"]["poam"]["closed"] is True
    poam = desk.get(f"/poam/{finding['system_id']}", headers=OFFICER).json()
    risks = poam["plan-of-action-and-milestones"]["risks"]
    assert any(r["status"] == "closed" for r in risks)
    records = desk.get(f"/findings/{finding['id']}/decisions", headers=OFFICER).json()
    assert [r["action"] for r in records][-1] == "confirm-closure"


def test_a_rejected_closure_goes_back_and_waiting_is_required(
    desk: TestClient, impact_report: dict[str, Any]
) -> None:
    finding = _remediated(desk, impact_report)
    desk.put(f"/findings/{finding['id']}/recheck", json=_draft("met", 0.95), headers=ENGINE)
    no_reason = decide(desk, finding["id"], {"action": "reject-closure"})
    assert no_reason.status_code == 422
    back = decide(desk, finding["id"], {"action": "reject-closure",
                                        "annotation": "The register is still incomplete."})  # fmt: skip
    assert back.json()["finding"]["state"] == "accepted-with-remediation"
    open_one = load_report(desk, impact_report)[1]
    refused = desk.put(f"/findings/{open_one['id']}/recheck", json=_draft("met", 0.95),
                       headers=ENGINE)  # fmt: skip
    assert refused.status_code == 409
    assert desk.put(f"/findings/{finding['id']}/recheck", json=_draft("met", 0.95),
                    headers=OFFICER).status_code == 403  # fmt: skip
