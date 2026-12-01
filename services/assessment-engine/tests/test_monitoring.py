"""Monitoring of data, models and outputs: measures and mappings, thresholds per department
and system (versioned), results judged and kept with their threshold, monitoring checks
(missing data is never met), breaches, who may do what, and the append-only history."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from ae_support import REPO
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from assessment_engine import monitoring
from govhub_shared.auth.testing import headers, service, user

SYS = "SYS-002"  # office-fictional-permits
TENANT = "office-fictional-permits"
OTHER = "SYS-001"  # agency-sample-benefits
AS_OF = "2026-12-01"
CONFIG = monitoring.load_config(REPO / "data/config/monitoring.toml")


def as_(who: Any) -> Any:
    return headers(who, "assessment-engine")


def permits(**roles: Any) -> Any:
    return as_(user("u-permits", **{r: [TENANT] for r in roles}))


def record(api: TestClient, system: str, results: list[dict[str, Any]], who: Any = None) -> Any:
    return api.post(f"/systems/{system}/measurements", json={"results": results}, headers=who)


def result(measure: str, value: float, observed: str = "2026-11-20") -> dict[str, Any]:
    return {"measure": measure, "value": value, "observed_at": observed}


def checks(api: TestClient, system: str = SYS, as_of: str = AS_OF) -> dict[str, dict[str, Any]]:
    body = api.get(f"/systems/{system}/monitoring", params={"as_of": as_of}).json()
    return {c["control_id"]: c for c in body["checks"]}


# --- configuration ---------------------------------------------------------------------


def _control_ids(path: Path) -> set[str]:
    doc = json.loads(path.read_text("utf-8"))
    ids: set[str] = set()
    stack = list(doc["catalog"].get("groups", []))
    while stack:
        group = stack.pop()
        stack.extend(group.get("groups", []))
        ids |= {c["id"] for c in group.get("controls", [])}
    return ids


def test_the_config_covers_five_kinds_and_maps_to_real_checks() -> None:
    assert CONFIG.status == "PLACEHOLDER"
    assert {m.kind for m in CONFIG.measures.values()} == set(monitoring.KINDS)
    catalogs = {
        "dadm-section6": _control_ids(REPO / "data/catalogs/dadm-section6.en.json"),
        "example-widgets": _control_ids(REPO / "data/demo/catalogs/example-widgets.en.json"),
    }
    for m in CONFIG.mappings:
        assert m.control in catalogs[m.catalog], m
    dadm = {m.control: m.status for m in CONFIG.mappings if m.catalog == "dadm-section6"}
    # The project owner's list; each mapping proposed, unverified until annotators confirm.
    assert dadm == dict.fromkeys(
        ["DADM-6.3.1-B", "DADM-6.3.2-A", "DADM-6.3.2-B", "DADM-6.3.4-A", "DADM-6.3.4-B"],
        "proposed-unverified",
    )
    widgets = {m.control for m in CONFIG.mappings if m.catalog == "example-widgets"}
    assert widgets == {"WID-6.5.1", "WID-6.5.2", "WID-6.5.3"}


@pytest.mark.parametrize(
    ("snippet", "message"),
    [
        ('[measures.x]\nkind = "speed"\ndirection = "min"\nthreshold = 1\nen = "a"\nfr = "b"\n',
         "kind must be"),
        ('[measures.x]\nkind = "accuracy"\ndirection = "up"\nthreshold = 1\nen = "a"\nfr = "b"\n',
         "direction must be"),
        ('[measures.x]\nkind = "accuracy"\ndirection = "max-drop"\nthreshold = 1\nen = "a"\n'
         'fr = "b"\n', "needs a baseline"),
        ('[[mapping]]\ncatalog = "c"\ncontrol = "C-1"\nmeasures = ["nope"]\n'
         'status = "proposed-unverified"\n', "unknown or no measures"),
    ],
)  # fmt: skip
def test_bad_config_is_refused(tmp_path: Path, snippet: str, message: str) -> None:
    path = tmp_path / "monitoring.toml"
    path.write_text(snippet, "utf-8")
    with pytest.raises(monitoring.MonitoringConfigError, match=message):
        monitoring.load_config(path)


def test_judging_each_direction() -> None:
    assert monitoring.judge(0.89, {"direction": "min", "threshold": 0.9}) == "breach"
    assert monitoring.judge(0.90, {"direction": "min", "threshold": 0.9}) == "within"
    assert monitoring.judge(0.06, {"direction": "max", "threshold": 0.05}) == "breach"
    drop = {"direction": "max-drop", "threshold": 0.05, "baseline": 0.92}
    assert monitoring.judge(0.86, drop) == "breach"
    assert monitoring.judge(0.88, drop) == "within"


# --- results and thresholds ------------------------------------------------------------


def test_results_are_judged_against_the_default_and_kept_with_it(engine_api: TestClient) -> None:
    resp = record(engine_api, SYS, [result("accuracy", 0.85), result("consistency", 0.99)])
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["recorded"], body["breaches"]) == (2, 1)
    accuracy = next(r for r in body["results"] if r["measure"] == "accuracy")
    assert accuracy["outcome"] == "breach"
    assert accuracy["threshold"]["scope"] == "default"
    assert accuracy["threshold"]["status"] == "PLACEHOLDER"
    assert accuracy["recorded_by"] == "test-user" and accuracy["source"] == "upload"


def test_a_threshold_change_is_a_new_version_and_old_results_keep_theirs(
    engine_api: TestClient,
) -> None:
    record(engine_api, SYS, [result("accuracy", 0.85, "2026-11-10")])
    admin = permits(tenant_admin=True)
    put = engine_api.put(f"/systems/{SYS}/monitoring/thresholds/accuracy",
                         json={"threshold": 0.8, "note": "agreed with the team"},
                         headers=admin)  # fmt: skip
    assert put.status_code == 200, put.text
    assert (put.json()["scope"], put.json()["version"], put.json()["threshold"]) == (
        "system", 1, 0.8,
    )  # fmt: skip
    again = engine_api.put(f"/systems/{SYS}/monitoring/thresholds/accuracy",
                           json={"threshold": 0.82}, headers=admin)  # fmt: skip
    assert again.json()["version"] == 2
    record(engine_api, SYS, [result("accuracy", 0.85, "2026-11-20")])
    history = engine_api.get(f"/systems/{SYS}/monitoring/history",
                             params={"measure": "accuracy"}).json()["results"]  # fmt: skip
    newest, oldest = history[0], history[-1]
    assert (newest["outcome"], newest["threshold"]["version"]) == ("within", 2)
    assert (oldest["outcome"], oldest["threshold"]["scope"]) == ("breach", "default")
    log = engine_api.get("/access-log", params={"tenant": TENANT}).json()
    actions = [r["action"] for r in log["records"]]
    assert actions.count("monitoring.threshold") == 2


def test_a_department_threshold_applies_to_its_systems(engine_api: TestClient) -> None:
    admin = permits(tenant_admin=True)
    resp = engine_api.put(f"/monitoring/tenants/{TENANT}/thresholds/fairness-gap",
                          json={"threshold": 0.02}, headers=admin)  # fmt: skip
    assert resp.status_code == 200, resp.text
    assert resp.json()["scope"] == "tenant"
    body = record(engine_api, SYS, [result("fairness-gap", 0.03)]).json()
    assert body["results"][0]["outcome"] == "breach"  # 0.03 > 0.02 (default 0.05 would pass)
    # Another department's system keeps the default.
    other = record(engine_api, OTHER, [result("fairness-gap", 0.03)]).json()
    assert other["results"][0]["outcome"] == "within"


def test_who_may_set_thresholds_and_record_results(engine_api: TestClient) -> None:
    body = {"threshold": 0.5}
    path = f"/systems/{SYS}/monitoring/thresholds/accuracy"
    assert engine_api.put(path, json=body, headers=permits(reviewer=True)).status_code == 403
    assert engine_api.put(path, json=body, headers=permits(system_owner=True)).status_code == 403
    other_admin = as_(user("u-x", tenant_admin=["agency-sample-benefits"]))
    assert engine_api.put(path, json=body, headers=other_admin).status_code == 404
    tenant_path = f"/monitoring/tenants/{TENANT}/thresholds/accuracy"
    assert engine_api.put(tenant_path, json=body, headers=other_admin).status_code == 404
    entry = [result("accuracy", 0.95)]
    assert record(engine_api, SYS, entry, permits(system_owner=True)).status_code == 201
    assert record(engine_api, SYS, entry, permits(reviewer=True)).status_code == 403
    assert record(engine_api, SYS, entry, permits(tenant_admin=True)).status_code == 403
    connector = as_(service("connector-hub", all_tenants=True))
    assert record(engine_api, SYS, entry, connector).status_code == 201
    desk = as_(service("review-desk", all_tenants=True))
    assert record(engine_api, SYS, entry, desk).status_code == 403
    # Reading: the department's roles; another department's system is "not found".
    assert engine_api.get(f"/systems/{OTHER}/monitoring", params={"as_of": AS_OF},
                          headers=permits(reviewer=True)).status_code == 404  # fmt: skip


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (result("speed", 1.0), "unknown measure"),
        ({"measure": "accuracy", "value": "high", "observed_at": "2026-11-01"}, "finite number"),
        (result("accuracy", 0.9, "2099-01-01"), "in the future"),
        ({"measure": "accuracy", "value": 0.9, "observed_at": "last week"}, "ISO date"),
    ],
)
def test_bad_results_are_refused(engine_api: TestClient, entry: dict[str, Any],
                                 message: str) -> None:  # fmt: skip
    resp = record(engine_api, SYS, [entry])
    assert resp.status_code == 422 and message in resp.text


def test_csv_upload(engine_api: TestClient) -> None:
    data = b"measure,value,observed_at,model_version\naccuracy,0.95,2026-11-20,v3\n" \
           b"harmful-output-rate,0.02,2026-11-20,v3\n"  # fmt: skip
    resp = engine_api.post(f"/systems/{SYS}/measurements/csv",
                           files={"file": ("m.csv", data, "text/csv")})  # fmt: skip
    assert resp.status_code == 201, resp.text
    assert (resp.json()["recorded"], resp.json()["breaches"]) == (2, 1)
    assert {r["model_version"] for r in resp.json()["results"]} == {"v3"}
    assert {r["source"] for r in resp.json()["results"]} == {"upload:csv"}


# --- monitoring checks and breaches ----------------------------------------------------


def test_missing_data_is_never_met(engine_api: TestClient) -> None:
    found = checks(engine_api)
    assert found["WID-6.5.1"]["verdict"] == "unable-to-determine"
    assert found["WID-6.5.1"]["reason"] == "no-recent-result"
    record(engine_api, SYS, [result("accuracy", 0.95), result("consistency", 0.99)])
    found = checks(engine_api)  # accuracy-drop still missing
    assert found["WID-6.5.1"]["verdict"] == "unable-to-determine"
    record(engine_api, SYS, [result("accuracy-drop", 0.91)])  # a drop of 0.01 from 0.92
    found = checks(engine_api)
    assert found["WID-6.5.1"]["verdict"] == "met"
    assert found["DADM-6.3.1-B"]["mapping_status"] == "proposed-unverified"
    # An old result is not recent: unable to determine again a year later.
    assert checks(engine_api, as_of="2027-12-01")["WID-6.5.1"]["verdict"] == "unable-to-determine"


def test_a_breach_makes_the_check_not_met_and_is_listed(engine_api: TestClient) -> None:
    record(engine_api, SYS, [result("harmful-output-rate", 0.03), result("accuracy", 0.95)])
    found = checks(engine_api)
    assert found["WID-6.5.3"]["verdict"] == "not-met"
    assert found["WID-6.5.3"]["measures"][0]["outcome"] == "breach"
    assert found["DADM-6.3.2-B"]["verdict"] == "not-met"
    body = engine_api.get("/monitoring/breaches", params={"as_of": AS_OF}).json()
    hits = {(b["system_id"], b["control_id"]): b["measures"] for b in body["breaches"]}
    assert hits[(SYS, "WID-6.5.3")] == ["harmful-output-rate"]
    assert (SYS, "WID-6.5.1") not in hits  # accuracy within; missing data is not a breach
    only = engine_api.get("/monitoring/breaches",
                          params={"as_of": AS_OF, "catalog": "example-widgets"}).json()  # fmt: skip
    assert {b["catalog"] for b in only["breaches"]} == {"example-widgets"}
    # A newer result within the threshold clears it.
    record(engine_api, SYS, [result("harmful-output-rate", 0.005, "2026-11-25")])
    assert checks(engine_api)["WID-6.5.3"]["verdict"] == "met"


def test_breaches_are_for_the_callers_tenants_only(engine_api: TestClient) -> None:
    record(engine_api, OTHER, [result("harmful-output-rate", 0.5)])
    reviewer = permits(reviewer=True)
    body = engine_api.get("/monitoring/breaches", params={"as_of": AS_OF}, headers=reviewer)
    assert body.status_code == 200 and body.json()["breaches"] == []
    owner = engine_api.get("/monitoring/breaches", params={"as_of": AS_OF},
                           headers=permits(system_owner=True))  # fmt: skip
    assert owner.status_code == 403


def test_the_engine_judges_monitoring_checks_from_results(engine_api: TestClient) -> None:
    record(engine_api, SYS, [result("harmful-output-rate", 0.03)])
    resp = engine_api.post("/assessments", json={
        "system_id": SYS, "catalog": "example-widgets", "catalog_version": "1.0.0",
        "control_ids": ["WID-6.5.3", "WID-6.5.2"], "as_of": AS_OF,
    })  # fmt: skip
    assert resp.status_code == 201, resp.text
    by_id = {a["control_id"]: a for a in resp.json()["assessments"]}
    assert by_id["WID-6.5.3"]["method"] == "monitoring"
    assert (by_id["WID-6.5.3"]["verdict"], by_id["WID-6.5.3"]["confidence"]) == ("not-met", 1.0)
    assert (by_id["WID-6.5.2"]["verdict"], by_id["WID-6.5.2"]["confidence"]) == (
        "unable-to-determine", None,
    )  # fmt: skip


def test_measurement_recorders_count_as_fact_writers(engine_api: TestClient) -> None:
    record(engine_api, SYS, [result("accuracy", 0.95)], as_(user("u-owner", system_owner=[TENANT])))
    desk = as_(service("review-desk", all_tenants=True))
    body = engine_api.get(f"/systems/{SYS}/provenance", headers=desk).json()
    assert "u-owner" in body["fact_writers"]


def test_history_is_append_only(engine_api: TestClient, ae_engine: Engine) -> None:
    record(engine_api, SYS, [result("accuracy", 0.95)])
    engine_api.put(f"/systems/{SYS}/monitoring/thresholds/accuracy", json={"threshold": 0.5})
    for statement in ("UPDATE monitoring_results SET value = 1",
                      "DELETE FROM monitoring_results",
                      "UPDATE monitoring_thresholds SET threshold = 0",
                      "DELETE FROM monitoring_thresholds"):  # fmt: skip
        with pytest.raises(DBAPIError, match="append-only"), ae_engine.begin() as conn:
            conn.execute(text(statement))


def test_latest_ignores_results_after_the_as_of_date(engine_api: TestClient) -> None:
    record(engine_api, SYS, [result("accuracy", 0.80, "2026-11-01"),
                             result("accuracy", 0.95, "2026-11-30")])  # fmt: skip
    found = checks(engine_api, as_of="2026-11-15")
    assert next(m for m in found["DADM-6.3.1-B"]["measures"]
                if m["measure"] == "accuracy")["value"] == 0.80  # fmt: skip
    assert date.fromisoformat(AS_OF)  # the default as-of used above
