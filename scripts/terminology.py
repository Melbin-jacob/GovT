#!/usr/bin/env python3
"""Terminology check (claim TR-5): French catalog text, French UI strings and the demo
video's French narration against data/terminology/terminology-en-fr.csv. Run by
`make check` (target `terminology`).

How a term is checked: every French text is paired with its English counterpart (the same
control and part in the EN and FR catalogs; the same key in the EN and FR locale files; the
same scene in the EN and FR demo video scripts).
Where the English mentions a term, the French should use the term's French.

- Official terms (and any term a translator has decided): FAIL when the English mentions
  the term and the French does not use the listed French. Exit code 1.
- Likely and Verify terms: WARN, never fail, when the French varies: every place each
  variant appears is listed (the listed French and the variants quoted in the Notes, e.g.
  "données d'apprentissage" vs "données d'entraînement"), plus pairs whose French differs.

A translator's decision overrides the list: when "Translator's French" is filled, it
replaces the French column; when "Translator decision" is filled, the term is decided and
checked like an Official one.

Matching is plain text, case-insensitive for words (abbreviations are case-sensitive),
apostrophes normalized, plural/feminine endings (s, x, e, es) allowed on each word.

    uv run python scripts/terminology.py [--report PATH] [--quiet]
"""

from __future__ import annotations

import csv
import json
import re
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMS = ROOT / "data/terminology/terminology-en-fr.csv"
CATALOGS = ("dadm-section6", "psd", "aia", "gc-ai-strategy", "gc-ai-principles")
LOCALES = (  # (EN file, FR file, table)
    ("services/control-centre/src/control_centre/locales/en.toml",
     "services/control-centre/src/control_centre/locales/fr.toml", "strings"),
    ("services/rulebook/src/rulebook/locales/explanations.en.toml",
     "services/rulebook/src/rulebook/locales/explanations.fr.toml", "templates"),
    ("services/assessment-engine/src/assessment_engine/locales/messages.en.toml",
     "services/assessment-engine/src/assessment_engine/locales/messages.fr.toml", "messages"),
    ("services/connector-hub/src/connector_hub/locales/notifications.en.toml",
     "services/connector-hub/src/connector_hub/locales/notifications.fr.toml", "messages"),
)  # fmt: skip
DECIDED = ("Official",)
SUFFIX = r"(?:s|x|e|es)?"


@dataclass
class Term:
    term_id: str
    english: list[str]
    french: list[str]
    confidence: str
    decided: bool
    variants: list[str] = field(default_factory=list)  # other French forms (from the Notes)
    en_res: list[re.Pattern[str]] = field(default_factory=list)
    fr_res: dict[str, re.Pattern[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Text:
    place: str  # e.g. "catalog dadm-section6 DADM-6.3.4-A statement", "ui fr.toml nav.log"
    en: str
    fr: str


def norm(text: str) -> str:
    text = text.replace(chr(0x2019), "'").replace(chr(0xA0), " ")  # typographic forms
    return re.sub(r"\s+", " ", text).strip()


def _is_abbreviation(text: str) -> bool:
    return len(text.split()) <= 3 and any(c.isupper() for c in text)


def forms(cell: str) -> list[str]:
    """'Name (ABBR)' -> ['Name', 'ABBR']; 'a, b' -> ['a', 'b']; an explanatory
    parenthesis (lower case, e.g. '(one testable requirement)') is dropped."""
    cell = norm(cell)
    out: list[str] = []
    paren = re.search(r"\(([^)]*)\)\s*$", cell)
    if paren:
        cell = cell[: paren.start()].strip()
        if _is_abbreviation(paren.group(1)):
            out.append(paren.group(1).strip())
    parts = [p.strip() for p in cell.split(", ") if p.strip()]
    # "examinateur, examinatrice": one-word alternatives; any other comma is part of a phrase
    if not all(len(p.split()) == 1 for p in parts):
        parts = [cell]
    return parts + out


def pattern(phrase: str) -> re.Pattern[str]:
    """Words with optional plural/feminine endings; abbreviations exact and case-sensitive."""
    words = norm(phrase).split(" ")
    if _is_abbreviation(phrase) and phrase.upper() == phrase.replace("Plus", "PLUS").upper():
        body = r"\s+".join(re.escape(w) for w in words)
        return re.compile(rf"(?<!\w){body}(?!\w)")
    body = r"\s+".join(re.escape(w) + (SUFFIX if w[-1:].isalpha() else "") for w in words)
    return re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)


def load_terms(path: Path = TERMS) -> list[Term]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    terms = []
    for row in rows:
        french_cell = (row.get("Translator's French") or "").strip() or row["Français"]
        decided = bool((row.get("Translator decision") or "").strip())
        confidence = row["Confidence"].strip()
        french = forms(french_cell)
        quoted = re.findall(r'"([^"]+)"', row.get("Notes") or "")
        variants = [q for q in quoted if norm(q).lower() not in {f.lower() for f in french}]
        term = Term(row["Term ID"], forms(row["English"]), french, confidence,
                    decided or confidence in DECIDED, variants)  # fmt: skip
        term.en_res = [pattern(e) for e in term.english]  # each with its own case rule
        term.fr_res = {f: pattern(f) for f in [*term.french, *term.variants]}
        terms.append(term)
    return terms


def _catalog_texts() -> Iterator[Text]:
    for name in CATALOGS:
        docs = {
            lang: json.loads((ROOT / f"data/catalogs/{name}.{lang}.json").read_text("utf-8"))
            for lang in ("en", "fr")
        }
        en, fr = docs["en"]["catalog"], docs["fr"]["catalog"]
        for key in ("title", "remarks"):
            yield Text(f"catalog {name} metadata {key}", en["metadata"][key], fr["metadata"][key])
        fr_groups = {g["id"]: g for g in fr.get("groups", [])}
        for group in en.get("groups", []):
            fgroup = fr_groups[group["id"]]
            yield Text(f"catalog {name} group {group['id']} title", group["title"], fgroup["title"])
            fr_controls = {c["id"]: c for c in fgroup.get("controls", [])}
            for control in group.get("controls", []):
                fparts = {
                    p["name"]: p["prose"] for p in fr_controls[control["id"]].get("parts", [])
                }
                for part in control.get("parts", []):
                    if part["name"] in fparts:
                        yield Text(f"catalog {name} {control['id']} {part['name']}",
                                   part["prose"], fparts[part["name"]])  # fmt: skip


def _locale_texts() -> Iterator[Text]:
    for en_path, fr_path, table in LOCALES:
        en = tomllib.loads((ROOT / en_path).read_text("utf-8")).get(table, {})
        fr = tomllib.loads((ROOT / fr_path).read_text("utf-8")).get(table, {})
        for key, value in fr.items():
            if isinstance(value, str) and isinstance(en.get(key), str):
                yield Text(f"ui {Path(fr_path).name} {key}", en[key], value)
    for path in sorted((ROOT / "data/rules").glob("*.rules.toml")):
        data = tomllib.loads(path.read_text("utf-8"))
        for name, fact in data.get("facts", {}).items():
            yield Text(f"rules {path.name} fact {name}", fact.get("en", ""), fact.get("fr", ""))
        for rule in data.get("rule", []):
            yield Text(
                f"rules {path.name} {rule['control']}", rule.get("en", ""), rule.get("fr", "")
            )


def _video_texts() -> Iterator[Text]:
    """The demo video's narration (data/demo-video/script.{en,fr}.toml), scene by scene."""
    en, fr = (tomllib.loads((ROOT / f"data/demo-video/script.{lang}.toml").read_text("utf-8"))
              for lang in ("en", "fr"))  # fmt: skip
    fr_scenes = {s["id"]: s for s in fr.get("scene", [])}
    for scene in en.get("scene", []):
        other = fr_scenes.get(scene["id"], {})
        for key in ("title", "narration"):
            yield Text(f"video scene {scene['id']} {key}", scene.get(key, ""), other.get(key, ""))
    for card in ("title_card", "end_card", "scene5_card"):
        yield Text(f"video {card}", " / ".join(en.get(card, {}).get("lines", [])),
                   " / ".join(fr.get(card, {}).get("lines", [])))  # fmt: skip


def texts() -> list[Text]:
    return [t for t in (*_catalog_texts(), *_locale_texts(), *_video_texts()) if t.fr]


@dataclass
class Result:
    failures: list[str] = field(default_factory=list)
    warnings: dict[str, list[str]] = field(default_factory=dict)  # term -> lines


def check(terms: list[Term], corpus: list[Text]) -> Result:
    result = Result()
    for term in terms:
        expected = [term.fr_res[f] for f in term.french]

        def mentions(t: Text, term: Term = term) -> bool:
            return any(r.search(norm(t.en)) for r in term.en_res)

        differs = [
            t for t in corpus if mentions(t) and not any(r.search(norm(t.fr)) for r in expected)
        ]
        label = f"{term.term_id} {term.english[0]!r} -> {' / '.join(term.french)!r}"
        if term.decided:
            for t in differs:
                result.failures.append(f"{label}: {t.place}: French is {norm(t.fr)[:140]!r}")
            continue
        found = {
            form: [t.place for t in corpus if rx.search(norm(t.fr))]
            for form, rx in term.fr_res.items()
        }
        in_use = {form: places for form, places in found.items() if places}
        if len(in_use) < 2 and not differs:
            continue  # one form used consistently: nothing to decide
        lines = [
            f"{term.confidence}: variants in use: {', '.join(repr(f) for f in in_use) or 'none'}"
        ]
        for form, places in in_use.items():
            lines.append(f"{form!r} in {len(places)} place(s):")
            lines += [f"  - {p}" for p in places]
        if differs:
            lines.append(f"English mentions the term but the French uses none of {term.french!r} "
                         f"in {len(differs)} place(s):")  # fmt: skip
            lines += [f"  - {t.place}: {norm(t.fr)[:120]!r}" for t in differs]
        result.warnings[label] = lines
    return result


def report(result: Result, terms: list[Term]) -> str:
    out = ["# Terminology check (data/terminology/terminology-en-fr.csv)", ""]
    decided = sum(1 for t in terms if t.decided)
    out.append(f"{len(terms)} terms: {decided} checked as Official or translator-decided, "
               f"{len(terms) - decided} Likely/Verify (warnings only).")  # fmt: skip
    out += ["", f"## FAIL ({len(result.failures)})", ""]
    out += [f"- {f}" for f in result.failures] or ["None."]
    out += ["", f"## WARN ({len(result.warnings)} terms)", ""]
    for label, lines in result.warnings.items():
        out.append(f"### {label}")
        out += [f"- {lines[0]}", *[f"  {line}" for line in lines[1:]], ""]
    if not result.warnings:
        out.append("None.")
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    terms = load_terms()
    result = check(terms, texts())
    text = report(result, terms)
    if "--report" in argv:
        Path(argv[argv.index("--report") + 1]).write_text(text, "utf-8")
    if "--quiet" in argv:
        print(f"terminology: {len(result.failures)} FAIL, {len(result.warnings)} WARN")
    else:
        print(text)
    for failure in result.failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if result.failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
