#!/usr/bin/env python3
"""Handoff packs for outside reviewers, generated under docs/handoff/ (Milestone 11).

- translator/: every French catalog text and French UI string beside its English, who
  wrote the French, and the terminology terms each contains (french-text.csv, opens in
  Excel); the terminology list and the current terminology check report.
- security/: the ITSG-33 control matrix for Protected B (control, how the hub meets it,
  where in the code or configuration, evidence, status: met / partial / needs deployer
  action / not met (planned)), from docs/itsg-33/controls.toml.
- accessibility/: a WCAG 2.1 AA manual test checklist per screen and language (keyboard,
  NVDA screen reader, 200% zoom and reflow, contrast) with result columns to fill in.
- real-run/: written by hand (README.md); not generated.

Deterministic; `--check` fails if any generated file is stale (CI).

    uv run python scripts/handoff.py [--check]
"""

from __future__ import annotations

import csv
import io
import runpy
import sys
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs/handoff"
TERMS_CSV = ROOT / "data/terminology/terminology-en-fr.csv"
ITSG = ROOT / "docs/itsg-33/controls.toml"
FR_UI = ROOT / "services/control-centre/src/control_centre/locales/fr.toml"
STATUS = {
    "implemented": "met",
    "partial": "partial",
    "deployment": "needs deployer action",
    "planned": "not met (planned)",
}
# Screens of the control centre (web.SCREENS) plus the pages around them.
SCREENS = [
    ("Home and language choice", "/", "the first page; English / Français"),
    ("Sign in", "/en/sign-in", "sign-in page (or the demo person picker)"),
    ("1. Policy change", "/{lang}/policy-change", "compare two versions of a directive"),
    ("2. Impact report", "/{lang}/impact", "systems affected by a change, tasks, effort"),
    ("3. Review queue", "/{lang}/review", "the queue, batch accept, blind re-check, rollout plan"),
    ("3a. A finding", "/{lang}/review/<finding>", "evidence, verdict, the five decisions"),
    ("4. Decision log", "/{lang}/decision-log", "the hash-chained log and its verification"),
    ("5. System inventory", "/{lang}/inventory", "AI systems and their data gaps"),
    ("6. Rulebook drafts", "/{lang}/drafts", "drafted control changes, edit, approve, publish"),
    ("7. Data settings", "/{lang}/settings", "tenant data settings, governance lead"),
    ("8. Break-glass access", "/{lang}/break-glass", "request and approve emergency access"),
    ("9. Access log", "/{lang}/access-log", "who read evidence, admin actions"),
    ("10. Monitoring", "/{lang}/monitoring", "measures, thresholds, results, monitoring checks"),
    ("11. Other frameworks", "/{lang}/frameworks", "crosswalks, roll-ups, related checks"),
]  # fmt: skip
CHECKS = [
    ("Keyboard", "Every link, button and form field can be reached with Tab and Shift+Tab in a "
     "logical order and used with Enter or Space; the focus is always visible; nothing traps "
     "the focus; the 'Skip to main content' link works (WCAG 2.1.1, 2.1.2, 2.4.1, 2.4.3, 2.4.7)."),
    ("Screen reader (NVDA)", "With NVDA and Firefox or Chrome: the page title and the main "
     "heading are read; headings (H) and landmarks (D) let you move around; every form field "
     "says its label; tables read their caption and column headers; notices after an action "
     "are read; the page language is read correctly in English and in French (WCAG 1.1.1, "
     "1.3.1, 2.4.2, 2.4.6, 3.1.1, 3.3.2, 4.1.2, 4.1.3)."),
    ("Zoom 200% and reflow", "At 200% browser zoom nothing is cut off or overlaps and every "
     "function still works; at 400% (as on a 320 px wide screen) the page reads in one column "
     "without scrolling sideways, except data tables (WCAG 1.4.4, 1.4.10, 1.4.12)."),
    ("Contrast", "Text has a contrast of at least 4.5:1 (3:1 for large text); focus outlines, "
     "form borders, badges and other controls at least 3:1 against what is around them "
     "(WCAG 1.4.3, 1.4.11). A colour is never the only way something is shown (1.4.1)."),
]  # fmt: skip
RESULT_COLUMNS = ["Result (pass / fail / n.a.)", "Tester", "Date", "Notes"]


def _csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return "\ufeff" + out.getvalue()  # BOM: Excel opens the accents correctly


# --- translator ------------------------------------------------------------------------


def translator() -> dict[str, str]:
    term = runpy.run_path(str(ROOT / "scripts/terminology.py"))
    terms = term["load_terms"]()
    norm = term["norm"]
    owner_keys = set(tomllib.loads(FR_UI.read_text("utf-8"))["provenance"]
                     ["provided_by_project_owner"])  # fmt: skip
    rows = [["Source", "Place", "English", "French (current)", "French written by",
             "Terms in this text", "Translator's French", "Translator notes"]]  # fmt: skip
    for text in term["texts"]():
        kind, _, rest = text.place.partition(" ")
        if kind == "catalog":
            author = "project owner (golden set, paraphrase pending verification)"
        elif rest.startswith("fr.toml ") and rest.split(" ", 1)[1] in owner_keys:
            author = "project owner"
        else:
            author = "Claude Code, unverified"
        found = [t.term_id for t in terms if any(r.search(norm(text.en)) for r in t.en_res)]
        rows.append([kind, rest, text.en, text.fr, author, " ".join(found), "", ""])
    result = term["check"](terms, term["texts"]())
    table = "\n".join([
        f"| `french-text.csv` | {len(rows) - 1} texts: the five catalogs (checks, guidance, "
        "titles) and every UI string, generated text and rule label. Opens in Excel. Fill "
        "**Translator's French** and **Translator notes** where you change something. |",
        "| `terminology-en-fr.csv` | The terminology list (copy of "
        "`data/terminology/terminology-en-fr.csv`). Fill **Translator decision** and "
        "**Translator's French**: once filled, they override the French column and the hub "
        "checks every text against your choice. |",
        f"| `terminology-report.md` | Today's terminology check: {len(result.failures)} "
        f"failure(s) on Official terms, {len(result.warnings)} term(s) with variants to "
        "decide (every place listed). |",
    ])  # fmt: skip
    readme = f"""# Translator pack (generated: uv run python scripts/handoff.py)

Everything French the hub shows, beside its English, for a translator to review.

| File | What it is |
|---|---|
{table}

**French written by** says who wrote each text: the catalog texts are the project owner's
paraphrases (pending verification against the official French); most UI strings were
written by Claude Code and are unverified. Policy wording is never changed in the UI: send
changes to catalog texts back as golden-set CSV edits (column `Contrôle (FR)`, or
`Libellé final convenu` once agreed).

How to send it back: return both CSV files. The project imports your terminology
decisions as they are (`data/terminology/`) and applies text changes through the golden
set and the locale files; `make terminology` then checks every text against your choices.
"""
    return {
        "translator/french-text.csv": _csv(rows),
        "translator/terminology-en-fr.csv": TERMS_CSV.read_text("utf-8"),
        "translator/terminology-report.md": term["report"](result, terms),
        "translator/README.md": readme,
    }


# --- security --------------------------------------------------------------------------


def _split(paths: list[str]) -> tuple[list[str], list[str]]:
    evidence = [p for p in paths if "/tests" in p or p.startswith(("deploy/tests", ".github"))]
    return [p for p in paths if p not in evidence], evidence


def security() -> dict[str, str]:
    data: dict[str, Any] = tomllib.loads(ITSG.read_text("utf-8"))
    header = ["Control", "Family", "Name (unverified summary)", "How the hub meets it",
              "Where (code / configuration / docs)", "Evidence (tests / CI)", "Status",
              "What remains / deployer action"]  # fmt: skip
    rows = [header]
    counts: dict[str, int] = {}
    for c in data["control"]:
        where, evidence = _split(list(c.get("evidence", [])))
        status = STATUS[c["status"]]
        counts[status] = counts.get(status, 0) + 1
        name = c["name"].replace(" (unverified summary)", "")
        rows.append([c["id"], c["family"], name, c["how"], "; ".join(where),
                     "; ".join(evidence), status, c.get("gaps", "")])  # fmt: skip
    md = [
        "# ITSG-33 control matrix for Protected B (security handoff)",
        "",
        "Generated by `uv run python scripts/handoff.py` from `docs/itsg-33/controls.toml`.",
        "**First draft, needs security review.** Control names are short unverified summaries",
        "(the official ITSG-33 Annex 3A / NIST SP 800-53 text governs). Profile in mind:",
        "Protected B, medium integrity, medium availability. The same table is in",
        "`itsg33-protected-b.csv` for comments.",
        "",
        "Status: **met** (the hub does it, with tests), **partial** (part of it; what remains is",
        "stated), **needs deployer action** (the deploying organization or its platform must",
        "provide it), **not met (planned)** (not built yet).",
        "",
        "| Status | Controls |",
        "|---|---|",
        *[f"| {s} | {counts.get(s, 0)} |" for s in STATUS.values()],
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
    ]
    for row in rows[1:]:
        cells = [cell.replace("|", "\\|").replace("\n", " ") for cell in row]
        cells[4] = "<br>".join(f"`{p}`" for p in row[4].split("; ") if p)
        cells[5] = "<br>".join(f"`{p}`" for p in row[5].split("; ") if p)
        md.append("| " + " | ".join(cells) + " |")
    return {
        "security/itsg33-protected-b.md": "\n".join(md) + "\n",
        "security/itsg33-protected-b.csv": _csv(rows),
    }


# --- accessibility ---------------------------------------------------------------------


def accessibility() -> dict[str, str]:
    rows = [["Screen", "Address", "Language", "Check", "What to test", *RESULT_COLUMNS]]
    for screen, address, _ in SCREENS:
        for lang in ("EN", "FR"):
            path = address.replace("{lang}", lang.lower())
            for check, what in CHECKS:
                rows.append([screen, path, lang, check, what, "", "", "", ""])
    md = [
        "# WCAG 2.1 AA manual test checklist (accessibility handoff)",
        "",
        "Generated by `uv run python scripts/handoff.py`. The automated axe scans in CI already",
        "report zero violations on every screen in both languages (`make demo-ui`); these",
        "manual checks cover what a tool cannot. Record results in `wcag-checklist.csv`",
        f"({len(rows) - 1} rows: {len(SCREENS)} screens x 2 languages x {len(CHECKS)} checks).",
        "",
        "Set up: `make demo-all`, then open http://127.0.0.1:8004 (fictional users; use",
        "**Change person** in the header to see the screens of each role). Test in English",
        "and in French. Use NVDA (free) with Firefox or Chrome on Windows.",
        "",
        "## The four checks",
        "",
        *[f"- **{check}**: {what}" for check, what in CHECKS],
        "",
        "## Screens",
        "",
        "| Screen | Address | What is on it | Keyboard | NVDA | Zoom 200% / reflow | Contrast |",
        "|---|---|---|---|---|---|---|",
        *[f"| {s} | `{a}` | {d} | EN [ ] FR [ ] | EN [ ] FR [ ] | EN [ ] FR [ ] | EN [ ] FR [ ] |"
          for s, a, d in SCREENS],
        "",
    ]  # fmt: skip
    return {
        "accessibility/wcag-checklist.md": "\n".join(md),
        "accessibility/wcag-checklist.csv": _csv(rows),
    }


def files() -> dict[str, str]:
    return {**translator(), **security(), **accessibility()}


def main(argv: list[str]) -> int:
    stale = []
    for name, text in files().items():
        path = OUT / name
        if "--check" in argv:
            if not path.is_file() or path.read_text("utf-8") != text:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")
            print(f"wrote docs/handoff/{name}")
    for name in stale:
        print(f"docs/handoff/{name} is stale: run uv run python scripts/handoff.py")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
