import os
from pathlib import Path

import pytest
from playwright.sync_api import expect
from sellbird.signals import SIGNAL_CATALOG
from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


@pytest.mark.parametrize("lang,width", [("fr", 1366), ("en", 960)])
def test_signals_return_help(browser, lang, width):
    page = browser.new_page(viewport={"width": width, "height": 720})
    replies = _base_replies()
    replies["/api/signals"] = {"groups": [{"label": "Recherche", "blurb": "",
        "signals": [dict(s, status="rejected") for s in SIGNAL_CATALOG]}]}
    errors, blocked = _setup_routes(page, replies)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("lang => window.sellbirdI18n.setLang(lang)", lang)
    page.evaluate("mode => setTheme(mode)", "dark" if lang == "fr" else "light")
    page.click("#scope-local")
    page.fill("#dir-role", "Maintenance")
    page.locator('.navitem[data-place="prospection"]').click()
    page.click("#prospection-signals-link")
    expect(page.locator("#signals.active")).to_be_visible()
    btn = page.locator(".sig-decide button").first
    if lang == "fr":
        expect(page.locator("#signals-groups")).to_contain_text("Entreprise trouvée par recherche")
        expect(page.locator("#signals-groups")).not_to_contain_text("Sellbird")
    btn.hover()
    tip = page.locator("#control-help")
    expect(tip).to_be_visible()
    expect(tip).to_contain_text("indice" if lang == "fr" else "clue")
    rect = tip.bounding_box()
    assert 0 <= rect["x"] <= page.evaluate("document.documentElement.clientWidth") - rect["width"]
    if os.getenv("LODEGE_QA_CAPTURE_DIR"):
        path = Path(os.environ["LODEGE_QA_CAPTURE_DIR"]) / f"signals-{lang}.png"
        path.parent.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path)
    page.keyboard.press("Escape")
    expect(tip).to_be_hidden()
    page.locator("#signals-back").scroll_into_view_if_needed()
    page.focus("#signals-back")
    expect(tip).to_be_visible()
    page.keyboard.press("Enter")
    expect(page.locator("#directory.active")).to_be_visible()
    expect(page.locator("#sc-workspace")).to_be_visible()
    page.locator('.navitem[data-place="contacts"]').click()
    expect(page.locator("#dir-role")).to_have_value("Maintenance")
    page.locator('.navitem[data-place="prospection"]').click()
    page.click("#prospection-signals-link")
    page.click('.navitem[data-place="prospection"]')
    expect(page.locator("#directory.active")).to_be_visible()
    page.evaluate("goTab('contacts')")
    page.evaluate("goTab('signals')")
    page.click("#signals-back")
    expect(page.locator("#prospects.active")).to_be_visible()
    assert not errors and not blocked
    page.close()
