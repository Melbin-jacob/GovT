"""docs/evaluator-walkthrough.md stays true to the UI: every label it quotes in **[...]**
is exactly a string of that language's UI, the versions it names exist in the synthetic
sources, and both languages walk the same eight steps."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOC = ROOT / "docs/evaluator-walkthrough.md"
LOCALES = ROOT / "services/control-centre/src/control_centre/locales"


def _sections() -> dict[str, str]:
    text = DOC.read_text("utf-8")
    en = text[text.index("## English") : text.index("## Français")]
    fr = text[text.index("## Français") :]
    return {"en": en, "fr": fr}


def _strings(lang: str) -> set[str]:
    data = tomllib.loads((LOCALES / f"{lang}.toml").read_text("utf-8"))["strings"]
    return {v for v in data.values() if isinstance(v, str)}


def test_every_quoted_label_is_on_the_screen_in_that_language() -> None:
    for lang, section in _sections().items():
        labels = re.findall(r"\*\*\[([^\]]+)\]\*\*", section)
        assert len(labels) >= 15, lang
        known = _strings(lang)
        missing = [label for label in labels if label not in known]
        assert missing == [], (lang, missing)


def test_both_languages_walk_the_same_steps() -> None:
    steps = {lang: re.findall(r"^\| (\d) \|", s, re.M) for lang, s in _sections().items()}
    assert steps["en"] == steps["fr"] == [str(i) for i in range(1, 9)]


def test_the_versions_named_exist_in_the_synthetic_sources() -> None:
    names = " ".join(p.name for p in (ROOT / "data/demo/sources").iterdir())
    for version in ("2023-01-01", "2025-01-01"):
        assert version in names, version


def test_what_is_not_built_is_said_in_both_languages() -> None:
    """Every step the hub cannot do yet says so, in both languages (none left since M9)."""
    sections = _sections()
    assert sections["en"].count("**Not built:**") == sections["fr"].count(
        "**Pas encore construit :**"
    )
