"""Sign-in end to end with a real OIDC provider: the pinned Keycloak of the Compose
profile ``oidc`` and its fictional realm (docs/identity.md).

Run with ``make demo-oidc`` against a stack started with ``AUTH_MODE=oidc``. Skipped when
``CONTROL_CENTRE_OIDC_URL`` is not set.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from e2e_support import AXE_RESULTS, OUT, Recorder  # services/control-centre/e2e (pythonpath)
from playwright.sync_api import Browser, sync_playwright

BASE = os.environ.get("CONTROL_CENTRE_OIDC_URL", "").rstrip("/")


@pytest.fixture(scope="session")
def base_url() -> str:
    if not BASE:
        pytest.skip("CONTROL_CENTRE_OIDC_URL not set: start the stack with AUTH_MODE=oidc")
    return BASE


@pytest.fixture(scope="session")
def browser(base_url: str) -> Iterator[Browser]:
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def rec(browser: Browser, base_url: str) -> Iterator[Recorder]:
    context = browser.new_context(viewport={"width": 1280, "height": 900},
                                  device_scale_factor=2, base_url=base_url)  # fmt: skip
    page = context.new_page()
    page.set_default_timeout(20_000)
    yield Recorder(page, base_url)
    context.close()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not BASE or not AXE_RESULTS:
        return
    lines = ["## Keycloak sign-in (OIDC) end to end", "", "| Screen | axe violations |",
             "|---|---|"]  # fmt: skip
    lines += [f"| {name} | {r['violations']} |" for name, r in sorted(AXE_RESULTS.items())]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "oidc-summary.md").write_text("\n".join(lines) + "\n", "utf-8")
