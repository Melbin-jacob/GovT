"""Screen 4: decision logs (one hash chain per tenant), verification, the external
checkpoints, and the closed legacy log."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from control_centre.db import get_session
from control_centre.tenants import tenant_names
from control_centre.web import BackendsDep, LangDep, render

router = APIRouter()
SHOWN = 200  # newest records shown on the page; the export has them all
TRUST = ("file", "servicenow")


def parse_export(text: str) -> list[dict[str, Any]]:
    """Records of the JSON Lines export, newest first, with their hashes."""
    records = []
    for line in text.splitlines():
        if line.strip():
            entry = json.loads(line)
            record = json.loads(entry["record"])
            record["record-hash"] = entry["record_hash"]
            records.append(record)
    return sorted(records, key=lambda r: int(r["seq"]), reverse=True)


def checkpoint_state(source: dict[str, Any]) -> str:
    """in-step, behind, ahead (records missing from the database), none or unavailable."""
    if source.get("available") is False:
        return "unavailable"
    behind = source.get("behind_database")
    if behind is None:
        return "none"
    if behind < 0:
        return "ahead"
    return "in-step" if behind == 0 else "behind"


@router.get("/{lang}/decision-log", response_class=HTMLResponse)
def decision_log(
    request: Request,
    lang: LangDep,
    backends: BackendsDep,
    db: Annotated[Session, Depends(get_session)],
    tenant: str | None = None,
    verify: bool = False,
    legacy: bool = False,
    trust: Annotated[list[str], Query()] = [],  # noqa: B006 - FastAPI query default
) -> HTMLResponse:
    chains = backends.desk.get("/decision-log/chains")
    tenants = [c["tenant"] for c in chains["chains"]]
    chosen = tenant if tenant in tenants else (tenants[0] if tenants else None)
    trusted = [s for s in trust if s in TRUST]
    records: list[dict[str, Any]] = []
    status = result = legacy_result = None
    if chosen is not None:
        q = {"tenant": chosen}
        records = parse_export(backends.desk.text("/decision-log/export", **q))
        status = backends.desk.get("/decision-log/checkpoint-status", **q)
        if verify and not legacy:
            result = backends.desk.get("/decision-log/verify", trust=trusted, **q)
    if verify and legacy:
        legacy_result = backends.desk.get("/decision-log/legacy", trust=trusted)
    return render(
        request,
        lang,
        "decision-log.html",
        title_key="log.title",
        screen="log",
        tenants=tenants,
        names=tenant_names(db, lang),
        chosen=chosen,
        records=records[:SHOWN],
        total=len(records),
        status=status,
        sources={n: checkpoint_state(status[n]) for n in TRUST} if status else {},
        result=result,
        closure=chains.get("legacy"),
        legacy_result=legacy_result,
        trusted=trusted if verify else list(TRUST),
    )
