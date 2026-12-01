"""Impact reports honour applicability (Milestone 10): a changed check that does not apply
at a system's impact level is not in its scope, and a check assessed once per department
goes to one system per tenant. Edits are synthetic test data."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from helpers import new_version, set_statement
from test_inventory import payload, put_profiles

REPO = Path(__file__).resolve().parents[3]
CATALOGS = REPO / "data" / "catalogs"
LEVEL = {"SYS-001": "IV", "SYS-002": "III", "SYS-003": "II", "SYS-004": "I",
         "SYS-005": "III", "SYS-006": "I", "SYS-007": "II"}  # fmt: skip


def _seed(client: TestClient, catalog: str, edits: list[str]) -> dict[str, Any]:
    for lang in ("en", "fr"):
        doc = json.loads((CATALOGS / f"{catalog}.{lang}.json").read_text("utf-8"))
        assert client.post("/catalogs", json=doc).status_code == 201
    base = json.loads((CATALOGS / f"{catalog}.en.json").read_text("utf-8"))
    put_profiles(client)
    inventory = payload()
    for system in inventory["systems"]:  # every demo system is also scoped to this framework
        system["profiles"] = [*system["profiles"], f"{catalog}-all"]
    assert client.put("/inventory", json=inventory).status_code == 201
    nxt = copy.deepcopy(base)
    for cid in edits:
        set_statement(nxt, cid, f"Synthetic test edit of {cid}: it must now be done.")
    version = base["catalog"]["metadata"]["version"]
    major, minor, _ = version.split(".")
    to = f"{major}.{int(minor) + 1}.0"
    assert client.post("/catalogs", json=new_version(nxt, to)).status_code == 201
    resp = client.post("/impact-reports", json={
        "catalog": catalog, "catalog_change": {"from": version, "to": to},
        "as_of": "2026-12-01"})  # fmt: skip
    assert resp.status_code == 200, resp.json()
    body: dict[str, Any] = resp.json()
    return body


def test_checks_are_scoped_by_impact_level(client: TestClient) -> None:
    body = _seed(client, "aia", ["AIA-C-PEER-II", "AIA-C-PEER-IV", "AIA-C-HUMAN-III"])
    got = {s["system_id"]: s["controls"] for s in body["systems"]}
    for system, controls in got.items():
        level = LEVEL[system]
        expected = {"IV": ["AIA-C-HUMAN-III", "AIA-C-PEER-IV"],
                    "III": ["AIA-C-HUMAN-III", "AIA-C-PEER-II"],
                    "II": ["AIA-C-PEER-II"]}[level]  # fmt: skip
        assert controls == expected, system
    assert {s for s, lv in LEVEL.items() if lv != "I"} == set(got)
    level_one = {e["system_id"]: e for e in body["excluded_systems"]}
    for system in ("SYS-004", "SYS-006"):
        assert level_one[system]["code"] == "not-applicable-level"
        assert "impact level I" in level_one[system]["text"]["en"]
        assert "niveau d'incidence I" in level_one[system]["text"]["fr"]
    sys2 = next(s for s in body["systems"] if s["system_id"] == "SYS-002")
    assert sys2["not_applicable"] == ["AIA-C-PEER-IV"]


def test_a_department_level_check_is_assessed_once_per_tenant(client: TestClient) -> None:
    body = _seed(client, "psd", ["PSD-GOV-01"])
    owners = {s["tenant"]: s["system_id"] for s in body["systems"]}
    assert owners == {  # the first system of each tenant (retired SYS-008 is excluded)
        "agency-sample-benefits": "SYS-001",
        "office-fictional-permits": "SYS-002",
        "dept-example-services": "SYS-003",
    }
    for s in body["systems"]:
        assert s["controls"] == ["PSD-GOV-01"]
    excluded = {e["system_id"]: e for e in body["excluded_systems"]}
    for system in ("SYS-004", "SYS-005", "SYS-006", "SYS-007"):
        assert excluded[system]["code"] == "assessed-once-per-tenant", system
