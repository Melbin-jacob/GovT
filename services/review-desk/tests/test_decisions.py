"""Reviewer decisions and the hash-chained decision log."""

from __future__ import annotations

import itertools
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from review_desk_support import OFFICER, REVIEWER, VIEWER, decide, legacy_log, load_report
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from review_desk import decision_log
from review_desk.cli import main

ALL_ACTIONS: list[dict[str, Any]] = [
    {"action": "accept", "annotation": "Evidence is sufficient."},
    {
        "action": "accept-with-remediation",
        "annotation": "Notices missing for two channels.",
        "remediation": {
            "description": "Deliver telephone notice scripts.",
            "due_date": "2027-01-31",
        },
    },
    {"action": "reject", "annotation": "Control does not apply to this system."},
    {"action": "request-more-evidence", "annotation": "Attach the calibration log for 2026."},
    {"action": "override-verdict", "verdict": "partially-met", "annotation": "Online only."},
]


@pytest.fixture
def findings(desk: TestClient, impact_report: dict[str, Any]) -> list[dict[str, Any]]:
    return load_report(desk, impact_report)


def test_each_action_updates_the_finding(desk: TestClient, findings: list[dict[str, Any]]) -> None:
    expected = [
        "accepted",
        "accepted-with-remediation",
        "rejected",
        "awaiting-evidence",
        "overridden",
    ]
    for finding, body, state in zip(findings, ALL_ACTIONS, expected, strict=False):
        resp = decide(desk, finding["id"], body)
        assert resp.status_code == 200, resp.json()
        assert resp.json()["finding"]["state"] == state
    overridden = desk.get(f"/findings/{findings[4]['id']}", headers=OFFICER).json()
    assert overridden["verdict"] == "partially-met"
    record = desk.get(f"/findings/{findings[4]['id']}/decisions", headers=OFFICER).json()[0]
    assert (record["verdict-before"], record["verdict-after"]) == (
        "unable-to-determine",
        "partially-met",
    )
    assert record["reviewer"] == {
        "id": "governance-officer-01",
        "role": "reviewer",  # the role the decision was made in (reviewer of the tenant)
        "authorized": True,
    }
    assert record["placeholder-finding"] is True
    assert record["confidence-at-review"] is None


def test_awaiting_evidence_can_be_decided_later_but_decided_cannot(
    desk: TestClient, findings: list[dict[str, Any]]
) -> None:
    fid = findings[0]["id"]
    assert decide(desk, fid, ALL_ACTIONS[3]).json()["finding"]["state"] == "awaiting-evidence"
    assert decide(desk, fid, ALL_ACTIONS[0], REVIEWER).status_code == 200
    again = decide(desk, fid, ALL_ACTIONS[0])
    assert again.status_code == 409
    assert "already accepted" in again.json()["detail"]
    assert [
        r["action"] for r in desk.get(f"/findings/{fid}/decisions", headers=OFFICER).json()
    ] == [
        "request-more-evidence",
        "accept",
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"action": "reject"},
        {"action": "request-more-evidence", "annotation": "  "},
        {"action": "override-verdict", "annotation": "x"},
        {"action": "accept", "verdict": "met"},
        {"action": "accept-with-remediation"},
        {"action": "accept", "remediation": {"description": "x", "due_date": "2027-01-01"}},
        {"action": "escalate"},
    ],
)
def test_invalid_decisions(
    desk: TestClient, findings: list[dict[str, Any]], body: dict[str, Any]
) -> None:
    assert decide(desk, findings[0]["id"], body).status_code == 422


def test_override_to_same_verdict_is_refused(
    desk: TestClient, findings: list[dict[str, Any]]
) -> None:
    body = {"action": "override-verdict", "verdict": "unable-to-determine", "annotation": "x"}
    assert decide(desk, findings[0]["id"], body).status_code == 422


def test_review_time_is_measured_on_the_server(
    desk: TestClient, findings: list[dict[str, Any]]
) -> None:
    fid = findings[0]["id"]
    opened = desk.post(f"/findings/{fid}/open", headers=OFFICER).json()
    decide(desk, fid, {**ALL_ACTIONS[0], "session_id": opened["session_id"]})
    record = desk.get(f"/findings/{fid}/decisions", headers=OFFICER).json()[0]
    assert record["review-seconds"] is not None and record["review-seconds"] >= 0
    other = findings[1]["id"]
    decide(desk, other, ALL_ACTIONS[0])  # never opened: no timing
    assert (
        desk.get(f"/findings/{other}/decisions", headers=OFFICER).json()[0]["review-seconds"]
        is None
    )
    third = findings[2]["id"]
    assert decide(desk, third, {**ALL_ACTIONS[0], "session_id": 999}).status_code == 409


# --- the chains (one per tenant) ------------------------------------------------------

T = "agency-sample-benefits"  # the chain these tests use
Q = {"tenant": T}


@pytest.fixture
def mine(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The findings of tenant T (7 in the fixture report)."""
    return [f for f in findings if f["tenant"] == T]


def _decide_all(desk: TestClient, findings: list[dict[str, Any]]) -> None:
    for finding, body in zip(findings, ALL_ACTIONS, strict=False):
        assert decide(desk, finding["id"], body).status_code == 200


def test_chain_links_and_verifies(desk: TestClient, mine: list[dict[str, Any]]) -> None:
    _decide_all(desk, mine)
    result = desk.get("/decision-log/verify", headers=VIEWER, params=Q).json()
    assert result["ok"] is True and result["records"] == 5 and result["problems"] == []
    assert result["tenant"] == T
    lines = desk.get("/decision-log/export", headers=VIEWER, params=Q).text.splitlines()
    entries = [json.loads(line) for line in lines]
    assert {e["tenant"] for e in entries} == {T}
    assert entries[0]["previous_hash"] == decision_log.GENESIS
    for prev, cur in itertools.pairwise(entries):
        assert cur["previous_hash"] == prev["record_hash"]
    checkpoint = desk.get("/decision-log/checkpoint", headers=VIEWER, params=Q).json()
    assert checkpoint == {"tenant": T, "head_seq": 5, "head_hash": entries[-1]["record_hash"],
                          "records": 5}  # fmt: skip


def test_each_tenant_has_its_own_chain(desk: TestClient, findings: list[dict[str, Any]]) -> None:
    by_tenant: dict[str, list[dict[str, Any]]] = {}
    for f in findings:
        by_tenant.setdefault(f["tenant"], []).append(f)
    for group in by_tenant.values():
        _decide_all(desk, group[:2])
    chains = desk.get("/decision-log/chains", headers=VIEWER).json()
    assert [(c["tenant"], c["head_seq"]) for c in chains["chains"]] == [
        (t, 2) for t in sorted(by_tenant)
    ]
    for tenant in by_tenant:
        verified = desk.get("/decision-log/verify", headers=VIEWER, params={"tenant": tenant})
        assert verified.json()["ok"] is True and verified.json()["records"] == 2


def test_database_refuses_changes(
    desk: TestClient, mine: list[dict[str, Any]], review_db: Session
) -> None:
    _decide_all(desk, mine)
    for statement in (
        "UPDATE tenant_decision_log SET action = 'accept' WHERE seq = 2",
        "DELETE FROM tenant_decision_log WHERE seq = 2",
        "TRUNCATE tenant_decision_log",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            review_db.execute(text(statement))
        review_db.rollback()


def _tamper(engine: Engine, statement: str) -> None:
    """Simulate an attacker with owner rights who switches the triggers off."""
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE tenant_decision_log DISABLE TRIGGER USER"))
        for part in filter(None, (p.strip() for p in statement.split(";"))):
            conn.execute(text(part.replace("WHERE", f"WHERE tenant = '{T}' AND")))
        conn.execute(text("ALTER TABLE tenant_decision_log ENABLE TRIGGER USER"))


@pytest.mark.parametrize(
    ("statement", "problem"),
    [
        (
            "UPDATE tenant_decision_log SET record_text = replace(record_text, 'sufficient', "
            "'fine') WHERE seq = 1",
            "seq 1: record content does not match its hash",
        ),
        ("DELETE FROM tenant_decision_log WHERE seq = 3", "seq 4: expected seq 3"),
        (
            "UPDATE tenant_decision_log SET seq = 99 WHERE seq = 2; "
            "UPDATE tenant_decision_log SET seq = 2 WHERE seq = 4; "
            "UPDATE tenant_decision_log SET seq = 4 WHERE seq = 99",
            "previous hash does not match",
        ),
    ],
)
def test_database_tampering_is_detected(
    desk: TestClient,
    mine: list[dict[str, Any]],
    review_engine: Engine,
    statement: str,
    problem: str,
) -> None:
    _decide_all(desk, mine)
    _tamper(review_engine, statement)
    result = desk.get("/decision-log/verify", headers=VIEWER, params=Q).json()
    assert result["ok"] is False
    assert any(problem in p for p in result["problems"]), result["problems"]


def test_exported_file_tampering_and_truncation(
    desk: TestClient,
    mine: list[dict[str, Any]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _decide_all(desk, mine)
    export = tmp_path / "log.jsonl"
    export.write_text(desk.get("/decision-log/export", headers=VIEWER, params=Q).text, "utf-8")
    head = desk.get("/decision-log/checkpoint", headers=VIEWER, params=Q).json()
    assert main(["verify-log", "--file", str(export)]) == 0

    tampered = tmp_path / "tampered.jsonl"
    lines = export.read_text("utf-8").splitlines()
    lines[1] = lines[1].replace("Notices missing", "Notices present")
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["verify-log", "--file", str(tampered)]) == 1
    assert "seq 2: record content does not match its hash" in capsys.readouterr().out

    truncated = tmp_path / "truncated.jsonl"
    truncated.write_text("\n".join(export.read_text("utf-8").splitlines()[:3]) + "\n", "utf-8")
    assert main(["verify-log", "--file", str(truncated)]) == 0  # a chain alone can't tell
    args = ["--expect-seq", str(head["head_seq"]), "--expect-head", head["head_hash"]]
    assert main(["verify-log", "--file", str(truncated), *args]) == 1
    assert main(["verify-log", "--file", str(export), *args]) == 0


def test_concurrent_decisions_keep_every_chain_linear(
    desk: TestClient, findings: list[dict[str, Any]]
) -> None:
    """Twelve decisions at once across three tenants: one lock per chain, no forks."""
    errors: list[str] = []

    def run(finding_id: str) -> None:
        resp = decide(desk, finding_id, ALL_ACTIONS[0])
        if resp.status_code != 200:
            errors.append(resp.text)

    chosen = findings[:12]
    threads = [threading.Thread(target=run, args=(f["id"],), daemon=True) for f in chosen]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []
    total = 0
    for tenant in {f["tenant"] for f in chosen}:
        result = desk.get("/decision-log/verify", headers=VIEWER, params={"tenant": tenant})
        assert result.json()["ok"] is True
        total += result.json()["records"]
    assert total == 12


def test_verify_uploaded_export(desk: TestClient, mine: list[dict[str, Any]]) -> None:
    _decide_all(desk, mine)
    export = desk.get("/decision-log/export", headers=VIEWER, params=Q).text
    head = desk.get("/decision-log/checkpoint", headers=VIEWER, params=Q).json()
    ok = desk.post("/decision-log/verify-export", content=export, headers=VIEWER).json()
    assert ok["ok"] is True and ok["records"] == 5 and ok["tenant"] == T
    tampered = export.replace("Evidence is sufficient.", "Evidence is excellent.")
    bad = desk.post("/decision-log/verify-export", content=tampered, headers=VIEWER).json()
    assert bad["ok"] is False
    assert bad["problems"] == ["seq 1: record content does not match its hash (modified)"]
    cut = "\n".join(export.splitlines()[:2])
    params = {"expect_seq": head["head_seq"], "expect_head": head["head_hash"]}
    short = desk.post("/decision-log/verify-export", content=cut, headers=VIEWER, params=params)
    assert short.json()["ok"] is False
    junk = desk.post("/decision-log/verify-export", content="not json", headers=VIEWER)
    assert junk.status_code == 422
    mixed = export.replace(f'"tenant": "{T}"', '"tenant": "other"', 1)
    assert (
        desk.post("/decision-log/verify-export", content=mixed, headers=VIEWER).status_code == 422
    )


def test_a_tenant_reads_only_its_own_chain(desk: TestClient, mine: list[dict[str, Any]]) -> None:
    from govhub_shared.auth.testing import headers, user

    _decide_all(desk, mine[:1])
    other = headers(user("au", auditor=["office-fictional-permits"]), "review-desk")
    for path in ("/decision-log/verify", "/decision-log/export", "/decision-log/checkpoint",
                 "/decision-log/checkpoint-status"):  # fmt: skip
        assert desk.get(path, headers=other, params=Q).status_code == 404, path
    assert desk.get("/decision-log/verify", headers=VIEWER).status_code == 422  # tenant needed


# --- the closed legacy log ------------------------------------------------------------


def test_the_legacy_log_is_closed_kept_and_linked(
    desk: TestClient, mine: list[dict[str, Any]], review_engine: Engine, review_db: Session
) -> None:
    hashes = legacy_log(review_engine, 4)
    with pytest.raises(DBAPIError, match="closed"):
        review_db.execute(text("INSERT INTO decision_log (seq, uuid, finding_id, action, "
                               "record_text, previous_hash, record_hash) VALUES "
                               "(5, 'x', 'f', 'accept', '{}', 'p', 'h')"))  # fmt: skip
    review_db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):  # the closing head stays put
        review_db.execute(text("UPDATE log_closures SET records = 0"))
    review_db.rollback()
    legacy = desk.get("/decision-log/legacy", headers=VIEWER).json()
    assert legacy["ok"] is True and legacy["records"] == 4
    assert legacy["closure"]["head_hash"] == hashes[-1]
    # The tenant's new chain starts at seq 1 and names the closed log's head.
    _decide_all(desk, mine[:1])
    first = json.loads(desk.get("/decision-log/export", headers=VIEWER, params=Q).text)
    record = json.loads(first["record"])
    assert record["seq"] == 1 and first["previous_hash"] == decision_log.GENESIS
    assert record["continues-legacy-log"] == {"head-seq": 4, "head-hash": hashes[-1]}


def test_truncating_the_legacy_log_is_detected(desk: TestClient, review_engine: Engine) -> None:
    legacy_log(review_engine, 4)
    with review_engine.begin() as conn:  # an owner removes the newest legacy record
        conn.execute(text("ALTER TABLE decision_log DISABLE TRIGGER USER"))
        conn.execute(text("DELETE FROM decision_log WHERE seq = 4"))
        conn.execute(text("ALTER TABLE decision_log ENABLE TRIGGER USER"))
    legacy = desk.get("/decision-log/legacy", headers=VIEWER).json()
    assert legacy["ok"] is False and legacy["records"] == 3
