#!/usr/bin/env python3
"""Crosswalks between frameworks, as OSCAL 1.1.3 profiles (data/frameworks/crosswalks).

OSCAL 1.1.3 has no mapping model (it arrives in OSCAL 1.2). Until the hub moves to 1.2, a
crosswalk is a profile that imports the target catalog's mapped controls and, through
``modify.alters``, adds to each one a link to the source framework's control and a
namespaced ``crosswalk`` property whose ``class`` is the relationship (equivalent, subset,
superset, intersects) and whose ``remarks`` carry the status (proposed-unverified until a
person confirms). The profile is validated against the vendored NIST schema. It is never
resolved into a baseline (the resolver refuses alters): it records links, nothing else.

Milestone 10 adds ``crosswalk-canada``: links between the five Canadian frameworks, from
``data/golden/crosswalk-canada.csv`` (one reviewable row per link; a target check may be a
pattern such as ``DADM-*`` or ``AIA-C-*``, expanded to every active check of that catalog).
Its profile imports several catalogs; relationships include ``rolls-up`` (the source is a
roll-up check whose status is derived from its targets: govhub_shared.crosswalk).

    uv run python scripts/crosswalk.py [--check]
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "data/frameworks/crosswalks"
RELATIONSHIPS = ("equivalent", "subset", "superset", "intersects")
MULTI_RELATIONSHIPS = (*RELATIONSHIPS, "rolls-up")
CATALOGS = ROOT / "data/catalogs"
MULTI = {
    "crosswalk-canada": {
        "csv": ROOT / "data/golden/crosswalk-canada.csv",
        "title": (
            "Crosswalk: links between the five Canadian frameworks (roll-ups and related checks)"
        ),
        "source_date": "2026-12-01T00:00:00+00:00",
    }
}
STATUSES = ("proposed-unverified", "confirmed")
PAIRS = {
    "nist-ai-rmf-to-dadm": {
        "source": ("nist-ai-rmf-demo", "../nist-ai-rmf/catalogs/nist-ai-rmf-demo.en.json"),
        "target": ("dadm-section6", "../../catalogs/dadm-section6.en.json"),
        "title": "Crosswalk: NIST AI RMF 1.0 (illustrative subset) to DADM section 6 checks",
        "source_date": "2026-12-01T00:00:00+00:00",
    }
}


def build(name: str) -> dict[str, Any]:
    from govhub_shared import OSCAL_NS, OSCAL_VERSION
    from govhub_shared.oscal import normalize, stable_uuid, validate

    spec = PAIRS[name]
    (src_name, src_href), (dst_name, dst_href) = spec["source"], spec["target"]
    with (FOLDER / f"{name}.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    by_target: dict[str, list[dict[str, str]]] = {}
    for i, row in enumerate(rows, start=2):
        if row["Relationship"] not in RELATIONSHIPS or row["Status"] not in STATUSES:
            raise ValueError(f"{name}.csv line {i}: relationship or status not allowed")
        by_target.setdefault(row["DADM check"], []).append(row)
    alters = []
    for target, mapped in sorted(by_target.items()):
        props, links = [], []
        for row in mapped:
            source = row["NIST AI RMF"]
            props.append(
                {
                    "name": "crosswalk",
                    "ns": OSCAL_NS,
                    "value": f"{src_name}:{source}",
                    "class": row["Relationship"],
                    "remarks": f"{row['Status']}: {row['Why (paraphrase)']}",
                }
            )
            links.append(
                {
                    "href": f"{src_href}#{source}",
                    "rel": "related",
                    "text": f"{source} ({row['Relationship']})",
                }
            )
        alters.append(
            {"control-id": target, "adds": [{"position": "ending", "props": props, "links": links}]}
        )
    body: dict[str, Any] = {
        "uuid": stable_uuid("crosswalk", name),
        "metadata": {
            "title": spec["title"],
            "last-modified": spec["source_date"],
            "version": "1.0.0",
            "oscal-version": OSCAL_VERSION,
            "props": [
                {"name": "crosswalk-source", "ns": OSCAL_NS, "value": src_name},
                {"name": "crosswalk-target", "ns": OSCAL_NS, "value": dst_name},
                {"name": "crosswalk-status", "ns": OSCAL_NS, "value": "proposed-unverified"},
            ],
            "remarks": "Every mapping is proposed and unverified (written by Claude Code at "
            "the project owner's request); annotators confirm them. OSCAL 1.1.3 has no "
            "mapping model: links and properties stand in until the move to OSCAL 1.2.",
        },
        "imports": [{"href": dst_href, "include-controls": [{"with-ids": sorted(by_target)}]}],
        "merge": {"as-is": True},
        "modify": {"alters": alters},
    }
    doc = normalize({"profile": body}, "profile")
    validate(doc, "profile")
    return doc


def _active_ids(catalog: str) -> list[str]:
    doc = json.loads((CATALOGS / f"{catalog}.en.json").read_text("utf-8"))
    out = []
    for group in doc["catalog"].get("groups", []):
        for control in group.get("controls", []):
            withdrawn = any(p["name"] == "status" and p["value"] == "withdrawn" and "ns" not in p
                            for p in control.get("props", []))  # fmt: skip
            if not withdrawn:
                out.append(control["id"])
    return out


def build_multi(name: str) -> dict[str, Any]:
    from fnmatch import fnmatchcase

    from govhub_shared import OSCAL_NS, OSCAL_VERSION
    from govhub_shared.oscal import normalize, stable_uuid, validate

    spec = MULTI[name]
    with spec["csv"].open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    ids: dict[str, list[str]] = {}
    targets: dict[str, dict[str, list[dict[str, str]]]] = {}  # catalog -> control -> rows
    for i, row in enumerate(rows, start=2):
        where = f"{spec['csv'].name} line {i}"
        if row["Relationship"] not in MULTI_RELATIONSHIPS or row["Status"] not in STATUSES:
            raise ValueError(f"{where}: relationship or status not allowed")
        src, dst = row["Source catalog"], row["Target catalog"]
        for catalog in (src, dst):
            if catalog not in ids:
                ids[catalog] = _active_ids(catalog)
        if row["Source check"] not in ids[src]:
            raise ValueError(f"{where}: {row['Source check']} is not an active check of {src}")
        matched = [c for c in ids[dst] if fnmatchcase(c, row["Target check"])]
        if not matched:
            raise ValueError(f"{where}: {row['Target check']} matches no check of {dst}")
        for target in matched:
            if (dst, target) == (src, row["Source check"]):
                continue  # a check never links to itself
            targets.setdefault(dst, {}).setdefault(target, []).append(row)
    alters = []
    for catalog in sorted(targets):
        for target in sorted(targets[catalog]):
            props, links = [], []
            for row in targets[catalog][target]:
                src, source = row["Source catalog"], row["Source check"]
                props.append({
                    "name": "crosswalk", "ns": OSCAL_NS, "value": f"{src}:{source}",
                    "class": row["Relationship"],
                    "remarks": f"{row['Status']}: {row['Why (paraphrase)']}",
                })  # fmt: skip
                links.append({
                    "href": f"../../catalogs/{src}.en.json#{source}", "rel": "related",
                    "text": f"{source} ({row['Relationship']})",
                })  # fmt: skip
            alters.append(
                {"control-id": target,
                 "adds": [{"position": "ending", "props": props, "links": links}]}
            )  # fmt: skip
    involved = sorted({r["Source catalog"] for r in rows} | set(targets))
    body: dict[str, Any] = {
        "uuid": stable_uuid("crosswalk", name),
        "metadata": {
            "title": spec["title"],
            "last-modified": spec["source_date"],
            "version": "1.0.0",
            "oscal-version": OSCAL_VERSION,
            "props": [
                *({"name": "crosswalk-catalog", "ns": OSCAL_NS, "value": c} for c in involved),
                {"name": "crosswalk-status", "ns": OSCAL_NS, "value": "proposed-unverified"},
            ],
            "remarks": "Every link is proposed and unverified (written by Claude Code at the "
            "project owner's request, from data/golden/crosswalk-canada.csv); annotators "
            "confirm them. rolls-up: the source check's status is derived from its targets. "
            "OSCAL 1.1.3 has no mapping model: links and properties stand in until OSCAL 1.2.",
        },
        "imports": [
            {
                "href": f"../../catalogs/{catalog}.en.json",
                "include-controls": [{"with-ids": sorted(targets[catalog])}],
            }
            for catalog in sorted(targets)
        ],
        "merge": {"as-is": True},
        "modify": {"alters": alters},
    }
    doc = normalize({"profile": body}, "profile")
    validate(doc, "profile")
    return doc


def main(argv: list[str]) -> int:
    status = 0
    builders = [(n, build) for n in PAIRS] + [(n, build_multi) for n in MULTI]
    for name, builder in builders:
        text = json.dumps(builder(name), indent=2, ensure_ascii=False) + "\n"
        path = FOLDER / f"{name}.json"
        if "--check" in argv:
            if not path.exists() or path.read_text("utf-8") != text:
                print(f"{path.relative_to(ROOT)} is stale: run scripts/crosswalk.py")
                status = 1
        else:
            path.write_text(text, "utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
