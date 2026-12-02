"""`make servicenow-check` prints one plain-language PASS/FAIL line per step, against the
mock ServiceNow: all pass; a wrong password, a missing role and a hibernating instance
each fail at the right step and say what it means."""

from __future__ import annotations

from fastapi.testclient import TestClient
from mock_support import mock_client
from test_task_sync import MAPPING

from connector_hub.live_check import MEANING, SMOKE_ID, run_check


def _run(**kwargs: str) -> tuple[int, list[str], TestClient]:
    client, app = mock_client(**kwargs)
    lines: list[str] = []
    return run_check(client, MAPPING, lines.append), lines, TestClient(app)


def test_every_step_passes_and_the_test_task_is_closed() -> None:
    code, lines, mock = _run()
    assert code == 0
    steps = [line.split(":")[0] for line in lines if line.startswith(("PASS", "FAIL"))]
    assert steps == [
        "PASS  1/6 Reach the instance", "PASS  2/6 Sign in",
        "PASS  3/6 Read the AI-system inventory", "PASS  4/6 Create a test task",
        "PASS  5/6 Add a work note", "PASS  6/6 Clean up the test task",
    ]  # fmt: skip
    assert lines[-1] == "All checks passed: the hub can work with this instance."
    (task,) = [t for t in mock.get("/__mock/tables/u_govhub_task").json()
               if t["correlation_id"] == SMOKE_ID]  # fmt: skip
    assert task["state"] == "3"  # closed, not deleted


def test_a_second_run_finds_the_same_task() -> None:
    client, _app = mock_client()
    lines: list[str] = []
    assert run_check(client, MAPPING, lines.append) == 0
    again: list[str] = []
    assert run_check(client, MAPPING, again.append) == 0
    assert any(line.startswith("PASS  4/6") and "unchanged" in line for line in again)


def test_wrong_password_fails_at_sign_in_and_explains_401() -> None:
    code, lines, _ = _run(password="wrong")
    assert code == 1
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert fail.startswith("FAIL  2/6 Sign in: error 401:")
    assert "user name or password was refused" in fail
    assert [line[:9] for line in lines if line.startswith("SKIP")] == [
        "SKIP  3/6", "SKIP  4/6", "SKIP  5/6", "SKIP  6/6"]  # fmt: skip


def test_missing_role_fails_at_the_task_step_and_explains_403() -> None:
    code, lines, _ = _run(username="readonly.tester")  # cmdb_read only
    assert code == 1
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert fail.startswith("FAIL  4/6 Create a test task: error 403:")
    assert "u_govhub_task_writer" in fail


def test_a_hibernating_instance_fails_at_reach() -> None:
    client, app = mock_client()
    TestClient(app).post("/__mock/hibernate")
    lines: list[str] = []
    assert run_check(client, MAPPING, lines.append) == 1
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert fail.startswith("FAIL  1/6 Reach the instance: hibernating:")
    assert "developer.servicenow.com" in fail


def test_every_error_in_the_setup_guide_has_a_meaning() -> None:
    assert set(MEANING) == {401, 403, 404, "timeout", "hibernating", "not stored"}


def _dropping(fields: str) -> tuple[int, list[str]]:
    """Run the check while the mock silently drops these u_govhub_task fields, as a real
    instance does when inherited field-level ACLs deny them (every call still succeeds)."""
    client, app = mock_client()
    TestClient(app).post("/__mock/drop-fields", params={"table": "u_govhub_task", "fields": fields})
    lines: list[str] = []
    return run_check(client, MAPPING, lines.append), lines


def test_a_silently_dropped_description_fails_the_create_step() -> None:
    code, lines = _dropping("description")
    assert code == 1
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert fail.startswith("FAIL  4/6 Create a test task: not stored (description):")
    assert "field-level access controls" in fail


def test_silently_dropped_fields_are_all_named() -> None:
    code, lines = _dropping("short_description,priority")
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert code == 1 and "not stored (short_description, priority)" in fail


def test_a_silently_dropped_work_note_fails_the_note_step() -> None:
    code, lines = _dropping("work_notes")
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert code == 1 and fail.startswith("FAIL  5/6 Add a work note: not stored (work_notes)")


def test_a_silently_dropped_state_fails_the_clean_up_step() -> None:
    # The new task's state is "open" anyway, so only closing it shows the state is dropped.
    code, lines = _dropping("state")
    fail = next(line for line in lines if line.startswith("FAIL"))
    assert code == 1 and fail.startswith("FAIL  6/6 Clean up the test task: not stored (state)")
