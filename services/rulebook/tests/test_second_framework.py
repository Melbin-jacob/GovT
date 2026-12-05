"""A second framework (an illustrative NIST AI RMF subset) loads through the ordinary
golden-set import and POST /catalogs, and links to the Canadian checks through an OSCAL
1.1.3 crosswalk: no framework-specific code anywhere in the services."""

from __future__ import annotations

import json
import re
import runpy
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from govhub_shared.oscal import validate

REPO = Path(__file__).resolve().parents[3]
NIST = REPO / "data/frameworks/nist-ai-rmf/catalogs"


def _json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def test_the_catalogs_are_valid_and_marked_illustrative() -> None:
    for lang in ("en", "fr"):
        doc = _json(NIST / f"nist-ai-rmf-demo.{lang}.json")
        validate(doc, "catalog")
        meta = doc["catalog"]["metadata"]
        assert "illustrati" in meta["title"].lower() or "illustratif" in meta["title"].lower()
        assert "UNVERIFIED" in meta["remarks"].upper() or "NON VÉRIFIÉ" in meta["remarks"]
    titles = json.dumps(_json(NIST / "nist-ai-rmf-demo.en.json"))
    assert titles.count("Paraphrase, unverified") == 8  # every check says it


def test_the_crosswalk_is_valid_and_current() -> None:
    script = runpy.run_path(str(REPO / "scripts/crosswalk.py"))
    doc = script["build"]("nist-ai-rmf-to-dadm")
    validate(doc, "profile")
    stored = _json(REPO / "data/frameworks/crosswalks/nist-ai-rmf-to-dadm.json")
    assert doc == stored, "run uv run python scripts/crosswalk.py"


def test_no_framework_specific_code_in_the_services() -> None:
    for path in (REPO / "services").glob("*/src/**/*.py"):
        text = path.read_text("utf-8")
        assert not re.search(r"nist[-_ ]ai|NIST AI", text, re.IGNORECASE), path


def _nist(client: TestClient) -> dict[str, Any]:
    views = client.get("/crosswalks").json()["crosswalks"]
    found: dict[str, Any] = next(v for v in views if v["name"] == "nist-ai-rmf-to-dadm")
    return found


def test_store_and_link_the_second_framework(client: TestClient) -> None:
    for name in ("nist-ai-rmf-demo",):
        for lang in ("en", "fr"):
            resp = client.post("/catalogs", json=_json(NIST / f"{name}.{lang}.json"))
            assert resp.status_code == 201, resp.text
    before = _nist(client)
    assert before["source_catalog_stored"] and not before["target_catalog_stored"]
    for lang in ("en", "fr"):
        resp = client.post(
            "/catalogs", json=_json(REPO / f"data/catalogs/dadm-section6.{lang}.json")
        )
        assert resp.status_code == 201, resp.text
    cw = _nist(client)
    assert (cw["source"], cw["target"], cw["status"]) == (
        "nist-ai-rmf-demo", "dadm-section6", "proposed-unverified",
    )  # fmt: skip
    assert len(cw["mappings"]) == 7
    assert all(m["source_stored"] and m["target_stored"] for m in cw["mappings"])
    assert {m["relationship"] for m in cw["mappings"]} == {"intersects"}
    one = client.get("/crosswalks/nist-ai-rmf-to-dadm").json()
    assert one["document"]["profile"]["modify"]["alters"]
    assert client.get("/crosswalks/none").status_code == 404
