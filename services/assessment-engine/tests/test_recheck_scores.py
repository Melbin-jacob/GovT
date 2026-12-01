"""Human-vs-human agreement from blind re-checks: its own score block, never mixed."""

from __future__ import annotations

import json
from pathlib import Path

from assessment_engine import recheck_scores
from assessment_engine.cli import main

PAIRS = [
    {"recheck_id": "r1", "first_verdict": "met", "second_verdict": "met"},
    {"recheck_id": "r2", "first_verdict": "met", "second_verdict": "partially-met"},
    {"recheck_id": "r3", "first_verdict": "not-met", "second_verdict": "not-met"},
    {"recheck_id": "r4", "first_verdict": "met", "second_verdict": None},  # not done
]


def test_agreement_per_first_verdict() -> None:
    block = recheck_scores.scores(PAIRS)
    assert block["label_source"] == "human-recheck"
    assert (block["pairs"], block["agreement"]) == (3, 0.6667)
    assert block["by_first_verdict"]["met"] == {"pairs": 2, "agree": 1}
    assert block["disagreements"] == {"met -> partially-met": 1}


def test_the_cli_writes_only_the_human_recheck_block(tmp_path: Path) -> None:
    pairs = tmp_path / "pairs.json"
    pairs.write_text(json.dumps({"label_source": "human-recheck", "pairs": PAIRS}), "utf-8")
    assert main(["accuracy", "recheck", "--pairs", str(pairs), "--out", str(tmp_path / "out")]) == 0
    written = json.loads((tmp_path / "out/human-recheck.json").read_text("utf-8"))
    assert set(written["scores"]) == {"human-recheck"}  # never next to synthetic or model
    assert "human-vs-human" in (tmp_path / "out/human-recheck.md").read_text("utf-8")
