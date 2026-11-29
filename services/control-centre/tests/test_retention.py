"""The retention job in control-centre: each tenant's period from its data settings, one
engine call per tenant, a run row and an access-log record per tenant; a failure in one
tenant never stops the others."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from control_centre.models import ACCESS_LOG, RetentionRun, TenantSettings
from control_centre.retention import HttpEvidenceRetention, run_retention
from control_centre.tenants import seed
from govhub_shared import accesslog, tenancy

ROOT = Path(__file__).resolve().parents[3]
NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
PERMITS, BENEFITS = "office-fictional-permits", "agency-sample-benefits"


class FakeEngine:
    def __init__(self, fail: str | None = None) -> None:
        self.calls: list[tuple[str, datetime, str]] = []
        self.fail = fail

    def apply(self, tenant: str, cutoff: datetime, run: str) -> dict[str, Any]:
        self.calls.append((tenant, cutoff, run))
        if tenant == self.fail:
            raise httpx.ConnectError("engine unreachable")
        return {"deleted": [{"document": f"{tenant}-doc"}], "kept": 4}


@pytest.fixture
def db(cc_db: Session) -> Session:
    seed(cc_db, ROOT / "data/demo/tenants.toml")
    cc_db.get(TenantSettings, PERMITS).retention_days = 365  # type: ignore[union-attr]
    cc_db.commit()
    tenancy.bind(cc_db, tenancy.ALL_TENANTS, actor="housekeeping")
    return cc_db


def test_each_tenant_uses_its_own_period(db: Session) -> None:
    engine = FakeEngine()
    runs = run_retention(db, engine, NOW)
    cutoffs = {tenant: cutoff for tenant, cutoff, _ in engine.calls}
    assert cutoffs[PERMITS] == NOW - timedelta(days=365)
    assert cutoffs[BENEFITS] == NOW - timedelta(days=730)  # the PLACEHOLDER default
    assert len({run for *_, run in engine.calls}) == 1  # one run ID across tenants
    assert {r["status"] for r in runs} == {"done"}
    rows = db.query(RetentionRun).all()
    assert len(rows) == 3 and {r.deleted for r in rows} == {1}
    (record,) = accesslog.records(db, ACCESS_LOG, PERMITS)
    assert record["action"] == "retention.run" and record["actor"]["id"] == "control-centre-service"
    assert record["target"]["retention-days"] == 365 and record["target"]["deleted"] == 1


def test_a_failing_tenant_does_not_stop_the_others(db: Session) -> None:
    runs = {r["tenant"]: r for r in run_retention(db, FakeEngine(fail=BENEFITS), NOW)}
    assert runs[BENEFITS]["status"] == "failed" and "engine unreachable" in runs[BENEFITS]["detail"]
    assert runs[PERMITS]["status"] == "done"
    failed = accesslog.records(db, ACCESS_LOG, BENEFITS)[0]
    assert failed["target"]["status"] == "failed"  # recorded too
    for tenant in runs:
        assert accesslog.verify(db, ACCESS_LOG, tenant).ok


def test_the_engine_is_called_as_the_retention_job() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"deleted": [], "kept": 0})

    from govhub_shared.auth.client import ServiceAuth
    from govhub_shared.auth.testing import KEYS
    from govhub_shared.auth.tokens import verify

    client = httpx.Client(base_url="http://engine",
                          transport=httpx.MockTransport(handler),
                          auth=ServiceAuth(KEYS.keys["control-centre-service"],
                                           "assessment-engine", all_tenants=True))  # fmt: skip
    HttpEvidenceRetention("http://engine", http=client).apply(PERMITS, NOW, "r-1")
    token = seen[0].headers["authorization"].split()[1]
    who = verify(token, KEYS.trust, "assessment-engine")
    assert who.id == "control-centre-service" and who.all_tenants
    assert seen[0].url.path == "/retention/apply"
