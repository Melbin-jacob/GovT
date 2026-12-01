"""Shared constants and helpers for review-desk tests (unique module name on purpose)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from govhub_shared.auth import GOVERNANCE_OFFICER
from govhub_shared.auth.testing import headers, service, user

FIXTURES = Path(__file__).parent / "fixtures"
# Every review-desk table; a test fails if a new table is missing (no leaks between tests).
REVIEW_TABLES = (
    "findings", "review_sessions", "decision_log", "tenant_decision_log", "log_closures",
    "poam_versions", "governance_leads", "rollout_plans", "recheck_items",
)  # fmt: skip
# Tables with tenant data (row-level security).
TENANT_TABLES = ("findings", "review_sessions", "decision_log", "tenant_decision_log",
                 "poam_versions", "governance_leads", "rollout_plans",
                 "recheck_items")  # fmt: skip
# Tables whose rows the database refuses to change (TRUNCATE needs their triggers off).
APPEND_ONLY = ("decision_log", "tenant_decision_log", "log_closures")
DEMO_TENANTS = ["agency-sample-benefits", "dept-example-services", "office-fictional-permits"]
# Decisions are recorded by reviewers of the finding's tenant. "OFFICER" (historic name in
# these tests) is a governance officer who also reviews in every demo tenant.
OFFICER = headers(
    user("governance-officer-01", platform=(GOVERNANCE_OFFICER,), reviewer=DEMO_TENANTS),
    "review-desk",
)
REVIEWER = headers(user("reviewer-02", reviewer=DEMO_TENANTS), "review-desk")
VIEWER = headers(user("viewer-03", auditor=DEMO_TENANTS), "review-desk")  # reads, never decides
ENGINE = headers(service("assessment-engine", all_tenants=True), "review-desk")


def load_report(desk: TestClient, report: dict[str, Any]) -> list[dict[str, Any]]:
    resp = desk.post("/intake/impact-report", json={"report": report}, headers=OFFICER)
    assert resp.status_code == 200, resp.json()
    findings: list[dict[str, Any]] = desk.get(
        "/queue", headers=OFFICER, params={"limit": 1000}
    ).json()["findings"]
    return findings


def decide(
    desk: TestClient, finding_id: str, body: dict[str, Any], headers: dict[str, str] = OFFICER
) -> Any:
    return desk.post(f"/findings/{finding_id}/decisions", json=body, headers=headers)


def legacy_log(engine: Engine, records: int) -> list[str]:
    """A legacy single log of ``records`` linked records cycling through the demo tenants,
    closed the way migration 0008 closes it (as the owner). Returns the record hashes."""
    from sqlalchemy import text

    from govhub_shared.hashchain import GENESIS, canonical, hash_text

    hashes, previous = [], GENESIS
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE decision_log DISABLE TRIGGER USER"))  # it is closed
        for seq in range(1, records + 1):
            body = {"uuid": f"00000000-0000-0000-0000-{seq:012d}", "finding-uuid": f"f-{seq}",
                    "action": "accept", "tenant": DEMO_TENANTS[(seq - 1) % len(DEMO_TENANTS)],
                    "review-seconds": 60, "seq": seq, "previous-record-hash": previous}  # fmt: skip
            record_text = canonical(body)
            digest = hash_text(record_text)
            conn.execute(
                text("INSERT INTO decision_log (seq, uuid, finding_id, action, record_text, "
                     "previous_hash, record_hash) VALUES (:s, :u, :f, 'accept', :t, :p, :h)"),
                {"s": seq, "u": body["uuid"], "f": body["finding-uuid"], "t": record_text,
                 "p": previous, "h": digest},
            )  # fmt: skip
            hashes.append(digest)
            previous = digest
        conn.execute(text("ALTER TABLE decision_log ENABLE TRIGGER USER"))
        conn.execute(text("INSERT INTO log_closures (log, head_seq, head_hash, records) "
                          "VALUES ('decision_log', :s, :h, :n)"),
                     {"s": records, "h": previous, "n": records})  # fmt: skip
    return hashes
