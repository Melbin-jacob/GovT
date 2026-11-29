"""Every evidence or facts read (and write) is recorded in the tenant's hash-chained access
log before anything is returned; records hold IDs and codes, never evidence text or
search queries; only the tenant's tenant-admins and auditors read the log."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from govhub_shared.auth.testing import headers, service, user

SYS, OTHER = "SYS-002", "SYS-001"
PERMITS, BENEFITS = "office-fictional-permits", "agency-sample-benefits"
SECRET = b"Widget notices are sent by post to Ms Example at 12 Fictional Lane."
FACTS = {"facts": {"widgets_in_service": {"value": 2, "source": "register"}}}


def as_(who: Any) -> Any:
    return headers(who, "assessment-engine")


def _log(api: TestClient, tenant: str = PERMITS) -> list[dict[str, Any]]:
    admin = as_(user("ta", tenant_admin=[tenant]))
    resp = api.get("/access-log", params={"tenant": tenant}, headers=admin)
    assert resp.status_code == 200, resp.text
    records: list[dict[str, Any]] = resp.json()["records"]
    return records


def _upload(api: TestClient) -> str:
    resp = api.post(f"/systems/{SYS}/evidence", files={"file": ("e.txt", SECRET)})
    assert resp.status_code == 201
    doc: str = resp.json()["id"]
    return doc


def test_every_evidence_read_is_recorded_once(engine_api: TestClient) -> None:
    doc = _upload(engine_api)
    assert engine_api.put(f"/systems/{SYS}/facts", json=FACTS).status_code == 200
    reader = as_(user("rv", reviewer=[PERMITS]))
    calls = [
        (f"/systems/{SYS}/evidence", "evidence.list", {"system": SYS, "documents": [doc]}),
        (f"/evidence/{doc}/passages", "evidence.read", {"system": SYS, "document": doc}),
        (f"/systems/{SYS}/facts", "facts.read", {"system": SYS, "facts": ["widgets_in_service"]}),
    ]
    for path, action, target in calls:
        before = len(_log(engine_api))
        assert engine_api.get(path, headers=reader).status_code == 200, path
        newest = _log(engine_api)
        assert len(newest) == before + 1, path
        assert newest[0]["action"] == action
        assert target.items() <= newest[0]["target"].items(), (path, newest[0]["target"])
        assert newest[0]["actor"] == {"id": "rv", "kind": "user", "tenant-roles": ["reviewer"]}
    search = engine_api.get(f"/systems/{SYS}/evidence/search",
                            params={"q": "notices by post"}, headers=reader)  # fmt: skip
    assert search.status_code == 200 and search.json()
    record = _log(engine_api)[0]
    assert record["action"] == "evidence.search"
    assert record["target"]["passages"] == [p["id"] for p in search.json()]
    # Writes too: the upload and the facts at the start.
    actions = [r["action"] for r in reversed(_log(engine_api))]
    assert actions[:2] == ["evidence.upload", "facts.write"]


def test_records_hold_ids_never_evidence_text_or_queries(
    engine_api: TestClient, ae_engine: Engine
) -> None:
    doc = _upload(engine_api)
    engine_api.get(f"/evidence/{doc}/passages")
    engine_api.get(f"/systems/{SYS}/evidence/search", params={"q": "Fictional Lane"})
    with ae_engine.connect() as conn:
        stored = " ".join(conn.scalars(text("SELECT record_text FROM access_log")))
    for fragment in ("Ms Example", "Fictional Lane", "notices are sent", "e.txt"):
        assert fragment not in stored, fragment


def test_review_desk_provenance_checks_are_recorded(engine_api: TestClient) -> None:
    _upload(engine_api)
    desk = as_(service("review-desk", all_tenants=True))
    assert engine_api.get(f"/systems/{SYS}/provenance", headers=desk).status_code == 200
    record = _log(engine_api)[0]
    assert record["action"] == "provenance.read"
    assert record["actor"] == {"id": "review-desk", "kind": "service", "all-tenants": True}


def test_no_record_no_access(engine_api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """If the access cannot be recorded, the evidence is not returned (fail closed)."""
    from govhub_shared import accesslog

    doc = _upload(engine_api)

    def broken(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("access log unavailable")

    monkeypatch.setattr(accesslog, "record", broken)
    with pytest.raises(RuntimeError, match="access log unavailable"):
        engine_api.get(f"/evidence/{doc}/passages")


def test_the_chain_verifies_and_tampering_is_detected(
    engine_api: TestClient, ae_engine: Engine
) -> None:
    doc = _upload(engine_api)
    for _ in range(3):
        engine_api.get(f"/evidence/{doc}/passages")
    admin = as_(user("ta", tenant_admin=[PERMITS]))
    ok = engine_api.get("/access-log/verify", params={"tenant": PERMITS}, headers=admin).json()
    assert ok["ok"] is True and ok["records"] == 4
    with ae_engine.begin() as conn:  # an owner edits a record with the triggers off
        conn.execute(text("ALTER TABLE access_log DISABLE TRIGGER USER"))
        conn.execute(text("UPDATE access_log SET record_text = replace(record_text, "
                          "'evidence.read', 'evidence.list') WHERE seq = 2"))  # fmt: skip
        conn.execute(text("ALTER TABLE access_log ENABLE TRIGGER USER"))
    bad = engine_api.get("/access-log/verify", params={"tenant": PERMITS}, headers=admin).json()
    assert bad["ok"] is False and "seq 2" in bad["problems"][0]


def test_the_log_is_append_only(engine_api: TestClient, ae_db: Session) -> None:
    _upload(engine_api)
    for statement in ("UPDATE access_log SET action = 'x'", "DELETE FROM access_log",
                      "TRUNCATE access_log"):  # fmt: skip
        with pytest.raises(DBAPIError, match="append-only"):
            ae_db.execute(text(statement))
        ae_db.rollback()


def test_one_chain_per_tenant(engine_api: TestClient) -> None:
    _upload(engine_api)
    engine_api.post(f"/systems/{OTHER}/evidence", files={"file": ("o.txt", b"Other text.")})
    assert [r["seq"] for r in _log(engine_api, PERMITS)] == [1]
    assert [r["seq"] for r in _log(engine_api, BENEFITS)] == [1]
    assert {r["tenant"] for r in _log(engine_api, BENEFITS)} == {BENEFITS}


@pytest.mark.parametrize(
    ("who", "status"),
    [
        (user("ta", tenant_admin=[PERMITS]), 200),
        (user("au", auditor=[PERMITS]), 200),
        (user("rv", reviewer=[PERMITS]), 403),  # reviewers do not read the access log
        (user("so", system_owner=[PERMITS]), 403),
        (user("ta-b", tenant_admin=[BENEFITS]), 404),  # another tenant's admin
        (user("pa", platform=("platform-admin",)), 403),
        (service("connector-hub", all_tenants=True), 403),
    ],
)
def test_who_reads_the_access_log(engine_api: TestClient, who: Any, status: int) -> None:
    for path in ("/access-log", "/access-log/verify"):
        resp = engine_api.get(path, params={"tenant": PERMITS}, headers=as_(who))
        assert resp.status_code == status, (path, who.id)


def test_a_break_glass_grant_is_named_in_the_record(engine_api: TestClient) -> None:
    from govhub_shared.auth.principal import Principal

    doc = _upload(engine_api)
    reader = Principal(kind="user", id="pa", platform_roles=frozenset({"platform-admin"}),
                       tenant_roles={PERMITS: frozenset({"auditor"})}, grant="bg-123")  # fmt: skip
    assert engine_api.get(f"/evidence/{doc}/passages", headers=as_(reader)).status_code == 200
    record = _log(engine_api)[0]
    assert record["break-glass-grant"] == "bg-123"
    assert record["actor"]["platform-roles"] == ["platform-admin"]
    assert json.dumps(record).count("bg-123") == 1
