"""Monitoring sweep: breaches become findings, through the same path as a policy change.

1. assessment-engine ``GET /monitoring/breaches`` (mapped checks whose latest recent result
   is outside its threshold), less those that already have an open breach finding;
2. rulebook ``POST /impact-reports`` with ``monitoring`` (per catalog, latest version): the
   affected systems, due dates and bilingual task text, as for any report;
3. connector-hub ``POST /tasks/sync-impact-report`` (ServiceNow tasks, idempotent);
4. review-desk ``POST /intake/impact-report`` (findings, idempotent per report);
5. assessment-engine ``POST /systems/{id}/assess-open-findings`` for each affected system:
   breach findings are judged from monitoring results (plain code), so the queue shows
   "not met" with the measures, not a placeholder.

Run by a governance officer (screen 10) or by ``control-centre housekeeping`` with
control-centre's service key. Nothing is decided: findings stay open for a person.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from control_centre.backends import BackendError, Backends


def latest_versions(hub: Backends) -> dict[str, str]:
    return {str(c["name"]): str(c["latest"]) for c in hub.rulebook.get("/catalogs")}


def already_open(hub: Backends) -> set[tuple[str, str]]:
    """(system, check) pairs with an open finding raised by a monitoring breach: a breach
    that lasts is one finding, not one a day."""
    queue = hub.desk.get("/queue", limit=1000)["findings"]
    return {
        (f["system_id"], f["control_id"])
        for f in queue
        if any(isinstance(r, dict) and r.get("code") == "monitoring-breach"
               for r in f.get("reasons") or [])
    }  # fmt: skip


def notify_breaches(hub: Backends, report: dict[str, Any], breaches: list[dict[str, Any]]) -> int:
    """One "monitoring.breach" notification per affected system, to its tenant (sent by
    connector-hub; IDs and codes only). Best effort: never stops the sweep."""
    tenants = {s["system_id"]: s.get("tenant") for s in report["systems"]}
    sent = 0
    for system_id, tenant in sorted(tenants.items()):
        mine = [b for b in breaches if b["system_id"] == system_id]
        if not tenant or not mine:
            continue
        params = {
            "system": system_id,
            "measures": sorted({m for b in mine for m in b["measures"]}),
            "checks": sorted({b["control_id"] for b in mine}),
        }
        body = {"tenant": tenant, "event": "monitoring.breach", "params": params,
                "link_path": f"/en/monitoring?system={system_id}"}  # fmt: skip
        try:
            hub.connector.post("/notifications/events", body)
            sent += 1
        except BackendError:
            continue
    return sent


def sweep(hub: Backends, as_of: date) -> dict[str, Any]:
    found = hub.engine.get("/monitoring/breaches", as_of=as_of.isoformat())["breaches"]
    open_pairs = already_open(hub)
    by_catalog: dict[str, list[dict[str, Any]]] = defaultdict(list)
    skipped = 0
    for b in found:
        if (b["system_id"], b["control_id"]) in open_pairs:
            skipped += 1
            continue
        by_catalog[b["catalog"]].append(
            {"system_id": b["system_id"], "control_id": b["control_id"], "measures": b["measures"]}
        )
    versions = latest_versions(hub)
    reports = []
    for catalog, breaches in sorted(by_catalog.items()):
        if catalog not in versions:
            reports.append({"catalog": catalog, "skipped": "catalog-not-stored"})
            continue
        report = hub.rulebook.post(
            "/impact-reports",
            {
                "catalog": catalog,
                "catalog_version": versions[catalog],
                "monitoring": {"breaches": breaches},
                "as_of": as_of.isoformat(),
            },
        )
        entry: dict[str, Any] = {
            "catalog": catalog,
            "catalog_version": versions[catalog],
            "report_id": report["report_id"],
            "systems": [s["system_id"] for s in report["systems"]],
            "tasks": len(report["tasks"]),
        }
        if report["tasks"]:
            synced = hub.connector.post("/tasks/sync-impact-report", report)
            numbers = {t["task_id"]: t["number"] for t in synced["tasks"] if t.get("number")}
            intake = hub.desk.post(
                "/intake/impact-report", {"report": report, "servicenow": numbers}
            )
            entry["findings_created"] = intake["created"]
            assessed = {}
            for system_id in entry["systems"]:
                out = hub.engine.post(
                    f"/systems/{system_id}/assess-open-findings",
                    {"as_of": as_of.isoformat(), "monitoring_only": True},
                )
                assessed[system_id] = sum(len(r["assessments"]) for r in out["runs"])
            entry["assessed"] = assessed
            entry["notified"] = notify_breaches(hub, report, breaches)
        reports.append(entry)
    return {
        "as_of": as_of.isoformat(),
        "breaches": len(found),
        "already_open": skipped,
        "reports": reports,
    }
