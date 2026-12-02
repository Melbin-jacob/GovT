"""install_status -> lifecycle is read by the stored code (a real developer instance
returned codes, and a label-only mapping misread 9 of 10 DEMO systems, Milestone 12b).
Labels are still accepted where the stored value is not a code. The mock stores codes,
like an instance, so every other test exercises the real format too."""

from __future__ import annotations

import copy
import json
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest
from mock_support import REPO, SEED, mock_client

from connector_hub import demo_servicenow as demo
from connector_hub.inventory import lifecycle_of, pull_inventory
from connector_hub.mapping import Mapping, load_mapping
from connector_hub.mock_servicenow import create_app

MAPPING_FILE = REPO / "data" / "config" / "servicenow-mapping.toml"
MAPPING = load_mapping(MAPPING_FILE)
BASE = json.loads(SEED.read_text("utf-8"))
CHOICES = BASE["choices"]["cmdb_ci_business_app"]

# Every install_status code of each table's choice list, and the hub lifecycle it must
# give (docs/servicenow-setup.md). cmdb_ci_business_app overrides the generic list (read on
# a real developer instance): 1 In Production -> production, 2 Pilot -> pilot,
# 0 Implementing / 4 Under Evaluation -> development, 3 Retired -> retired; else a gap.
BUSINESS_APP = [
    ("0", "Implementing", "development"),
    ("1", "In Production", "production"),
    ("2", "Pilot", "pilot"),
    ("3", "Retired", "retired"),
    ("4", "Under Evaluation", "development"),
    ("5", "", "unknown"),  # not on this table's list (DEMO-SYS-010's messy value)
    ("7", "", "unknown"),  # Retired on the generic list, invalid here
    ("100", "", "unknown"),
]
# The generic CMDB list (cmdb_ci), the alternative profile.
CMDB_CI = [
    ("1", "Installed", "production"),
    ("2", "On Order", "development"),
    ("3", "In Maintenance", "pilot"),
    ("4", "Pending Install", "development"),
    ("5", "Pending Repair", "unknown"),
    ("6", "In Stock", "development"),
    ("7", "Retired", "retired"),
    ("8", "Stolen", "unknown"),
    ("100", "Absent", "unknown"),
    ("0", "", "unknown"),
]


def _mapping_for(table: str) -> Mapping:
    text = MAPPING_FILE.read_text("utf-8").replace(
        'table = "cmdb_ci_business_app"', f'table = "{table}"', 1)  # fmt: skip
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mapping.toml"
        path.write_text(text, "utf-8")
        return load_mapping(path)


@pytest.mark.parametrize(("table", "rows"), [("cmdb_ci_business_app", BUSINESS_APP),
                                             ("cmdb_ci", CMDB_CI)])  # fmt: skip
def test_every_code_maps_to_its_lifecycle(table: str, rows: list[tuple[str, str, str]]) -> None:
    mapping = _mapping_for(table)
    assert mapping.inventory_table == table
    listed = BASE["choices"][table]["install_status"]
    for code, label, lifecycle in rows:
        assert lifecycle_of(mapping, code, label) == lifecycle, (table, code)
        assert lifecycle_of(mapping, code, "") == lifecycle, (table, code)  # code alone
        assert listed.get(code, "") == label, (table, code)  # the mock's list is the table's
        if label and lifecycle != "unknown":
            assert lifecycle_of(mapping, label, label) == lifecycle  # label stored instead
    assert set(listed) <= {code for code, _, _ in rows}  # every listed code is covered


def test_the_profile_follows_the_inventory_table() -> None:
    assert MAPPING.inventory_table == "cmdb_ci_business_app"
    assert lifecycle_of(MAPPING, "3", "Retired") == "retired"  # business app: 3 Retired
    assert lifecycle_of(_mapping_for("cmdb_ci"), "3", "In Maintenance") == "pilot"
    with pytest.raises(ValueError, match=re.escape("[inventory.lifecycle_profiles.cmdb_ci_x]")):
        _mapping_for("cmdb_ci_x")


def test_the_stored_code_wins_over_a_different_label() -> None:
    """The real-PDI symptom: codes read through labels of another table's list."""
    assert lifecycle_of(MAPPING, "2", "In Maintenance") == "pilot"
    assert lifecycle_of(MAPPING, "1", "Retired") == "production"
    assert lifecycle_of(MAPPING, "5", "Pilot") == "unknown"  # never falls back to a label
    assert lifecycle_of(MAPPING, "", "") == "unknown"
    assert lifecycle_of(MAPPING, "", "Pilot") == "pilot"


@pytest.mark.parametrize("table", ["cmdb_ci_business_app", "cmdb_ci"])
def test_mapping_labels_match_the_tables_choice_list(table: str) -> None:
    """Fails if a profile's labels are not the labels the (mock) instance gives that table's
    codes: a mapping written for another table's list would misread every lifecycle."""
    mapping = _mapping_for(table)
    listed = BASE["choices"][table]["install_status"]
    assert {code: listed.get(code) for code in mapping.lifecycle_labels} == (
        mapping.lifecycle_labels)  # fmt: skip
    assert demo.INSTALL_STATUS["invalid"] not in BASE["choices"]["cmdb_ci_business_app"][
        "install_status"]  # fmt: skip


def test_label_mismatches_are_reported() -> None:
    seed = _seed_with([("1", "", ""), ("2", "", "")])
    seed["choices"]["cmdb_ci_business_app"]["install_status"]["2"] = "In Maintenance"
    client, _ = mock_client(create_app(seed=seed))
    result = pull_inventory(client, MAPPING)
    assert result.label_mismatches(MAPPING) == {"2": ("In Maintenance", "Pilot")}


def _seed_with(codes: list[tuple[str, str, str]]) -> dict[str, Any]:
    seed = copy.deepcopy(BASE)
    template = seed["tables"]["cmdb_ci_business_app"][0]
    seed["tables"]["cmdb_ci_business_app"] = [
        {**template, "sys_id": f"ci{n}", "correlation_id": f"SYS-{100 + n}",
         "install_status": code}
        for n, (code, _, _) in enumerate(codes)
    ]  # fmt: skip
    return seed


def test_the_mock_returns_codes_and_labels_like_an_instance() -> None:
    client, _ = mock_client(create_app(seed=_seed_with(BUSINESS_APP)))
    rows = client.query("cmdb_ci_business_app", "correlation_idSTARTSWITHSYS-1",
                        ["correlation_id", "install_status"])  # fmt: skip
    got = {r["install_status"]["value"]: r["install_status"]["display_value"] for r in rows}
    assert got == {code: label or code for code, label, _ in BUSINESS_APP}
    assert client.query("cmdb_ci_business_app", "install_status=3", ["correlation_id"])


def test_pull_maps_every_code_and_records_a_gap_only_for_unknown() -> None:
    client, _ = mock_client(create_app(seed=_seed_with(BUSINESS_APP)))
    result = pull_inventory(client, MAPPING)
    by_id = {s["system_id"]: s for s in result.systems}
    for n, (code, _label, lifecycle) in enumerate(BUSINESS_APP):
        system = by_id[f"SYS-{100 + n}"]
        assert system["lifecycle"] == lifecycle, code
        assert ("lifecycle" in system["data_gaps"]) == (lifecycle == "unknown"), code
        assert result.lifecycle_raw[system["system_id"]][0] == code


def test_impact_level_is_read_by_its_stored_code_too() -> None:
    """The other choice field the connector reads: u_aia_impact_level (codes 1-4, labels
    I-IV). Even with a relabelled choice list, the stored code decides."""
    seed = _seed_with([("1", "In Production", "production")])
    seed["tables"]["cmdb_ci_business_app"][0]["u_aia_impact_level"] = "4"
    seed["choices"]["cmdb_ci_business_app"]["u_aia_impact_level"]["4"] = "II"
    client, _ = mock_client(create_app(seed=seed))
    (system,) = pull_inventory(client, MAPPING).systems
    assert system["impact_level"] == 4
