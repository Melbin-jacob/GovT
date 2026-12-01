"""Fictional users sign in through Keycloak (code flow with PKCE), in EN and FR: their
roles come from the realm's groups, the hub's services accept the tokens minted for them,
and signing out ends the session. Only the hub's own pages are axe-scanned (Keycloak's
login page is the provider's)."""

from __future__ import annotations

import re

from e2e_support import OUT, Recorder
from playwright.sync_api import Page, expect

PASSWORD = "dev-only-fictional"  # noqa: S105 - the fictional realm's development password
PERMITS = "office-fictional-permits"


def keycloak_sign_in(page: Page, user: str) -> None:
    """On Keycloak's login page (another origin: 127.0.0.1:8080)."""
    expect(page).to_have_url(re.compile(r"/realms/govhub/"))
    page.fill("#username", user)
    page.fill("#password", PASSWORD)
    page.click("#kc-login")
    try:
        page.wait_for_url(re.compile(r"^http://127\.0\.0\.1:8004/"), timeout=15_000)
    except Exception as exc:  # what Keycloak showed instead, for the CI log
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=OUT / f"keycloak-stuck-{user}.png", full_page=True)
        shown = page.locator("body").inner_text()[:800]
        raise AssertionError(f"Keycloak did not return to the hub; at {page.url}: {shown}") from exc


def test_english_sign_in_roles_and_sign_out(rec: Recorder) -> None:
    page = rec.page
    page.goto("/en/review")
    expect(page).to_have_url(re.compile(r"/en/sign-in"))
    expect(page.locator("html")).to_have_attribute("lang", "en")
    rec.capture("oidc-en-sign-in")
    page.get_by_role("button", name="Sign in").click()
    keycloak_sign_in(page, "demo-reviewer-01")
    page.wait_for_url("**/en/review")  # back where they started
    expect(page.locator('[data-user="demo-reviewer-01"]')).to_be_visible()
    expect(page.locator(".user-row")).to_contain_text("reviewer")
    expect(page.locator("#actor")).to_have_count(0)  # no "Acting as" outside demo mode
    expect(page.locator(".demo-banner")).to_have_count(0)
    # The review desk accepted the token minted for this user: the queue is there.
    expect(page.locator("table[data-table=queue]")).to_be_visible()
    rec.capture("oidc-en-review-queue")
    page.get_by_role("button", name="Sign out").click()
    page.goto("/en/review")
    expect(page).to_have_url(re.compile(r"/en/sign-in"))


def test_french_sign_in_as_a_tenant_admin(rec: Recorder) -> None:
    page = rec.page
    page.goto("/fr/settings")
    expect(page.locator("html")).to_have_attribute("lang", "fr")
    rec.capture("oidc-fr-sign-in")
    page.get_by_role("button", name="Se connecter").click()
    keycloak_sign_in(page, "demo-tenant-admin-01")
    page.wait_for_url("**/fr/settings")
    expect(page.locator('[data-user="demo-tenant-admin-01"]')).to_be_visible()
    expect(page.locator(".user-row")).to_contain_text("administrateur du locataire")
    # Group /govhub/office-fictional-permits/tenant-admin: this tenant's settings, editable.
    expect(page.locator(f"#tenant-{PERMITS} form[data-form=data-settings]")).to_be_visible()
    rec.capture("oidc-fr-settings")
    page.locator("form.sign-out button").click()
    page.goto("/fr/settings")
    expect(page).to_have_url(re.compile(r"/fr/sign-in"))


def test_a_platform_admin_signed_in_sees_no_tenant_data(rec: Recorder) -> None:
    page = rec.page
    page.goto("/en/access-log")
    page.get_by_role("button", name="Sign in").click()
    keycloak_sign_in(page, "demo-platform-admin-01")
    page.wait_for_url("**/en/access-log")
    expect(page.get_by_text("You are not tenant administrator or auditor")).to_be_visible()
    rec.capture("oidc-en-platform-admin")
