#!/usr/bin/env python3
"""Status of the proposal's claims: docs/claims.toml -> docs/claims.md.

Strict rules: statuses from a closed set; every claim a short paraphrase (the proposal is
not in the repository and is never quoted at length); every evidence path exists; every
claim that is not "proven" says why in a note. ``--check`` fails if docs/claims.md is stale.

    uv run python scripts/claims.py [--check]
"""

from __future__ import annotations

import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs/claims.toml"
DOC = ROOT / "docs/claims.md"
STATUSES = {
    "proven": "Proven",
    "pending-real-data": "Pending real data",
    "pending-external-review": "Pending external review",
    "not-built": "Not built",
    "cut": "Cut (to be removed from the proposal)",
}
PREFIXES = ("ES-", "DEMO-", "SD-", "INT-", "RT-", "TR-", "HW-")
MAX_CLAIM = 160


def load() -> dict[str, Any]:
    return tomllib.loads(SOURCE.read_text("utf-8"))


def problems(data: dict[str, Any] | None = None) -> list[str]:
    data = data if data is not None else load()
    out, seen = [], set()
    for c in data["claim"]:
        cid = c.get("id", "?")
        if cid in seen:
            out.append(f"{cid}: listed twice")
        seen.add(cid)
        if not cid.startswith(PREFIXES):
            out.append(f"{cid}: ID must start with one of {PREFIXES}")
        if c.get("status") not in STATUSES:
            out.append(f"{cid}: status {c.get('status')!r} not in {sorted(STATUSES)}")
        if len(c.get("claim", "")) > MAX_CLAIM:
            out.append(f"{cid}: paraphrase the claim in at most {MAX_CLAIM} characters")
        if not c.get("evidence"):
            out.append(f"{cid}: give the evidence (or, if not built, where it would be)")
        for path in c.get("evidence", []):
            if not (ROOT / path).exists():
                out.append(f"{cid}: evidence {path} does not exist")
        if c.get("status") != "proven" and not c.get("note"):
            out.append(f"{cid}: a claim that is not proven needs a note saying why")
    return out


def counts(data: dict[str, Any] | None = None) -> dict[str, int]:
    found = Counter(c["status"] for c in (data or load())["claim"])
    return {s: found.get(s, 0) for s in STATUSES}


def markdown() -> str:
    data = load()
    by_status = counts(data)
    lines = [
        "# Status of claims",
        "",
        "Each claim of the solution proposal, paraphrased and referenced by a short ID",
        "(the proposal is not in this repository), with its evidence and a strict status.",
        "Generated from `docs/claims.toml` by `scripts/claims.py`; CI checks it is current",
        "and that every evidence path exists.",
        "",
        "- **Proven**: built and shown by a test or CI job, on synthetic data.",
        "- **Pending real data**: built; showing it needs real data, a real ServiceNow",
        "  instance or a real model (only synthetic or mock so far).",
        "- **Pending external review**: built; showing it needs someone outside the project",
        "  (security assessment, an OpenShift cluster, French reviewers, annotators).",
        "- **Not built**: not in the code (verified by searching it).",
        "- **Cut**: the project owner decided not to build it; to be removed from the proposal.",
        "",
        "Kubernetes/OpenShift: tested on kind with restricted pod security and random UIDs;",
        "not yet tested on a real OpenShift cluster.",
        "",
        "| Status | Claims |",
        "|---|---|",
        *[f"| {STATUSES[s]} | {n} |" for s, n in by_status.items()],
        f"| **Total** | **{sum(by_status.values())}** |",
        "",
        "ID prefixes: ES executive summary, DEMO demo, SD solution design, INT integrations,",
        "RT requirement traceability, TR trustworthiness, HW how it works.",
        "",
        "| ID | Claim (paraphrased) | Status | Evidence | Note |",
        "|---|---|---|---|---|",
    ]
    for c in data["claim"]:
        evidence = "<br>".join(f"`{e}`" for e in c["evidence"])
        lines.append(f"| {c['id']} | {c['claim']} | {STATUSES[c['status']]} | {evidence} "
                     f"| {c.get('note', '')} |")  # fmt: skip
    not_built = [c for c in data["claim"] if c["status"] == "not-built"]
    lines += ["", "## Not built (for decision)", ""]
    lines += [f"- **{c['id']}** {c['claim']}. {c.get('note', '')}".rstrip() for c in not_built]
    cut = [c for c in data["claim"] if c["status"] == "cut"]
    lines += ["", "## Cut (to be removed from the proposal)", ""]
    lines += [f"- **{c['id']}** {c['claim']}. {c.get('note', '')}".rstrip() for c in cut]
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
            print("docs/claims.md is stale: run scripts/claims.py")
            return 1
        return 0
    DOC.write_text(text, "utf-8")
    print(f"wrote {DOC.relative_to(ROOT)}: {counts()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
