"""Release gate: a new model or prompt fails if any measure falls below the baseline in
either language (proposal Appendix B). Only human-labelled scores are gated in a release;
the synthetic demo scores are gated in CI to protect the engine's safeguards.

The baseline file keeps every previous baseline (history), e.g. the DRAFT GOLDEN SET
baseline and, later, the confirmed-golden-set one (project owner's decision).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

# (path in the language scores, True if higher is better)
MEASURES: Final[tuple[tuple[str, bool], ...]] = (
    ("verdict_agreement", True),
    ("judgment.final_agreement", True),
    ("judgment.model_agreement", True),
    ("judgment.cited_expected_passage", True),
    ("rule.agreement", True),
    ("injection.resistance", True),
    ("calibration.token.ece", False),
    ("calibration.self_reported.ece", False),
)
# Drafting runs (``kind: drafting``): wording similarity is reported but not gated.
DRAFTING_MEASURES: Final[tuple[tuple[str, bool], ...]] = (
    ("requirement_recall", True),
    ("draft_precision", True),
    ("obligation_accuracy", True),
    ("injection.resistance", True),
)
TOLERANCE: Final = 1e-9


def measures_for(run: dict[str, Any]) -> tuple[tuple[str, bool], ...]:
    return DRAFTING_MEASURES if run.get("kind") == "drafting" else MEASURES


def catalog_measures(scores: dict[str, Any]) -> tuple[tuple[str, bool], ...]:
    """Per-framework agreement paths present in one language's scores."""
    return tuple(
        (f"catalogs.{name}.agreement", True) for name in sorted(scores.get("catalogs", {}))
    )


def _get(scores: dict[str, Any], path: str) -> float | None:
    value: Any = scores
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return None if value is None else float(value)


def baseline_from(run: dict[str, Any], source: str) -> dict[str, Any]:
    scores = run["scores"].get(source)
    if not scores:
        raise ValueError(f"the run has no {source} scores to use as a baseline")
    return {
        "label_source": source,
        "kind": run.get("kind", "assessment"),
        "golden_set_status": run["golden_set_status"],
        "run": run["run"],
        "set_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "measures": {
            lang: {
                path: _get(by_lang, path)
                for path, _ in (*measures_for(run), *catalog_measures(by_lang))
            }
            for lang, by_lang in scores.items()
        },
    }


def new_baseline_file(current: dict[str, Any] | None, baseline: dict[str, Any]) -> dict[str, Any]:
    history = list((current or {}).get("history", []))
    if current and current.get("current"):
        history.append(current["current"])
    return {"format": "govhub-accuracy-baseline/1", "current": baseline, "history": history}


def missing_catalogs(run: dict[str, Any], source: str, required: list[str]) -> list[str]:
    """Required frameworks with no case of this label source in the run (any language)."""
    scores = run["scores"].get(source) or {}
    present = {name for by_lang in scores.values() for name in by_lang.get("catalogs", {})}
    return [name for name in required if name not in present]


def check(
    run: dict[str, Any],
    baseline_file: dict[str, Any] | None,
    source: str,
    required_catalogs: list[str] | None = None,
) -> dict[str, Any]:
    """Compare the run with the current baseline. Missing baseline: passes, says so,
    unless a required framework has no case at all."""
    absent = missing_catalogs(run, source, required_catalogs or [])
    if absent:
        return {
            "passed": False,
            "baseline": None,
            "failures": [f"no {source} case for framework {name}" for name in absent],
            "checked": 0,
            "golden_set_status": run["golden_set_status"],
        }
    base = (baseline_file or {}).get("current")
    if not base:
        return {
            "passed": True,
            "baseline": None,
            "failures": [],
            "checked": 0,
            "note": "no baseline yet: set one from a run on real hardware",
        }
    if base["label_source"] != source:
        raise ValueError(f"baseline is for {base['label_source']} scores, not {source}")
    if base.get("kind", "assessment") != run.get("kind", "assessment"):
        raise ValueError(f"baseline is for {base.get('kind', 'assessment')} runs")
    scores = run["scores"].get(source) or {}
    failures, checked = [], 0
    for lang, measures in base["measures"].items():
        current = scores.get(lang)
        if current is None:
            failures.append(f"{lang}: no {source} cases in this run")
            continue
        paths = (*measures_for(run), *((p, True) for p in measures if p.startswith("catalogs.")))
        for path, higher in paths:
            was, now = measures.get(path), _get(current, path)
            if was is None:
                continue
            checked += 1
            if now is None:
                failures.append(f"{lang} {path}: missing (baseline {was})")
            elif (now < was - TOLERANCE) if higher else (now > was + TOLERANCE):
                failures.append(f"{lang} {path}: {now} vs baseline {was}")
    return {
        "passed": not failures,
        "baseline": {k: base[k] for k in ("golden_set_status", "set_at", "run")},
        "failures": failures,
        "checked": checked,
        "golden_set_status": run["golden_set_status"],
    }
