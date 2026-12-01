"""Terminology check (TR-5): Official terms fail when translated differently; Likely and
Verify terms only warn, listing every place each variant appears; a translator's decision
overrides the list. Synthetic fixtures, plus the real list against the real text."""

from __future__ import annotations

import csv
import runpy
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
M: dict[str, Any] = runpy.run_path(str(ROOT / "scripts/terminology.py"))
HEADER = ["Term ID", "English", "Français", "Category", "Where it appears", "Confidence",
          "Notes", "Translator decision", "Translator's French", "Translator notes"]  # fmt: skip


def _terms(tmp_path: Path, *rows: dict[str, str]) -> list[Any]:
    path = tmp_path / "terms.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow({h: row.get(h, "") for h in HEADER})
    return list(M["load_terms"](path))


def _text(place: str, en: str, fr: str) -> Any:
    return M["Text"](place, en, fr)


AIA = {"Term ID": "T-1", "English": "Algorithmic Impact Assessment (AIA)",
       "Français": "évaluation de l'incidence algorithmique (EIA)", "Confidence": "Official"}  # fmt: skip
TRAIN = {"Term ID": "T-2", "English": "training data", "Français": "données d'entraînement",
         "Confidence": "Verify",
         "Notes": 'The golden set uses both "données d\'apprentissage" and "données d\'entraînement".'}  # fmt: skip


def test_an_official_term_translated_differently_fails(tmp_path: Path) -> None:
    corpus = [
        _text("a", "The AIA is approved.", "L'EIA est approuvée."),  # abbreviation: fine
        _text(
            "b",
            "An Algorithmic Impact Assessment is done.",
            "Une évaluation de l'incidence algorithmique est faite.",
        ),
        _text("c", "The AIA is published.", "L'évaluation d'impact est publiée."),  # wrong
    ]
    result = M["check"](_terms(tmp_path, AIA), corpus)
    assert len(result.failures) == 1 and "c: French is" in result.failures[0]
    assert result.warnings == {}


def test_likely_and_verify_terms_warn_with_every_place(tmp_path: Path) -> None:
    corpus = [
        _text("dadm", "Training data are validated.", "Les données d'apprentissage sont validées."),
        _text("gp1", "Training data are lawful.", "Les données d'entraînement sont légales."),
        _text("gp2", "Publish training data.", "Publier les données d'entraînement."),
    ]
    result = M["check"](_terms(tmp_path, TRAIN), corpus)
    assert result.failures == []  # never fails
    (lines,) = result.warnings.values()
    text = "\n".join(lines)
    assert '"données d\'entraînement" in 2 place(s)' in text and "- gp1" in text and "- gp2" in text
    assert '"données d\'apprentissage" in 1 place(s)' in text and "- dadm" in text


def test_a_consistent_likely_term_gives_no_warning(tmp_path: Path) -> None:
    corpus = [_text("x", "Training data are lawful.", "Les données d'entraînement sont légales.")]
    assert M["check"](_terms(tmp_path, TRAIN), corpus).warnings == {}


def test_the_translator_decision_overrides_column_c(tmp_path: Path) -> None:
    decided = {**TRAIN, "Translator decision": "Use the DADM wording",
               "Translator's French": "données d'apprentissage"}  # fmt: skip
    corpus = [
        _text("dadm", "Training data are validated.", "Les données d'apprentissage sont validées."),
        _text("gp", "Training data are lawful.", "Les données d'entraînement sont légales."),
    ]
    result = M["check"](_terms(tmp_path, decided), corpus)
    assert [f.split(":")[1].strip() for f in result.failures] == ["gp"]  # now checked as decided
    assert result.warnings == {}


def test_plural_and_feminine_forms_match(tmp_path: Path) -> None:
    term = {"Term ID": "T-3", "English": "automated decision system",
            "Français": "système décisionnel automatisé", "Confidence": "Official"}  # fmt: skip
    corpus = [_text("p", "Automated decision systems are used.",
                    "Les systèmes décisionnels automatisés sont utilisés.")]  # fmt: skip
    assert M["check"](_terms(tmp_path, term), corpus).failures == []


def test_the_real_list_passes_on_the_real_text() -> None:
    terms = M["load_terms"]()
    assert len(terms) == 40 and sum(t.decided for t in terms) == 16
    result = M["check"](terms, M["texts"]())
    assert result.failures == [], result.failures
    labels = " ".join(result.warnings)
    assert "T-022" in labels and "T-021" in labels  # the variants the list calls out


def test_confidence_counts_are_read_from_column_f() -> None:
    """Pinned against the supplied list: 16 Official, 15 Likely, 9 Verify (column F,
    "Confidence"); a change to the list must update these on purpose."""
    with (ROOT / "data/terminology/terminology-en-fr.csv").open(encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        assert header[5] == "Confidence"
        column_f = [row[5] for row in reader]
    assert Counter(column_f) == {"Official": 16, "Likely": 15, "Verify": 9}
    terms = M["load_terms"]()
    assert Counter(t.confidence for t in terms) == Counter(column_f)
    official = sorted(t.term_id for t in terms if t.confidence == "Official")
    assert official == [
        "T-001", "T-002", "T-003", "T-004", "T-005", "T-006", "T-009", "T-010",
        "T-012", "T-013", "T-014", "T-015", "T-016", "T-017", "T-020", "T-029",
    ]  # fmt: skip
    # Checked as Official: exactly these 16 while no translator decision is filled.
    assert sorted(t.term_id for t in terms if t.decided) == official
