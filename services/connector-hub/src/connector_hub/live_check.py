"""`make servicenow-check`: check a real ServiceNow instance step by step (run on your
machine; never in CI). Each step prints one plain-language PASS or FAIL line; a FAIL
says what it usually means and what to do (docs/servicenow-pdi-setup.md). It stops at
the first FAIL, because later steps depend on earlier ones.

Steps: reach the instance, sign in, read the inventory, create a test task, add a work
note, clean up (the test task is closed, never deleted: the hub never deletes tasks).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import httpx

from connector_hub.mapping import Mapping
from connector_hub.servicenow import ServiceNowClient, display
from connector_hub.servicenow.client import (
    ServiceNowAuthError,
    ServiceNowError,
    ServiceNowUnavailableError,
)
from connector_hub.task_sync import TaskRequest, upsert_request
from connector_hub.tasks import TaskWriter

SMOKE_ID = "GOVHUB-SMOKE-TEST"

# What an error usually means, in plain language (also the table in the setup guide).
MEANING = {
    401: "the user name or password was refused. Check SERVICENOW_USERNAME and "
    "SERVICENOW_PASSWORD in .env.servicenow, and that the integration user is active.",
    403: "signed in, but this user is not allowed to do this. Give the integration user the "
    "role u_govhub_task_writer (and cmdb_read), and check that the update set's access "
    "controls were committed.",
    404: "the table or record does not exist. Import and commit the GovHub update set "
    "(integrations/servicenow/), or check the table names in "
    "data/config/servicenow-mapping.toml.",
    "timeout": "the instance did not answer. Check SERVICENOW_INSTANCE_URL, your network, "
    "and that the host is in CONNECTOR_ALLOWED_HOSTS.",
    "hibernating": "the developer instance is asleep. Sign in at developer.servicenow.com "
    "and wake it (this takes a few minutes), then run the check again.",
}


@dataclass
class Step:
    number: int
    title: str


def explain(exc: Exception) -> str:
    text = str(exc)
    if isinstance(exc, ServiceNowUnavailableError):
        key: int | str = "hibernating" if "hibernat" in text.lower() else "timeout"
    elif isinstance(exc, ServiceNowError):
        key = exc.status if exc.status in (401, 403, 404) else 0
    elif isinstance(exc, httpx.TransportError):
        key = "timeout"
    else:
        key = 0
    meaning = MEANING.get(key, "unexpected answer; see the details.")
    code = f"error {key}" if isinstance(key, int) and key else str(key)
    return f"{code}: {meaning} (details: {text})" if key else f"{meaning} (details: {text})"


def run_check(client: ServiceNowClient, mapping: Mapping, out: Callable[[str], None]) -> int:
    steps = [
        "Reach the instance", "Sign in", "Read the AI-system inventory",
        "Create a test task", "Add a work note", "Clean up the test task",
    ]  # fmt: skip
    total = len(steps)

    def passed(n: int, detail: str) -> None:
        out(f"PASS  {n}/{total} {steps[n - 1]}: {detail}")

    def failed(n: int, exc: Exception) -> int:
        out(f"FAIL  {n}/{total} {steps[n - 1]}: {explain(exc)}")
        for skipped in range(n + 1, total + 1):
            out(f"SKIP  {skipped}/{total} {steps[skipped - 1]}: not run (an earlier step failed)")
        return 1

    out(f"Checking {client.config.instance_url} as {client.config.username}")
    # 1. Reach: any answer from the instance counts (even "please sign in").
    try:
        response = client.http.get("/api/now/table/sys_user", params={"sysparm_limit": "1"})
        if "hibernat" in response.text.lower():
            raise ServiceNowUnavailableError(response.status_code, "instance is hibernating")
    except (httpx.TransportError, ServiceNowUnavailableError) as exc:
        return failed(1, exc)
    passed(1, f"{client.config.host} answered")
    # 2. Sign in: the password is accepted (a 403 still means signed in).
    try:
        client.query("sys_user", f"user_name={client.config.username}", ["user_name"],
                     page_size=1)  # fmt: skip
        passed(2, "the user name and password were accepted")
    except ServiceNowAuthError as exc:
        if exc.status != 403:
            return failed(2, exc)
        passed(2, "the password was accepted (this user cannot read user records: fine)")
    except ServiceNowError as exc:
        return failed(2, exc)
    # 3. Read the inventory.
    fields = mapping.inventory_fields
    try:
        rows = client.query(mapping.inventory_table, mapping.inventory_query,
                            sorted(set(fields.values())), page_size=5)  # fmt: skip
    except ServiceNowError as exc:
        return failed(3, exc)
    names = ", ".join(display(r, fields["system_id"]) for r in rows[:3]) or "none yet"
    passed(3, f"{len(rows)} AI system(s) on the first page of {mapping.inventory_table} "
              f"(e.g. {names})")  # fmt: skip
    # 4. Create (or find again) the test task.
    writer = TaskWriter(client, mapping)
    request = TaskRequest(
        correlation_id=SMOKE_ID,
        type="smoke",
        short_description="GovHub connection check (safe to close)",
        description="Created by `make servicenow-check`.",
        tenant=display(rows[0], fields["tenant"]) if rows else None,
        priority=4,
    )
    try:
        result = upsert_request(writer, request)
    except (ServiceNowError, LookupError) as exc:
        return failed(4, exc)
    passed(4, f"{result['action']} {result['number']} in {mapping.task_table}")
    # 5. Work note.
    try:
        writer.note(SMOKE_ID, "GovHub connection check: work note test.")
    except (ServiceNowError, LookupError) as exc:
        return failed(5, exc)
    passed(5, f"work note added to {result['number']}")
    # 6. Clean up: close the test task (the hub never deletes tasks).
    try:
        writer.note(SMOKE_ID, "GovHub connection check passed; closing.", "closed_complete")
    except (ServiceNowError, LookupError) as exc:
        return failed(6, exc)
    passed(6, f"{result['number']} closed (tasks are never deleted)")
    for warning in writer.warnings:
        out(f"NOTE  {warning}")
    out("All checks passed: the hub can work with this instance.")
    return 0
