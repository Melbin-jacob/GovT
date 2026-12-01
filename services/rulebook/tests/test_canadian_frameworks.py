"""The five Canadian frameworks as golden-set catalogs (Milestone 10): DADM section 6, the
Policy on Service and Digital (psd), the AIA and Appendix C (aia), the AI Strategy
(gc-ai-strategy) and the guiding principles (gc-ai-principles). Each imports with the same
importer, deterministically, and round-trips: CSV cells -> catalogs -> rows -> catalogs."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from govhub_shared.oscal import dump_json, iter_controls, validate
from rulebook.catalog_rows import rows_from_catalogs
from rulebook.golden import (
    CHECK_TYPE_CODES,
    LANGS,
    NUMBERING_STATUS_CODES,
    GoldenImportError,
    build_catalog,
    import_golden,
    parse_numbering,
)
from rulebook.parity import require_parity

REPO = Path(__file__).resolve().parents[3]
GOLDEN = REPO / "data" / "golden"
CATALOGS = REPO / "data" / "catalogs"
FRAMEWORKS = ("dadm-section6", "psd", "aia", "gc-ai-strategy", "gc-ai-principles")
GROUPS = {
    "dadm-section6": ["dadm-6.1", "dadm-6.2", "dadm-6.3", "dadm-6.4", "dadm-6.5"],
    "psd": ["psd-adm", "psd-gov", "psd-data", "psd-ea"],
    "aia": ["aia-tool", "aia-appendix-c"],
    "gc-ai-strategy": ["strat-expectations", "strat-principles", "strat-register"],
    "gc-ai-principles": ["gp-principles"],
}
ROWS = {"dadm-section6": 39, "psd": 9, "aia": 13, "gc-ai-strategy": 9, "gc-ai-principles": 13}


def _csv(name: str) -> list[dict[str, str]]:
    with (GOLDEN / f"{name}.csv").open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("name", FRAMEWORKS)
def test_committed_catalogs_are_current_valid_and_in_parity(name: str) -> None:
    result = import_golden(GOLDEN / f"{name}.csv", CATALOGS, write=False)
    assert result.changed == {"en": False, "fr": False}, "re-run `make import-golden`"
    docs = {la: json.loads((CATALOGS / f"{name}.{la}.json").read_text("utf-8")) for la in LANGS}
    for doc in docs.values():
        validate(doc, "catalog")
        assert doc["catalog"]["metadata"]["oscal-version"] == "1.1.3"
    require_parity(docs["en"], docs["fr"])
    assert len(result.rows) == ROWS[name]
    assert [g["id"] for g in docs["en"]["catalog"]["groups"]] == GROUPS[name]


@pytest.mark.parametrize("name", FRAMEWORKS)
def test_import_is_deterministic(name: str, tmp_path: Path) -> None:
    import_golden(GOLDEN / f"{name}.csv", tmp_path)
    first = {la: (tmp_path / f"{name}.{la}.json").read_bytes() for la in LANGS}
    import_golden(GOLDEN / f"{name}.csv", tmp_path)
    assert first == {la: (tmp_path / f"{name}.{la}.json").read_bytes() for la in LANGS}
    assert first == {la: (CATALOGS / f"{name}.{la}.json").read_bytes() for la in LANGS}


@pytest.mark.parametrize("name", FRAMEWORKS)
def test_csv_cells_round_trip_verbatim(name: str) -> None:
    """Text is copied, never rewritten; the Numbering column becomes the numbering-status
    prop (confirmed / likely / verify) the UI flags; no French text is invented."""
    result = import_golden(GOLDEN / f"{name}.csv", CATALOGS, write=False)
    en = {c.id: c for c in iter_controls(result.catalogs["en"])}
    fr = {c.id: c for c in iter_controls(result.catalogs["fr"])}
    rows = _csv(name)
    assert [r["Check ID"] for r in rows] == [r.check_id for r in result.rows]
    for row in rows:
        cid = row["Check ID"]
        status, note = parse_numbering(row["Numbering"])
        for control in (en[cid], fr[cid]):
            assert control.prop("label") == row["Clause (draft numbering)"]
            assert control.hub_prop("check-type") == CHECK_TYPE_CODES[row["Check type"]]
            assert control.hub_prop("numbering-status") == NUMBERING_STATUS_CODES[status]
            assert control.hub_prop("numbering-note") == note
        assert en[cid].part("statement") == row["Check (EN)"]
        assert en[cid].part("guidance") == row["Applies when"]
        assert en[cid].part("assessment-objective") == row["Evidence that would satisfy it"]
        assert fr[cid].part("statement") == row["Contrôle (FR)"]
        assert fr[cid].part("guidance") is None  # no French column: omitted, not translated


@pytest.mark.parametrize("name", FRAMEWORKS)
def test_stored_catalogs_rebuild_exactly(name: str) -> None:
    """The rulebook rebuilds golden rows from a stored version (drafting, M6); for every
    framework this gives byte-identical catalogs."""
    docs = {la: json.loads((CATALOGS / f"{name}.{la}.json").read_text("utf-8")) for la in LANGS}
    rows, groups, settings, source_name = rows_from_catalogs(docs)
    for lang in LANGS:
        rebuilt = build_catalog(
            rows, groups, lang, name=name, version=settings.version, source_name=source_name,
            last_modified=settings.source_date, settings=settings,
        )  # fmt: skip
        assert dump_json(rebuilt) == dump_json(docs[lang])


def test_no_address_is_made_up() -> None:
    """psd and aia have no source address on record: the catalogs carry none."""
    for name in ("psd", "aia"):
        doc = json.loads((CATALOGS / f"{name}.en.json").read_text("utf-8"))["catalog"]
        assert "links" not in doc["metadata"]
        assert all("rlinks" not in r for r in doc["back-matter"]["resources"])


def test_group_from_id_must_match_every_check_id(tmp_path: Path) -> None:
    for suffix in (".csv", ".groups.csv", ".settings.toml"):
        shutil.copy(GOLDEN / f"psd{suffix}", tmp_path / f"psd{suffix}")
    path = tmp_path / "psd.csv"
    path.write_text(path.read_text("utf-8").replace('"PSD-GOV-01"', '"GOV-01"'), "utf-8")
    with pytest.raises(GoldenImportError, match="GROUP_FROM_ID does not match"):
        import_golden(path, tmp_path)
    settings = tmp_path / "psd.settings.toml"
    settings.write_text(
        settings.read_text("utf-8").replace('"^PSD-([A-Z]+)-"', '"^PSD-[A-Z]+-"'), "utf-8"
    )
    with pytest.raises(GoldenImportError, match="exactly one capture group"):
        import_golden(path, tmp_path)


def test_five_frameworks_store_and_link_through_the_api(client: TestClient) -> None:
    """All five catalogs store through the API in both languages; the Canadian crosswalk
    then resolves every link against the stored catalogs (roll-ups and related checks)."""
    for name in FRAMEWORKS:
        for lang in LANGS:
            doc = json.loads((CATALOGS / f"{name}.{lang}.json").read_text("utf-8"))
            resp = client.post("/catalogs", json=doc)
            assert resp.status_code == 201, (name, lang, resp.text)
    assert sorted(c["name"] for c in client.get("/catalogs").json()) == sorted(FRAMEWORKS)
    view = client.get("/crosswalks/crosswalk-canada").json()
    assert view["catalogs"] == sorted(FRAMEWORKS)
    assert view["catalogs_stored"] == dict.fromkeys(sorted(FRAMEWORKS), True)
    mappings = view["mappings"]
    assert len(mappings) == 128
    assert all(m["source_stored"] and m["target_stored"] for m in mappings)
    rolls = {(m["source_catalog"], m["source_control"]) for m in mappings
             if m["relationship"] == "rolls-up"}  # fmt: skip
    assert rolls == {("psd", "PSD-ADM-01"), ("gc-ai-strategy", "STRAT-EXP-06"),
                     ("dadm-section6", "DADM-6.1.2")}  # fmt: skip
