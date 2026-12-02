"""The ServiceNow setup package (Milestone 11): the update set is current, well-formed and
holds exactly what the hub needs; .env.servicenow.example covers every variable the code
reads; the plain-language guide documents every error the check explains."""

from __future__ import annotations

import re
import runpy
import xml.etree.ElementTree as ET
from pathlib import Path

from connector_hub.live_check import MEANING

REPO = Path(__file__).resolve().parents[3]
UPDATE_SET = REPO / "integrations/servicenow/govhub-update-set.xml"


def _records() -> list[ET.Element]:
    root = ET.parse(UPDATE_SET).getroot()  # noqa: S314 - our own generated file
    assert root.tag == "unload"
    assert root.find("sys_remote_update_set/name").text == "GovHub integration v2"  # type: ignore[union-attr]
    out = []
    for update in root.findall("sys_update_xml"):
        payload = ET.fromstring(update.findtext("payload") or "")  # noqa: S314
        out.append(payload[0])
    return out


def test_update_set_is_current() -> None:
    script = runpy.run_path(str(REPO / "scripts/servicenow_update_set.py"))
    assert script["main"](["--check"]) == 0, "run scripts/servicenow_update_set.py"


def test_update_set_creates_role_table_fields_and_acls() -> None:
    records = _records()
    by_table: dict[str, list[ET.Element]] = {}
    for r in records:
        by_table.setdefault(r.tag, []).append(r)
    assert [r.findtext("name") for r in by_table["sys_user_role"]] == ["u_govhub_task_writer"]
    (table,) = by_table["sys_db_object"]
    assert table.findtext("name") == "u_govhub_task" and table.findtext("super_class") == "task"
    columns = {(r.findtext("name"), r.findtext("element")) for r in by_table["sys_dictionary"]}
    assert columns == {
        ("u_govhub_task", ""), ("u_govhub_task", "u_govhub_type"),
        ("u_govhub_task", "u_govhub_reference"),
        ("cmdb_ci_business_app", "u_aia_impact_level"),
        ("cmdb_ci_business_app", "u_govhub_profiles"),
    }  # fmt: skip
    acls = sorted((r.findtext("name") or "", r.findtext("operation") or "")
                  for r in by_table["sys_security_acl"])  # fmt: skip
    assert acls == sorted(
        [
            ("u_govhub_task", "read"),
            ("u_govhub_task", "write"),
            ("u_govhub_task", "create"),
            ("u_govhub_task.*", "read"),
            ("u_govhub_task.*", "write"),
            ("u_govhub_task.short_description", "write"),
            ("u_govhub_task.description", "write"),
            ("u_govhub_task.state", "write"),
            ("u_govhub_task.priority", "write"),
            ("u_govhub_task.work_notes", "write"),
            ("u_govhub_task.work_notes", "read"),
        ]
    )  # fmt: skip  (never delete)
    roles = by_table["sys_security_acl_role"]
    assert len(roles) == len(acls)
    assert {r.findtext("sys_user_role") for r in roles} == {
        by_table["sys_user_role"][0].findtext("sys_id")
    }  # the writer role only
    assert {r.findtext("sys_security_acl") for r in roles} == {
        r.findtext("sys_id") for r in by_table["sys_security_acl"]}  # fmt: skip
    assert sorted(r.findtext("label") or "" for r in by_table["sys_choice"]) == [
        "I", "II", "III", "IV"]  # fmt: skip


def test_update_set_matches_the_mapping() -> None:
    mapping = (REPO / "data/config/servicenow-mapping.toml").read_text("utf-8")
    text = UPDATE_SET.read_text("utf-8")
    for name in ("u_govhub_task", "u_govhub_type", "u_govhub_reference", "u_aia_impact_level",
                 "u_govhub_profiles"):  # fmt: skip
        assert name in mapping and name in text


def test_env_example_covers_every_variable_with_a_comment() -> None:
    code = "".join(p.read_text("utf-8") for p in
                   (REPO / "services/connector-hub/src/connector_hub").rglob("*.py"))  # fmt: skip
    used = set(re.findall(r'"((?:SERVICENOW|CONNECTOR)_[A-Z_]+)"', code))
    used -= {"CONNECTOR_HUB_DATABASE_URL", "CONNECTOR_HUB_MIGRATION_DATABASE_URL"}  # not ServiceNow
    lines = (REPO / ".env.servicenow.example").read_text("utf-8").splitlines()
    for var in used:
        index = next(i for i, line in enumerate(lines) if var in line)
        assert lines[index].startswith(("#", var)), var
        if lines[index].startswith(var):  # a value line: its comment is the line above
            assert lines[index - 1].startswith("#"), var
    assert "SERVICENOW_PASSWORD=\n" in "\n".join(lines) + "\n"  # never a real value


def test_guide_documents_every_error_the_check_explains() -> None:
    guide = (REPO / "docs/servicenow-pdi-setup.md").read_text("utf-8")
    for key in MEANING:
        label = f"error {key}" if isinstance(key, int) else key
        assert f"| `{label}` |" in guide, label
    for found_on_a_real_pdi in ("security_admin", "cache.do", "FAILED TRYING TO EXECUTE ON CONNECTION",
                                "Internal Integration User", "Identity type", "Generate",
                                "## Troubleshooting", "Failed API level ACL Validation",
                                "u_govhub_task.work_notes", "duplicate"):  # fmt: skip
        assert found_on_a_real_pdi in guide, found_on_a_real_pdi
    for step in ("Retrieved Update Sets", "Import Update Set from XML", "Web service access only",
                 "u_govhub_task_writer", ".env.servicenow", "make servicenow-check"):  # fmt: skip
        assert step in guide


def test_every_record_is_in_the_global_scope() -> None:
    """Found on a real PDI: records committed with an empty scope made the Table API refuse
    every call ("Failed API level ACL Validation")."""
    for r in _records():
        scope = r.find("sys_scope")
        assert scope is not None and scope.text == "global", (r.tag, r.findtext("sys_id"))
        assert scope.get("display_value") == "Global"


def test_table_application_access() -> None:
    (table,) = [r for r in _records() if r.tag == "sys_db_object"]
    assert {k: table.findtext(k) for k in ("access", "read_access", "create_access",
            "update_access", "delete_access", "ws_access")} == {
        "access": "public", "read_access": "true", "create_access": "true",
        "update_access": "true", "delete_access": "false", "ws_access": "true",
    }  # fmt: skip


def test_no_itil_or_task_editor_and_no_delete() -> None:
    text = UPDATE_SET.read_text("utf-8")
    assert "itil" not in text and "task_editor" not in text
    assert "<operation display_value=&quot;delete&quot;" not in text and ">delete<" not in text
