"""The live ServiceNow demo's presenter (Milestone 12): an impact report asked for as
"Pat Presenter (fictional)" shows the DEMO systems, and only them; the other fictional
reviewer does not see them. The DEMO systems come from the same import files an admin
loads (integrations/servicenow/demo/)."""

from __future__ import annotations

import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from test_impact import REQUEST, seed
from test_inventory import payload

from govhub_shared.auth.mint import demo_user
from govhub_shared.auth.testing import headers

REPO = Path(__file__).resolve().parents[3]
FILES = REPO / "integrations/servicenow/demo"
USERS = REPO / "data/demo/users.toml"
# install_status codes of cmdb_ci_business_app, from the connector's mapping.
LIFECYCLE = {
    code: entry["lifecycle"]
    for code, entry in tomllib.loads(
        (REPO / "data/config/servicenow-mapping.toml").read_text("utf-8")
    )["inventory"]["lifecycle_profiles"]["cmdb_ci_business_app"].items()
}


def _rows(name: str) -> list[dict[str, str]]:
    root = ET.parse(FILES / name).getroot()  # noqa: S314 - our own generated file
    return [{c.tag: c.text or "" for c in record} for record in root]


def demo_systems() -> list[dict[str, Any]]:
    groups = {g["sys_id"]: g["name"] for g in _rows("1-groups.xml")}
    return [
        {
            "system_id": a["correlation_id"], "name": a["name"],
            "tenant": groups[a["managed_by_group"]], "department": "DEMO (fictional)",
            "owner": "DEMO owner (fictional)", "owner_email": None,
            "impact_level": int(a["u_aia_impact_level"]) if a["u_aia_impact_level"] else None,
            "lifecycle": LIFECYCLE.get(a["install_status"], "unknown"),
            "profiles": a["u_govhub_profiles"].split(";"), "notes": None, "data_gaps": [],
        }
        for a in _rows("4-ai-systems.xml")
    ]  # fmt: skip


def _report(client: TestClient, person: str) -> dict[str, Any]:
    who = demo_user(USERS, person)
    resp = client.post("/impact-reports", json=REQUEST, headers=headers(who, "rulebook"))
    assert resp.status_code == 200, resp.text
    data: dict[str, Any] = resp.json()
    return data


def test_pat_sees_the_demo_systems_and_only_them(client: TestClient) -> None:
    seed(client)
    inventory = payload()
    inventory["systems"] += demo_systems()
    assert client.put("/inventory", json=inventory).status_code == 201
    pat = _report(client, "demo-presenter-01")
    shown = {s["system_id"] for s in pat["systems"]}
    assert shown == {f"DEMO-SYS-{n:03d}" for n in range(1, 11)} - {"DEMO-SYS-008"}  # retired
    assert {s["tenant"] for s in pat["systems"]} == {
        "demo-agency-fictional-benefits", "demo-dept-example-services",
        "demo-office-fictional-permits"}  # fmt: skip
    assert {e["system_id"] for e in pat["excluded_systems"]} == {"DEMO-SYS-008"}
    riley = _report(client, "demo-reviewer-01")  # reviewer of the original fictional tenants
    assert riley["systems"] and not any(s["system_id"].startswith("DEMO-")
                                        for s in riley["systems"])  # fmt: skip
