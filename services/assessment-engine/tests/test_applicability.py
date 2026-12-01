"""The engine applies a check's rule-checkable "Applies when" before any method: a check
that does not apply at the system's impact level (or without a proprietary licence) is
not applicable, by plain code; a missing fact gives unable-to-determine, and the model is
never asked."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from ae_support import ScriptedGateway
from sqlalchemy.orm import Session

from assessment_engine import engine, rules
from assessment_engine.controls import FileControls
from assessment_engine.settings_file import AssessmentConfig

REPO = Path(__file__).resolve().parents[3]
SOURCE = FileControls(REPO / "data/catalogs")


def _assess(session: Session, catalog: str, control: str, **facts: Any) -> tuple[Any, ...]:
    version = SOURCE.controls(catalog, _version(catalog), "en")
    controls = {"en": version, "fr": SOURCE.controls(catalog, _version(catalog), "fr")}
    gateway = ScriptedGateway()  # no reply scripted: a call to the model would fail
    out = engine.assess_control(
        session, gateway=gateway, controls=controls, ruleset=None,
        facts={k: rules.Fact(v, "test") for k, v in facts.items()},
        system_id="SYS-T", control_id=control, as_of=date(2026, 12, 1),
        config=AssessmentConfig(), catalog=catalog,
    )  # fmt: skip
    assert gateway.requests == []
    return out


def _version(catalog: str) -> str:
    import json

    doc = json.loads((REPO / f"data/catalogs/{catalog}.en.json").read_text("utf-8"))
    return str(doc["catalog"]["metadata"]["version"])


@pytest.mark.parametrize(
    ("control", "level", "verdict"),
    [
        ("AIA-C-PEER-IV", 1, "not-applicable"),
        ("AIA-C-PEER-IV", 3, "not-applicable"),
        ("AIA-C-PEER-II", 4, "not-applicable"),
        ("AIA-C-NOTICE-III", 2, "not-applicable"),
        # Applies: goes on to the rule-based check (no rule written yet -> unable).
        ("AIA-C-PEER-IV", 4, "unable-to-determine"),
        ("AIA-C-TRAIN", 2, "unable-to-determine"),
    ],
)
def test_applicability_by_impact_level(
    ae_db: Session, control: str, level: int, verdict: str
) -> None:
    method, got, confidence, _, detail = _assess(ae_db, "aia", control, impact_level=level)
    assert (method, got) == ("rule", verdict)
    if verdict == "not-applicable":
        assert confidence == 1.0
        assert detail["applicability"]["reason"] == "level"
        assert detail["facts_used"] == {"impact_level": level}
        assert "level" in detail["rationale"]["en"] and "niveau" in detail["rationale"]["fr"]
    else:
        assert "applicability" not in detail


def test_unknown_impact_level_is_unable_to_determine(ae_db: Session) -> None:
    method, verdict, confidence, _, detail = _assess(ae_db, "aia", "AIA-C-HUMAN-III")
    assert (method, verdict, confidence) == ("rule", "unable-to-determine", None)
    assert detail["missing_facts"] == ["impact_level"]
    assert "Missing facts: AIA impact level" in detail["rationale"]["en"]


def test_judgment_check_not_applicable_never_reaches_the_model(ae_db: Session) -> None:
    # AIA-C-HUMAN-III is a judgment check: at level II it does not apply; no model call.
    _, verdict, *_ = _assess(ae_db, "aia", "AIA-C-HUMAN-III", impact_level=2)
    assert verdict == "not-applicable"


def test_proprietary_licence_condition(ae_db: Session) -> None:
    _, verdict, _, _, detail = _assess(
        ae_db, "dadm-section6", "DADM-6.2.6.1", proprietary_licence=False
    )
    assert verdict == "not-applicable" and detail["applicability"]["reason"] == "condition"
    _, verdict, _, _, detail = _assess(ae_db, "dadm-section6", "DADM-6.2.6.2")
    assert verdict == "unable-to-determine"
    assert detail["missing_facts"] == ["proprietary_licence"]
