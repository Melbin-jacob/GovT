"""Tenant data settings (residency, retention) in control-centre: only the tenant's own
tenant-admins change them, its auditors read them, nobody else sees them; every change is
in the tenant's access log. Row-level security is tested through a non-owner role."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from cc_support import sign_in
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from control_centre.app import app
from control_centre.db import get_session
from control_centre.models import ACCESS_LOG, TenantSettings
from control_centre.tenants import seed
from govhub_shared import accesslog, tenancy
from govhub_shared.rls_testing import (
    app_role_engine,
    owner_tenants,
    rls_enabled,
    session,
    tenants_seen,
    unbound_session,
)

ROOT = Path(__file__).resolve().parents[3]
PERMITS, BENEFITS = "office-fictional-permits", "agency-sample-benefits"
TENANT_TABLES = ("tenant_settings", "access_log", "break_glass_grants", "retention_runs")


@pytest.fixture
def seeded(cc_db: Session) -> Session:
    seed(cc_db, ROOT / "data/demo/tenants.toml")
    return cc_db


@pytest.fixture(scope="session")
def app_engine(cc_engine: Engine) -> Iterator[Engine]:
    engine = app_role_engine(cc_engine)
    yield engine
    engine.dispose()


@pytest.fixture
def ui_rls(ui: TestClient, seeded: Session, app_engine: Engine) -> TestClient:
    """The UI with every request's database session logged in as the app role."""
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)

    def _session() -> Iterator[Session]:
        with factory() as s:
            yield s

    app.dependency_overrides[get_session] = _session
    return ui


def _tenants_on_page(html: str) -> list[str]:
    return re.findall(r'<section class="card" id="tenant-([^"]+)"', html)


def _change(ui: TestClient, tenant: str, residency: str = "ca-only", days: str = "365",
            lang: str = "en") -> object:  # fmt: skip
    return ui.post(f"/{lang}/settings/{tenant}", data={"residency": residency,
                   "retention_days": days}, follow_redirects=False)  # fmt: skip


def test_settings_are_seeded_with_placeholder_retention(seeded: Session) -> None:
    rows = {r.tenant: r for r in seeded.query(TenantSettings)}
    assert len(rows) == 3
    assert {r.retention_days for r in rows.values()} == {730}  # 2 years PLACEHOLDER
    assert {r.residency for r in rows.values()} == {"unrestricted-synthetic"}


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_a_tenant_admin_sees_and_changes_only_their_tenant(ui_rls: TestClient, lang: str) -> None:
    sign_in(ui_rls, "demo-tenant-admin-01")  # tenant-admin of PERMITS only
    html = ui_rls.get(f"/{lang}/settings").text
    assert _tenants_on_page(html) == [PERMITS]
    assert 'data-note="placeholder-settings"' in html
    done = _change(ui_rls, PERMITS, lang=lang)
    assert done.status_code == 303  # type: ignore[attr-defined]
    html = ui_rls.get(f"/{lang}/settings?saved={PERMITS}").text
    assert 'id="settings-saved"' in html and 'value="365"' in html
    refused = _change(ui_rls, BENEFITS, lang=lang)  # not theirs
    assert refused.status_code == 403  # type: ignore[attr-defined]


def test_another_tenants_admin_sees_nothing_of_it(ui_rls: TestClient) -> None:
    sign_in(ui_rls, "demo-tenant-admin-02")  # tenant-admin of BENEFITS only
    assert _tenants_on_page(ui_rls.get("/en/settings").text) == [BENEFITS]
    assert _change(ui_rls, PERMITS).status_code == 403  # type: ignore[attr-defined]


def test_auditors_read_and_cannot_change(ui_rls: TestClient) -> None:
    sign_in(ui_rls, "demo-auditor-01")
    html = ui_rls.get("/en/settings").text
    assert sorted(_tenants_on_page(html)) == sorted([BENEFITS, "dept-example-services", PERMITS])
    assert '<form method="post" action="/en/settings/' not in html
    assert _change(ui_rls, PERMITS).status_code == 403  # type: ignore[attr-defined]


@pytest.mark.parametrize("who", ["demo-reviewer-01", "demo-officer-01", "demo-platform-admin-01"])
def test_other_roles_see_no_settings(ui_rls: TestClient, who: str) -> None:
    sign_in(ui_rls, who)
    html = ui_rls.get("/en/settings").text
    assert _tenants_on_page(html) == []
    assert "You are not tenant administrator or auditor" in html


@pytest.mark.parametrize(
    ("residency", "days", "message"),
    [
        ("anywhere", "365", "Choose one of the listed residency labels."),
        ("ca-only", "5", "between 30 and 3650"),
        ("ca-only", "two years", "between 30 and 3650"),
    ],
)
def test_invalid_values_are_refused_with_a_reason(
    ui_rls: TestClient, residency: str, days: str, message: str
) -> None:
    sign_in(ui_rls, "demo-tenant-admin-01")
    resp = _change(ui_rls, PERMITS, residency=residency, days=days)
    assert resp.status_code == 422  # type: ignore[attr-defined]
    assert message in resp.text  # type: ignore[attr-defined]


def test_a_real_tenant_cannot_take_the_synthetic_label(seeded: Session) -> None:
    from control_centre.models import Tenant
    from control_centre.tenant_data import SettingsError, change
    from govhub_shared.auth.testing import user

    seeded.add(Tenant(id="dept-real", name_en="R", name_fr="R", synthetic=False, created_by="t"))
    seeded.add(TenantSettings(tenant="dept-real", residency="ca-only", retention_days=730,
                              updated_by="t"))  # fmt: skip
    seeded.commit()
    admin = user("ta", tenant_admin=["dept-real"])
    with pytest.raises(SettingsError, match="synthetic-label"):
        change(seeded, admin, "dept-real", residency="unrestricted-synthetic", retention_days=730)


def test_every_change_is_in_the_tenants_access_log(ui_rls: TestClient, seeded: Session) -> None:
    sign_in(ui_rls, "demo-tenant-admin-01")
    _change(ui_rls, PERMITS, residency="ca-protected-b", days="400")
    _change(ui_rls, PERMITS, residency="ca-protected-b", days="400")  # no change: no record
    tenancy.bind(seeded, tenancy.ALL_TENANTS)
    (record,) = accesslog.records(seeded, ACCESS_LOG, PERMITS)
    assert record["action"] == "settings.change" and record["service"] == "control-centre"
    assert record["actor"] == {"id": "demo-tenant-admin-01", "kind": "user",
                               "tenant-roles": ["tenant-admin"]}  # fmt: skip
    assert record["target"] == {
        "before": {"residency": "unrestricted-synthetic", "retention_days": 730},
        "after": {"residency": "ca-protected-b", "retention_days": 400},
    }
    assert accesslog.verify(seeded, ACCESS_LOG, PERMITS).ok
    assert accesslog.records(seeded, ACCESS_LOG, BENEFITS) == []


# --- row-level security through the app role ------------------------------------------


def test_every_tenant_table_has_row_level_security(cc_engine: Engine) -> None:
    with cc_engine.connect() as conn:
        with_tenant = set(conn.scalars(text(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = 'tenant'")))  # fmt: skip
    assert with_tenant == set(TENANT_TABLES)
    for table in TENANT_TABLES:
        assert rls_enabled(cc_engine, table) == (True, False), table
    with cc_engine.connect() as conn:  # the tenants list itself stays platform-wide
        assert conn.scalar(text("SELECT relrowsecurity FROM pg_class "
                                "WHERE relname = 'tenants'")) is False  # fmt: skip


def test_settings_rows_are_isolated_in_the_database(
    ui_rls: TestClient, cc_engine: Engine, app_engine: Engine
) -> None:
    sign_in(ui_rls, "demo-tenant-admin-01")
    _change(ui_rls, PERMITS)
    sign_in(ui_rls, "demo-tenant-admin-02")
    _change(ui_rls, BENEFITS)
    for table in ("tenant_settings", "access_log"):  # grants: test_breakglass.py
        owner = owner_tenants(cc_engine, table)
        assert {PERMITS, BENEFITS} <= set(owner), table
        with unbound_session(app_engine) as s:
            assert s.scalar(text(f"SELECT count(*) FROM {table}")) == 0  # noqa: S608
        assert tenants_seen(app_engine, table, frozenset({PERMITS})) == {PERMITS: owner[PERMITS]}
    with session(app_engine, frozenset({PERMITS})) as s, pytest.raises(ProgrammingError,
                                                                     match="row-level"):  # fmt: skip
        s.execute(text("UPDATE tenant_settings SET tenant = :b WHERE tenant = :p"),
                  {"b": BENEFITS, "p": PERMITS})  # fmt: skip
    with session(app_engine, frozenset({PERMITS})) as s:
        hit = s.execute(text("UPDATE tenant_settings SET retention_days = 31 WHERE tenant = :b"),
                        {"b": BENEFITS})  # fmt: skip
        assert hit.rowcount == 0  # type: ignore[attr-defined]
        s.rollback()
    assert json.dumps(owner_tenants(cc_engine, "tenant_settings"))  # the owner sees all
