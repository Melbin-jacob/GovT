"""Milestone 9 in a real browser: the monitoring screen (EN and FR, axe-scanned) after
``scripts/demo-monitoring.sh``, and a breach finding in the review queue, judged from
monitoring results with the measures it used."""

from __future__ import annotations

from e2e_support import Recorder
from playwright.sync_api import expect
from test_access_demo import act_as
from test_demo import assert_no_english

PAGE = "/{lang}/monitoring?system=SYS-002&as_of=2026-12-01"


def test_monitoring_screen_and_a_breach_finding(rec: Recorder) -> None:
    page = rec.page
    page.goto("/en/")
    act_as(page, "demo-reviewer-01")
    page.goto(PAGE.format(lang="en"))
    expect(page.locator('tr[data-check="WID-6.5.3"]')).to_have_attribute("data-verdict", "not-met")
    expect(page.locator('tr[data-measure="harmful-output-rate"]')).to_have_attribute(
        "data-outcome", "breach"
    )
    expect(page.locator('tr[data-check="DADM-6.3.2-B"]')).to_contain_text("not yet confirmed")
    rec.capture("en-10-monitoring")

    act_as(page, "demo-tenant-admin-01")  # the group's admin sees the threshold form
    page.goto(PAGE.format(lang="en"))
    expect(page.get_by_role("heading", name="Set a threshold for this system")).to_be_visible()
    rec.capture("en-10-monitoring-tenant-admin")

    act_as(page, "demo-reviewer-01")
    page.goto("/en/review")
    breach = page.locator("table[data-table=queue] tbody tr", has_text="WID-6.5.3").first
    breach.locator("a").first.click()
    expect(page.locator("dl[data-assessment=monitoring]")).to_contain_text(
        "Monitoring results (plain code)"
    )
    expect(page.locator('table[data-table=measures-used] tr[data-outcome="breach"]')).to_have_count(
        1
    )
    rec.capture("en-10-monitoring-finding")


def test_monitoring_screen_in_french(rec: Recorder) -> None:
    page = rec.page
    page.goto("/fr/")
    act_as(page, "demo-reviewer-01")
    page.goto(PAGE.format(lang="fr"))
    expect(page.locator("h1")).to_contain_text("Surveillance des données")
    expect(page.locator('tr[data-check="WID-6.5.3"]')).to_contain_text("Résultats de surveillance")
    rec.capture("fr-10-monitoring")
    assert_no_english(page)
