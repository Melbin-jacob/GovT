"""Live demo on a ServiceNow developer instance (Milestone 12), against the mock ServiceNow:
seed (import files + what the instance holds), run (DEMO inventory -> impact report ->
tasks read back -> forecast), reset (close, never delete), and the guard rails."""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mock_support import REPO, mock_config
from test_task_sync import MAPPING

from connector_hub import cli
from connector_hub import demo_servicenow as demo
from connector_hub.mock_servicenow import create_app
from connector_hub.servicenow import ServiceNowClient

BASE_SEED = json.loads((REPO / "data/demo/servicenow/seed.json").read_text("utf-8"))
AS_OF = date(2026, 12, 2)
LEVEL = {1: "I", 2: "II", 3: "III", 4: "IV", None: "unknown"}


def _instance(with_demo: bool = True) -> tuple[ServiceNowClient, TestClient]:
    app = create_app(seed=demo.mock_seed(BASE_SEED) if with_demo else BASE_SEED)
    http = TestClient(app, base_url="http://mock-servicenow")
    client = ServiceNowClient(mock_config(), http=http, sleep=lambda _s: None)
    return client, TestClient(app)


class FakeHub:
    """Stands in for the local stack (rulebook + review-desk), which is tested on its own:
    affects every non-retired system, ranked by impact level (unknown ranks as IV)."""

    def __init__(self, extra_task: dict[str, Any] | None = None) -> None:
        self.systems: list[dict[str, Any]] = []
        self.prepared = False
        self.extra_task = extra_task

    def prepare(self) -> None:
        self.prepared = True

    def put_inventory(self, systems: list[dict[str, Any]]) -> None:
        self.systems = systems

    def impact_report(self, as_of: date) -> dict[str, Any]:
        live = [s for s in self.systems if s["lifecycle"] != "retired"]
        live.sort(key=lambda s: (-(s["impact_level"] or 4), s["system_id"]))
        ranked = [{"system_id": s["system_id"], "name": s["name"], "tenant": s["tenant"],
                   "impact_level": LEVEL[s["impact_level"]], "findings_to_review": 2}
                  for s in live]  # fmt: skip
        tasks = [{"task_id": f"IMP-0123abcd-{s['system_id']}", "system_id": s["system_id"],
                  "short_description": f"Re-assess {s['name']}", "description": "Synthetic.",
                  "assignment_group": s["tenant"], "assigned_to": s["owner_email"],
                  "priority": 2, "due_date": "2027-01-15"} for s in live]  # fmt: skip
        if self.extra_task:
            tasks.append(self.extra_task)
        retired = [{"system_id": s["system_id"], "code": "lifecycle-retired",
                    "reason": "System retired"}
                   for s in self.systems if s["lifecycle"] == "retired"]  # fmt: skip
        return {"report_id": "0123abcd", "systems": ranked, "tasks": tasks,
                "excluded_systems": retired,
                "summary": {"affected_controls": 5, "obligation_changes": 1}}  # fmt: skip

    def forecast(self, report: dict[str, Any]) -> dict[str, Any]:
        return {"findings": 2 * len(report["systems"]), "reviewer_hours": 4.0,
                "rate": {"source": "PLACEHOLDER: 20 min per finding"},
                "by_tenant": [{"tenant": "demo-agency-fictional-benefits", "reviewer_hours": 2.0,
                               "capacity_hours_per_week": 1, "exceeds_weekly_capacity": True}]}  # fmt: skip


def _tasks(mock: TestClient) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = mock.get("/__mock/tables/u_govhub_task").json()
    return rows


# --- seed ------------------------------------------------------------------------------


def test_import_files_are_current_and_every_record_is_demo() -> None:
    assert demo.write_files(REPO, check=True) == []
    data = demo.records()
    apps = data["cmdb_ci_business_app"]
    assert len(apps) == 10
    assert all(a["name"].startswith("DEMO – ") for a in apps)
    assert [a["correlation_id"] for a in apps] == [f"DEMO-SYS-{n:03d}" for n in range(1, 11)]
    assert all(g["name"].startswith("demo-") for g in data["sys_user_group"])
    assert all(d["name"].startswith("DEMO – ") for d in data["cmn_department"])
    assert all(u["user_name"].startswith("demo.") and u["email"].endswith("@example.invalid")
               for u in data["sys_user"])  # fmt: skip
    assert {a["u_aia_impact_level"] for a in apps} == {"1", "2", "3", "4", ""}  # I-IV + missing
    # Business-app codes (0 Implementing, 1 In Production, 2 Pilot, 3 Retired), plus 5:
    # not on that table's list, DEMO-SYS-010's messy value.
    status = {a["correlation_id"][-3:]: a["install_status"] for a in apps}
    assert status == {"001": "1", "002": "1", "003": "1", "004": "1", "005": "2", "006": "0",
                      "007": "1", "008": "3", "009": "1", "010": "5"}  # fmt: skip
    ids = [r["sys_id"] for rows in data.values() for r in rows]
    assert len(ids) == len(set(ids)) and data == demo.records()  # fixed: re-import updates


def test_reset_file_only_retires() -> None:
    seed, retired = demo.records()["cmdb_ci_business_app"], demo.records(retired=True)
    for before, after in zip(seed, retired["cmdb_ci_business_app"], strict=True):
        assert after["install_status"] == "3"  # Retired on cmdb_ci_business_app
        assert {k for k in before if before[k] != after[k]} <= {"install_status"}


def test_seed_check_reports_missing_then_present() -> None:
    client, _ = _instance(with_demo=False)
    lines: list[str] = []
    assert demo.check_seed(client, MAPPING, lines.append) == 1
    assert sum(line.startswith("MISSING") for line in lines) == 10
    client, _ = _instance()
    lines = []
    assert demo.check_seed(client, MAPPING, lines.append) == 0
    ok = {line.split()[1]: line for line in lines if line.startswith("OK")}
    assert len(ok) == 10
    assert "impact_level" in ok["DEMO-SYS-009"] and "lifecycle" in ok["DEMO-SYS-010"]


# --- run -------------------------------------------------------------------------------


def test_run_creates_read_back_tasks_only_for_affected_demo_systems() -> None:
    client, mock = _instance()
    hub = FakeHub()
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, hub, lines.append, as_of=AS_OF) == 0, lines
    assert hub.prepared and len(hub.systems) == 10
    assert {s["system_id"] for s in hub.systems} == {f"DEMO-SYS-{n:03d}" for n in range(1, 11)}
    rows = _tasks(mock)
    assert len(rows) == 9  # DEMO-SYS-008 is retired: no task
    assert all(r["correlation_id"].startswith("DEMO-IMP-") for r in rows)
    assert all(r["short_description"] and r["description"] and r["priority"] == "2" for r in rows)
    created = [line for line in lines if "read back OK" in line]
    assert len(created) == 9
    assert all("http://mock-servicenow/u_govhub_task.do?sys_id=" in line for line in created)
    text = "\n".join(lines)
    assert "data gaps (DEMO-SYS-009, DEMO-SYS-010)" in text
    assert "not affected: DEMO-SYS-008" in text and "over weekly capacity" in text
    assert text.index("DEMO-SYS-001") < text.index("DEMO-SYS-004")  # IV before I


def test_rerunning_never_duplicates() -> None:
    client, mock = _instance()
    assert demo.run_demo(client, MAPPING, FakeHub(), lambda _l: None, as_of=AS_OF) == 0
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, FakeHub(), lines.append, as_of=AS_OF) == 0
    assert len(_tasks(mock)) == 9
    assert sum("(unchanged, read back OK)" in line for line in lines) == 9


def test_dry_run_writes_nothing() -> None:
    client, mock = _instance()
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, FakeHub(), lines.append, as_of=AS_OF,
                         dry_run=True) == 0  # fmt: skip
    assert _tasks(mock) == []
    assert sum(line.strip().startswith("- would create DEMO-IMP-") for line in lines) == 9


def test_a_silently_dropped_field_stops_the_demo() -> None:
    client, mock = _instance()
    mock.post("/__mock/drop-fields", params={"table": "u_govhub_task", "fields": "description"})
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, FakeHub(), lines.append, as_of=AS_OF) == 1
    assert "STOPPED: not stored (description)" in lines[-1]


# --- guard rails -----------------------------------------------------------------------


def test_a_non_demo_inventory_record_stops_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the DEMO query ever let a real record through, the second check stops the run."""
    client, mock = _instance()
    monkeypatch.setattr(demo, "DEMO_QUERY", "correlation_idSTARTSWITHSYS-")
    hub = FakeHub()
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, hub, lines.append, as_of=AS_OF) == 1
    assert "refused: inventory record 'SYS-001' is not a DEMO record" in lines[-1]
    assert hub.systems == [] and _tasks(mock) == []


def test_a_non_demo_task_stops_before_any_write() -> None:
    client, mock = _instance()
    hub = FakeHub(extra_task={"task_id": "IMP-0123abcd-SYS-001", "system_id": "SYS-001",
                              "short_description": "real system", "priority": 2})  # fmt: skip
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, hub, lines.append, as_of=AS_OF) == 1
    assert "refused: task system 'SYS-001'" in lines[-1]
    assert _tasks(mock) == []  # checked before the first write


def test_no_demo_systems_stops_with_a_hint() -> None:
    client, mock = _instance(with_demo=False)
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, FakeHub(), lines.append, as_of=AS_OF) == 1
    assert "make demo-servicenow-seed" in lines[-1] and _tasks(mock) == []


def test_a_host_not_in_the_allowed_list_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("SERVICENOW_ENV_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://dev99999.service-now.com")
    monkeypatch.setenv("SERVICENOW_USERNAME", "govhub.integration")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "x")
    monkeypatch.setenv("CONNECTOR_ALLOWED_HOSTS", "dev11111.service-now.com")
    for action in ("run", "reset", "seed"):
        monkeypatch.chdir(tmp_path)  # seed writes the import files under the working folder
        assert cli.main(["demo-servicenow", action]) == 1
        assert "not in CONNECTOR_ALLOWED_HOSTS" in capsys.readouterr().out


def test_demo_tasks_refuses_a_non_demo_row() -> None:
    class Stub:
        def query(self, *_a: Any, **_k: Any) -> list[dict[str, Any]]:
            return [{"correlation_id": {"value": "IMP-1-SYS-001", "display_value": "x"}}]

    with pytest.raises(demo.GuardError, match="not a DEMO record"):
        demo.demo_tasks(Stub(), MAPPING)  # type: ignore[arg-type]


# --- reset -----------------------------------------------------------------------------


def test_reset_closes_only_demo_tasks_and_never_deletes() -> None:
    client, mock = _instance()
    assert demo.run_demo(client, MAPPING, FakeHub(), lambda _l: None, as_of=AS_OF) == 0
    other = client.create("u_govhub_task", {"correlation_id": "IMP-0000-SYS-001",
                                            "short_description": "not a demo task"})  # fmt: skip
    lines: list[str] = []
    assert demo.reset_demo(client, MAPPING, lines.append, dry_run=True) == 0
    assert all(r["state"] == "1" for r in _tasks(mock))  # dry run: unchanged
    assert demo.reset_demo(client, MAPPING, lines.append) == 0
    rows = {r["correlation_id"]: r for r in _tasks(mock)}
    assert len(rows) == 10  # nothing deleted
    assert all(r["state"] == "3" for c, r in rows.items() if c.startswith("DEMO-"))
    assert rows["IMP-0000-SYS-001"]["state"] == "1" and other["sys_id"]  # untouched
    assert sum("read back OK" in line for line in lines) == 9
    assert "reset-retire-ai-systems.xml" in lines[-1]
    again: list[str] = []
    assert demo.reset_demo(client, MAPPING, again.append) == 0
    assert again[0].startswith("9 DEMO task(s) found, 0 open")


def test_after_a_reset_a_run_starts_fresh_and_never_reopens() -> None:
    client, mock = _instance()
    assert demo.run_demo(client, MAPPING, FakeHub(), lambda _l: None, as_of=AS_OF) == 0
    assert demo.reset_demo(client, MAPPING, lambda _l: None) == 0
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, FakeHub(), lines.append, as_of=AS_OF) == 0
    rows = _tasks(mock)
    assert len(rows) == 18  # 9 closed (kept) + 9 new
    first = [r for r in rows if not r["correlation_id"].endswith("-R2")]
    second = [r for r in rows if r["correlation_id"].endswith("-R2")]
    assert all(r["state"] == "3" for r in first) and all(r["state"] == "1" for r in second)
    assert sum("(created, read back OK)" in line for line in lines) == 9


def test_the_guide_names_the_real_commands_files_and_presenter() -> None:
    guide = (REPO / "docs/demo-servicenow.md").read_text("utf-8")
    makefile = (REPO / "Makefile").read_text("utf-8")
    for target in ("demo-servicenow-seed", "demo-servicenow", "demo-servicenow-reset"):
        assert f"make {target}" in guide and f"\n{target}:" in makefile
    for name in demo.import_files():
        assert name in guide, name
    users = (REPO / "data/demo/users.toml").read_text("utf-8")
    assert demo.PRESENTER in users and "Pat Presenter (fictional)" in guide
    for group in demo.GROUPS:
        assert group in users  # the presenter reviews every DEMO group
    assert "DRY_RUN=1" in guide and "never deletes" in guide


# --- rehearsal: what the instance must give (lifecycle by stored code, M12b) -----------


def test_rehearsal_gives_the_expected_lifecycles_gaps_and_exclusions() -> None:
    client, mock = _instance()
    hub = FakeHub()
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, hub, lines.append, as_of=AS_OF) == 0, lines
    lifecycle = {s["system_id"]: s["lifecycle"] for s in hub.systems}
    assert lifecycle == {"DEMO-SYS-001": "production", "DEMO-SYS-002": "production",
                         "DEMO-SYS-003": "production", "DEMO-SYS-004": "production",
                         "DEMO-SYS-005": "pilot", "DEMO-SYS-006": "development",
                         "DEMO-SYS-007": "production", "DEMO-SYS-008": "retired",
                         "DEMO-SYS-009": "production", "DEMO-SYS-010": "unknown"}  # fmt: skip
    gaps = {s["system_id"]: s["data_gaps"] for s in hub.systems if s["data_gaps"]}
    assert gaps == {"DEMO-SYS-009": ["impact_level"], "DEMO-SYS-010": ["lifecycle"]}
    report = hub.impact_report(AS_OF)
    assert [e["system_id"] for e in report["excluded_systems"]] == ["DEMO-SYS-008"]
    assert "DEMO-SYS-005" in {s["system_id"] for s in report["systems"]}
    assert not any(r["correlation_id"].endswith("DEMO-SYS-008") for r in _tasks(mock))


def _relabelled(seed_change: Any) -> tuple[Any, TestClient]:
    seed = demo.mock_seed(BASE_SEED)
    seed_change(seed)
    app = create_app(seed=seed)
    client = ServiceNowClient(mock_config(), http=TestClient(app, base_url="http://mock-servicenow"),
                              sleep=lambda _s: None)  # fmt: skip
    return client, TestClient(app)


def _generic_list(seed: dict[str, Any]) -> None:
    """The instance shows business apps with the generic CMDB list (the M12b mistake)."""
    seed["choices"]["cmdb_ci_business_app"]["install_status"] = seed["choices"]["cmdb_ci"][
        "install_status"]  # fmt: skip


def _retire_all(seed: dict[str, Any]) -> None:
    for row in seed["tables"]["cmdb_ci_business_app"]:
        if row["correlation_id"].startswith("DEMO-SYS-"):
            row["install_status"] = "3"


def test_an_instance_with_a_different_choice_list_is_refused() -> None:
    client, mock = _relabelled(_generic_list)
    lines: list[str] = []
    assert demo.check_seed(client, MAPPING, lines.append) == 1
    assert any("FAIL     DEMO-SYS-005: install_status 2 is labelled 'On Order' on this "
               "instance, but the mapping expects 'Pilot'" in line for line in lines)  # fmt: skip
    (message,) = [line for line in lines if "labels differ from the mapping" in line]
    assert "code 1 is 'Installed' there, 'In Production' in the mapping" in message
    assert "Troubleshooting script 6" in message and "lifecycle_profiles" in message
    hub = FakeHub()
    lines = []
    assert demo.run_demo(client, MAPPING, hub, lines.append, as_of=AS_OF, dry_run=True) == 1
    assert "differ from the import files" in lines[-1] and "DEMO-SYS-005" in lines[-1]
    assert hub.systems == [] and _tasks(mock) == []  # refused before anything else


def test_retired_demo_systems_are_refused_with_a_hint() -> None:
    client, mock = _relabelled(_retire_all)
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, FakeHub(), lines.append, as_of=AS_OF) == 1
    assert "import 4-ai-systems.xml again" in lines[-1] and _tasks(mock) == []


def test_a_wrong_lifecycle_mapping_is_refused() -> None:
    codes = {**MAPPING.lifecycle_codes, "2": "retired"}
    wrong = dataclasses.replace(MAPPING, lifecycle_codes=codes)
    client, mock = _instance()
    lines: list[str] = []
    assert demo.run_demo(client, wrong, FakeHub(), lines.append, as_of=AS_OF) == 1
    assert "DEMO-SYS-005: install_status 2 (Pilot) maps to 'retired'" in lines[-1]
    assert _tasks(mock) == []


def test_an_unexpected_impact_report_writes_no_task() -> None:
    class KeepsRetired(FakeHub):
        def impact_report(self, as_of: date) -> dict[str, Any]:
            report = super().impact_report(as_of)
            report["excluded_systems"] = []
            report["systems"] = [s for s in report["systems"] if s["system_id"] != "DEMO-SYS-005"]
            return report

    client, mock = _instance()
    lines: list[str] = []
    assert demo.run_demo(client, MAPPING, KeepsRetired(), lines.append, as_of=AS_OF) == 1
    assert "DEMO-SYS-008 should be left out as retired" in lines[-1]
    assert "DEMO-SYS-005 is missing from the impact report" in lines[-1]
    assert _tasks(mock) == []
