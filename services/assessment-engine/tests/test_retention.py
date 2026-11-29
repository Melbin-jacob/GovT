"""Deleting evidence: the retention job (control-centre's service identity, all tenants)
and a tenant-admin's deletion. Every deleted document is one record in the tenant's
access log (IDs and the file's SHA-256, never content); other tenants' evidence and
files, assessments and every log stay; each hash chain still verifies."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from assessment_engine.config import get_settings
from assessment_engine.evidence import store_for
from govhub_shared.auth.testing import headers, service, user

SYS, OTHER = "SYS-002", "SYS-001"
PERMITS, BENEFITS = "office-fictional-permits", "agency-sample-benefits"
JOB = service("control-centre-service", all_tenants=True)


def as_(who: Any) -> Any:
    return headers(who, "assessment-engine")


def _upload(api: TestClient, system: str, data: bytes, name: str = "e.txt") -> dict[str, Any]:
    resp = api.post(f"/systems/{system}/evidence", files={"file": (name, data)})
    assert resp.status_code == 201, resp.text
    doc: dict[str, Any] = resp.json()
    return doc


def _age(engine: Engine, doc_id: str, days: int) -> None:
    """Pretend the document was uploaded ``days`` ago."""
    with engine.begin() as conn:
        conn.execute(text("UPDATE evidence_documents SET uploaded_at = now() - make_interval("
                          "days => :d) WHERE id = :i"), {"d": days, "i": doc_id})  # fmt: skip


def _apply(api: TestClient, tenant: str, cutoff: datetime, who: Any = JOB) -> Any:
    body = {"tenant": tenant, "cutoff": cutoff.isoformat(), "run": "run-1"}
    return api.post("/retention/apply", json=body, headers=as_(who))


def _log(api: TestClient, tenant: str) -> list[dict[str, Any]]:
    admin = as_(user("ta", tenant_admin=[tenant]))
    records: list[dict[str, Any]] = api.get("/access-log", params={"tenant": tenant},
                                            headers=admin).json()["records"]  # fmt: skip
    return records


def _file(relative: str) -> Path:
    return Path(get_settings().evidence_dir) / relative


def _stored_path(engine: Engine, doc_id: str) -> str:
    with engine.connect() as conn:
        path: str = conn.scalar(text("SELECT stored_path FROM evidence_documents WHERE id = :i"),
                                {"i": doc_id})  # fmt: skip
    return path


def test_retention_deletes_old_evidence_and_records_each_document(
    engine_api: TestClient, ae_engine: Engine
) -> None:
    old = _upload(engine_api, SYS, b"Old notice evidence from 2023.")
    new = _upload(engine_api, SYS, b"New notice evidence from 2026.")
    theirs = _upload(engine_api, OTHER, b"Old evidence of another tenant.")
    _age(ae_engine, old["id"], 800)
    _age(ae_engine, theirs["id"], 800)
    old_path = _stored_path(ae_engine, old["id"])
    body = {"system_id": SYS, "catalog": "example-widgets", "catalog_version": "1.0.0",
            "control_ids": ["WID-6.1.2"], "as_of": "2026-12-01"}  # fmt: skip
    assert engine_api.post("/assessments", json=body).status_code == 201
    with ae_engine.connect() as conn:
        assessments = conn.scalar(text("SELECT count(*) FROM assessments"))

    cutoff = datetime.now(UTC) - timedelta(days=730)
    resp = _apply(engine_api, PERMITS, cutoff)
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert [d["document"] for d in result["deleted"]] == [old["id"]] and result["kept"] == 1
    assert result["deleted"][0]["file-deleted"] is True and not _file(old_path).exists()
    with ae_engine.connect() as conn:
        ids = set(conn.scalars(text("SELECT id FROM evidence_documents")))
        assert ids == {new["id"], theirs["id"]}  # the other tenant's old file is untouched
        assert conn.scalar(text("SELECT count(*) FROM evidence_passages WHERE document_id = :i"),
                           {"i": old["id"]}) == 0  # fmt: skip
        assert conn.scalar(text("SELECT count(*) FROM assessments")) == assessments  # kept
    record = _log(engine_api, PERMITS)[0]
    assert record["action"] == "retention.delete"
    assert record["actor"] == {"id": "control-centre-service", "kind": "service",
                               "all-tenants": True}  # fmt: skip
    assert record["target"] == {"system": SYS, "document": old["id"], "sha256": old["sha256"],
                                "uploaded-at": record["target"]["uploaded-at"], "run": "run-1",
                                "file-deleted": True}  # fmt: skip
    assert "Old notice evidence" not in str(record)
    admin = as_(user("ta", tenant_admin=[PERMITS]))
    verified = engine_api.get("/access-log/verify", params={"tenant": PERMITS}, headers=admin)
    assert verified.json()["ok"] is True
    assert all(r["action"] != "retention.delete" for r in _log(engine_api, BENEFITS))


@pytest.mark.parametrize(
    "who",
    [
        service("control-centre-service"),  # no all-tenants scope
        service("connector-hub", all_tenants=True),
        service("review-desk", all_tenants=True),
        user("ta", tenant_admin=[PERMITS]),
        user("pa", platform=("platform-admin",)),
    ],
)
def test_only_the_retention_job_applies_retention(engine_api: TestClient, who: Any) -> None:
    assert _apply(engine_api, PERMITS, datetime.now(UTC), who).status_code == 403


def test_each_tenant_has_its_own_files(engine_api: TestClient, ae_engine: Engine) -> None:
    same = b"Identical bytes uploaded by two tenants."
    mine, theirs = _upload(engine_api, SYS, same), _upload(engine_api, OTHER, same)
    mine_path, their_path = _stored_path(ae_engine, mine["id"]), _stored_path(ae_engine,
                                                                               theirs["id"])  # fmt: skip
    assert mine_path.startswith(f"tenants/{PERMITS}/") and mine_path != their_path
    _age(ae_engine, mine["id"], 800)
    _apply(engine_api, PERMITS, datetime.now(UTC) - timedelta(days=730))
    assert not _file(mine_path).exists() and _file(their_path).exists()


def test_a_tenant_admin_deletes_one_document(engine_api: TestClient, ae_engine: Engine) -> None:
    doc = _upload(engine_api, SYS, b"Uploaded by mistake.")
    path = _stored_path(ae_engine, doc["id"])
    for who, status in ((user("rv", reviewer=[PERMITS]), 403),
                        (user("ta-b", tenant_admin=[BENEFITS]), 404),
                        (user("pa", platform=("platform-admin",)), 404)):  # fmt: skip
        assert engine_api.delete(f"/evidence/{doc['id']}", headers=as_(who)).status_code == status
    admin = user("ta", tenant_admin=[PERMITS])
    resp = engine_api.delete(f"/evidence/{doc['id']}", headers=as_(admin))
    assert resp.status_code == 200 and resp.json()["file-deleted"] is True
    assert not _file(path).exists()
    record = _log(engine_api, PERMITS)[0]
    assert record["action"] == "evidence.delete" and record["actor"]["id"] == "ta"
    assert engine_api.delete(f"/evidence/{doc['id']}", headers=as_(admin)).status_code == 404


def test_shared_pre_milestone_7_files_go_only_when_nobody_uses_them(
    engine_api: TestClient, ae_engine: Engine
) -> None:
    """A file stored before per-tenant paths may be used by documents of other tenants: a
    tenant-admin's deletion keeps the bytes; the retention job (all tenants) removes them
    once no document anywhere refers to them."""
    same = b"Bytes stored before Milestone 7."
    mine, theirs = _upload(engine_api, SYS, same), _upload(engine_api, OTHER, same)
    store = store_for(get_settings())
    _, shared = store.put(same)  # the old, shared layout
    with ae_engine.begin() as conn:
        conn.execute(text("UPDATE evidence_documents SET stored_path = :p"), {"p": shared})
    admin = user("ta", tenant_admin=[PERMITS])
    first = engine_api.delete(f"/evidence/{mine['id']}", headers=as_(admin)).json()
    assert first["file-deleted"] is False and _file(shared).exists()
    _age(ae_engine, theirs["id"], 800)
    result = _apply(engine_api, BENEFITS, datetime.now(UTC) - timedelta(days=730)).json()
    assert result["deleted"][0]["file-deleted"] is True and not _file(shared).exists()
