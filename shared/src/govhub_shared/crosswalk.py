"""Crosswalks between catalogs, read back from their OSCAL 1.1.3 profiles (Milestones 9, 10).

A crosswalk profile imports the target catalogs' mapped controls and, through
``modify.alters``, adds to each target control a namespaced ``crosswalk`` prop whose value
is ``<source catalog>:<source control>``, whose ``class`` is the relationship and whose
``remarks`` start with the status (``proposed-unverified`` until a person confirms).

Relationships say how the SOURCE relates to the TARGET: ``equivalent``, ``subset``,
``superset``, ``intersects`` (related checks: one piece of evidence can serve both), and
``rolls-up`` (the source is a roll-up check whose status is derived from its targets).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from govhub_shared import OSCAL_NS

RELATED = ("equivalent", "subset", "superset", "intersects")
ROLLS_UP = "rolls-up"
RELATIONSHIPS = (*RELATED, ROLLS_UP)
STATUSES = ("proposed-unverified", "confirmed")


@dataclass(frozen=True)
class Link:
    source_catalog: str
    source: str
    target_catalog: str
    target: str
    relationship: str
    status: str
    why: str
    crosswalk: str = ""


def catalog_of_href(href: str) -> str | None:
    """``../../catalogs/dadm-section6.en.json`` -> ``dadm-section6``."""
    name = href.rsplit("/", 1)[-1].split("#", 1)[0]
    for suffix in (".en.json", ".fr.json", ".json"):
        if name.endswith(suffix):
            return name.removesuffix(suffix)
    return None


def links_of(doc: Mapping[str, Any], name: str = "") -> list[Link]:
    """Every link in one crosswalk profile."""
    profile = doc["profile"]
    target_of: dict[str, str] = {}
    for imp in profile.get("imports", []):
        catalog = catalog_of_href(str(imp["href"]))
        if catalog is None:
            continue
        for selection in imp.get("include-controls", []):
            for cid in selection.get("with-ids", []):
                target_of[str(cid)] = catalog
    out: list[Link] = []
    for alter in profile.get("modify", {}).get("alters", []):
        target = str(alter["control-id"])
        for add in alter.get("adds", []):
            for prop in add.get("props", []):
                if prop.get("ns") != OSCAL_NS or prop.get("name") != "crosswalk":
                    continue
                source_catalog, _, source = str(prop["value"]).partition(":")
                status, _, why = str(prop.get("remarks", "")).partition(": ")
                out.append(
                    Link(source_catalog, source, target_of.get(target, ""), target,
                         str(prop.get("class", "")), status, why, name)
                )  # fmt: skip
    return out


def all_links(docs: Mapping[str, Mapping[str, Any]]) -> list[Link]:
    """Links of several crosswalk profiles (name -> document)."""
    return [link for name, doc in sorted(docs.items()) for link in links_of(doc, name)]


def components(links: Iterable[Link], catalog: str, control: str) -> list[tuple[str, str]]:
    """What a roll-up check rolls up: (catalog, control), in a stable order."""
    key = (catalog, control)
    found = {
        (link.target_catalog, link.target)
        for link in links
        if link.relationship == ROLLS_UP and (link.source_catalog, link.source) == key
    }
    return sorted(found)


def related(links: Iterable[Link], catalog: str, control: str) -> list[dict[str, str]]:
    """Checks linked to this one by a non-roll-up relationship, in either direction: the
    places where the same evidence may serve. Direct links only (never transitive)."""
    out: dict[tuple[str, str], dict[str, str]] = {}
    for link in links:
        if link.relationship not in RELATED:
            continue
        if (link.source_catalog, link.source) == (catalog, control):
            other = (link.target_catalog, link.target)
        elif (link.target_catalog, link.target) == (catalog, control):
            other = (link.source_catalog, link.source)
        else:
            continue
        out.setdefault(other, {
            "catalog": other[0], "control": other[1],
            "relationship": link.relationship, "status": link.status,
        })  # fmt: skip
    return [out[k] for k in sorted(out)]
