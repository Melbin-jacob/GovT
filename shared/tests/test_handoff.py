"""Handoff packs for outside reviewers (Milestone 11): generated files are current and
complete; the hand-written real-run guide names only commands and settings that exist."""

from __future__ import annotations

import csv
import io
import runpy
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
HANDOFF = ROOT / "docs/handoff"
M: dict[str, Any] = runpy.run_path(str(ROOT / "scripts/handoff.py"))


def _rows(name: str) -> list[list[str]]:
    text = (HANDOFF / name).read_text("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


def test_generated_packs_are_current() -> None:
    assert M["main"](["--check"]) == 0, "run uv run python scripts/handoff.py"


def test_translator_pack_has_every_french_text_beside_its_english() -> None:
    term = runpy.run_path(str(ROOT / "scripts/terminology.py"))
    texts = term["texts"]()
    rows = _rows("translator/french-text.csv")
    assert rows[0][:4] == ["Source", "Place", "English", "French (current)"]
    assert len(rows) - 1 == len(texts)
    assert {(r[2], r[3]) for r in rows[1:]} == {(t.en, t.fr) for t in texts}
    authors = {r[4] for r in rows[1:]}
    assert "Claude Code, unverified" in authors
    assert any(a.startswith("project owner") for a in authors)
    assert (HANDOFF / "translator/terminology-en-fr.csv").read_text("utf-8") == (
        ROOT / "data/terminology/terminology-en-fr.csv"
    ).read_text("utf-8")


def test_security_matrix_uses_the_closed_statuses_and_every_control() -> None:
    controls = tomllib.loads((ROOT / "docs/itsg-33/controls.toml").read_text("utf-8"))["control"]
    rows = _rows("security/itsg33-protected-b.csv")
    assert [r[0] for r in rows[1:]] == [c["id"] for c in controls]
    assert {r[6] for r in rows[1:]} <= {"met", "partial", "needs deployer action",
                                        "not met (planned)"}  # fmt: skip
    for row in rows[1:]:
        for path in [p for p in (row[4] + "; " + row[5]).split("; ") if p]:
            assert (ROOT / path).exists(), path


def test_accessibility_checklist_covers_every_screen_both_languages_four_checks() -> None:
    web = (ROOT / "services/control-centre/src/control_centre/web.py").read_text("utf-8")
    addresses = {a for _, a, _ in M["SCREENS"]}
    for slug in ("policy-change", "impact", "review", "decision-log", "inventory", "drafts",
                 "settings", "break-glass", "access-log", "monitoring", "frameworks"):  # fmt: skip
        assert f'"{slug}"' in web and f"/{{lang}}/{slug}" in addresses, slug
    rows = _rows("accessibility/wcag-checklist.csv")
    assert len(rows) - 1 == len(M["SCREENS"]) * 2 * 4
    assert {r[3] for r in rows[1:]} == {"Keyboard", "Screen reader (NVDA)",
                                        "Zoom 200% and reflow", "Contrast"}  # fmt: skip
    assert rows[0][-4:] == ["Result (pass / fail / n.a.)", "Tester", "Date", "Notes"]


def test_real_run_guide_names_only_real_commands_and_settings() -> None:
    guide = (HANDOFF / "real-run/README.md").read_text("utf-8")
    makefile = (ROOT / "Makefile").read_text("utf-8")
    script = (ROOT / "scripts/real_run.py").read_text("utf-8")
    for target in ("real-run", "setup"):
        assert f"make {target}" in guide and f"\n{target}:" in makefile
    for var in ("MODEL_GATEWAY_URL", "MODEL_GATEWAY_MODEL", "MODEL_GATEWAY_ALLOWED_HOSTS",
                "REAL_RUN_HARDWARE"):  # fmt: skip
        assert var in guide and var in (script + (ROOT / "docs/model-setup.md").read_text())
    assert "real-run-output/report.md" in guide and '"report.md"' in script
    for section in ("Quick start: CPU with llama.cpp", "GPU VM in a Canadian region with vLLM"):
        assert section in guide and section in (ROOT / "docs/model-setup.md").read_text("utf-8")
