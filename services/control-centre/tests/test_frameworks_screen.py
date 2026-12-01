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
