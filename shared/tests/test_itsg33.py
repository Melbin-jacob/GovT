"""The first-draft ITSG-33 matrix: every row marked for security review, statuses from
a closed set, evidence paths that exist, the Markdown current, and the cross-tenant
exceptions taken from the access matrix."""

from __future__ import annotations

import runpy
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _script() -> dict[str, Any]:
    return runpy.run_path(str(ROOT / "scripts/itsg33.py"))


def test_the_draft_is_valid_and_current() -> None:
    script = _script()
    assert script["problems"]() == []
    assert (ROOT / "docs/itsg-33-draft.md").read_text("utf-8") == script["markdown"]()


def test_every_row_says_draft_needs_security_review() -> None:
    text = (ROOT / "docs/itsg-33-draft.md").read_text("utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| ") and "-" in line[:6]]
    controls = [r for r in rows if r.split("|")[1].strip()[:2].isalpha() and r.count("|") == 9]
    assert controls and all(r.rstrip(" |").endswith("draft, needs security review")
                            for r in controls)  # fmt: skip


def test_the_cross_tenant_exceptions_match_the_access_matrix() -> None:
    import tomllib

    exceptions = tomllib.loads((ROOT / "docs/access-matrix.toml").read_text("utf-8"))["exception"]
    text = (ROOT / "docs/itsg-33-draft.md").read_text("utf-8")
    for e in exceptions:
        for function in e["functions"]:
            assert f"`{function}`" in text, function


def test_bad_rows_are_refused() -> None:
    script = _script()
    data = script["load"]()
    bad = {**data, "review": "approved", "control": [
        {**data["control"][0], "status": "done"},
        {**data["control"][1], "evidence": ["no/such/file.py"]},
        {**data["control"][2], "status": "planned", "gaps": ""},
        {**data["control"][3], "name": "Separation of duties"},
    ]}  # fmt: skip
    issues = script["problems"](bad)
    assert any("review must be" in i for i in issues)
    assert any("not in" in i for i in issues)
    assert any("does not exist" in i for i in issues)
    assert any("must state its gap" in i for i in issues)
    assert any("unverified summary" in i for i in issues)
