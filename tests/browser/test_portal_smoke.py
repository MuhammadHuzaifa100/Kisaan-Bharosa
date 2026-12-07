"""Headless browser check for the portal.

`node --check` only proves the file parses; it never loads the page, so a redeclared
binding, a missing element or a thrown exception in the DOMContentLoaded handler all
passed it. This starts a real Chromium against a real server and fails on any uncaught
error or unhandled rejection the page raises.

Run it with the server already listening:

    uvicorn main:app --host 127.0.0.1 --port 8000
    pytest -q tests/browser

PORTAL_BASE_URL overrides the address. PORTAL_REQUIRE_BROWSER=1 turns a missing
Playwright install into a failure instead of a skip, which is what CI sets.
"""

import os

import pytest

if os.environ.get("PORTAL_REQUIRE_BROWSER") == "1":
    from playwright.sync_api import sync_playwright
else:
    pytest.importorskip("playwright.sync_api", reason="playwright is not installed")
    from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("PORTAL_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

# Collects both a thrown exception and a rejected promise before any page script runs:
# an async handler that throws surfaces as an unhandled rejection, not as pageerror.
ERROR_PROBE = """
window.__kbErrors = [];
window.addEventListener('error', (event) => window.__kbErrors.push(String(event.message)));
window.addEventListener('unhandledrejection', (event) => {
    const reason = event.reason;
    window.__kbErrors.push(String((reason && reason.message) || reason));
});
"""


@pytest.fixture(scope="module")
def portal():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.add_init_script(ERROR_PROBE)
        page.goto(f"{BASE_URL}/", wait_until="load")
        # The portal binds its handlers on DOMContentLoaded and then loads its data, so
        # give those requests a moment to settle before reading the error log.
        page.wait_for_timeout(1500)
        yield page
        context.close()
        browser.close()


def test_portal_script_runs_without_errors(portal):
    assert portal.title().strip() != ""
    # A top-level function declaration in a classic script becomes a window property, so
    # this proves app.js executed instead of dying on a syntax or runtime error.
    assert portal.evaluate("typeof window.runAuditAnalysis") == "function"
    assert portal.evaluate("typeof window.switchTab") == "function"
    assert portal.evaluate("window.__kbErrors") == []


def test_tab_navigation_switches_panels(portal):
    portal.click('.tab-btn[data-tab="registry"]')
    assert portal.is_visible("#tab-pane-registry")
    assert not portal.is_visible("#tab-pane-audit")

    portal.click('.tab-btn[data-tab="audit"]')
    assert portal.is_visible("#tab-pane-audit")
