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
        cw["source_titles"] = titles(backends, cw["source"], lang)
        cw["target_titles"] = titles(backends, cw["target"], lang)
    return render(
        request,
        lang,
        "frameworks.html",
        title_key="frameworks.title",
        screen="frameworks",
        crosswalks=crosswalks,
    )
