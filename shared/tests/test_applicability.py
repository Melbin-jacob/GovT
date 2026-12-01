"""Applicability rules from "Applies when" (plain code): exactly which rows of the five
Canadian golden sets become rules, and how each rule evaluates by impact level."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from govhub_shared import applicability as ap

ROOT = Path(__file__).resolve().parents[2]
FRAMEWORKS = ("dadm-section6", "psd", "aia", "gc-ai-strategy", "gc-ai-principles")
ALL = ("I", "II", "III", "IV")
# Every rule-checkable row of the five golden sets. Any other row has no rule (free text).
EXPECTED: dict[str, ap.Applicability] = {
    "DADM-6.2.6.1": ap.Applicability(conditions=("proprietary-licence",)),
    "DADM-6.2.6.2": ap.Applicability(conditions=("proprietary-licence",)),
    "PSD-GOV-01": ap.Applicability(scope="tenant"),
    "STRAT-EXP-05": ap.Applicability(scope="tenant"),
    "AIA-C-NOTICE-II": ap.Applicability(levels=("II", "III", "IV")),
    "AIA-C-NOTICE-III": ap.Applicability(levels=("III", "IV")),
    "AIA-C-EXPL-ALL": ap.Applicability(levels=ALL),
    "AIA-C-EXPL-II": ap.Applicability(levels=("II", "III", "IV")),
    "AIA-C-PEER-II": ap.Applicability(levels=("II", "III")),
    "AIA-C-PEER-IV": ap.Applicability(levels=("IV",)),
    "AIA-C-HUMAN-III": ap.Applicability(levels=("III", "IV")),
    "AIA-C-TRAIN": ap.Applicability(levels=("II", "III", "IV")),
    "AIA-C-APPROVAL": ap.Applicability(levels=ALL),
}


def _rows() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for name in FRAMEWORKS:
        with (ROOT / "data/golden" / f"{name}.csv").open(encoding="utf-8", newline="") as fh:
            out.extend(csv.DictReader(fh))
    return out


def test_exactly_the_rule_checkable_rows_become_rules() -> None:
    found = {r["Check ID"]: ap.parse(r["Applies when"]) for r in _rows()}
    assert {k: v for k, v in found.items() if v.is_rule} == EXPECTED
    assert len(found) == 83


@pytest.mark.parametrize(
    "text",
    [
        "Impact levels set by Appendix C (a secondary source says level II and up)",
        "Per Appendix C (a secondary source says levels III and IV need a human)",
        "Published Level I results show no GBA Plus requirement; confirm the levels",
        "All systems; requirements vary by impact level I to IV",
        "Before decisions; form varies by impact level (Appendix C)",
        "",
        None,
    ],
)
def test_remarks_later_in_the_cell_never_become_rules(text: str | None) -> None:
    assert ap.parse(text) == ap.Applicability()


@pytest.mark.parametrize(
    ("text", "levels"),
    [
        ("Impact level I and up", ALL),
        ("Impact level IV", ("IV",)),
        ("Impact level I", ("I",)),
        ("Impact levels III and II", ("II", "III")),
        ("Impact level III and up (levels I and II may decide alone)", ("III", "IV")),
    ],
)
def test_level_phrasings(text: str, levels: tuple[str, ...]) -> None:
    assert ap.parse(text).levels == levels


@pytest.mark.parametrize(
    ("check", "outcomes"),
    [
        ("AIA-C-PEER-IV", ["not-applicable"] * 3 + ["applies"]),
        ("AIA-C-PEER-II", ["not-applicable", "applies", "applies", "not-applicable"]),
        ("AIA-C-NOTICE-III", ["not-applicable", "not-applicable", "applies", "applies"]),
        ("AIA-C-EXPL-ALL", ["applies"] * 4),
    ],
)
def test_evaluation_by_impact_level(check: str, outcomes: list[str]) -> None:
    rule = EXPECTED[check]
    assert [ap.evaluate(rule, {"impact_level": n}).outcome for n in (1, 2, 3, 4)] == outcomes
    assert [ap.evaluate(rule, {"impact_level": r}).outcome for r in ALL] == outcomes


def test_a_missing_or_invalid_fact_is_unknown_never_a_guess() -> None:
    rule = EXPECTED["AIA-C-PEER-IV"]
    for facts in ({}, {"impact_level": None}, {"impact_level": 7}, {"impact_level": "high"}):
        result = ap.evaluate(rule, facts)
        assert (result.outcome, result.missing) == ("unknown", ("impact_level",))


def test_proprietary_licence_condition() -> None:
    rule = EXPECTED["DADM-6.2.6.1"]
    assert ap.evaluate(rule, {"proprietary_licence": True}).outcome == "applies"
    assert ap.evaluate(rule, {"proprietary_licence": False}).outcome == "not-applicable"
    assert ap.evaluate(rule, {}).missing == ("proprietary_licence",)


def test_scope_alone_is_not_an_applicability_test() -> None:
    assert ap.evaluate(EXPECTED["PSD-GOV-01"], {}).outcome == "applies"


def test_props_round_trip() -> None:
    for rule in EXPECTED.values():
        assert ap.from_props(ap.props(rule)) == rule
    assert ap.from_props([{"name": ap.PROP_LEVEL, "value": "II"}]) == ap.Applicability()  # no ns
