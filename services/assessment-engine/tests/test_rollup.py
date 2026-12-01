"""Roll-up checks derive their status from the checks they roll up (crosswalk links), and
duplicate checks share facts so one piece of evidence serves several (Milestone 10)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from ae_support import ScriptedGateway
from sqlalchemy.orm import Session

from assessment_engine import engine, rollup
from assessment_engine.controls import FileControls
from assessment_engine.models import Assessment, SystemFact
from assessment_engine.settings_file import AssessmentConfig

REPO = Path(__file__).resolve().parents[3]
SOURCE = FileControls(REPO / "data/catalogs", crosswalks=REPO / "data/frameworks/crosswalks")
SYSTEM = "SYS-ROLLUP"
T0 = datetime(2026, 11, 1, tzinfo=UTC)


def _version(catalog: str) -> str:
    doc = json.loads((REPO / f"data/catalogs/{catalog}.en.json").read_text("utf-8"))
    return str(doc["catalog"]["metadata"]["version"])


def _ids(catalog: str) -> list[str]:
    return sorted(SOURCE.controls(catalog, _version(catalog), "en"))


def _store(session: Session, catalog: str, verdicts: dict[str, str], minutes: int = 0) -> None:
    for i, (cid, verdict) in enumerate(sorted(verdicts.items())):
        session.add(Assessment(
            id=str(uuid.uuid4()), run_id="seed", finding_id=None, system_id=SYSTEM,
            tenant=None, catalog=catalog, catalog_version=_version(catalog), control_id=cid,
            method="rule", lang="both", verdict=verdict, confidence=None, detail={},
            created_at=T0 + timedelta(minutes=minutes, seconds=i),
        ))  # fmt: skip
    session.flush()


def _run(session: Session, catalog: str, controls: list[str]) -> dict[str, Any]:
    _id, rows, _doc = engine.run(
        session,
        engine.RunRequest(SYSTEM, catalog, _version(catalog), controls, date(2026, 12, 1), {}),
        gateway=ScriptedGateway(), source=SOURCE, rules_dir=REPO / "data/rules",
        config=AssessmentConfig(),
    )  # fmt: skip
    return {r.control_id: r for r in rows}


@pytest.mark.parametrize(
    ("verdicts", "expected"),
    [
        ({"met": 30, "not-applicable": 9}, "met"),
        ({"met": 38, "not-met": 1}, "not-met"),
        ({"met": 38, "partially-met": 1}, "partially-met"),
        ({"met": 37, "unable-to-determine": 2}, "unable-to-determine"),
        ({"met": 30, "missing": 9}, "unable-to-determine"),
        ({"not-applicable": 39}, "not-applicable"),
        ({"partially-met": 1, "not-met": 1, "met": 37}, "not-met"),
    ],
)
def test_psd_roll_up_status_from_dadm_results(
    ae_db: Session, verdicts: dict[str, int], expected: str
) -> None:
    dadm = _ids("dadm-section6")
    assigned: dict[str, str] = {}
    pool = iter(dadm)
    for verdict, count in verdicts.items():
        for _ in range(count):
            cid = next(pool)
            if verdict != "missing":
                assigned[cid] = verdict
    _store(ae_db, "dadm-section6", assigned)
    row = _run(ae_db, "psd", ["PSD-ADM-01"])["PSD-ADM-01"]
    assert (row.method, row.verdict) == ("rule", expected)
    detail = row.detail
    assert detail["rollup"]["components"] == 39
    assert detail["rule_status"] == "rollup-links-proposed-unverified"
    assert "Roll-up" in detail["rationale"]["en"] and "Regroupement" in detail["rationale"]["fr"]


def test_the_latest_result_counts(ae_db: Session) -> None:
    dadm = _ids("dadm-section6")
    _store(ae_db, "dadm-section6", dict.fromkeys(dadm, "not-met"), minutes=0)
    _store(ae_db, "dadm-section6", dict.fromkeys(dadm, "met"), minutes=5)  # later: all met
    assert _run(ae_db, "psd", ["PSD-ADM-01"])["PSD-ADM-01"].verdict == "met"


def test_nested_roll_up_strategy_over_dadm_and_psd(ae_db: Session) -> None:
    """STRAT-EXP-06 rolls up DADM and PSD; PSD's own roll-up is assessed first."""
    _store(ae_db, "dadm-section6", dict.fromkeys(_ids("dadm-section6"), "met"))
    psd = _run(ae_db, "psd", _ids("psd"))  # judgment checks: no model reply -> unable
    assert psd["PSD-ADM-01"].verdict == "met"
    strat = _run(ae_db, "gc-ai-strategy", ["STRAT-EXP-06"])["STRAT-EXP-06"]
    assert strat.detail["rollup"]["components"] == 48
    assert strat.verdict == "unable-to-determine"  # PSD judgment checks are not yet known
    assert "psd:PSD-ADM-01" not in strat.detail["rollup"]["not_assessed"]


# Direct crosswalk links only (never transitive), as in data/golden/crosswalk-canada.csv.
RELATED_TRAINING = {
    "DADM-6.3.8": {("aia", "AIA-C-TRAIN"), ("gc-ai-principles", "GP-11"),
                   ("gc-ai-strategy", "STRAT-EXP-03")},
    "AIA-C-TRAIN": {("dadm-section6", "DADM-6.3.8")},
    "GP-11": {("dadm-section6", "DADM-6.3.8"), ("gc-ai-strategy", "STRAT-EXP-03")},
    "STRAT-EXP-03": {("dadm-section6", "DADM-6.3.8"), ("gc-ai-principles", "GP-11")},
}  # fmt: skip


def test_one_fact_serves_every_duplicate_training_check(ae_db: Session) -> None:
    ae_db.add(SystemFact(system_id=SYSTEM, tenant=None, name="roles_trained_ratio", value=1.0,
                         source="training register", recorded_by="test",
                         recorded_at=T0))  # fmt: skip
    # STRAT-EXP-03 also needs its own approved-tool fact (test_strategy_rules.py).
    ae_db.add(SystemFact(system_id=SYSTEM, tenant=None, name="approved_tool_used", value=True,
                         source="tool register", recorded_by="test",
                         recorded_at=T0))  # fmt: skip
    ae_db.add(SystemFact(system_id=SYSTEM, tenant=None, name="impact_level", value=3,
                         source="AIA", recorded_by="test", recorded_at=T0))  # fmt: skip
    ae_db.flush()
    checks = {
        "dadm-section6": "DADM-6.3.8", "aia": "AIA-C-TRAIN",
        "gc-ai-principles": "GP-11", "gc-ai-strategy": "STRAT-EXP-03",
    }  # fmt: skip
    for catalog, cid in checks.items():
        row = _run(ae_db, catalog, [cid])[cid]
        assert (row.method, row.verdict) == ("rule", "met"), (catalog, row.detail)
        assert row.detail["facts_used"]["roles_trained_ratio"] == 1.0  # the one shared fact
        related = {(r["catalog"], r["control"]) for r in row.detail["related"]}
        assert related == RELATED_TRAINING[cid], cid
        assert all(r["status"] == "proposed-unverified" for r in row.detail["related"])


def test_derive_table() -> None:
    k = [("c", "A"), ("c", "B")]
    assert rollup.derive(k, {k[0]: "met", k[1]: "not-applicable"})[0] == "met"
    assert rollup.derive(k, {k[0]: "met"}) == (
        "unable-to-determine",
        {"met": 1, "partially-met": 0, "not-met": 0, "not-applicable": 0,
         "unable-to-determine": 1},
        [("c", "B")],
    )  # fmt: skip
