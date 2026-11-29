"""Break-glass grants: a platform-admin requests read-only access to one tenant, a
tenant-admin of that tenant (never the requester) approves, the grant ends after 4 hours
(PLACEHOLDER) or when revoked; every step is in the tenant's access log; the tenant's
people see its grants and a platform-admin sees only the grants they requested. Sessions
log in as a non-owner role and are bound as the app binds them (row-level security)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cc_support import sign_in
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from control_centre import breakglass
from control_centre.breakglass import DURATION, GrantError
from control_centre.models import ACCESS_LOG, BreakGlassGrant
from control_centre.tenant_data import visible_tenants
from control_centre.tenants import seed
from govhub_shared import accesslog, tenancy
from govhub_shared.auth import PLATFORM_ADMIN, Principal
from govhub_shared.auth.testing import KEYS, user
from govhub_shared.auth.tokens import TokenError, mint, verify
from govhub_shared.rls_testing import app_role_engine

ROOT = Path(__file__).resolve().parents[3]
A, B = "office-fictional-permits", "agency-sample-benefits"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
PA = user("pa-1", platform=(PLATFORM_ADMIN,))
PA2 = user("pa-2", platform=(PLATFORM_ADMIN,))
TA_A = user("ta-a", tenant_admin=[A])
TA_B = user("ta-b", tenant_admin=[B])
AU_A = user("au-a", auditor=[A])
RV_A = user("rv-a", reviewer=[A])


@pytest.fixture(scope="session")
def app_engine(cc_engine: Engine) -> Iterator[Engine]:
    engine = app_role_engine(cc_engine)
    yield engine
    engine.dispose()


@pytest.fixture
def as_(cc_db: Session, app_engine: Engine) -> Iterator[object]:
    """``as_(who)``: a session on the app role, bound as control-centre binds a request."""
    seed(cc_db, ROOT / "data/demo/tenants.toml")
    opened: list[Session] = []

    def make(who: Principal) -> Session:
        s = sessionmaker(bind=app_engine, expire_on_commit=False)()
        tenancy.bind(s, visible_tenants(who), actor=who.id)
        opened.append(s)
        return s

    yield make
    for s in opened:
        s.close()


def _ids(grants: list[breakglass.GrantView]) -> list[str]:
    return [g.id for g in grants]


def _log(cc_db: Session, tenant: str) -> list[str]:
    tenancy.bind(cc_db, tenancy.ALL_TENANTS)
    return [r["action"] for r in reversed(accesslog.records(cc_db, ACCESS_LOG, tenant))]


def test_request_approve_use_and_expire(as_, cc_db: Session) -> None:  # type: ignore[no-untyped-def]
    grant = breakglass.request(as_(PA), PA, A, "Investigate a failed sync for ticket INC-1",
                               now=T0)  # fmt: skip
    assert grant.state == "requested" and grant.requested_by == "pa-1"
    # Who sees it: the tenant's people and the requester; nobody else.
    assert _ids(breakglass.visible(as_(TA_A), TA_A)) == [grant.id]
    assert _ids(breakglass.visible(as_(AU_A), AU_A)) == [grant.id]
    assert _ids(breakglass.visible(as_(PA), PA)) == [grant.id]
    assert breakglass.visible(as_(PA2), PA2) == []  # another platform-admin
    assert breakglass.visible(as_(TA_B), TA_B) == []  # another tenant's admin
    assert breakglass.visible(as_(RV_A), RV_A) == []  # not a tenant-data role
    assert breakglass.active_grant(as_(PA), PA, T0) is None  # not approved yet

    approved = breakglass.decide(as_(TA_A), TA_A, grant.id, approve=True, note="OK for INC-1",
                                 now=T0 + timedelta(minutes=10))  # fmt: skip
    assert approved.state == "active"
    assert (
        approved.expires_at
        == T0 + timedelta(minutes=10) + DURATION
        == T0 + timedelta(hours=4, minutes=10)
    )
    during = T0 + timedelta(hours=2)
    active = breakglass.active_grant(as_(PA), PA, during)
    assert active is not None and active.id == grant.id
    reading = breakglass.with_grant(PA, active)
    assert reading.tenant_roles == {A: frozenset({"auditor"})} and reading.grant == grant.id
    # Its tokens carry the grant; a service accepts them and records reads with the grant.
    claims = verify(mint(KEYS.keys["control-centre"], reading, "assessment-engine"),
                    KEYS.trust, "assessment-engine")  # fmt: skip
    assert claims.grant == grant.id and claims.has("auditor", A) and not claims.has("auditor", B)

    after = T0 + timedelta(hours=4, minutes=11)
    assert breakglass.active_grant(as_(PA), PA, after) is None  # ended on its own
    housekeeping = as_(PA)
    tenancy.bind(housekeeping, tenancy.ALL_TENANTS, actor="housekeeping")
    assert breakglass.expire_due(housekeeping, after) == [grant.id]
    assert breakglass.expire_due(housekeeping, after) == []  # recorded once
    assert _log(cc_db, A) == ["break-glass.request", "break-glass.approve", "break-glass.expire"]
    assert _log(cc_db, B) == []
    assert accesslog.verify(cc_db, ACCESS_LOG, A).ok


def test_two_people_always(as_, cc_db: Session) -> None:  # type: ignore[no-untyped-def]
    grant = breakglass.request(as_(PA), PA, A, "Check the evidence index", now=T0)
    for who, code in ((PA, "not-found"), (PA2, "not-found"), (TA_B, "not-found"),
                      (AU_A, "not-tenant-admin"), (RV_A, "not-found")):  # fmt: skip
        with pytest.raises(GrantError, match=code):
            breakglass.decide(as_(who), who, grant.id, approve=True, now=T0)
    # Someone who is both platform-admin and tenant-admin of A cannot approve their own.
    both = user("pa-ta", platform=(PLATFORM_ADMIN,), tenant_admin=[A])
    mine = BreakGlassGrant(id="g-own", tenant=A, requested_by="pa-ta", reason="x",
                           requested_at=T0, status="requested")  # fmt: skip
    cc_db.add(mine)
    cc_db.commit()
    with pytest.raises(GrantError, match="own-request"):
        breakglass.decide(as_(both), both, "g-own", approve=True, now=T0)
    # The database refuses it too.
    with pytest.raises(IntegrityError, match="break_glass_two_people"):
        cc_db.execute(text("UPDATE break_glass_grants SET decided_by = requested_by "
                           "WHERE id = 'g-own'"))  # fmt: skip
    cc_db.rollback()


def test_deny_one_open_request_at_a_time_and_revoke(as_, cc_db: Session) -> None:  # type: ignore[no-untyped-def]
    first = breakglass.request(as_(PA), PA, A, "First", now=T0)
    with pytest.raises(GrantError, match="already-open"):
        breakglass.request(as_(PA), PA, B, "Second while the first is open", now=T0)
    denied = breakglass.decide(as_(TA_A), TA_A, first.id, approve=False, note="No ticket",
                               now=T0)  # fmt: skip
    assert denied.state == "denied"
    with pytest.raises(GrantError, match="not-pending"):
        breakglass.decide(as_(TA_A), TA_A, first.id, approve=True, now=T0)
    second = breakglass.request(as_(PA), PA, A, "Again, with a ticket", now=T0)
    breakglass.decide(as_(TA_A), TA_A, second.id, approve=True, now=T0)
    with pytest.raises(GrantError, match="not-found"):
        breakglass.revoke(as_(TA_B), TA_B, second.id, now=T0)  # not their tenant
    revoked = breakglass.revoke(as_(TA_A), TA_A, second.id, now=T0 + timedelta(minutes=30))
    assert revoked.state == "revoked" and revoked.ended_by == "ta-a"
    assert breakglass.active_grant(as_(PA), PA, T0 + timedelta(hours=1)) is None
    third = breakglass.request(as_(PA), PA, A, "Third", now=T0 + timedelta(hours=1))
    breakglass.decide(as_(TA_A), TA_A, third.id, approve=True, now=T0 + timedelta(hours=1))
    ended = breakglass.revoke(as_(PA), PA, third.id, now=T0 + timedelta(hours=2))  # own
    assert ended.state == "revoked"
    assert _log(cc_db, A) == [
        "break-glass.request", "break-glass.deny", "break-glass.request", "break-glass.approve",
        "break-glass.revoke", "break-glass.request", "break-glass.approve", "break-glass.revoke",
    ]  # fmt: skip


@pytest.mark.parametrize("who", [TA_A, AU_A, RV_A, user("go", platform=("governance-officer",))])
def test_only_platform_admins_request(as_, who: Principal) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(GrantError, match="not-platform-admin"):
        breakglass.request(as_(who), who, A, "Reason", now=T0)


def test_requests_need_a_reason_and_a_real_tenant(as_) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(GrantError, match="reason"):
        breakglass.request(as_(PA), PA, A, "   ", now=T0)
    with pytest.raises(GrantError, match="unknown-tenant"):
        breakglass.request(as_(PA), PA, "no-such-tenant", "Reason", now=T0)


def test_grant_rows_are_isolated_in_the_database(as_, app_engine: Engine) -> None:  # type: ignore[no-untyped-def]
    grant = breakglass.request(as_(PA), PA, A, "Isolation", now=T0)
    # Raw SQL, no code filter: another platform-admin's session sees no grant row at all,
    # the requester's sees exactly theirs.
    assert as_(PA2).scalar(text("SELECT count(*) FROM break_glass_grants")) == 0
    assert as_(PA).scalar(text("SELECT count(*) FROM break_glass_grants")) == 1
    s = as_(TA_B)
    assert s.scalar(text("SELECT count(*) FROM break_glass_grants")) == 0
    hit = s.execute(text("UPDATE break_glass_grants SET status = 'approved' WHERE id = :g"),
                    {"g": grant.id})  # fmt: skip
    assert hit.rowcount == 0  # type: ignore[attr-defined]
    s.rollback()
    # A platform-admin cannot plant a grant under someone else's name.
    planted = as_(PA2)
    planted.add(BreakGlassGrant(id="g-planted", tenant=A, requested_by="pa-1", reason="x",
                                requested_at=T0, status="approved"))  # fmt: skip
    with pytest.raises(ProgrammingError, match="row-level"):
        planted.flush()
    planted.rollback()
    with sessionmaker(bind=app_engine)() as unbound:
        assert unbound.scalar(text("SELECT count(*) FROM break_glass_grants")) == 0


def test_a_grant_claim_is_only_valid_for_one_tenant_read_only() -> None:
    key = KEYS.keys["control-centre"]
    good = Principal(kind="user", id="pa", platform_roles=frozenset({PLATFORM_ADMIN}),
                     tenant_roles={A: frozenset({"auditor"})}, grant="g-1")  # fmt: skip
    assert verify(mint(key, good, "rulebook"), KEYS.trust, "rulebook").grant == "g-1"
    bad = [
        good.model_copy(update={"platform_roles": frozenset()}),  # not a platform-admin
        good.model_copy(update={"tenant_roles": {A: frozenset({"reviewer"})}}),  # not read-only
        good.model_copy(update={"tenant_roles": {A: frozenset({"auditor"}),
                                                 B: frozenset({"auditor"})}}),  # two tenants
    ]  # fmt: skip
    for principal in bad:
        with pytest.raises(TokenError, match="break-glass grant"):
            verify(mint(key, principal, "rulebook"), KEYS.trust, "rulebook")


def test_the_signed_in_platform_admin_reads_the_tenant_while_the_grant_is_active(
    ui: TestClient, cc_db: Session
) -> None:
    seed(cc_db, ROOT / "data/demo/tenants.toml")
    now = datetime.now(UTC)
    cc_db.add(BreakGlassGrant(id="g-live", tenant=A, requested_by="demo-platform-admin-01",
                              reason="Live", requested_at=now, status="approved",
                              decided_by="demo-tenant-admin-01", decided_at=now,
                              expires_at=now + DURATION))  # fmt: skip
    cc_db.commit()
    sign_in(ui, "demo-platform-admin-01")
    html = ui.get("/en/settings").text
    assert re.findall(r'<section class="card" id="tenant-([^"]+)"', html) == [A]
    assert '<form method="post" action="/en/settings/' not in html  # read-only
    assert 'data-user="demo-platform-admin-01"' in html
