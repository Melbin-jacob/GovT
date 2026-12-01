"""STRAT-EXP-03 (approved tool AND training) needs both facts: either one missing gives
unable-to-determine, never a guess; the training fact is the one shared with DADM-6.3.8."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from assessment_engine import rules

REPO = Path(__file__).resolve().parents[3]
RULES = rules.load_rules(REPO / "data/rules", "gc-ai-strategy")
AS_OF = date(2026, 12, 1)


def _assess(**facts: Any) -> rules.RuleOutcome:
    return rules.assess_rule(
        RULES, "STRAT-EXP-03", {k: rules.Fact(v, "test") for k, v in facts.items()}, AS_OF
    )


def test_both_halves_present_and_met() -> None:
    out = _assess(approved_tool_used=True, roles_trained_ratio=1.0)
    assert out.verdict == "met"
    assert out.facts_used == {"approved_tool_used": True, "roles_trained_ratio": 1.0}


def test_approved_tool_fact_missing_is_unable_to_determine() -> None:
    out = _assess(roles_trained_ratio=1.0)  # training alone never meets the check
    assert (out.verdict, out.missing) == ("unable-to-determine", ["approved_tool_used"])
    assert out.confidence is None


def test_training_fact_missing_is_unable_to_determine() -> None:
    out = _assess(approved_tool_used=True)  # an approved tool alone never meets it
    assert (out.verdict, out.missing) == ("unable-to-determine", ["roles_trained_ratio"])
    assert out.confidence is None


def test_both_facts_missing() -> None:
    out = _assess()
    assert out.verdict == "unable-to-determine"
    assert out.missing == ["approved_tool_used", "roles_trained_ratio"]


@pytest.mark.parametrize(
    ("tool", "ratio", "verdict"),
    [
        (False, 1.0, "not-met"),  # trained, but the tool is not approved
        (True, 0.5, "partially-met"),  # approved tool, some roles trained
        (True, 0.0, "not-met"),  # approved tool, nobody trained
        (False, 0.5, "not-met"),
    ],
)
def test_one_half_failing(tool: bool, ratio: float, verdict: str) -> None:
    assert _assess(approved_tool_used=tool, roles_trained_ratio=ratio).verdict == verdict
