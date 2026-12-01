"""Milestone 9 in a real browser: screen 11 (EN and FR, axe-scanned). The demo stores the
illustrative NIST AI RMF subset and the DADM catalog, so the crosswalk shows both linked."""

from __future__ import annotations

from e2e_support import Recorder
from playwright.sync_api import expect
from test_access_demo import act_as
from test_demo import assert_no_english

ROW = 'tr[data-source="MEASURE-2.11"][data-target="DADM-6.3.2-A"]'


def test_frameworks_screen(rec: Recorder) -> None:
    page = rec.page
    page.goto("/en/")
    act_as(page, "demo-reviewer-01")
    page.goto("/en/frameworks")
    expect(page.locator(ROW)).to_have_attribute("data-stored", "yes")
    expect(page.locator(ROW)).to_contain_text("Paraphrase, unverified")
    expect(page.locator('[data-note="frameworks"]')).to_contain_text("ILLUSTRATIVE")
    canada = page.locator('[data-crosswalk="crosswalk-canada"]')
    expect(canada.locator('tr[data-rollup="PSD-ADM-01"] [data-target-catalog="dadm-section6"]')
           ).to_have_attribute("data-count", "39")  # fmt: skip
    expect(canada.locator('tr[data-source="GP-11"][data-target="DADM-6.3.8"]')).to_have_attribute(
        "data-stored", "yes"
    )
    rec.capture("en-11-frameworks")


def test_frameworks_screen_in_french(rec: Recorder) -> None:
    page = rec.page
    page.goto("/fr/")
    act_as(page, "demo-reviewer-01")
    page.goto("/fr/frameworks")
    expect(page.locator(ROW)).to_contain_text("Paraphrase non vérifiée")
    rec.capture("fr-11-frameworks")
    assert_no_english(page)
