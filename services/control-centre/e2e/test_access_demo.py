"""Milestone 7 in a real browser (demo mode, fictional people): data settings, a
break-glass walkthrough (request -> approval by the tenant's admin -> logged reads ->
ended) and the access log, in EN and FR, every screen axe-scanned.

Needs the synthetic demo data (``scripts/demo-review.sh``). Leaves no grant active, so it
can run again.
"""

from __future__ import annotations

from e2e_support import Recorder
from playwright.sync_api import Page, expect
from test_demo import assert_no_english

PERMITS = "office-fictional-permits"


def act_as(page: Page, user: str) -> None:
    """Demo mode's "Acting as" selector in the header."""
    page.select_option("#actor", user)
    page.locator("form.acting-as button").click()
    expect(page.locator(f'[data-user="{user}"]')).to_be_visible()


def test_break_glass_walkthrough_and_access_log(rec: Recorder) -> None:
    page = rec.page
    page.goto("/en/")

    # 1. The platform-admin asks for read-only access to one tenant.
    act_as(page, "demo-platform-admin-01")
    page.goto("/en/break-glass")
    page.get_by_label("Responsible group").select_option(PERMITS)
    page.get_by_label("Reason").fill("Incident INC-0042 (fictional): evidence index check")
    rec.capture("en-8-break-glass-request")
    page.get_by_role("button", name="Ask for read-only access").click()
    expect(page.locator("#break-glass-notice")).to_have_attribute("data-notice", "requested")
    grant = page.locator('tr[data-state="requested"]').first.get_attribute("data-grant")
    assert grant

    # 2. The tenant's admin approves it (and sees the reason).
    act_as(page, "demo-tenant-admin-01")
    page.goto("/en/break-glass")
    row = page.locator(f'tr[data-grant="{grant}"]')
    expect(row).to_contain_text("INC-0042")
    rec.capture("en-8-break-glass-approve")
    row.get_by_label("Note (optional)").fill("Approved for INC-0042")
    row.get_by_role("button", name="Approve").click()
    expect(page.locator(f'tr[data-grant="{grant}"]')).to_have_attribute("data-state", "active")

    # 3. The platform-admin reads the tenant's findings and evidence, read-only, bannered.
    act_as(page, "demo-platform-admin-01")
    page.goto("/en/review")
    expect(page.locator("#break-glass-banner")).to_have_attribute("data-grant", grant)
    page.locator("table[data-table=queue] tbody tr a").first.click()
    expect(page.locator("#evidence")).to_be_visible()
    rec.capture("en-8-break-glass-reading")
    page.goto("/en/break-glass")
    page.get_by_role("button", name="End access now").click()
    expect(page.locator("#break-glass-banner")).to_have_count(0)

    # 4. The tenant's admin sees every step and every read under the grant.
    act_as(page, "demo-tenant-admin-01")
    page.goto(f"/en/access-log?tenant={PERMITS}")
    for action in ("break-glass.request", "break-glass.approve", "break-glass.revoke"):
        expect(page.locator(f'tr[data-action="{action}"]').first).to_be_visible()
    expect(page.locator(f'tr[data-grant="{grant}"]').first).to_be_visible()  # reads under it
    for service in ("control-centre", "assessment-engine", "rulebook"):
        expect(page.locator(f'tr[data-service="{service}"][data-ok="true"]').first).to_be_visible()
    rec.capture("en-9-access-log")

    # Data settings (tenant-admin: the form).
    page.goto("/en/settings")
    expect(page.locator(f"#tenant-{PERMITS} form[data-form=data-settings]")).to_be_visible()
    rec.capture("en-7-settings")


def test_french_access_screens(rec: Recorder) -> None:
    page = rec.page
    page.goto("/fr/")
    act_as(page, "demo-tenant-admin-01")
    for path, name in (("/fr/settings", "fr-7-settings"), ("/fr/break-glass", "fr-8-break-glass"),
                       (f"/fr/access-log?tenant={PERMITS}", "fr-9-access-log")):  # fmt: skip
        page.goto(path)
        expect(page.locator("html")).to_have_attribute("lang", "fr")
        assert_no_english(page)
        rec.capture(name)
    act_as(page, "demo-auditor-01")
    page.goto("/fr/settings")
    expect(page.locator(f"#tenant-{PERMITS} form[data-form=data-settings]")).to_have_count(
        0
    )  # read only
    assert_no_english(page)
    rec.capture("fr-7-settings-auditor")
