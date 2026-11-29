#!/usr/bin/env python3
"""The first-draft ITSG-33 control matrix: docs/itsg-33/controls.toml -> docs/itsg-33-draft.md.

Every row is marked "draft, needs security review"; statuses are a closed set; every
evidence path must exist; the documented cross-tenant reads come from
docs/access-matrix.toml (one source). ``--check`` fails if the Markdown is stale.

    python3 scripts/itsg33.py [--check]
"""

from __future__ import annotations

import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs/itsg-33/controls.toml"
MATRIX = ROOT / "docs/access-matrix.toml"
DOC = ROOT / "docs/itsg-33-draft.md"
REVIEW = "draft, needs security review"
STATUSES = ("implemented", "partial", "deployment", "planned")


def load() -> dict[str, Any]:
    return tomllib.loads(SOURCE.read_text("utf-8"))


def problems(data: dict[str, Any] | None = None) -> list[str]:
    data = data if data is not None else load()
    out = []
    if data.get("review") != REVIEW:
        out.append(f"review must be {REVIEW!r}")
    seen = set()
    for c in data["control"]:
        cid = c.get("id", "?")
        if cid in seen:
            out.append(f"{cid}: listed twice")
        seen.add(cid)
        if c.get("status") not in STATUSES:
            out.append(f"{cid}: status {c.get('status')!r} not in {STATUSES}")
        if "(unverified summary)" not in c.get("name", ""):
            out.append(f"{cid}: the name must be marked (unverified summary)")
        for path in c.get("evidence", []):
            if not (ROOT / path).exists():
                out.append(f"{cid}: evidence {path} does not exist")
        if c.get("status") in ("partial", "deployment", "planned") and not c.get("gaps"):
            out.append(f"{cid}: a {c['status']} control must state its gap")
    return out


def counts(data: dict[str, Any] | None = None) -> dict[str, int]:
    data = data if data is not None else load()
    found = Counter(c["status"] for c in data["control"])
    return {s: found.get(s, 0) for s in STATUSES}


def markdown() -> str:
    data = load()
    exceptions = tomllib.loads(MATRIX.read_text("utf-8")).get("exception", [])
    by_status = counts(data)
    lines = [
        "# ITSG-33 control matrix: FIRST DRAFT (Protected B)",
        "",
        f"**Every row: {REVIEW}.** Generated from `docs/itsg-33/controls.toml` by",
        "`scripts/itsg33.py`. Written by Claude Code from the hub's design and code; the short",
        "control descriptions are unverified summaries, not the official ITSG-33 or",
        "NIST SP 800-53 wording, which governs. It is a starting point for the security",
        "assessment and authorization, not an assessment.",
        "",
        "Statuses: **implemented** (in the hub, with tests), **partial** (gap stated),",
        "**deployment** (the organization or its platform provides it), **planned** (not built).",
        "",
        "| Status | Rows |",
        "|---|---|",
        *[f"| {s} | {n} |" for s, n in by_status.items()],
        f"| **total** | **{sum(by_status.values())}** |",
        "",
        "| Control | Family | Description | Status | How the hub meets it | Evidence | Gaps "
        "| Review |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in data["control"]:
        evidence = "<br>".join(f"`{e}`" for e in c["evidence"])
        lines.append(f"| {c['id']} | {c['family']} | {c['name']} | {c['status']} | {c['how']} "
                     f"| {evidence} | {c.get('gaps') or '-'} | {REVIEW} |")  # fmt: skip
    lines += [
        "",
        "## Documented exceptions: cross-tenant reads (AC-3, AC-4)",
        "",
        "The only places where a service reads across tenants (row-level security widened in",
        "code; `scripts/access_matrix.py` fails on any other). Same list as",
        f"`docs/access-matrix.md`. Review: {REVIEW}.",
        "",
        "| # | Service | Code | Reads | Returns | Why |",
        "|---|---|---|---|---|---|",
    ]
    for i, e in enumerate(exceptions, start=1):
        code = "<br>".join(f"`{f}`" for f in e["functions"])
        lines.append(f"| {i} | {e['service']} | {code} | {e['reads']} | {e['returns']} "
                     f"| {e['why']} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    issues = problems()
    for issue in issues:
        print(issue)
    if issues:
        return 1
    text = markdown()
    if "--check" in argv:
        if not DOC.exists() or DOC.read_text("utf-8") != text:
            print("docs/itsg-33-draft.md is stale: run scripts/itsg33.py")
            return 1
        return 0
    DOC.write_text(text, "utf-8")
    print(f"wrote {DOC.relative_to(ROOT)}: {counts()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
