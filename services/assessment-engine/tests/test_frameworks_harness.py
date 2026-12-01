"""The accuracy harness and release gate cover the five Canadian frameworks (Milestone 10):
synthetic cases (NOT human labels) for rule, applicability, roll-up and judgment checks in
each framework, scored per framework, and a gate that fails when a framework has no case
or falls below its baseline."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from ae_support import REPO

from assessment_engine import gate, harness
from assessment_engine.controls import FileControls
from assessment_engine.settings_file import load_config
from govhub_shared.model_gateway import RecordedGateway

SET = REPO / "data/accuracy/synthetic-canada"
FRAMEWORKS = ["dadm-section6", "psd", "aia", "gc-ai-strategy", "gc-ai-principles"]


@pytest.fixture(scope="module")
def run() -> dict[str, Any]:
    source = FileControls(REPO / "data/catalogs", crosswalks=REPO / "data/frameworks/crosswalks")
    gateway = RecordedGateway(SET / "recordings", "scripted-fake-v1")
    config = load_config(REPO / "data/config/assessment.toml")
    results = [
        harness.run_case(
            c, gateway=gateway, source=source, rules_dir=REPO / "data/rules", config=config
        )
        for c in harness.load_cases(SET / "cases.csv")
    ]
    info = harness.RunInfo(
        model_id="scripted-fake-v1", prompt_version=config.prompt_version,
        gateway="recorded replies", hardware="test", golden_set_status="DRAFT GOLDEN SET",
        cases_file="cases.csv", cases_sha256=harness.sha256_file(SET / "cases.csv"),
    )  # fmt: skip
    return harness.report(results, info)


def test_every_framework_has_cases_of_each_method_in_both_languages(run: dict[str, Any]) -> None:
    scores = run["scores"]["synthetic-demo"]
    for lang in ("en", "fr"):
        assert sorted(scores[lang]["catalogs"]) == sorted(FRAMEWORKS)
        assert scores[lang]["judgment"]["cases"] == 5 and scores[lang]["rule"]["cases"] == 11
    assert run["scores"]["human"] is None  # synthetic only: never mixed with human labels
    methods = {(c["catalog"], c["method"]) for c in run["cases"]}
    assert {f for f, m in methods if m == "model"} == set(FRAMEWORKS)


def test_rule_applicability_and_roll_up_cases_agree(run: dict[str, Any]) -> None:
    by_id = {c["case_id"]: c for c in run["cases"]}
    for lang in ("EN", "FR"):
        assert by_id[f"CAN-{lang}-05"]["verdict"] == "not-applicable"  # AIA-C-PEER-IV, level II
        assert by_id[f"CAN-{lang}-04"]["verdict"] == "not-met"  # PSD-ADM-01, one DADM not met
        assert by_id[f"CAN-{lang}-09"]["verdict"] == "unable-to-determine"  # roll-up, unknown
    assert all(c["verdict"] == c["expected"] for c in run["cases"])


def test_the_committed_baseline_passes_and_requires_every_framework(run: dict[str, Any]) -> None:
    baseline = json.loads((SET / "baseline.json").read_text("utf-8"))
    result = gate.check(run, baseline, "synthetic-demo", FRAMEWORKS)
    assert result["passed"], result["failures"]
    assert result["checked"] == 24  # 7 overall measures + 5 frameworks, per language


def test_a_framework_below_its_baseline_fails(run: dict[str, Any]) -> None:
    baseline = json.loads((SET / "baseline.json").read_text("utf-8"))
    worse = copy.deepcopy(run)
    worse["scores"]["synthetic-demo"]["fr"]["catalogs"]["psd"]["agreement"] = 0.5
    result = gate.check(worse, baseline, "synthetic-demo", FRAMEWORKS)
    assert not result["passed"]
    assert result["failures"] == ["fr catalogs.psd.agreement: 0.5 vs baseline 1.0"]


def test_a_missing_framework_fails_even_without_a_baseline(run: dict[str, Any]) -> None:
    missing = copy.deepcopy(run)
    for by_lang in missing["scores"]["synthetic-demo"].values():
        by_lang["catalogs"].pop("gc-ai-principles")
    result = gate.check(missing, None, "synthetic-demo", FRAMEWORKS)
    assert not result["passed"]
    assert result["failures"] == ["no synthetic-demo case for framework gc-ai-principles"]


def test_reports_hold_scores_only(run: dict[str, Any], tmp_path: Path) -> None:
    text = json.dumps(run) + harness.markdown(run)
    for evidence in (SET / "evidence").glob("*.txt"):
        for line in evidence.read_text("utf-8").splitlines()[2:]:
            if len(line) > 30:
                assert line not in text, evidence.name
    assert "Framework psd: agreement (cases)" in harness.markdown(run)
