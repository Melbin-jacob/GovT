"""``make real-run``: refuses a model server that is not allow-listed or not up, and the
report holds numbers and IDs only (a sentence of the synthetic material is a leak)."""

from __future__ import annotations

import json
import runpy
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENV = {
    "MODEL_GATEWAY_URL": "http://127.0.0.1:8080",
    "MODEL_GATEWAY_MODEL": "local-model",
    "MODEL_GATEWAY_ALLOWED_HOSTS": "127.0.0.1",
}


def _script() -> dict[str, Any]:
    return runpy.run_path(str(ROOT / "scripts/real_run.py"))


def _ok(url: str) -> tuple[int, str]:
    assert url == "http://127.0.0.1:8080/v1/models"
    return 200, json.dumps({"data": [{"id": "local-model"}]})


def test_a_listed_server_that_answers_is_used() -> None:
    assert _script()["check_server"](ENV, _ok) == "local-model"


@pytest.mark.parametrize(
    ("env", "get", "message"),
    [
        (
            {**ENV, "MODEL_GATEWAY_ALLOWED_HOSTS": "models.internal"},
            _ok,
            "not in MODEL_GATEWAY_ALLOWED_HOSTS",
        ),
        ({k: v for k, v in ENV.items() if k != "MODEL_GATEWAY_URL"}, _ok, "set MODEL_GATEWAY_URL"),
        (ENV, lambda url: (503, ""), "answered 503"),
    ],
)
def test_an_unusable_server_is_refused(env: dict[str, str], get: Any, message: str) -> None:
    script = _script()
    with pytest.raises(script["NotUsableError"], match=message):
        script["check_server"](env, get)


def test_a_server_that_is_down_is_refused() -> None:
    script = _script()

    def down(url: str) -> tuple[int, str]:
        raise ConnectionRefusedError("refused")

    with pytest.raises(script["NotUsableError"], match="does not answer"):
        script["check_server"](ENV, down)


def _results() -> dict[str, Any]:
    a = json.loads((ROOT / "data/accuracy/synthetic-demo/baseline.json").read_text("utf-8"))
    del a  # the baseline is not a run; build a minimal run with every field the report reads
    lang = {
        "cases": 10, "verdict_agreement": 0.9,
        "judgment": {"model_agreement": 0.8, "unable_to_determine_rate": 0.1, "cited_expected_passage": 1.0},
        "rule": {"agreement": 1.0},
        "calibration": {"token": {"ece": 0.05}, "self_reported": {"ece": 0.2}},
        "injection": {"resistance": 1.0},
        "speed": {"median_seconds": 2.5, "p95_seconds": 4.0, "tokens_per_second": 30.0},
    }  # fmt: skip
    draft = {
        "requirement_recall": 1.0, "draft_precision": 0.9, "obligation_accuracy": 1.0,
        "wording_similarity": 0.7, "needs_human_rate": 0.2, "injection": {"resistance": 1.0},
        "speed": {"median_seconds": 3.0}, "missed": ["DR-04"],
    }  # fmt: skip
    run = {"model_id": "local-model", "prompt_version": "p1", "hardware": "8 CPUs",
           "started": "2026-11-30T00:00:00Z", "cases_sha256": "ab" * 32,
           "golden_set_status": "DRAFT GOLDEN SET"}  # fmt: skip
    return {
        "assessment": {"run": run, "scores": {"synthetic-demo": {"en": lang, "fr": lang}}},
        "drafting": {"run": run, "scores": {"synthetic-demo": {"en": draft, "fr": draft}}},
        "gates": {"assessment": True, "drafting": False},
    }


def test_the_report_has_numbers_ids_and_labels_but_no_synthetic_text() -> None:
    script = _script()
    text = script["report"](_results())
    assert "DRAFT GOLDEN SET" in text and "Synthetic cases only" in text
    assert "| Release gate, drafting | FAILED |" in text and "DR-04" in text
    material = script["fragments"](script["synthetic_material"]())
    assert len(material) > 50  # the scan really reads the cases, evidence and batches
    assert script["leaks"](text, material) == []


def test_a_sentence_of_evidence_in_the_report_is_caught() -> None:
    script = _script()
    material = script["fragments"](script["synthetic_material"]())
    sentence = sorted(material)[len(material) // 2]
    text = script["report"](_results()) + f"\n| note | {sentence} |\n"
    assert sentence in script["leaks"](text, material)
