#!/usr/bin/env python3
"""Annotation round trip: the golden-set sheet the annotators filled (exported as .xlsx,
tabs Checks, PSD, AIA, STRAT, GP) -> agreement report, and agreed wording back into the
CSVs under data/golden/.

    uv run python scripts/annotation_roundtrip.py SHEET.xlsx                # report only
    uv run python scripts/annotation_roundtrip.py SHEET.xlsx --write \\
        --source-date 2027-01-15T00:00:00Z                                  # write back

Report, per framework: rows both annotators labelled, percent agreement and Cohen's kappa
between the "Annotator A" and "Annotator B" columns (labels compared case-insensitively),
and every disagreement (check ID, both labels, both notes).

Write-back: each tab's "Agreed final wording" (and "Libellé final convenu" when the tab has
it) goes into the matching row of the CSV, found by Check ID. Nothing else changes: check
IDs, order and every other cell stay as they are; an ID in the sheet that is not in the CSV
(or the reverse) stops the write. The settings file's SOURCE_DATE becomes --source-date
(it must be later), as the golden-set guard requires; then run `make import-golden`.

The .xlsx is never committed (gitignored): it can hold annotators' names and notes.
"""

from __future__ import annotations

import csv
import io
import re
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data/golden"
TABS = {"Checks": "dadm-section6", "PSD": "psd", "AIA": "aia", "STRAT": "gc-ai-strategy",
        "GP": "gc-ai-principles"}  # fmt: skip
ID, A, B = "Check ID", "Annotator A", "Annotator B"
A_NOTES, B_NOTES = "Annotator A notes", "Annotator B notes"
AGREED = ("Agreed final wording", "Libellé final convenu")


class RoundTripError(ValueError):
    pass


@dataclass
class Framework:
    tab: str
    catalog: str
    rows: list[dict[str, str]]
    labelled: int = 0
    agreement: float | None = None
    kappa: float | None = None
    disagreements: list[dict[str, str]] = field(default_factory=list)


def _cell(value: Any) -> str:
    return "" if value is None else str(value).strip()


def read_sheet(path: Path) -> dict[str, list[dict[str, str]]]:
    from openpyxl import load_workbook  # installed with the workspace (via compliance-trestle)

    book = load_workbook(path, read_only=True, data_only=True)
    missing = [tab for tab in TABS if tab not in book.sheetnames]
    if missing:
        raise RoundTripError(f"{path.name}: missing tab(s) {missing}; expected {list(TABS)}")
    out: dict[str, list[dict[str, str]]] = {}
    for tab in TABS:
        rows = list(book[tab].iter_rows(values_only=True))
        header = [_cell(h) for h in rows[0]] if rows else []
        if ID not in header:
            raise RoundTripError(f"{path.name} tab {tab}: no {ID!r} column")
        out[tab] = [
            dict(zip(header, (_cell(v) for v in row), strict=False))
            for row in rows[1:]
            if any(_cell(v) for v in row)
        ]
    return out


def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa for two raters; None when it is undefined (no pairs, or chance
    agreement of 1 with observed agreement below 1)."""
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    count_a, count_b = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(count_a[c] * count_b[c] for c in set(count_a) | set(count_b)) / (n * n)
    if expected == 1:
        return 1.0 if observed == 1 else None
    return (observed - expected) / (1 - expected)


def analyse(sheet: dict[str, list[dict[str, str]]]) -> list[Framework]:
    out = []
    for tab, catalog in TABS.items():
        fw = Framework(tab, catalog, sheet[tab])
        pairs = [(r.get(A, "").lower(), r.get(B, "").lower()) for r in fw.rows
                 if r.get(A) and r.get(B)]  # fmt: skip
        fw.labelled = len(pairs)
        if pairs:
            fw.agreement = sum(a == b for a, b in pairs) / len(pairs)
            fw.kappa = cohen_kappa(pairs)
        fw.disagreements = [
            {"id": r[ID], "a": r.get(A, ""), "b": r.get(B, ""),
             "a_notes": r.get(A_NOTES, ""), "b_notes": r.get(B_NOTES, "")}
            for r in fw.rows
            if r.get(A) and r.get(B) and r[A].lower() != r[B].lower()
        ]  # fmt: skip
        out.append(fw)
    return out


def _fmt(value: float | None, pct: bool = False) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%" if pct else f"{value:.3f}"


def report(frameworks: list[Framework]) -> str:
    lines = ["# Annotation agreement (golden set)", "",
             "| Framework | Tab | Rows | Both labelled | Agreement | Cohen's kappa |",
             "|---|---|---|---|---|---|"]  # fmt: skip
    for fw in frameworks:
        lines.append(f"| {fw.catalog} | {fw.tab} | {len(fw.rows)} | {fw.labelled} | "
                     f"{_fmt(fw.agreement, True)} | {_fmt(fw.kappa)} |")  # fmt: skip
    for fw in frameworks:
        lines += ["", f"## Disagreements: {fw.catalog} ({len(fw.disagreements)})", ""]
        if not fw.disagreements:
            lines.append("None.")
        for d in fw.disagreements:
            lines.append(f"- **{d['id']}**: A = {d['a']!r}, B = {d['b']!r}")
            for who in ("a", "b"):
                if d[f"{who}_notes"]:
                    lines.append(f"  - {who.upper()} notes: {d[f'{who}_notes']}")
    return "\n".join(lines) + "\n"


def _source_date(settings: Path) -> datetime:
    return datetime.fromisoformat(tomllib.loads(settings.read_text("utf-8"))["SOURCE_DATE"])


def write_back(frameworks: list[Framework], source_date: str, golden: Path = GOLDEN) -> list[str]:
    """Write agreed wording into the CSVs (all or nothing). Returns what changed."""
    new_date = datetime.fromisoformat(source_date)
    if new_date.tzinfo is None:
        raise RoundTripError("--source-date needs a UTC offset, e.g. 2027-01-15T00:00:00Z")
    plans: list[tuple[Path, str, Path, str]] = []
    changes: list[str] = []
    for fw in frameworks:
        path = golden / f"{fw.catalog}.csv"
        raw = path.read_text("utf-8")
        reader = csv.DictReader(io.StringIO(raw))
        header = list(reader.fieldnames or [])
        rows = list(reader)
        ids = [r[ID] for r in rows]
        sheet_ids = [r[ID] for r in fw.rows]
        if sorted(sheet_ids) != sorted(ids):
            extra = sorted(set(sheet_ids) - set(ids))
            gone = sorted(set(ids) - set(sheet_ids))
            raise RoundTripError(
                f"{fw.tab}: check IDs differ from {path.name} "
                f"(only in the sheet: {extra}; only in the CSV: {gone})"
            )
        by_id = {r[ID]: r for r in fw.rows}
        changed = 0
        for row in rows:
            for column in AGREED:
                value = by_id[row[ID]].get(column, "")
                if column not in header:
                    if value:
                        header.append(column)  # the optional French column, now used
                    else:
                        continue
                if value and row.get(column, "") != value:
                    row[column] = value
                    changed += 1
        if not changed:
            continue
        settings = path.with_name(f"{fw.catalog}.settings.toml")
        if new_date <= _source_date(settings):
            raise RoundTripError(f"--source-date must be later than SOURCE_DATE in {settings.name}")
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=header, quoting=csv.QUOTE_ALL,
                                lineterminator="\r\n" if "\r\n" in raw else "\n")  # fmt: skip
        writer.writeheader()
        for row in rows:
            writer.writerow({h: row.get(h, "") for h in header})
        text = settings.read_text("utf-8")
        new_settings = re.sub(r'(?m)^SOURCE_DATE = "[^"]*"', f'SOURCE_DATE = "{source_date}"', text)
        plans.append((path, out.getvalue(), settings, new_settings))
        changes.append(f"{path.name}: {changed} agreed wording cell(s); SOURCE_DATE {source_date}")
    for path, csv_text, settings, settings_text in plans:  # only once every tab is valid
        path.write_text(csv_text, "utf-8")
        settings.write_text(settings_text, "utf-8")
    return changes


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    try:
        frameworks = analyse(read_sheet(Path(argv[0])))
        print(report(frameworks))
        if "--write" in argv:
            if "--source-date" not in argv:
                raise RoundTripError("--write needs --source-date (later than the current one)")
            changes = write_back(frameworks, argv[argv.index("--source-date") + 1])
            print("\n".join(changes) or "Nothing to write: no new agreed wording.")
            if changes:
                print("Next: make import-golden, review the diff, then commit (not the .xlsx).")
    except RoundTripError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
