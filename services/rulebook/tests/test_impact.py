"""Impact reports on the synthetic demo data (Directive on Example Widgets)."""

from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from helpers import control, new_version, set_label, set_statement
from test_inventory import payload, put_profiles

from rulebook import explain
from rulebook.impact import load_due_dates

REPO = Path(__file__).resolve().parents[3]
DEMO = REPO / "data" / "demo"
SOURCE = {"instrument": "example-widgets", "from": "2023-01-01", "to": "2025-01-01"}
REQUEST: dict[str, Any] = {
    "catalog": "example-widgets",
    "catalog_version": "1.0.0",
    "source": SOURCE,
    "as_of": "2026-12-01",
}


def _json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def seed(client: TestClient) -> None:
    for path in sorted((DEMO / "sources").glob("example-widgets.*.json")):
        if not path.name.endswith(".meta.json"):
            assert client.post("/sources", json=_json(path)).status_code == 201
    for lang in ("en", "fr"):
        resp = client.post(
            "/catalogs", json=_json(DEMO / "catalogs" / f"example-widgets.{lang}.json")
        )
        assert resp.status_code == 201
    put_profiles(client)
    assert client.put("/inventory", json=payload()).status_code == 201


def report(client: TestClient, **overrides: Any) -> dict[str, Any]:
    resp = client.post("/impact-reports", json={**REQUEST, **overrides})
    assert resp.status_code == 200, resp.json()
    data: dict[str, Any] = resp.json()
    return data


def test_source_change_report(client: TestClient) -> None:
    seed(client)
    body = report(client)

    affected = {c["id"]: c for c in body["affected_controls"]}
    assert sorted(affected) == ["WID-6.1.2", "WID-6.2.1", "WID-6.3.1", "WID-6.3.2", "WID-6.4.2"]
    assert [r["code"] for r in affected["WID-6.3.1"]["reasons"]] == ["clause-split"]
    assert [r["code"] for r in affected["WID-6.3.2"]["reasons"]] == ["clause-removed"]
    split = affected["WID-6.3.1"]["reasons"][0]
    assert split["params"] == {"old": "6.3.1", "into": ["6.4.1", "6.4.2"]}
    assert split["text"] == {
        "en": "Clause 6.3.1 split into 6.4.1 and 6.4.2",
        "fr": "Disposition 6.3.1 scindée en 6.4.1 et 6.4.2",
    }
    assert split["detail"] == split["text"]["en"]
    assert affected["WID-6.2.1"]["obligation_change"] is True
    assert affected["WID-6.2.1"]["reasons"][0]["flags"] == ["renumbered", "obligation-change"]
    assert [c for c in affected if affected[c]["obligation_change"]] == ["WID-6.2.1"]

    ranked = [(s["system_id"], s["impact_level"], s["findings_to_review"]) for s in body["systems"]]
    assert ranked == [
        ("SYS-001", "IV", 5),
        ("SYS-002", "III", 5),
        ("SYS-005", "III", 2),
        ("SYS-003", "II", 3),
        ("SYS-007", "II", 2),
        ("SYS-004", "I", 3),
    ]
    assert body["summary"]["findings_to_review"] == 20
    assert body["summary"]["findings_by_impact_level"] == {"IV": 5, "III": 7, "II": 5, "I": 3}
    excluded = {e["system_id"]: (e["code"], e["reason"]) for e in body["excluded_systems"]}
    assert excluded == {
        "SYS-006": (
            "no-profile",
            "No profile of this system selects controls from example-widgets",
        ),
        "SYS-008": ("lifecycle-retired", "System retired"),
    }

    maintenance = {(m["code"], m["clause"]) for m in body["maintenance"]}
    assert maintenance == {
        ("update-reference", "6.2.2"),
        ("update-reference", "6.2.3"),
        ("update-reference", "6.4.1"),
        ("update-reference", "6.5.1"),
        ("update-reference", "6.5.2"),
        ("update-reference", "6.5.3"),
        ("unmapped-added", "6.2.1"),
        ("unmapped-added", "6.2.2"),
    }
    trigger = body["triggers"]["source"]
    assert trigger["threshold"] == 0.6 and "Hungarian" in trigger["method"]
    assert trigger["language_divergences"] == 0


def test_tasks(client: TestClient) -> None:
    seed(client)
    tasks = {t["system_id"]: t for t in report(client)["tasks"]}
    assert list(tasks) == ["SYS-001", "SYS-002", "SYS-005", "SYS-003", "SYS-007", "SYS-004"]
    top = tasks["SYS-001"]
    assert top["table"] == "sc_task" and top["type"] == "reassessment"
    assert top["priority"] == 1
    assert top["assigned_to"] == "benefits.owner@example.invalid"
    assert top["assignment_group"] == "agency-sample-benefits"
    assert top["due_date"] == "2026-12-31"  # as_of + 30 days (PLACEHOLDER, level IV)
    assert top["due_date_basis_text"] == {
        "en": "PLACEHOLDER: impact level IV = 30 days (default)",
        "fr": "PLACEHOLDER : niveau d'incidence IV = 30 jours (valeur par défaut)",
    }
    # ServiceNow text carries both languages: English first, then French.
    assert top["short_description"] == (
        "Reassess 5 control(s) for Sample Benefits Triage Assistant (fictional) / "
        "Réévaluer 5 contrôle(s) pour Sample Benefits Triage Assistant (fictional)"
    )
    en, fr = top["description"].split("\n\n")
    assert en.startswith("Rule change: example-widgets 2023-01-01 → 2025-01-01.")
    assert "[OBLIGATION CHANGE]" in en and "Clause 6.2.1 changed and became 6.3.1" in en
    assert fr.startswith("Changement de règle : example-widgets 2023-01-01 → 2025-01-01.")
    assert "[OBLIGATION MODIFIÉE]" in fr and "similarité 0,89" in fr
    cal = next(c for c in top["controls"] if c["id"] == "WID-6.2.1")
    assert cal["evidence_requested"] == "Calibration dates within the last 12 months"
    # Tenant override: office-fictional-permits level III = 30 days instead of 45.
    assert tasks["SYS-002"]["due_date"] == "2026-12-31"
    assert "override for office-fictional-permits" in tasks["SYS-002"]["due_date_basis"]
    assert tasks["SYS-005"]["due_date"] == "2027-01-15"  # default level III = 45 days
    assert tasks["SYS-004"]["priority"] == 4


def test_report_is_deterministic_and_tenant_filter(client: TestClient) -> None:
    seed(client)
    first, second = report(client), report(client)
    assert first == second
    assert len(first["report_id"]) == 16
    later = report(client, as_of="2027-01-01")
    assert later["report_id"] != first["report_id"]
    only = report(client, tenant="office-fictional-permits")
    assert [s["system_id"] for s in only["systems"]] == ["SYS-002", "SYS-007"]


def test_french_tasks_use_french_text(client: TestClient) -> None:
    seed(client)
    body = report(client, lang="fr")
    cal = next(c for c in body["tasks"][0]["controls"] if c["id"] == "WID-6.2.1")
    assert cal["statement"] == "Les widgets sont étalonnés au moins une fois par année."
    assert [s["system_id"] for s in body["systems"]][:2] == ["SYS-001", "SYS-002"]


def _english_fragments() -> set[str]:
    """Literal pieces of the English templates (outside the placeholders)."""
    pieces = set()
    for template in explain.templates("en").values():
        for piece in re.split(r"\{[^}]*\}", template):
            piece = piece.strip(" .:;,()")
            if len(piece) >= 8:
                pieces.add(piece)
    return pieces


def _fr_strings(value: Any) -> list[str]:
    """Every string a French consumer reads: detail/reason fields and the "fr" texts."""
    out: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("detail", "reason", "fr") and isinstance(item, str):
                out.append(item)
            elif key not in ("en", "short_description", "description", "due_date_basis"):
                out += _fr_strings(item)
    elif isinstance(value, list):
        for item in value:
            out += _fr_strings(item)
    return out


def test_report_id_is_language_neutral(client: TestClient) -> None:
    """One report, one ID in both languages: it still matches tasks and findings."""
    seed(client)
    en, fr = report(client, lang="en"), report(client, lang="fr")
    assert en["report_id"] == fr["report_id"]
    assert [t["task_id"] for t in en["tasks"]] == [t["task_id"] for t in fr["tasks"]]
    assert [t["description"] for t in en["tasks"]] == [t["description"] for t in fr["tasks"]]
    neutral = [
        [{k: r[k] for k in ("code", "params", "flags")} for r in c["reasons"]]
        for c in en["affected_controls"]
    ]
    assert neutral == [
        [{k: r[k] for k in ("code", "params", "flags")} for r in c["reasons"]]
        for c in fr["affected_controls"]
    ]
    assert en["inputs"]["lang"] == "en" and fr["inputs"]["lang"] == "fr"


def test_french_report_has_no_english_generated_text(client: TestClient) -> None:
    seed(client)
    body = report(client, lang="fr")
    texts = _fr_strings(body)
    assert texts, "expected generated French text"
    fragments = _english_fragments()
    leaks = sorted({f for f in fragments for t in texts if f in t})
    assert leaks == [], leaks
    assert any("Disposition 6.2.1 modifiée et devenue 6.3.1" in t for t in texts)


def test_explanation_templates_have_the_same_keys() -> None:
    assert explain.check_parity() == []


def test_catalog_change_trigger(client: TestClient) -> None:
    """Controls edited directly, with no source change. Edits are synthetic test data."""
    seed(client)
    nxt = copy.deepcopy(_json(DEMO / "catalogs" / "example-widgets.en.json"))
    set_statement(nxt, "WID-6.2.2", "A qualified technician must review calibration results.")
    set_statement(
        nxt, "WID-6.4.1", "Clients are told, in writing, when a widget processes their request."
    )
    assert client.post("/catalogs", json=new_version(nxt, "1.1.0")).status_code == 201
    body = report(
        client,
        source=None,
        catalog_version=None,
        catalog_change={"from": "1.0.0", "to": "1.1.0"},
    )
    affected = {c["id"]: c for c in body["affected_controls"]}
    assert sorted(affected) == ["WID-6.2.2", "WID-6.4.1"]
    reason = affected["WID-6.2.2"]["reasons"][0]
    assert reason["code"] == "control-changed"
    assert reason["text"]["fr"] == ("Contrôle modifié entre les versions 1.0.0 et 1.1.0 : énoncé")
    assert reason["text"]["en"] == "Control changed between versions 1.0.0 and 1.1.0: statement"
    assert affected["WID-6.2.2"]["obligation_change"] is True
    assert affected["WID-6.4.1"]["obligation_change"] is False
    assert "source" not in body["triggers"]
    assert body["inputs"]["catalog_version"] == "1.1.0"
    ranked = [(s["system_id"], s["findings_to_review"]) for s in body["systems"]]
    assert ranked == [
        ("SYS-001", 2),
        ("SYS-002", 2),
        ("SYS-005", 1),
        ("SYS-003", 1),
        ("SYS-007", 1),
        ("SYS-004", 1),
    ]


def test_catalog_change_bookkeeping_and_typography_are_not_reassessed(
    client: TestClient,
) -> None:
    """Renumbering (label, links), provenance props and typography alone never trigger
    re-review; a change of the coded obligation does, flagged as an obligation change."""
    seed(client)
    nxt = copy.deepcopy(_json(DEMO / "catalogs" / "example-widgets.en.json"))
    set_label(nxt, "WID-6.2.2", "6.3.2")
    for link in control(nxt, "WID-6.2.2").get("links", []):
        link["href"] = link["href"].replace("6.2.2", "6.3.2")
    ns = "https://egcsgroup.com/ns/oscal"
    control(nxt, "WID-6.2.3")["props"].append({"name": "approved-by", "ns": ns, "value": "x"})
    stmt = next(p for p in control(nxt, "WID-6.4.1")["parts"] if p["name"] == "statement")
    set_statement(nxt, "WID-6.4.1", stmt["prose"].replace("'", "\u2019") + "  ")
    for prop in control(nxt, "WID-6.2.1")["props"]:
        if prop["name"] == "obligation":
            before = prop["value"]
            prop["value"] = "must" if before != "must" else "should"
    assert client.post("/catalogs", json=new_version(nxt, "1.1.0")).status_code == 201
    body = report(
        client, source=None, catalog_version=None, catalog_change={"from": "1.0.0", "to": "1.1.0"}
    )
    affected = {c["id"]: c for c in body["affected_controls"]}
    assert sorted(affected) == ["WID-6.2.1"]
    assert affected["WID-6.2.1"]["obligation_change"] is True
    assert affected["WID-6.2.1"]["reasons"][0]["text"]["fr"].endswith(": obligation")
    trigger = body["triggers"]["catalog"]
    assert trigger["not_reassessed"] == ["WID-6.2.2", "WID-6.2.3", "WID-6.4.1"]
    assert trigger["summary"]["obligation-change"] == 1


def test_both_triggers_merge_reasons(client: TestClient) -> None:
    seed(client)
    nxt = copy.deepcopy(_json(DEMO / "catalogs" / "example-widgets.en.json"))
    set_statement(nxt, "WID-6.2.1", "Widgets are calibrated at least twice a year.")
    client.post("/catalogs", json=new_version(nxt, "1.1.0"))
    body = report(client, catalog_version=None, catalog_change={"from": "1.0.0", "to": "1.1.0"})
    kinds = [
        r["code"]
        for r in next(c for c in body["affected_controls"] if c["id"] == "WID-6.2.1")["reasons"]
    ]
    assert kinds == ["clause-changed-renumbered", "control-changed"]


def test_retired_control_is_reported(client: TestClient) -> None:
    seed(client)
    client.post("/catalogs/example-widgets/versions/1.0.0/retire-control/WID-6.3.2")
    body = report(
        client, source=None, catalog_version=None, catalog_change={"from": "1.0.0", "to": "1.1.0"}
    )
    assert body["affected_controls"] == []
    (item,) = body["maintenance"]
    assert item["code"] == "control-retired" and item["control"] == "WID-6.3.2"
    assert item["systems"] == ["SYS-001", "SYS-002", "SYS-003", "SYS-004"]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"source": None}, "give a source change"),
        ({"catalog_version": None}, "catalog_version is required"),
        ({"catalog_change": {"from": "1.0.0", "to": "1.1.0"}}, "must equal catalog_change.to"),
        ({"source": {**SOURCE, "instrument": "dadm"}}, "is linked to 'example-widgets'"),
        (
            {"source": {**SOURCE, "from": "2025-01-01", "to": "2030-01-01"}},
            "must start or end there",
        ),
    ],
)
def test_bad_requests(client: TestClient, overrides: dict[str, Any], message: str) -> None:
    seed(client)
    resp = client.post("/impact-reports", json={**REQUEST, **overrides})
    assert resp.status_code == 422
    assert message in json.dumps(resp.json())


def test_due_date_config_is_marked_placeholder() -> None:
    policy = load_due_dates(REPO / "data" / "config" / "due-dates.toml")
    assert {status for _, status in policy.default.values()} == {"PLACEHOLDER"}
    assert {d for d, _ in policy.default.values()} == {30, 45, 60, 90}


def test_due_date_config_validation(tmp_path: Path) -> None:
    bad = tmp_path / "due.toml"
    bad.write_text('[default]\nlevel_4 = { days = 30, status = "PLACEHOLDER" }\n', "utf-8")
    with pytest.raises(ValueError, match="missing level"):
        load_due_dates(bad)


def test_tenant_override_applies_only_to_that_tenant(client: TestClient) -> None:
    """The fictional override (office-fictional-permits, level III = 30 days) must not leak:
    same-level systems elsewhere keep the default 45 days, and the overriding tenant keeps
    the defaults for every other level."""
    seed(client)
    tasks = report(client)["tasks"]
    level_iii = {t["system_id"]: t for t in tasks if t["impact_level"] == "III"}
    assert set(level_iii) == {"SYS-002", "SYS-005"}  # both level III, different tenants
    overridden = level_iii["SYS-002"]  # office-fictional-permits
    default = level_iii["SYS-005"]  # agency-sample-benefits
    assert overridden["assignment_group"] == "office-fictional-permits"
    assert overridden["due_date"] == "2026-12-31"  # 30 days
    assert default["assignment_group"] == "agency-sample-benefits"
    assert default["due_date"] == "2027-01-15"  # 45 days
    assert "override" not in default["due_date_basis"]
    # Same tenant, other level (SYS-007 is level II in office-fictional-permits): default.
    (sys7,) = [t for t in tasks if t["system_id"] == "SYS-007"]
    assert sys7["due_date"] == "2027-01-30"  # 60 days
    assert sys7["due_date_basis_text"]["en"] == "PLACEHOLDER: impact level II = 60 days (default)"
    # Only one task in the whole report uses the override.
    assert [t["system_id"] for t in tasks if "override" in t["due_date_basis"]] == ["SYS-002"]


def test_due_date_policy_lookup() -> None:
    policy = load_due_dates(REPO / "data" / "config" / "due-dates.toml")
    as_of = date(2026, 12, 1)
    for level, days in ((4, 30), (3, 45), (2, 60), (1, 90)):
        due, bases = policy.due("some-other-tenant", level, as_of)
        basis = bases["en"]
        assert (due - as_of).days == days
        assert basis.endswith("(default)")
    for level, days in ((4, 30), (3, 30), (2, 60), (1, 90)):
        due, _ = policy.due("office-fictional-permits", level, as_of)
        assert (due - as_of).days == days


def test_unknown_impact_level_ranks_first(client: TestClient) -> None:
    """A system pulled from ServiceNow without an impact level (data gap) ranks first and is
    treated as level IV for its due date, so it is not silently deprioritized."""
    seed(client)
    systems = payload()["systems"]
    gap = {
        **systems[1],
        "system_id": "SYS-009",
        "impact_level": None,
        "owner_email": None,
        "data_gaps": ["impact_level", "owner_email"],
    }
    resp = client.put("/inventory", json={"source": "servicenow:mock", "systems": [*systems, gap]})
    assert resp.status_code == 201, resp.json()
    body = report(client)
    first = body["systems"][0]
    assert (first["system_id"], first["impact_level"]) == ("SYS-009", "unknown")
    assert first["data_gaps"] == ["impact_level", "owner_email"]
    task = body["tasks"][0]
    assert task["priority"] == 1
    assert task["assigned_to"] is None
    assert task["due_date_basis"].startswith("Impact level unknown, treated as IV")
    assert task["due_date_basis_text"]["fr"].startswith("Niveau d'incidence inconnu")
    assert body["summary"]["findings_by_impact_level"]["unknown"] == 5
