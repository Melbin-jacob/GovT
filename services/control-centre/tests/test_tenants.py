"""control-centre's tenants: migrations, seeding, constraints, the internal endpoint."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from control_centre.models import Tenant
from control_centre.tenants import TenantFileError, seed
from govhub_shared.auth import TENANT_ADMIN
from govhub_shared.auth.testing import headers, service, user

ROOT = Path(__file__).parents[3]
DEMO = ROOT / "data/demo/tenants.toml"


FICTIONAL = ["agency-sample-benefits", "dept-example-services", "office-fictional-permits"]
LIVE_DEMO = ["demo-agency-fictional-benefits", "demo-dept-example-services",
             "demo-office-fictional-permits"]  # fmt: skip


def test_seed_demo_tenants_once(cc_db: Session) -> None:
    """Outside demo mode the demo-only DEMO groups are skipped; in demo mode they are
    registered too (the live ServiceNow demo). Idempotent either way; all synthetic."""
    assert seed(cc_db, DEMO) == FICTIONAL
    assert seed(cc_db, DEMO) == []  # idempotent
    assert seed(cc_db, DEMO, include_demo_only=True) == LIVE_DEMO
    assert seed(cc_db, DEMO, include_demo_only=True) == []
    assert all(t.synthetic for t in cc_db.query(Tenant))
    assert sorted(t.id for t in cc_db.query(Tenant)) == sorted(FICTIONAL + LIVE_DEMO)


def test_demo_tenants_match_the_fictional_inventory() -> None:
    import csv
    import tomllib
    import xml.etree.ElementTree as ET

    entries = tomllib.loads(DEMO.read_text("utf-8"))["tenants"]
    with (ROOT / "data/inventory/systems.csv").open(encoding="utf-8") as fh:
        assert {r["Tenant"] for r in csv.DictReader(fh)} == {
            t["id"] for t in entries if not t.get("demo_only")}  # fmt: skip
    # The demo-only ones are exactly the live ServiceNow demo's DEMO groups.
    groups = ET.parse(ROOT / "integrations/servicenow/demo/1-groups.xml").getroot()  # noqa: S314
    assert {t["id"] for t in entries if t.get("demo_only")} == {
        g.findtext("name") for g in groups} == set(LIVE_DEMO)  # fmt: skip
    users = tomllib.loads((ROOT / "data/demo/users.toml").read_text("utf-8"))["users"]
    (presenter,) = [u for u in users if u.get("demo_only")]
    assert sorted(presenter["reviewer"]) == LIVE_DEMO  # the presenter reviews exactly those


def test_residency_labels_are_constrained(cc_db: Session, tmp_path: Path) -> None:
    bad = tmp_path / "t.toml"
    bad.write_text('[[tenants]]\nid="x"\nname_en="X"\nname_fr="X"\nsynthetic=true\n'
                   'residency="anywhere"\n', "utf-8")  # fmt: skip
    with pytest.raises(TenantFileError, match="residency must be one of"):
        seed(cc_db, bad)
    # A real tenant can never carry the synthetic-only label (a database trigger).
    from sqlalchemy.exc import DBAPIError

    from control_centre.models import TenantSettings

    cc_db.add(Tenant(id="real", name_en="R", name_fr="R", synthetic=False, created_by="t"))
    cc_db.flush()
    cc_db.add(TenantSettings(tenant="real", residency="unrestricted-synthetic",
                             retention_days=730, updated_by="t"))  # fmt: skip
    with pytest.raises(DBAPIError, match="only a synthetic tenant"):
        cc_db.commit()
    cc_db.rollback()
    cc_db.add(TenantSettings(tenant="real", residency="ca-only", retention_days=5,
                             updated_by="t"))  # fmt: skip
    with pytest.raises(IntegrityError, match="tenant_settings_retention_range"):
        cc_db.commit()


def test_internal_tenants_is_for_hub_services_only(ui: TestClient, cc_db: Session) -> None:
    seed(cc_db, DEMO)
    assert ui.get("/internal/tenants").status_code == 401
    admin = user("u-admin", tenant_admin=["office-fictional-permits"])
    assert TENANT_ADMIN in admin.tenant_roles["office-fictional-permits"]
    refused = ui.get("/internal/tenants", headers=headers(admin, "control-centre"))
    assert refused.status_code == 403
    wrong_aud = ui.get("/internal/tenants", headers=headers(service("rulebook"), "review-desk"))
    assert wrong_aud.status_code == 401
    ok = ui.get("/internal/tenants", headers=headers(service("rulebook"), "control-centre"))
    assert ok.status_code == 200
    assert [t["id"] for t in ok.json()] == [
        "agency-sample-benefits", "dept-example-services", "office-fictional-permits",
    ]  # fmt: skip
    assert ok.json()[0]["synthetic"] is True and ok.json()[0]["name"]["fr"]
