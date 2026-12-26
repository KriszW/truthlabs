"""Check a known fact and a known lie the way a person does: in the extension, in a real browser.

This needs a running server with a real model and real web search. The README explains how.
"""

import os
import uuid
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect, sync_playwright

EXTENSION = Path(__file__).parents[2] / "extension"
SCREENSHOTS = Path(__file__).parent / "screenshots"
# A local model without a graphics card can take minutes.
TIMEOUT = 10 * 60 * 1000


@pytest.fixture(scope="module")
def panel(tmp_path_factory):
    """The extension's panel, signed in with a new account."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch_persistent_context(
            tmp_path_factory.mktemp("profile"),
            channel="chromium",  # The full browser. The smaller default cannot load extensions.
            executable_path=os.environ.get("CHROMIUM_PATH"),
            args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}"],
            viewport={"width": 400, "height": 900},
        )
        workers = browser.service_workers or [browser.wait_for_event("serviceworker")]
        page = browser.new_page()
        page.goto(f"chrome-extension://{workers[0].url.split('/')[2]}/panel.html")
        page.get_by_role("button", name="Create an account").click()
        page.get_by_label("Email").fill(f"e2e-{uuid.uuid4().hex}@example.com")
        page.locator("#auth-form").get_by_label("Password").fill(uuid.uuid4().hex)
        page.get_by_role("button", name="Create account").click()
        expect(page.locator("#signed-in")).to_be_visible()
        yield page
        browser.close()


@pytest.mark.parametrize(
    ("statement", "verdict", "stance", "opposite"),
    [
        ("The Eiffel Tower is in Paris.", "Supported", "Supports", "Contradicts"),
        ("The Eiffel Tower is in Berlin.", "Refuted", "Contradicts", "Supports"),
    ],
    ids=["fact", "lie"],
)
def test_verdict(panel: Page, request, statement: str, verdict: str, stance: str, opposite: str):
    panel.get_by_label("Text to fact-check").fill(statement)
    panel.get_by_role("button", name="Fact-check", exact=True).click()
    # The result of the check before this one must be gone first.
    expect(panel.locator("#checked-text")).to_have_text(statement)
    try:
        done = panel.locator("#caveat").or_(panel.get_by_text("This check didn’t finish"))
        expect(done.filter(visible=True)).to_have_count(1, timeout=TIMEOUT)
    finally:
        SCREENSHOTS.mkdir(exist_ok=True)
        panel.screenshot(path=SCREENSHOTS / f"{request.node.callspec.id}.png", full_page=True)
        print(panel.locator("#result").inner_text())

    [claim] = panel.locator("#claims > li").all()
    expect(claim.locator(".verdict")).to_have_text(verdict)
    # The verdict rests on at least one real page that takes the same side.
    sources = claim.locator(".sources > li")
    backing = sources.filter(has=panel.get_by_text(f"{stance} the claim"))
    assert backing.count() >= 1
    assert backing.first.get_by_role("link").get_attribute("href").startswith("http")
    # No page about the real tower may be read as speaking for the wrong city.
    expect(sources.filter(has=panel.get_by_text(f"{opposite} the claim"))).to_have_count(0)
