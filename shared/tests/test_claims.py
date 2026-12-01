"""The status-of-claims table: strict statuses, short paraphrases, evidence that exists,
a reason for every claim not proven, the Markdown current; the items the project owner
named as not built are listed as not built."""

from __future__ import annotations

import runpy
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _script() -> dict[str, Any]:
    return runpy.run_path(str(ROOT / "scripts/claims.py"))


def test_the_table_is_valid_and_current() -> None:
    script = _script()
    assert script["problems"]() == []
    assert (ROOT / "docs/claims.md").read_text("utf-8") == script["markdown"]()


def test_cut_claims_and_the_closure_wording() -> None:
    claims = {c["id"]: c for c in _script()["load"]()["claim"]}
    for cid in ("SD-2", "SD-3"):  # S3 storage and a message queue: cut by the project owner
        assert claims[cid]["status"] == "cut", cid
    assert "proposes closure; a person confirms" in claims["HW-1"]["claim"]  # never auto-close


def test_openshift_is_not_claimed_as_tested() -> None:
    claims = {c["id"]: c for c in _script()["load"]()["claim"]}
    assert claims["SD-1"]["status"] == "pending-external-review"
    assert "not yet tested on a real OpenShift cluster" in claims["SD-1"]["note"]


def test_bad_rows_are_refused() -> None:
    script = _script()
    data = script["load"]()
    bad = {"claim": [
        {**data["claim"][0], "status": "mostly"},
        {**data["claim"][1], "claim": "x" * 300},
        {**data["claim"][2], "evidence": ["no/such/file"]},
        {**data["claim"][3], "status": "not-built", "note": ""},
        {**data["claim"][3]},
    ]}  # fmt: skip
    issues = " ".join(script["problems"](bad))
    for expected in ("not in", "at most", "does not exist", "needs a note", "listed twice"):
        assert expected in issues, expected
