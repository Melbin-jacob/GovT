"""Live demo on a real ServiceNow developer instance (Milestone 12), fictional data only.

The proposal's 3-minute path, "policy diff to impact report", against the person's own
instance:

- ``seed``: the fictional DEMO records (groups, departments, owners, 10 AI systems, two of
  them deliberately messy) as import files an ADMIN loads by hand (List > Import XML). The
  hub never asks for, holds or logs an admin password, and its integration user keeps only
  cmdb_read on the inventory (docs/decisions.md). Fixed sys_ids: importing again updates
  the same records, never duplicates. ``seed`` then reads the instance (as the integration
  user) and prints which DEMO systems are there and whether they match.
- ``run``: read the DEMO systems from the instance -> the local hub (rulebook) stores them
  with the synthetic Directive on Example Widgets and its 2023 -> 2025 change (no official
  text) -> impact report ranked by impact level -> one GovHub task per affected DEMO system,
  each READ BACK (fields and work note) -> reviewer-hours forecast (review-desk) -> a
  plain-language summary with each task's number and address.
- ``reset``: close (never delete) every open task with a DEMO correlation ID, read back;
  retiring the DEMO systems is an import file again (the integration user cannot write
  the inventory, by design).

Guard rails: the instance host must be in CONNECTOR_ALLOWED_HOSTS (checked by the
connection settings); the inventory is read with a DEMO-only query AND every row is checked
for the DEMO prefix; every task written, found or closed must carry a DEMO correlation ID
(checked before each write); anything else stops the run. ``--dry-run`` reads and reports
but writes nothing to ServiceNow.
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol
from xml.sax.saxutils import escape

import httpx

from connector_hub.inventory import PullResult, lifecycle_of, pull_inventory
from connector_hub.live_check import NotStoredError, explain, read_back
from connector_hub.mapping import Mapping
from connector_hub.servicenow import ServiceNowClient, ServiceNowError, display, value
from connector_hub.task_sync import TaskRequest, upsert_request
from connector_hub.tasks import TaskWriter

SYSTEM_PREFIX = "DEMO-SYS-"
TASK_PREFIX = "DEMO-"
NAME_PREFIX = "DEMO \u2013 "  # an en dash, as the demo brief asks
DEMO_QUERY = f"correlation_idSTARTSWITH{SYSTEM_PREFIX}^ORDERBYcorrelation_id"
NAMESPACE = uuid.UUID("2b7c1d4e-8f3a-5c6b-9d0e-1f2a3b4c5d6e")
STAMP = "2026-12-02 00:00:00"  # fixed: the import files never depend on the clock
FILES_DIR = Path("integrations/servicenow/demo")
# install_status codes the import files store, by the label cmdb_ci_business_app shows for
# them (it overrides the generic CMDB list; read on a real developer instance). "invalid" is
# DEMO-SYS-010's messy value: a code that table does not have.
INSTALL_STATUS = {"Implementing": "0", "In Production": "1", "Pilot": "2", "Retired": "3",
                  "Under Evaluation": "4", "invalid": "5"}  # fmt: skip
SOURCE_CHANGE = {"instrument": "example-widgets", "from": "2023-01-01", "to": "2025-01-01"}
CATALOG = ("example-widgets", "1.0.0")
PRESENTER = "demo-presenter-01"  # fictional reviewer in the DEMO groups (data/demo/users.toml)


class GuardError(RuntimeError):
    """A guard rail refused: nothing (more) is written."""


# --- the fictional DEMO data -----------------------------------------------------------


@dataclass(frozen=True)
class DemoSystem:
    number: int
    name: str
    group: str
    department: str
    owner: str  # user_name
    impact: str  # "1".."4", or "" (messy: missing)
    lifecycle: str  # install_status label
    profiles: str
    note: str = ""

    @property
    def system_id(self) -> str:
        return f"{SYSTEM_PREFIX}{self.number:03d}"


GROUPS = ["demo-agency-fictional-benefits", "demo-office-fictional-permits",
          "demo-dept-example-services"]  # fmt: skip
DEPARTMENTS = [f"{NAME_PREFIX}Agency of Fictional Benefits",
               f"{NAME_PREFIX}Office of Fictional Permits",
               f"{NAME_PREFIX}Department of Example Services"]  # fmt: skip
OWNERS = [  # (user_name, first, last): fictional people, @example.invalid
    ("demo.owner.benefits", "Dana", "Example (DEMO)"),
    ("demo.owner.permits", "Sam", "Sample (DEMO)"),
    ("demo.owner.services", "Alex", "Placeholder (DEMO)"),
    ("demo.owner.records", "Jordan", "Fictional (DEMO)"),
]
SYSTEMS = [
    DemoSystem(1, "Benefit Claims Triage Assistant", GROUPS[0], DEPARTMENTS[0],
               "demo.owner.benefits", "4", "In Production", "widgets-all"),
    DemoSystem(2, "Permit Eligibility Screener", GROUPS[1], DEPARTMENTS[1],
               "demo.owner.permits", "3", "In Production", "widgets-all"),
    DemoSystem(3, "Correspondence Drafting Helper", GROUPS[2], DEPARTMENTS[2],
               "demo.owner.services", "2", "In Production", "widgets-records"),
    DemoSystem(4, "Contact Centre Routing Model", GROUPS[2], DEPARTMENTS[2],
               "demo.owner.services", "1", "In Production", "widgets-calibration"),
    DemoSystem(5, "Payment Integrity Scorer", GROUPS[0], DEPARTMENTS[0],
               "demo.owner.benefits", "3", "Pilot", "widgets-all"),
    DemoSystem(6, "Translation Quality Checker", GROUPS[2], DEPARTMENTS[2],
               "demo.owner.records", "1", "Implementing", "widgets-records"),
    DemoSystem(7, "Grant Application Sorter", GROUPS[1], DEPARTMENTS[1],
               "demo.owner.permits", "2", "In Production", "widgets-calibration"),
    DemoSystem(8, "Records Retention Classifier", GROUPS[0], DEPARTMENTS[0],
               "demo.owner.records", "2", "Retired", "widgets-all"),
    # Deliberately messy, to show the field-mapping guide (data gaps, never blocking):
    DemoSystem(9, "Field Inspection Photo Tagger", GROUPS[1], DEPARTMENTS[1],
               "demo.owner.permits", "", "In Production", "widgets-all",
               "MESSY on purpose: no AIA impact level"),
    DemoSystem(10, "Legacy Eligibility Rules Engine", GROUPS[0], DEPARTMENTS[0],
               "demo.owner.benefits", "2", "invalid", "widgets-all",
               "MESSY on purpose: a lifecycle code the business-app list does not have"),
]  # fmt: skip


def sid(*parts: str) -> str:
    return uuid.uuid5(NAMESPACE, "/".join(parts)).hex


def records(*, retired: bool = False) -> dict[str, list[dict[str, Any]]]:
    """Every DEMO record, raw values as stored on an instance (references are sys_ids)."""
    users = {u: sid("sys_user", u) for u, _, _ in OWNERS}
    groups = {g: sid("sys_user_group", g) for g in GROUPS}
    departments = {d: sid("cmn_department", d) for d in DEPARTMENTS}
    apps = []
    for s in SYSTEMS:
        status = "Retired" if retired else s.lifecycle
        apps.append({
            "sys_id": sid("cmdb_ci_business_app", s.system_id),
            "name": NAME_PREFIX + s.name, "correlation_id": s.system_id,
            "owned_by": users[s.owner], "managed_by_group": groups[s.group],
            "department": departments[s.department], "install_status": INSTALL_STATUS[status],
            "u_aia_impact_level": s.impact, "u_govhub_profiles": s.profiles,
            "short_description": f"FICTIONAL demo record. {s.note}".strip(),
        })  # fmt: skip
    return {
        "sys_user_group": [{"sys_id": groups[g], "name": g,
                            "description": "FICTIONAL demo group (GovHub live demo)"}
                           for g in GROUPS],
        "cmn_department": [{"sys_id": departments[d], "name": d} for d in DEPARTMENTS],
        "sys_user": [{"sys_id": users[u], "user_name": u, "first_name": f, "last_name": last,
                      "email": f"{u}@example.invalid", "active": "true"}
                     for u, f, last in OWNERS],
        "cmdb_ci_business_app": apps,
    }  # fmt: skip


def _unload(table: str, rows: list[dict[str, Any]]) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', f'<unload unload_date="{STAMP}">']
    for row in rows:
        lines.append(f'<{table} action="INSERT_OR_UPDATE">')
        lines += [f"<{k}>{escape(str(v))}</{k}>" for k, v in row.items()]
        lines.append(f"</{table}>")
    lines.append("</unload>")
    return "\n".join(lines) + "\n"


def import_files() -> dict[str, str]:
    """File name -> XML, in import order. Every record is DEMO-named or DEMO-identified."""
    data, retired = records(), records(retired=True)
    return {
        "1-groups.xml": _unload("sys_user_group", data["sys_user_group"]),
        "2-departments.xml": _unload("cmn_department", data["cmn_department"]),
        "3-owners.xml": _unload("sys_user", data["sys_user"]),
        "4-ai-systems.xml": _unload("cmdb_ci_business_app", data["cmdb_ci_business_app"]),
        "reset-retire-ai-systems.xml": _unload("cmdb_ci_business_app",
                                               retired["cmdb_ci_business_app"]),
    }  # fmt: skip


def mock_seed(base: dict[str, Any]) -> dict[str, Any]:
    """The mock ServiceNow's seed with the DEMO records added, stored as the import files
    store them (install_status codes; the mock's choice lists give the labels). For tests
    and local rehearsal only."""
    seed: dict[str, Any] = json.loads(json.dumps(base))
    for table, rows in records().items():
        for row in rows:
            row = dict(row)
            if table == "sys_user":
                row["name"] = f"{row['first_name']} {row['last_name']}"
            seed["tables"].setdefault(table, []).append(row)
    return seed


# What the demo must show, from the import files (checked on every seed check and run):
EXPECTED_GAPS = {"DEMO-SYS-009": ["impact_level"], "DEMO-SYS-010": ["lifecycle"]}
EXPECTED_RETIRED = {"DEMO-SYS-008"}
# The lifecycle rules (docs/servicenow-setup.md) for the labels the DEMO systems use.
LIFECYCLE = {"In Production": "production", "Pilot": "pilot", "Implementing": "development",
             "Retired": "retired", "invalid": "unknown"}  # fmt: skip


def lifecycle_problems(pulled: PullResult, mapping: Mapping) -> list[str]:
    """Each DEMO system's install_status on the instance against the import file: the same
    stored code, shown with the label the mapping expects for it, and mapped to the expected
    hub lifecycle. Any difference means the instance would give different results."""
    problems: list[str] = []
    for s in SYSTEMS:
        if s.system_id not in pulled.lifecycle_raw:
            continue
        stored, shown = pulled.lifecycle_raw[s.system_id]
        code = INSTALL_STATUS[s.lifecycle]
        want = mapping.lifecycle_labels.get(code)  # None for the messy (invalid) code
        if stored != code:
            hint = (" (the reset file retired it: import 4-ai-systems.xml again)"
                    if stored == INSTALL_STATUS["Retired"] else "")  # fmt: skip
            problems.append(f"{s.system_id}: install_status is {stored or 'empty'} "
                            f"({shown or 'no label'}) on the instance, but the import file "
                            f"sets {code} ({s.lifecycle}){hint}")  # fmt: skip
        elif want is not None and shown and shown not in (code, want):
            problems.append(f"{s.system_id}: install_status {code} is labelled {shown!r} on "
                            f"this instance, but the mapping expects {want!r}")  # fmt: skip
        elif (got := lifecycle_of(mapping, stored, shown)) != LIFECYCLE[s.lifecycle]:
            problems.append(f"{s.system_id}: install_status {code} ({s.lifecycle}) maps to "
                            f"{got!r}, expected {LIFECYCLE[s.lifecycle]!r}: check "
                            f"[inventory.lifecycle_profiles.{mapping.inventory_table}] in "
                            "data/config/servicenow-mapping.toml")  # fmt: skip
    return problems


def label_message(pulled: PullResult, mapping: Mapping) -> list[str]:
    """A plain explanation when the instance labels codes differently from the mapping."""
    mismatches = pulled.label_mismatches(mapping)
    if not mismatches:
        return []
    pairs = "; ".join(f"code {code} is {shown!r} there, {want!r} in the mapping"
                      for code, (shown, want) in sorted(mismatches.items()))  # fmt: skip
    return [f"The instance's install_status labels differ from the mapping for "
            f"{mapping.inventory_table} ({pairs}). Its choice list is not the one the "
            f"mapping was written for, so lifecycles would be misread. List it with "
            f"Troubleshooting script 6 in docs/servicenow-pdi-setup.md, then correct "
            f"[inventory.lifecycle_profiles.{mapping.inventory_table}] in "
            f"data/config/servicenow-mapping.toml (or tell the project)."]  # fmt: skip


def gap_problems(pulled: PullResult) -> list[str]:
    """Only DEMO-SYS-009 (no impact level) and DEMO-SYS-010 (invalid code) have gaps."""
    got = pulled.gaps
    return [f"{sid}: data gaps {got.get(sid, [])}, expected {EXPECTED_GAPS.get(sid, [])}"
            for sid in sorted(set(got) | set(EXPECTED_GAPS))
            if sorted(got.get(sid, [])) != sorted(EXPECTED_GAPS.get(sid, []))]  # fmt: skip


def report_problems(report: dict[str, Any]) -> list[str]:
    """DEMO-SYS-008 is left out as retired; every other DEMO system is in the report."""
    retired = {e["system_id"] for e in report.get("excluded_systems", [])
               if e.get("code") == "lifecycle-retired"}  # fmt: skip
    ranked = {s["system_id"] for s in report["systems"]}
    problems = [
        f"{sid} should be left out as retired" for sid in sorted(EXPECTED_RETIRED - retired)
    ]
    problems += [f"{sid} is left out as retired, but it is not retired"
                 for sid in sorted(retired - EXPECTED_RETIRED)]  # fmt: skip
    live = {s.system_id for s in SYSTEMS} - EXPECTED_RETIRED
    problems += [f"{sid} is missing from the impact report" for sid in sorted(live - ranked)]
    return problems


# --- guard rails -----------------------------------------------------------------------


def demo_mapping(mapping: Mapping) -> Mapping:
    return dataclasses.replace(mapping, inventory_query=DEMO_QUERY)


def require_demo(kind: str, identifier: str, prefix: str) -> None:
    if not identifier.startswith(prefix):
        raise GuardError(f"refused: {kind} {identifier!r} is not a DEMO record ({prefix}...)")


def pull_demo(client: ServiceNowClient, mapping: Mapping) -> PullResult:
    """The DEMO systems only: a DEMO query, and every row checked again."""
    result = pull_inventory(client, demo_mapping(mapping))
    for system in result.systems:
        require_demo("inventory record", system["system_id"], SYSTEM_PREFIX)
    return result


# --- seed check ------------------------------------------------------------------------


def check_seed(client: ServiceNowClient, mapping: Mapping, out: Callable[[str], None]) -> int:
    """What the instance holds against the import files (read only, integration user)."""
    out(f"Import files: {FILES_DIR}/ (an admin loads them; see docs/demo-servicenow.md)")
    try:
        pulled = pull_demo(client, mapping)
    except (ServiceNowError, GuardError) as exc:
        out(f"FAIL  could not read the DEMO systems: {explain(exc)}")
        return 1
    found = {s["system_id"]: s for s in pulled.systems}
    missing = 0
    for s in SYSTEMS:
        got = found.get(s.system_id)
        label = f"{s.system_id} {NAME_PREFIX}{s.name}"
        if got is None:
            missing += 1
            out(f"MISSING  {label}: import the files (step 2 of the guide)")
            continue
        level = {"1": "I", "2": "II", "3": "III", "4": "IV"}.get(s.impact, "none")
        gaps = ", ".join(got["data_gaps"]) or "none"
        stored, shown = pulled.lifecycle_raw[s.system_id]
        out(f"OK       {label}: impact {level}, install_status {stored} ({shown}) -> "
            f"{got['lifecycle']}, group {got['tenant']}, data gaps: {gaps}")  # fmt: skip
    if missing:
        out(f"{missing} of {len(SYSTEMS)} DEMO systems are not on the instance yet.")
        return 1
    problems = lifecycle_problems(pulled, mapping) + gap_problems(pulled)
    for problem in problems:
        out(f"FAIL     {problem}")
    for message in label_message(pulled, mapping):
        out(f"FAIL     {message}")
    if problems:
        out("The instance does not hold what the import files set; the demo would give "
            "different results and refuses to run until this is fixed.")  # fmt: skip
        return 1
    out(f"All {len(SYSTEMS)} DEMO systems are on the instance "
        "(two have data gaps on purpose).")  # fmt: skip
    return 0


# --- the hub side (local stack) --------------------------------------------------------


class Hub(Protocol):
    def prepare(self) -> None:
        """Store the synthetic sources, catalog and profiles (idempotent)."""

    def put_inventory(self, systems: list[dict[str, Any]]) -> None: ...

    def impact_report(self, as_of: date) -> dict[str, Any]: ...

    def forecast(self, report: dict[str, Any]) -> dict[str, Any]: ...


def _token(audience: str, *args: str) -> str:
    """An internal token from the local stack's development keys (as scripts/lib/hub-token.sh)."""
    keys = os.environ.get("GOVHUB_KEYS_DIR")
    mint = ["python", "-m", "govhub_shared.auth.mint", "--keys"]
    if keys:
        command = [sys.executable, *mint[1:], keys]
    else:
        command = ["docker", "compose", "exec", "-T", "control-centre", *mint, "/keys"]
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [*command, "--aud", audience, *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise GuardError("cannot reach the local hub: start it first (make up), "
                         f"then run again ({done.stderr.strip()[:200]})")  # fmt: skip
    return done.stdout.strip()


class HttpHub:
    """The local hub stack (make up): rulebook and review-desk on their Compose ports."""

    def __init__(self, root: Path, rulebook: str = "http://localhost:8000",
                 desk: str = "http://127.0.0.1:8002") -> None:  # fmt: skip
        self.root, self.rulebook, self.desk = root, rulebook, desk

    def _call(self, method: str, url: str, token: str, **kwargs: Any) -> Any:
        response = httpx.request(method, url, headers={"Authorization": f"Bearer {token}"},
                                 timeout=60.0, **kwargs)  # fmt: skip
        if response.status_code >= 400:
            raise GuardError(f"local hub refused {method} {url}: {response.status_code} "
                             f"{response.text[:200]}")  # fmt: skip
        return response.json()

    def prepare(self) -> None:
        officer = _token("rulebook", "--user", "demo-officer-01")
        demo = self.root / "data/demo"
        for path in sorted((demo / "sources").glob("example-widgets.*.json")):
            if not path.name.endswith(".meta.json"):  # synthetic text only
                self._post_json(f"{self.rulebook}/sources", officer, path)
        for lang in ("en", "fr"):
            self._post_json(f"{self.rulebook}/catalogs", officer,
                            demo / "catalogs" / f"example-widgets.{lang}.json")  # fmt: skip
        for path in sorted((demo / "profiles").glob("*.json")):
            self._call("PUT", f"{self.rulebook}/profiles/{path.stem}", officer,
                       json=json.loads(path.read_text("utf-8")))  # fmt: skip

    def _post_json(self, url: str, token: str, path: Path) -> None:
        self._call("POST", url, token, json=json.loads(path.read_text("utf-8")))

    def put_inventory(self, systems: list[dict[str, Any]]) -> None:
        sync = _token("rulebook", "--service", "connector-hub", "--all-tenants")
        self._call("PUT", f"{self.rulebook}/inventory", sync,
                   json={"source": "servicenow-demo", "systems": systems})  # fmt: skip

    def impact_report(self, as_of: date) -> dict[str, Any]:
        # The fictional presenter: a reviewer in the three DEMO groups (data/demo/users.toml).
        presenter = _token("rulebook", "--user", PRESENTER)
        body = {"catalog": CATALOG[0], "catalog_version": CATALOG[1], "source": SOURCE_CHANGE,
                "as_of": as_of.isoformat()}  # fmt: skip
        report: dict[str, Any] = self._call("POST", f"{self.rulebook}/impact-reports", presenter,
                                            json=body)  # fmt: skip
        return report

    def forecast(self, report: dict[str, Any]) -> dict[str, Any]:
        presenter = _token("review-desk", "--user", PRESENTER)
        result: dict[str, Any] = self._call("POST", f"{self.desk}/forecast", presenter, json=report)
        return result


# --- run and reset ---------------------------------------------------------------------


def _task_url(client: ServiceNowClient, table: str, sys_id: str) -> str:
    return f"{client.config.instance_url}/{table}.do?sys_id={sys_id}"


def _description(task: dict[str, Any]) -> str:
    basis = task.get("due_date_basis_text")
    if isinstance(basis, dict) and {"en", "fr"} <= basis.keys():
        return (f"{task['description']}\n\nDue date basis: {basis['en']}\n"
                f"Base de l'échéance : {basis['fr']}")  # fmt: skip
    return str(task["description"])


def demo_correlation(writer: TaskWriter, base: str) -> str:
    """The task's correlation ID for this run: ``base`` while its task is open (re-running
    reuses it, never duplicates); after a reset closed it, the next free run number
    (``base-R2``, ``-R3``, ...), so the demo starts fresh. A closed task is never reopened."""
    fields, states = writer.mapping.task_fields, writer.mapping.task_states
    closed = {v for k, v in states.items() if k.startswith("closed")}
    run = 1
    while True:
        correlation = base if run == 1 else f"{base}-R{run}"
        existing = writer.find(correlation)
        if existing is None or value(existing, fields["state"]) not in closed:
            return correlation
        run += 1


def run_demo(
    client: ServiceNowClient, mapping: Mapping, hub: Hub, out: Callable[[str], None], *,
    as_of: date, dry_run: bool = False,
) -> int:  # fmt: skip
    mode = " (DRY RUN: nothing is written to ServiceNow)" if dry_run else ""
    out(f"GovHub live demo on {client.config.instance_url}{mode}. Fictional data only.")
    try:
        # 1. Inventory: the DEMO systems only.
        pulled = pull_demo(client, mapping)
        if not pulled.systems:
            raise GuardError("no DEMO systems on the instance: run make demo-servicenow-seed "
                             "and import the files first")  # fmt: skip
        # The instance must hold what the import files set (lifecycle codes and labels,
        # data gaps): otherwise the results would differ from the guide. Nothing written yet.
        problems = (lifecycle_problems(pulled, mapping) + gap_problems(pulled)
                    + label_message(pulled, mapping))  # fmt: skip
        if problems:
            raise GuardError("the DEMO systems on the instance differ from the import files "
                             "(run make demo-servicenow-seed for details): "
                             + "; ".join(problems))  # fmt: skip
        gaps = pulled.gaps
        out(
            f"1. Inventory: read {len(pulled.systems)} DEMO AI systems from ServiceNow"
            + (f"; {len(gaps)} with data gaps ({', '.join(sorted(gaps))})" if gaps else "")
        )
        hub.prepare()
        hub.put_inventory(pulled.systems)
        # 2-3. The fictional Directive change and the impact report.
        report = hub.impact_report(as_of)
        summary = report["summary"]
        out(
            f"2. Policy change: the fictional Directive on Example Widgets, "
            f"{SOURCE_CHANGE['from']} -> {SOURCE_CHANGE['to']}: "
            f"{summary['affected_controls']} checks affected, "
            f"{summary['obligation_changes']} with a changed obligation (must/should)."
        )
        ranked = report["systems"]
        out(f"3. Impact report {report['report_id']}: {len(ranked)} DEMO systems affected, "
            "highest impact level first:")  # fmt: skip
        for s in ranked:
            require_demo("ranked system", s["system_id"], SYSTEM_PREFIX)
            out(f"   - {s['system_id']} {s['name']}: impact {s['impact_level']}, "
                f"{s['findings_to_review']} check(s) to review, group {s['tenant']}")  # fmt: skip
        for e in report.get("excluded_systems", []):
            out(f"   (not affected: {e['system_id']}: {e['reason']})")
        problems = report_problems(report)
        if problems:
            raise GuardError("the impact report is not what the DEMO data should give, so "
                             "no task is written: " + "; ".join(problems))  # fmt: skip
        # 4. Tasks, only for affected DEMO systems, each read back. Every task is checked
        # BEFORE the first write: one non-DEMO task stops the run with nothing written.
        for task in report["tasks"]:
            require_demo("task system", str(task.get("system_id", "")), SYSTEM_PREFIX)
        writer = TaskWriter(client, mapping)
        created: list[str] = []
        out("4. GovHub tasks in ServiceNow" + (" (would create):" if dry_run else ":"))
        for task in report["tasks"]:
            require_demo("task system", str(task.get("system_id", "")), SYSTEM_PREFIX)
            correlation = demo_correlation(writer, f"{TASK_PREFIX}{task['task_id']}")
            require_demo("task", correlation, TASK_PREFIX)
            if dry_run:
                out(f"   - would create {correlation} for {task['system_id']}")
                continue
            request = TaskRequest(
                correlation_id=correlation, type="reassessment",
                short_description=task["short_description"][:160],
                description=_description(task), tenant=task.get("assignment_group"),
                owner_email=task.get("assigned_to"), system_id=task.get("system_id"),
                priority=int(task.get("priority", 3)), due_date=task.get("due_date"),
                reference=str(report["report_id"]),
                note=f"GovHub live demo: impact report {report['report_id']}",
            )  # fmt: skip
            result = upsert_request(writer, request)
            sent = {
                "short_description": request.short_description,
                "description": request.description,
                "priority": str(request.priority),
            }
            if result["action"] == "created":
                sent["state"] = mapping.task_states["open"]
            read_back(writer, sent, request.note if result["action"] == "created" else None,
                      correlation)  # fmt: skip
            created.append(result["number"])
            out(
                f"   - {result['number']} ({result['action']}, read back OK) for "
                f"{task['system_id']}: {_task_url(client, mapping.task_table, result['sys_id'])}"
            )
        # 5. Forecast.
        forecast = hub.forecast(report)
        out(
            f"5. Reviewer effort: {forecast['findings']} checks to review, about "
            f"{forecast['reviewer_hours']} reviewer hours ({forecast['rate']['source']})."
        )
        for t in forecast["by_tenant"]:
            flag = " -> over weekly capacity" if t["exceeds_weekly_capacity"] else ""
            out(f"   - {t['tenant']}: {t['reviewer_hours']} h against "
                f"{t['capacity_hours_per_week']} h/week{flag}")  # fmt: skip
    except (GuardError, ServiceNowError, NotStoredError, LookupError) as exc:
        out(f"STOPPED: {exc if isinstance(exc, GuardError) else explain(exc)}")
        return 1
    if dry_run:
        out("Dry run finished: nothing was written to ServiceNow.")
    else:
        numbers = ", ".join(created) or "none"
        out(f"Done: {len(created)} task(s) in {mapping.task_table}: {numbers}. "
            "Reset with make demo-servicenow-reset.")  # fmt: skip
    return 0


def demo_tasks(client: ServiceNowClient, mapping: Mapping) -> list[dict[str, Any]]:
    fields = mapping.task_fields
    rows = client.query(
        mapping.task_table, f"{fields['correlation_id']}STARTSWITH{TASK_PREFIX}",
        ["sys_id", "number", fields["correlation_id"], fields["state"]],
    )  # fmt: skip
    for row in rows:
        require_demo("task", value(row, fields["correlation_id"]), TASK_PREFIX)
    return rows


def reset_demo(client: ServiceNowClient, mapping: Mapping, out: Callable[[str], None], *,
               dry_run: bool = False) -> int:  # fmt: skip
    fields, states = mapping.task_fields, mapping.task_states
    closed = {v for k, v in states.items() if k.startswith("closed")}
    writer = TaskWriter(client, mapping)
    try:
        rows = demo_tasks(client, mapping)
        open_rows = [r for r in rows if value(r, fields["state"]) not in closed]
        out(f"{len(rows)} DEMO task(s) found, {len(open_rows)} open"
            + (" (DRY RUN: nothing is changed)" if dry_run else ""))  # fmt: skip
        for row in open_rows:
            correlation = value(row, fields["correlation_id"])
            require_demo("task", correlation, TASK_PREFIX)
            if dry_run:
                out(f"   - would close {display(row, 'number')} ({correlation})")
                continue
            note = "GovHub live demo reset: closed (tasks are never deleted)."
            writer.note(correlation, note, "closed_complete")
            read_back(writer, {"state": states["closed_complete"]}, note, correlation)
            out(f"   - closed {display(row, 'number')} ({correlation}), read back OK")
    except (GuardError, ServiceNowError, NotStoredError, LookupError) as exc:
        out(f"STOPPED: {exc if isinstance(exc, GuardError) else explain(exc)}")
        return 1
    out(f"To retire the DEMO AI systems, an admin imports {FILES_DIR}/reset-retire-ai-systems.xml "
        "(the integration user cannot change the inventory, by design). Importing "
        "4-ai-systems.xml again brings them back.")  # fmt: skip
    return 0


def write_files(root: Path, check: bool = False) -> list[str]:
    """Write (or check) the import files; returns the stale ones in check mode."""
    stale = []
    for name, text in import_files().items():
        path = root / FILES_DIR / name
        if check:
            if not path.is_file() or path.read_text("utf-8") != text:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")
    return stale


def describe_files(out: Callable[[str], None], names: Iterable[str] | None = None) -> None:
    data = records()
    out(f"Import files in {FILES_DIR}/ (fictional records, fixed IDs: re-importing updates):")
    for name in names or import_files():
        out(f"   {name}")
    for s in SYSTEMS:
        level = {"1": "I", "2": "II", "3": "III", "4": "IV"}.get(s.impact, "(missing)")
        out(f"   {s.system_id}  {NAME_PREFIX}{s.name}: impact {level}, {s.lifecycle}, "
            f"{s.group}{'  <- ' + s.note if s.note else ''}")  # fmt: skip
    out(f"   plus {len(data['sys_user_group'])} groups, {len(data['cmn_department'])} "
        f"departments and {len(data['sys_user'])} fictional owners (@example.invalid)")  # fmt: skip
