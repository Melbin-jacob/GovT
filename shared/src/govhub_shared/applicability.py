"""Applicability rules read from a check's "Applies when" text, by plain code (Milestone 10).

Only a few fixed phrasings are rule-checkable; each is matched at the START of the English
cell, so a remark later in the cell (for example "a secondary source says level II and
up") never becomes a rule. Anything else stays free-text guidance, judged by people.

- ``Impact level II and up``      -> levels II, III, IV
- ``Impact levels II and III``    -> levels II, III
- ``Impact level IV``             -> level IV
- ``All impact levels``           -> levels I to IV (stated explicitly in the catalog)
- ``Only if a proprietary licence is used`` -> condition ``proprietary-licence``
- ``Department level: assessed once per tenant`` -> scope ``tenant``

In a catalog these are namespaced control props: ``applies-impact-level`` (one per level),
``applies-condition`` and ``assessment-scope``. Evaluation needs the system's facts
``impact_level`` (1 to 4) and ``proprietary_licence`` (true/false); a missing fact gives
"unknown", never a guess.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from govhub_shared import OSCAL_NS

LEVELS: tuple[str, ...] = ("I", "II", "III", "IV")
LEVEL_NUMBER: dict[str, int] = {name: i + 1 for i, name in enumerate(LEVELS)}
CONDITIONS: dict[str, str] = {"proprietary-licence": "proprietary_licence"}  # code -> fact
SCOPES: tuple[str, ...] = ("system", "tenant")
PROP_LEVEL = "applies-impact-level"
PROP_CONDITION = "applies-condition"
PROP_SCOPE = "assessment-scope"

_LEVEL = r"(IV|III|II|I)"
_AND_UP = re.compile(rf"^Impact level {_LEVEL} and up\b")
_PAIR = re.compile(rf"^Impact levels {_LEVEL} and {_LEVEL}\b")
_ONE = re.compile(rf"^Impact level {_LEVEL}(?=$|[ ;,.(])(?! and)")
_ALL = re.compile(r"^All impact levels\b")
_PROPRIETARY = re.compile(r"^Only if a proprietary licence is used\b")
_TENANT = re.compile(r"^Department level: assessed once per tenant\b")

Outcome = Literal["applies", "not-applicable", "unknown"]


@dataclass(frozen=True)
class Applicability:
    levels: tuple[str, ...] = ()  # empty: no level rule
    conditions: tuple[str, ...] = ()
    scope: str = "system"

    @property
    def is_rule(self) -> bool:
        return bool(self.levels or self.conditions or self.scope != "system")


@dataclass(frozen=True)
class Evaluation:
    outcome: Outcome
    reason: str  # code: "level", "condition", "no-rule", "applies"
    missing: tuple[str, ...] = ()
    facts_used: tuple[tuple[str, Any], ...] = ()


def _span(first: str, last: str) -> tuple[str, ...]:
    a, b = LEVEL_NUMBER[first], LEVEL_NUMBER[last]
    return LEVELS[min(a, b) - 1 : max(a, b)]


def parse(applies_when: str | None) -> Applicability:
    """The rule in an English "Applies when" cell, or no rule."""
    text = (applies_when or "").strip()
    if m := _AND_UP.match(text):
        return Applicability(levels=_span(m.group(1), "IV"))
    if m := _PAIR.match(text):
        return Applicability(levels=_span(m.group(1), m.group(2)))
    if m := _ONE.match(text):
        return Applicability(levels=(m.group(1),))
    if _ALL.match(text):
        return Applicability(levels=LEVELS)
    if _PROPRIETARY.match(text):
        return Applicability(conditions=("proprietary-licence",))
    if _TENANT.match(text):
        return Applicability(scope="tenant")
    return Applicability()


def props(rule: Applicability) -> list[dict[str, str]]:
    out = [{"name": PROP_LEVEL, "ns": OSCAL_NS, "value": level} for level in rule.levels]
    out += [{"name": PROP_CONDITION, "ns": OSCAL_NS, "value": c} for c in rule.conditions]
    if rule.scope != "system":
        out.append({"name": PROP_SCOPE, "ns": OSCAL_NS, "value": rule.scope})
    return out


def from_props(control_props: Iterable[Mapping[str, Any]]) -> Applicability:
    levels: list[str] = []
    conditions: list[str] = []
    scope = "system"
    for prop in control_props:
        if prop.get("ns") != OSCAL_NS:
            continue
        name, value = prop.get("name"), str(prop.get("value"))
        if name == PROP_LEVEL and value in LEVEL_NUMBER:
            levels.append(value)
        elif name == PROP_CONDITION and value in CONDITIONS:
            conditions.append(value)
        elif name == PROP_SCOPE and value in SCOPES:
            scope = value
    return Applicability(tuple(levels), tuple(conditions), scope)


def level_name(value: Any) -> str | None:
    """1..4 or "I".."IV" -> "I".."IV"; anything else -> None."""
    if isinstance(value, str) and value in LEVEL_NUMBER:
        return value
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return LEVELS[number - 1] if 1 <= number <= len(LEVELS) else None


def evaluate(rule: Applicability, facts: Mapping[str, Any]) -> Evaluation:
    """Does the check apply to a system with these facts (fact name -> value)?"""
    if not (rule.levels or rule.conditions):
        return Evaluation("applies", "no-rule")
    used: list[tuple[str, Any]] = []
    missing: list[str] = []
    if rule.levels:
        level = level_name(facts.get("impact_level"))
        if level is None:
            missing.append("impact_level")
        else:
            used.append(("impact_level", facts["impact_level"]))
            if level not in rule.levels:
                return Evaluation("not-applicable", "level", (), tuple(used))
    for code in rule.conditions:
        fact = CONDITIONS[code]
        value = facts.get(fact)
        if value is None:
            missing.append(fact)
        else:
            used.append((fact, value))
            if value is not True:
                return Evaluation("not-applicable", "condition", (), tuple(used))
    if missing:
        return Evaluation("unknown", "missing", tuple(missing), tuple(used))
    return Evaluation("applies", "applies", (), tuple(used))
