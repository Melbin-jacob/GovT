"""Screen 11: a second framework linked to the Canadian checks by a crosswalk, in English
and French, with every mapping shown as proposed and unverified."""

from __future__ import annotations

from typing import Any

import pytest
from cc_support import FakeHub
from fastapi.testclient import TestClient

CROSSWALK = {
    "name": "nist-ai-rmf-to-dadm", "title": "Crosswalk", "source": "nist-ai-rmf-demo",
    "target": "dadm-section6", "status": "proposed-unverified",
    "source_catalog_stored": True, "target_catalog_stored": True,
    "mappings": [{"source_control": "MEASURE-2.11", "target_control": "DADM-6.3.2-A",
                  "relationship": "intersects", "status": "proposed-unverified", "why": "x",
                  "source_stored": True, "target_stored": True}],
}  # fmt: skip


def catalog(cid: str, prose: str) -> dict[str, Any]:
    return {"catalog": {"groups": [{"id": "g", "controls": [
        {"id": cid, "title": cid, "parts": [{"name": "statement", "prose": prose}]}]}]}}  # fmt: skip


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_crosswalk_shows_both_frameworks_linked(ui: TestClient, hub: FakeHub,
                                                     lang: str) -> None:  # fmt: skip
    hub.rulebook.on("GET", "/crosswalks", {"crosswalks": [CROSSWALK]})
    hub.rulebook.on("GET", "/catalogs", [{"name": "nist-ai-rmf-demo", "latest": "1.0.0"},
                                         {"name": "dadm-section6", "latest": "1.0.0"}])  # fmt: skip
    hub.rulebook.on("GET", "/catalogs/nist-ai-rmf-demo/versions/1.0.0",
                    catalog("MEASURE-2.11", "Paraphrase, unverified: fairness"))  # fmt: skip
    hub.rulebook.on("GET", "/catalogs/dadm-section6/versions/1.0.0",
                    catalog("DADM-6.3.2-A", "Check wording"))  # fmt: skip
    html = ui.get(f"/{lang}/frameworks").text
    assert 'data-crosswalk="nist-ai-rmf-to-dadm"' in html
    assert 'data-source="MEASURE-2.11" data-target="DADM-6.3.2-A" data-stored="yes"' in html
    assert "Paraphrase, unverified: fairness" in html and "Check wording" in html
    assert 'data-note="frameworks"' in html and "badge-mapping-proposed-unverified" in html
    assert ("overlaps" if lang == "en" else "recoupe") in html
    assert 'href="/' + lang + '/frameworks"' in html  # in the navigation


def test_no_crosswalk(ui: TestClient, hub: FakeHub) -> None:
    hub.rulebook.on("GET", "/crosswalks", {"crosswalks": []})
    assert "No crosswalk is configured." in ui.get("/en/frameworks").text


CANADA = {
    "name": "crosswalk-canada", "title": "Crosswalk", "source": None, "target": None,
    "catalogs": ["dadm-section6", "gc-ai-principles", "psd"], "status": "proposed-unverified",
    "source_catalog_stored": None, "target_catalog_stored": None,
    "catalogs_stored": {"dadm-section6": True, "gc-ai-principles": True, "psd": True},
    "mappings": [
        *({"source_catalog": "psd", "source_control": "PSD-ADM-01",
           "target_catalog": "dadm-section6", "target_control": f"DADM-{i}",
           "relationship": "rolls-up", "status": "proposed-unverified", "why": "",
           "source_stored": True, "target_stored": True} for i in range(3)),
        {"source_catalog": "gc-ai-principles", "source_control": "GP-11",
         "target_catalog": "dadm-section6", "target_control": "DADM-6.3.8",
         "relationship": "intersects", "status": "proposed-unverified", "why": "",
         "source_stored": True, "target_stored": True},
    ],
}  # fmt: skip


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_a_crosswalk_between_several_catalogs(ui: TestClient, hub: FakeHub, lang: str) -> None:
    hub.rulebook.on("GET", "/crosswalks", {"crosswalks": [CANADA]})
    hub.rulebook.on("GET", "/catalogs", [])
    html = ui.get(f"/{lang}/frameworks").text
    assert 'data-rollup="PSD-ADM-01"' in html
    assert 'data-target-catalog="dadm-section6" data-count="3"' in html
    assert 'data-source="GP-11" data-target="DADM-6.3.8" data-stored="yes"' in html
    assert ("Links between 3 frameworks" if lang == "en" else "Liens entre 3 cadres") in html
    assert ("Roll-up checks" if lang == "en" else "Contrôles de regroupement") in html


def _real_views() -> list[dict[str, Any]]:
    """The committed crosswalks as the rulebook serves them (every real link)."""
    import json
    from pathlib import Path

    from govhub_shared.crosswalk import links_of

    root = Path(__file__).resolve().parents[3] / "data/frameworks/crosswalks"
    views = []
    for path in sorted(root.glob("*.json")):
        links = links_of(json.loads(path.read_text("utf-8")), path.stem)
        catalogs = sorted({x.source_catalog for x in links} | {x.target_catalog for x in links})
        views.append({
            "name": path.stem, "title": path.stem, "source": None, "target": None,
            "catalogs": catalogs, "status": "proposed-unverified",
            "catalogs_stored": dict.fromkeys(catalogs, True),
            "mappings": [{
                "source_catalog": x.source_catalog, "source_control": x.source,
                "target_catalog": x.target_catalog, "target_control": x.target,
                "relationship": x.relationship, "status": x.status, "why": x.why,
                "source_stored": True, "target_stored": True} for x in links],
        })  # fmt: skip
    return views


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_every_real_link_is_shown_as_an_unverified_proposal(
    ui: TestClient, hub: FakeHub, lang: str
) -> None:
    import re

    views = _real_views()
    hub.rulebook.on("GET", "/crosswalks", {"crosswalks": views})
    hub.rulebook.on("GET", "/catalogs", [])
    html = ui.get(f"/{lang}/frameworks").text
    rows = re.findall(r"<tr (data-(?:rollup|source)=[^>]*)>(.*?)</tr>", html, re.S)
    related = sum(1 for v in views for m in v["mappings"] if m["relationship"] != "rolls-up")
    rollups = {(m["source_catalog"], m["source_control"]) for v in views
               for m in v["mappings"] if m["relationship"] == "rolls-up"}  # fmt: skip
    assert len(rows) == related + len(rollups) == 31 + 7 + 3  # Canadian + NIST + roll-ups
    label = "Proposed link, unverified" if lang == "en" else "Lien proposé, non vérifié"
    for attrs, body in rows:
        assert 'data-status="proposed-unverified"' in attrs, attrs
        assert label in body, attrs
    assert html.count("Every link is a proposal" if lang == "en" else "Chaque lien est une") == 2
