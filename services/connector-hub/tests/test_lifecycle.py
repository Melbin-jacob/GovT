"""install_status -> lifecycle is read by the stored code (a real developer instance
returned codes, and a label-only mapping misread 9 of 10 DEMO systems, Milestone 12b).
Labels are still accepted where the stored value is not a code. The mock stores codes,
like an instance, so every other test exercises the real format too."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from mock_support import REPO, SEED, mock_client

from connector_hub import demo_servicenow as demo
from connector_hub.inventory import lifecycle_of, pull_inventory
from connector_hub.mapping import load_mapping
from connector_hub.mock_servicenow import create_app

MAPPING = load_mapping(REPO / "data" / "config" / "servicenow-mapping.toml")
BASE = json.loads(SEED.read_text("utf-8"))
CHOICES = BASE["choices"]["cmdb_ci_business_app"]

# Every install_status code of the base choice list, and the hub lifecycle it must give
# (docs/servicenow-setup.md): Installed -> production, In Maintenance -> pilot,
# On Order / Pending Install / In Stock -> development, Retired -> retired; else a gap.
CODES = [
    ("1", "Installed", "production"),
    ("2", "On Order", "development"),
    ("3", "In Maintenance", "pilot"),
    ("4", "Pending Install", "development"),
    ("5", "Pending Repair", "unknown"),
    ("6", "In Stock", "development"),
    ("7", "Retired", "retired"),
    ("100", "Absent", "unknown"),
    ("42", "", "unknown"),  # a code not on the list
]


@pytest.mark.parametrize(("code", "label", "lifecycle"), CODES)
def test_every_code_maps_to_its_lifecycle(code: str, label: str, lifecycle: str) -> None:
    assert lifecycle_of(MAPPING, code, label) == lifecycle  # as an instance returns it
    assert lifecycle_of(MAPPING, code, "") == lifecycle  # code alone (no display value)
    if label:
        assert CHOICES["install_status"][code] == label  # the mock's list is the base list
        assert lifecycle_of(MAPPING, label, label) == lifecycle  # label stored instead


def test_the_stored_code_wins_over_a_different_label() -> None:
    """The real-PDI symptom: an In Maintenance system (code 3) read as retired."""
    assert lifecycle_of(MAPPING, "3", "Retired") == "pilot"
    assert lifecycle_of(MAPPING, "7", "Installed") == "retired"
    assert lifecycle_of(MAPPING, "5", "Installed") == "unknown"  # never falls back to a label
    assert lifecycle_of(MAPPING, "", "") == "unknown"
    assert lifecycle_of(MAPPING, "", "In Maintenance") == "pilot"


def test_code_and_label_tables_agree() -> None:
    labels = CHOICES["install_status"]
    for code, lifecycle in MAPPING.lifecycle_codes.items():
        assert MAPPING.lifecycle[labels[code]] == lifecycle, code
    assert set(MAPPING.lifecycle.values()) <= {"production", "pilot", "development", "retired"}
    assert {label: code for label, code in demo.INSTALL_STATUS.items()} == {
        labels[code]: code for code in demo.INSTALL_STATUS.values()}  # fmt: skip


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
    client, _ = mock_client(create_app(seed=_seed_with(CODES)))
    rows = client.query("cmdb_ci_business_app", "correlation_idSTARTSWITHSYS-1",
                        ["correlation_id", "install_status"])  # fmt: skip
    got = {r["install_status"]["value"]: r["install_status"]["display_value"] for r in rows}
    assert got == {code: label or code for code, label, _ in CODES}
    assert client.query("cmdb_ci_business_app", "install_status=7", ["correlation_id"])


def test_pull_maps_every_code_and_records_a_gap_only_for_unknown() -> None:
    client, _ = mock_client(create_app(seed=_seed_with(CODES)))
    result = pull_inventory(client, MAPPING)
    by_id = {s["system_id"]: s for s in result.systems}
    for n, (code, _label, lifecycle) in enumerate(CODES):
        system = by_id[f"SYS-{100 + n}"]
        assert system["lifecycle"] == lifecycle, code
        assert ("lifecycle" in system["data_gaps"]) == (lifecycle == "unknown"), code
        assert result.lifecycle_raw[system["system_id"]][0] == code


def test_impact_level_is_read_by_its_stored_code_too() -> None:
    """The other choice field the connector reads: u_aia_impact_level (codes 1-4, labels
    I-IV). Even with a relabelled choice list, the stored code decides."""
    seed = _seed_with([("1", "Installed", "production")])
    seed["tables"]["cmdb_ci_business_app"][0]["u_aia_impact_level"] = "4"
    seed["choices"]["cmdb_ci_business_app"]["u_aia_impact_level"]["4"] = "II"
    client, _ = mock_client(create_app(seed=seed))
    (system,) = pull_inventory(client, MAPPING).systems
    assert system["impact_level"] == 4
