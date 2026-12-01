#!/usr/bin/env python3
"""Write integrations/servicenow/govhub-update-set.xml: a ServiceNow update set that
creates what the hub needs on an instance, for import through System Update Sets >
Retrieved Update Sets > Import Update Set from XML (then Preview, then Commit).

Contents (names match data/config/servicenow-mapping.toml and docs/servicenow-setup.md):
- role u_govhub_task_writer (the integration user's only custom role);
- table u_govhub_task (extends Task, auto-number GOVT) with fields u_govhub_type and
  u_govhub_reference;
- access controls: read, write and create on u_govhub_task for that role (no delete: the
  hub never deletes tasks);
- inventory fields on cmdb_ci_business_app: u_aia_impact_level (choice 1-4 shown as I-IV)
  and u_govhub_profiles.

STATUS: written from ServiceNow's update-set XML format; NOT yet imported into a real
instance (none was available when it was built). If Preview reports problems, the manual
steps in docs/servicenow-setup.md create the same records. Deterministic: sys_ids are
derived from names, no clock.

    uv run python scripts/servicenow_update_set.py [--check]
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "integrations/servicenow/govhub-update-set.xml"
NAMESPACE = uuid.UUID("6f1f3c52-4a5e-5b9c-9d0e-6a7b8c9d0e1f")
STAMP = "2026-12-01 00:00:00"  # fixed: the file never depends on the clock
SET_NAME = "GovHub integration v1"
ROLE = "u_govhub_task_writer"
TABLE = "u_govhub_task"
INVENTORY = "cmdb_ci_business_app"


def sid(*parts: str) -> str:
    return uuid.uuid5(NAMESPACE, "/".join(parts)).hex


def element(tag: str, value: str | None = None, /, **attrs: str) -> str:
    attr = "".join(f" {k}={quoteattr(v)}" for k, v in attrs.items())
    return f"<{tag}{attr}/>" if value is None else f"<{tag}{attr}>{escape(value)}</{tag}>"


def record(table: str, key: str, fields: list[str]) -> tuple[str, str, str]:
    """(update name, sys_id, payload) for one record."""
    sys_id = sid(table, key)
    body = "".join(fields) + element("sys_id", sys_id)
    payload = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<record_update table="{table}"><{table} action="INSERT_OR_UPDATE">{body}</{table}>'
        "</record_update>"
    )
    return f"{table}_{sys_id}", sys_id, payload


def dictionary(
    table: str, column: str, label: str, kind: str, length: str
) -> list[tuple[str, str, str]]:
    key = f"{table}.{column}"
    out = [
        record("sys_dictionary", key, [
            element("active", "true"), element("column_label", label),
            element("element", column), element("internal_type", kind, display_value=kind),
            element("max_length", length), element("name", table), element("read_only", "false"),
        ]),
        record("sys_documentation", f"{key}/en", [
            element("element", column), element("label", label), element("language", "en"),
            element("name", table), element("plural", label),
        ]),
    ]  # fmt: skip
    return out


def records() -> list[tuple[str, str, str]]:
    out = [
        record("sys_user_role", ROLE, [
            element("description", "GovHub integration: read, create and update GovHub tasks"),
            element("elevated_privilege", "false"), element("name", ROLE),
        ]),
        record("sys_number", TABLE, [
            element("category", TABLE), element("maximum_digits", "7"),
            element("number", "1000"), element("prefix", "GOVT"),
        ]),
        record("sys_db_object", TABLE, [
            element("create_access_controls", "false"), element("is_extendable", "true"),
            element("label", "GovHub Task"), element("name", TABLE),
            element("number_ref", sid("sys_number", TABLE), display_value="GOVT"),
            element("super_class", "task", display_value="Task", name="task"),
            element("user_role", sid("sys_user_role", ROLE), display_value=ROLE),
        ]),
        record("sys_dictionary", f"{TABLE}.collection", [
            element("active", "true"), element("column_label", "GovHub Task"),
            element("element"), element("internal_type", "collection", display_value="Collection"),
            element("name", TABLE),
        ]),
        *dictionary(TABLE, "u_govhub_type", "GovHub type", "string", "40"),
        *dictionary(TABLE, "u_govhub_reference", "GovHub reference", "string", "100"),
        *dictionary(INVENTORY, "u_aia_impact_level", "AIA impact level", "choice", "40"),
        *dictionary(INVENTORY, "u_govhub_profiles", "GovHub profiles", "string", "255"),
    ]  # fmt: skip
    for value, label in (("1", "I"), ("2", "II"), ("3", "III"), ("4", "IV")):
        out.append(record("sys_choice", f"{INVENTORY}.u_aia_impact_level.{value}", [
            element("element", "u_aia_impact_level"), element("label", label),
            element("language", "en"), element("name", INVENTORY), element("sequence", value),
            element("value", value),
        ]))  # fmt: skip
    for operation in ("read", "write", "create"):  # never delete
        acl = sid("sys_security_acl", f"{TABLE}/{operation}")
        out.append(record("sys_security_acl", f"{TABLE}/{operation}", [
            element("active", "true"), element("admin_overrides", "true"),
            element("description", f"GovHub: {operation} GovHub tasks ({ROLE})"),
            element("name", TABLE), element("operation", operation, display_value=operation),
            element("type", "record", display_value="record"),
        ]))  # fmt: skip
        out.append(record("sys_security_acl_role", f"{TABLE}/{operation}/{ROLE}", [
            element("sys_security_acl", acl, display_value=TABLE),
            element("sys_user_role", sid("sys_user_role", ROLE), display_value=ROLE),
        ]))  # fmt: skip
    return out


def build() -> str:
    set_id = sid("sys_remote_update_set", SET_NAME)
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<unload unload_date="{STAMP}">',
        '<sys_remote_update_set action="INSERT_OR_UPDATE">',
        element("application", "global", display_value="Global"),
        element("application_name", "Global"),
        element("application_scope", "global"),
        element("description", "Canadian AI Governance Hub: role, GovHub task table, access "
                "controls and inventory fields. See docs/servicenow-pdi-setup.md."),
        element("name", SET_NAME),
        element("origin_sys_id"),
        element("release_date"),
        element("remote_sys_id", set_id),
        element("state", "loaded"),
        element("sys_class_name", "sys_remote_update_set"),
        element("sys_created_by", "admin"),
        element("sys_created_on", STAMP),
        element("sys_id", set_id),
        "</sys_remote_update_set>",
    ]  # fmt: skip
    for name, sys_id, payload in records():
        table = name.rsplit("_", 1)[0]
        parts += [
            '<sys_update_xml action="INSERT_OR_UPDATE">',
            element("action", "INSERT_OR_UPDATE"),
            element("application", "global", display_value="Global"),
            element("category", "customer"),
            element("name", name),
            element("payload", payload),
            element("remote_update_set", set_id, display_value=SET_NAME),
            element("replace_on_upgrade", "false"),
            element("sys_created_by", "admin"),
            element("sys_created_on", STAMP),
            element("sys_id", sid("sys_update_xml", name)),
            element("table", table if table != "sys_db_object" else ""),
            element("target_name", name),
            element("type", table),
            element("update_domain", "global"),
            element("update_guid", sid("guid", name)),
            "</sys_update_xml>",
        ]  # fmt: skip
        del sys_id
    parts.append("</unload>")
    return "\n".join(parts) + "\n"


def main(argv: list[str]) -> int:
    text = build()
    if "--check" in argv:
        if not OUT.is_file() or OUT.read_text("utf-8") != text:
            print(f"{OUT.relative_to(ROOT)} is stale: run scripts/servicenow_update_set.py")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, "utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(records())} records)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
