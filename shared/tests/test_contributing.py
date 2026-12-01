"""The pre-push gate (Milestone 10): a hook that blocks a push unless `make check` passes,
enabled by `make setup` and documented in CONTRIBUTING.md."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".githooks/pre-push"


def test_hook_runs_make_check_and_is_executable() -> None:
    text = HOOK.read_text("utf-8")
    assert os.access(HOOK, os.X_OK)
    assert "make check" in text and "exit 1" in text and "set -eu" in text


def test_make_setup_enables_the_hooks() -> None:
    makefile = (ROOT / "Makefile").read_text("utf-8")
    setup = makefile.split("\nsetup:", 1)[1].split("\n\n", 1)[0]
    assert "git config core.hooksPath .githooks" in setup
    check = next(line for line in makefile.splitlines() if line.startswith("check:"))
    assert check.split("#")[0].split(":", 1)[1].split() == [
        "lint",
        "typecheck",
        "terminology",
        "test",
    ]


def test_contributing_documents_the_gate() -> None:
    text = (ROOT / "CONTRIBUTING.md").read_text("utf-8")
    assert ".githooks/pre-push" in text and "make check" in text and "make setup" in text


def test_a_failing_check_blocks_the_push(tmp_path: Path) -> None:
    """Run the hook in a scratch repository whose `make check` fails: exit code 1."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "Makefile").write_text("check:\n\t@exit 3\n", "utf-8")
    done = subprocess.run([str(HOOK)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert "push is blocked" in done.stderr
    (tmp_path / "Makefile").write_text("check:\n\t@true\n", "utf-8")
    ok = subprocess.run([str(HOOK)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert ok.returncode == 0
