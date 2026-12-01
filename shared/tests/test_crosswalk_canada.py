"""The Canadian crosswalk (Milestone 10): data/golden/crosswalk-canada.csv -> an OSCAL 1.1.3
profile that is current and valid, and resolves to roll-up components and related checks."""

from __future__ import annotations

import csv
import json
import runpy
from pathlib import Path

from govhub_shared import crosswalk as cw
from govhub_shared.oscal import validate

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT / "data/golden/crosswalk-canada.csv"
PROFILE = ROOT / "data/frameworks/crosswalks/crosswalk-canada.json"


def _links() -> list[cw.Link]:
    return cw.links_of(json.loads(PROFILE.read_text("utf-8")), "crosswalk-canada")


def _active(catalog: str) -> set[str]:
    doc = json.loads((ROOT / f"data/catalogs/{catalog}.en.json").read_text("utf-8"))
    return {c["id"] for g in doc["catalog"]["groups"] for c in g["controls"]}


def test_profile_is_current_and_valid() -> None:
    script = runpy.run_path(str(ROOT / "scripts/crosswalk.py"))
    doc = script["build_multi"]("crosswalk-canada")
    validate(doc, "profile")
    assert doc == json.loads(PROFILE.read_text("utf-8")), "run scripts/crosswalk.py"


def test_every_row_is_reviewable_and_proposed() -> None:
    with CSV.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and all(r["Status"] == "proposed-unverified" for r in rows)
    assert all(r["Relationship"] in cw.RELATIONSHIPS and r["Why (paraphrase)"] for r in rows)


def test_every_link_names_existing_checks() -> None:
    for link in _links():
        assert link.source in _active(link.source_catalog), link
        assert link.target in _active(link.target_catalog), link
        assert link.status == "proposed-unverified"


def test_roll_ups_resolve_to_whole_catalogs() -> None:
    links = _links()
    psd = cw.components(links, "psd", "PSD-ADM-01")
    assert psd == sorted(("dadm-section6", c) for c in _active("dadm-section6"))
    strat = cw.components(links, "gc-ai-strategy", "STRAT-EXP-06")
    expected = {("dadm-section6", c) for c in _active("dadm-section6")}
    expected |= {("psd", c) for c in _active("psd")}
    assert set(strat) == expected
    appendix_c = cw.components(links, "dadm-section6", "DADM-6.1.2")
    assert appendix_c == sorted(("aia", c) for c in _active("aia") if c.startswith("AIA-C-"))
    assert cw.components(links, "psd", "PSD-ADM-02") == []  # not a roll-up


def test_roll_ups_have_no_cycle() -> None:
    links = _links()
    graph: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for link in links:
        if link.relationship == cw.ROLLS_UP:
            graph.setdefault((link.source_catalog, link.source), []).append(
                (link.target_catalog, link.target)
            )

    def visit(node: tuple[str, str], path: tuple[tuple[str, str], ...]) -> None:
        assert node not in path, f"roll-up cycle: {(*path, node)}"
        for nxt in graph.get(node, []):
            visit(nxt, (*path, node))

    for start in graph:
        visit(start, ())


def test_duplicates_resolve_in_both_directions() -> None:
    links = _links()
    training = {
        (r["catalog"], r["control"]) for r in cw.related(links, "dadm-section6", "DADM-6.3.8")
    }
    assert training == {
        ("aia", "AIA-C-TRAIN"),
        ("gc-ai-principles", "GP-11"),
        ("gc-ai-strategy", "STRAT-EXP-03"),
    }
    back = {(r["catalog"], r["control"]) for r in cw.related(links, "gc-ai-principles", "GP-11")}
    assert back == {("dadm-section6", "DADM-6.3.8"), ("gc-ai-strategy", "STRAT-EXP-03")}
    recourse = {
        (r["catalog"], r["control"]) for r in cw.related(links, "gc-ai-principles", "GP-07")
    }
    assert ("dadm-section6", "DADM-6.4.1") in recourse
    # Roll-up links are not "related": a roll-up has no evidence of its own.
    assert cw.related(links, "psd", "PSD-ADM-01") == []
