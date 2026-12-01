"""Annotation round trip (Milestone 11): agreement per framework (percent and Cohen's
kappa), disagreements listed, agreed wording written back into the CSVs without changing
check IDs. A synthetic workbook built from copies of the real CSVs; nothing is committed."""

from __future__ import annotations

import csv
import runpy
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[2]
M: dict[str, Any] = runpy.run_path(str(ROOT / "scripts/annotation_roundtrip.py"))
TABS: dict[str, str] = M["TABS"]


def _csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def _golden(tmp_path: Path) -> Path:
    golden = tmp_path / "golden"
    golden.mkdir()
    for catalog in TABS.values():
        for suffix in (".csv", ".settings.toml"):
            shutil.copy(ROOT / f"data/golden/{catalog}{suffix}", golden / f"{catalog}{suffix}")
    return golden


def _sheet(tmp_path: Path, golden: Path, edit: Any = None) -> Path:
    book = Workbook()
    book.remove(book.active)
    for tab, catalog in TABS.items():
        header, rows = _csv(golden / f"{catalog}.csv")
        sheet = book.create_sheet(tab)
        sheet.append(header)
        for i, row in enumerate(rows):
            row = dict(row, **{"Annotator A": "agree", "Annotator B": "agree"})
            if edit:
                edit(tab, i, row)
            sheet.append([row.get(h, "") for h in header])
    path = tmp_path / "sheet.xlsx"
    book.save(path)
    return path


def test_cohen_kappa_matches_a_worked_example() -> None:
    # 10 items: both "yes" 4, both "no" 3, A yes/B no 2, A no/B yes 1.
    pairs = [("y", "y")] * 4 + [("n", "n")] * 3 + [("y", "n")] * 2 + [("n", "y")]
    # observed 0.7; expected 0.6*0.5 + 0.4*0.5 = 0.5; kappa = 0.2/0.5 = 0.4
    assert M["cohen_kappa"](pairs) == pytest.approx(0.4)
    assert M["cohen_kappa"]([("a", "a")] * 3) == 1.0
    assert M["cohen_kappa"]([]) is None


def test_agreement_per_framework_and_disagreements(tmp_path: Path) -> None:
    golden = _golden(tmp_path)

    def edit(tab: str, i: int, row: dict[str, str]) -> None:
        if tab == "PSD" and i == 0:
            row.update({"Annotator B": "revise", "Annotator B notes": "clause renumbered"})
        if tab == "GP" and i == 1:
            row["Annotator B"] = ""  # labelled by A only: not counted

    frameworks = M["analyse"](M["read_sheet"](_sheet(tmp_path, golden, edit)))
    by = {f.catalog: f for f in frameworks}
    assert [f.catalog for f in frameworks] == list(TABS.values())
    assert (by["psd"].labelled, by["psd"].agreement) == (9, pytest.approx(8 / 9))
    assert by["gc-ai-principles"].labelled == 12 and by["gc-ai-principles"].agreement == 1.0
    (d,) = by["psd"].disagreements
    assert (d["id"], d["a"], d["b"], d["b_notes"]) == ("PSD-ADM-01", "agree", "revise",
                                                       "clause renumbered")  # fmt: skip
    text = M["report"](frameworks)
    assert "| psd | PSD | 9 | 9 | 88.9% |" in text and "**PSD-ADM-01**" in text


def test_write_back_changes_only_agreed_wording(tmp_path: Path) -> None:
    golden = _golden(tmp_path)

    def edit(tab: str, i: int, row: dict[str, str]) -> None:
        if tab == "AIA" and i == 2:
            row["Agreed final wording"] = "Synthetic agreed wording for the test."

    frameworks = M["analyse"](M["read_sheet"](_sheet(tmp_path, golden, edit)))
    before = {c: _csv(golden / f"{c}.csv") for c in TABS.values()}
    changes = M["write_back"](frameworks, "2027-01-15T00:00:00Z", golden)
    assert changes == ["aia.csv: 1 agreed wording cell(s); SOURCE_DATE 2027-01-15T00:00:00Z"]
    header, rows = _csv(golden / "aia.csv")
    old_header, old_rows = before["aia"]
    assert header == old_header and [r["Check ID"] for r in rows] == [
        r["Check ID"] for r in old_rows
    ]
    for i, (new, old) in enumerate(zip(rows, old_rows, strict=True)):
        diff = {k for k in new if new[k] != old[k]}
        assert diff == ({"Agreed final wording"} if i == 2 else set())
    assert 'SOURCE_DATE = "2027-01-15T00:00:00Z"' in (golden / "aia.settings.toml").read_text()
    for other in ("dadm-section6", "psd", "gc-ai-strategy", "gc-ai-principles"):
        assert _csv(golden / f"{other}.csv") == before[other]  # untouched


def test_write_back_refuses_changed_ids_and_an_old_source_date(tmp_path: Path) -> None:
    golden = _golden(tmp_path)

    def renumber(tab: str, i: int, row: dict[str, str]) -> None:
        if tab == "STRAT" and i == 0:
            row["Check ID"] = "STRAT-EXP-99"
            row["Agreed final wording"] = "x"

    frameworks = M["analyse"](M["read_sheet"](_sheet(tmp_path, golden, renumber)))
    with pytest.raises(M["RoundTripError"], match="check IDs differ"):
        M["write_back"](frameworks, "2027-01-15T00:00:00Z", golden)

    def agreed(tab: str, i: int, row: dict[str, str]) -> None:
        if tab == "GP" and i == 0:
            row["Agreed final wording"] = "y"

    frameworks = M["analyse"](M["read_sheet"](_sheet(tmp_path, golden, agreed)))
    with pytest.raises(M["RoundTripError"], match="must be later"):
        M["write_back"](frameworks, "2020-01-01T00:00:00Z", golden)
    assert _csv(golden / "gc-ai-principles.csv") == _csv(ROOT / "data/golden/gc-ai-principles.csv")


def test_a_missing_tab_is_reported(tmp_path: Path) -> None:
    book = Workbook()
    book.active.title = "Checks"
    path = tmp_path / "partial.xlsx"
    book.save(path)
    with pytest.raises(M["RoundTripError"], match="missing tab"):
        M["read_sheet"](path)


def test_xlsx_files_are_never_committed() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "data/golden/golden-set.xlsx"],
        cwd=ROOT, check=False,
    )  # fmt: skip
    assert ignored.returncode == 0
