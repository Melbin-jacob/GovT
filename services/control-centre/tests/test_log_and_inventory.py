"""Screens 4 (decision log) and 5 (inventory)."""

from __future__ import annotations

import re

import httpx
import pytest
from cc_support import LEGACY_CLOSURE, LOG_TENANTS, FakeHub, fixture, stub_inventory, stub_log
from fastapi.testclient import TestClient

from control_centre.screens.log import checkpoint_state


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_log_lists_records_newest_first_with_checkpoints(
    ui: TestClient, hub: FakeHub, lang: str
) -> None:
    stub_log(hub)
    html = ui.get(f"/{lang}/decision-log").text
    seqs = [int(s) for s in re.findall(r'<th scope="row" class="num">(\d+)</th>', html)]
    assert seqs == [5, 4, 3, 2, 1]
    assert 'data-source="file" data-state="in-step"' in html
    assert 'data-source="servicenow" data-state="in-step"' in html
    assert "verify-result" not in html  # verifying is a click
    assert not [r for r in hub.desk.requests if r.url.path == "/decision-log/verify"]


def test_each_responsible_group_has_its_own_log(ui: TestClient, hub: FakeHub) -> None:
    stub_log(hub)
    html = ui.get("/en/decision-log").text
    assert f'data-chain="{LOG_TENANTS[0]}"' in html  # the first chain by default
    select = html[html.index('id="log-tenant"') :].split("</select>")[0]
    assert select.count('<option value="') == len(LOG_TENANTS)
    html = ui.get(f"/en/decision-log?tenant={LOG_TENANTS[1]}").text
    assert f'data-chain="{LOG_TENANTS[1]}"' in html
    calls = [r for r in hub.desk.requests if r.url.path in (
        "/decision-log/export", "/decision-log/checkpoint-status")]  # fmt: skip
    assert {r.url.params["tenant"] for r in calls} == set(LOG_TENANTS)
    # A tenant the caller has no chain for is never requested: the first is shown.
    hub.desk.requests.clear()
    ui.get("/en/decision-log?tenant=someone-else")
    assert all(r.url.params.get("tenant") != "someone-else" for r in hub.desk.requests)


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_closed_legacy_log_is_shown_and_verified(
    ui: TestClient, hub: FakeHub, lang: str
) -> None:
    stub_log(hub)
    html = ui.get(f"/{lang}/decision-log").text
    assert LEGACY_CLOSURE["head_hash"] in html and "legacy-result" not in html
    html = ui.get(f"/{lang}/decision-log?verify=true&legacy=true&trust=file").text
    assert 'id="legacy-result" data-ok="true"' in html
    assert [r.url.path for r in hub.desk.requests].count("/decision-log/verify") == 0


def test_no_chain_yet(ui: TestClient, hub: FakeHub) -> None:
    hub.desk.on("GET", "/decision-log/chains", {"chains": [], "legacy": None})
    html = ui.get("/en/decision-log").text
    assert "None of your responsible groups has a decision log yet." in html


def test_verify_trusts_the_ticked_sources(ui: TestClient, hub: FakeHub) -> None:
    stub_log(hub)
    html = ui.get("/en/decision-log?verify=true&trust=file&trust=servicenow").text
    assert 'data-ok="true"' in html
    assert "5 records checked; 10 external checkpoints match." in html
    (call,) = [r for r in hub.desk.requests if r.url.path == "/decision-log/verify"]
    assert call.url.params.get_list("trust") == ["file", "servicenow"]
    assert call.url.params["tenant"] == LOG_TENANTS[0]


def test_verify_failure_lists_the_problems(ui: TestClient, hub: FakeHub) -> None:
    stub_log(hub)
    problem = "log ends at seq 3 but checkpoint says 6 (records removed from the end) [file x]"
    issue = {
        "code": "truncated",
        "params": {"head": 3, "checkpoint": 6, "source_kind": "file", "source_name": "x"},
    }
    hub.desk.on(
        "GET",
        "/decision-log/verify",
        {**fixture("verify.json"), "ok": False, "problems": [problem], "issues": [issue]},
    )
    html = ui.get("/fr/decision-log?verify=true&trust=file").text
    assert 'data-ok="false"' in html and 'role="alert"' in html
    assert "Le registre a été modifié" in html
    assert (
        "Le registre se termine à l&#39;enregistrement 3, mais le point de contrôle dans "
        "Fichier de points de contrôle (x) indique 6" in html
    )
    assert problem not in html
    en = ui.get("/en/decision-log?verify=true&trust=file").text
    assert "The log ends at record 3, but the checkpoint in Checkpoint file (x) says 6" in en


@pytest.mark.parametrize(
    ("source", "state"),
    [
        ({"behind_database": 0}, "in-step"),
        ({"behind_database": 2}, "behind"),
        ({"behind_database": -2}, "ahead"),
        ({"behind_database": None}, "none"),
        ({"available": False, "behind_database": None}, "unavailable"),
    ],
)
def test_checkpoint_state(source: dict[str, object], state: str) -> None:
    assert checkpoint_state(source) == state


def test_records_missing_from_the_database_are_flagged(ui: TestClient, hub: FakeHub) -> None:
    stub_log(hub)
    status = fixture("checkpoint-status.json")
    status["file"]["behind_database"] = -3
    hub.desk.on("GET", "/decision-log/checkpoint-status", status)
    html = ui.get("/en/decision-log").text
    assert "Ahead of the database by 3: records are missing" in html


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_inventory_lists_systems_with_gaps_first(ui: TestClient, hub: FakeHub, lang: str) -> None:
    stub_inventory(hub)
    html = ui.get(f"/{lang}/inventory").text
    order = re.findall(r'data-system="([^"]+)"', html)
    assert order[0] == "SYS-009" and len(order) == 9
    assert 'data-note="fictional"' in html
    assert 'data-note="synthetic"' not in html  # no policy text on this screen
    row = html[html.index('data-system="SYS-009"') :].split("</tr>")[0]
    assert row.count("badge-gap") == 4
    assert ("Missing: owner" if lang == "en" else "Manquant : responsable") in row
    assert ">IV<" in html  # impact level 4 shown as IV


def test_inventory_backend_failure(ui: TestClient, hub: FakeHub) -> None:
    hub.rulebook.on("GET", "/inventory", httpx.Response(404, json={"detail": "no inventory"}))
    resp = ui.get("/en/inventory")
    assert resp.status_code == 400 and "no inventory" in resp.text
