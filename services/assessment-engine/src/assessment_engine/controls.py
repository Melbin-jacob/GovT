"""Control text and check type, from the rulebook (internal HTTP) or local catalog files."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

from govhub_shared import applicability, crosswalk
from govhub_shared.applicability import Applicability
from govhub_shared.auth.client import ServiceAuth, signing_key
from govhub_shared.oscal import iter_controls


@dataclass(frozen=True)
class ControlInfo:
    control_id: str
    check_type: str
    statement: str
    objective: str | None
    # Rule-checkable "Applies when" (impact levels, conditions, scope) from the catalog.
    applicability: Applicability = field(default_factory=Applicability)


def controls_of(doc: dict[str, Any]) -> dict[str, ControlInfo]:
    out = {}
    for control in iter_controls(doc):
        out[control.id] = ControlInfo(
            control_id=control.id,
            check_type=control.hub_prop("check-type") or "judgment",
            statement=control.part("statement") or "",
            objective=control.part("assessment-objective"),
            applicability=applicability.from_props(
                {"name": p.name, "ns": p.ns, "value": p.value} for p in control.props
            ),
        )
    return out


class ControlSource(Protocol):
    def controls(self, catalog: str, version: str, lang: str) -> dict[str, ControlInfo]: ...

    def links(self) -> list[crosswalk.Link]:
        """Crosswalk links between catalogs (roll-ups, related checks)."""
        ...


def links_from_views(views: list[dict[str, Any]]) -> list[crosswalk.Link]:
    """The rulebook's GET /crosswalks views -> links."""
    return [
        crosswalk.Link(
            m.get("source_catalog") or cw.get("source") or "", m["source_control"],
            m.get("target_catalog") or cw.get("target") or "", m["target_control"],
            m["relationship"], m["status"], m.get("why", ""), cw["name"],
        )
        for cw in views
        for m in cw["mappings"]
    ]  # fmt: skip


class RulebookControls:
    def __init__(self, base_url: str, http: httpx.Client | None = None) -> None:
        # Signed as the assessment engine (its own key), for the rulebook only.
        self.http = http or httpx.Client(
            base_url=base_url, timeout=30.0,
            auth=ServiceAuth(signing_key("assessment-engine"), "rulebook"),
        )  # fmt: skip

    def controls(self, catalog: str, version: str, lang: str) -> dict[str, ControlInfo]:
        resp = self.http.get(f"/catalogs/{catalog}/versions/{version}", params={"lang": lang})
        resp.raise_for_status()
        return controls_of(resp.json())

    def links(self) -> list[crosswalk.Link]:
        resp = self.http.get("/crosswalks")
        resp.raise_for_status()
        return links_from_views(resp.json()["crosswalks"])


class FileControls:
    """Catalog files in the repository (accuracy harness, tests)."""

    def __init__(self, *directories: Path, crosswalks: Path | None = None) -> None:
        self.directories = directories
        self.crosswalks = crosswalks  # folder of crosswalk profiles; None: no links

    def links(self) -> list[crosswalk.Link]:
        if self.crosswalks is None:
            return []
        docs = {p.stem: json.loads(p.read_text("utf-8"))
                for p in sorted(self.crosswalks.glob("*.json"))}  # fmt: skip
        return crosswalk.all_links(docs)

    def controls(self, catalog: str, version: str, lang: str) -> dict[str, ControlInfo]:
        for directory in self.directories:
            path = directory / f"{catalog}.{lang}.json"
            if path.is_file():
                doc = json.loads(path.read_text("utf-8"))
                found = doc["catalog"]["metadata"]["version"]
                if found != version:
                    raise LookupError(f"{path} is version {found}, not {version}")
                return controls_of(doc)
        raise LookupError(f"no catalog file for {catalog} ({lang})")
