"""Screen 11: other frameworks and their crosswalks to the Canadian checks.

A second framework is an ordinary catalog (nothing here names one);
a crosswalk (OSCAL 1.1.3 links) says which of its controls relates to which DADM check and
how. Every mapping is shown with its status: proposed and unverified until confirmed.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from control_centre.backends import BackendError, Backends
from control_centre.web import BackendsDep, LangDep, render

router = APIRouter()


def titles(backends: Backends, catalog: str | None, lang: str) -> dict[str, str]:
    """Control ID -> statement in the page's language, from the stored catalog."""
    if not catalog:
        return {}
    try:
        latest = next(
            c["latest"] for c in backends.rulebook.get("/catalogs") if c["name"] == catalog
        )
        doc = backends.rulebook.get(f"/catalogs/{catalog}/versions/{latest}", lang=lang)
    except (BackendError, StopIteration):
        return {}
    out: dict[str, str] = {}
    stack: list[dict[str, Any]] = list(doc["catalog"].get("groups", []))
    while stack:
        group = stack.pop()
        stack.extend(group.get("groups", []))
        for control in group.get("controls", []):
            prose = next(
                (
                    p.get("prose", "")
                    for p in control.get("parts", [])
                    if p.get("name") == "statement"
                ),
                "",
            )
            out[control["id"]] = prose or control.get("title", "")
    return out


@router.get("/{lang}/frameworks", response_class=HTMLResponse)
def frameworks(request: Request, lang: LangDep, backends: BackendsDep) -> HTMLResponse:
    crosswalks = backends.rulebook.get("/crosswalks")["crosswalks"]
    for cw in crosswalks:
        names = cw.get("catalogs") or [c for c in (cw["source"], cw["target"]) if c]
        cw["titles"] = {name: titles(backends, name, lang) for name in names}
        cw["all_stored"] = all((cw.get("catalogs_stored") or {}).values()) if cw.get(
            "catalogs_stored") else bool(cw.get("source_catalog_stored")
                                         and cw.get("target_catalog_stored"))  # fmt: skip
        # Roll-ups: one line per roll-up check (its targets counted per catalog).
        rollups: dict[tuple[str, str], dict[str, int]] = {}
        statuses: dict[tuple[str, str], set[str]] = {}
        for mp in cw["mappings"]:
            if mp["relationship"] == "rolls-up":
                key = (mp.get("source_catalog", cw["source"]), mp["source_control"])
                per = rollups.setdefault(key, {})
                target = mp.get("target_catalog", cw["target"])
                per[target] = per.get(target, 0) + 1
                statuses.setdefault(key, set()).add(mp["status"])
        # A roll-up line is confirmed only when every one of its links is.
        cw["rollups"] = [
            {"catalog": c, "control": cid, "targets": sorted(per.items()),
             "status": "confirmed" if statuses[(c, cid)] == {"confirmed"}
             else "proposed-unverified"}
            for (c, cid), per in sorted(rollups.items())
        ]  # fmt: skip
        cw["related"] = [
            {**mp, "source_catalog": mp.get("source_catalog", cw["source"]),
             "target_catalog": mp.get("target_catalog", cw["target"])}
            for mp in cw["mappings"] if mp["relationship"] != "rolls-up"
        ]  # fmt: skip
    return render(
        request,
        lang,
        "frameworks.html",
        title_key="frameworks.title",
        screen="frameworks",
        crosswalks=crosswalks,
    )
