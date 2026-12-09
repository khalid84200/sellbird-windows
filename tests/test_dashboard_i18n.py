"""Exercise language switching with the real dashboard and an isolated API."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests.test_card_host import browser  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "sellbird" / "web"
ORIGIN = "http://sellbird.test"


@pytest.fixture
def dashboard_page(browser):
    page = browser.new_page(locale="fr-MA")
    replies = {
        "/api/outbox": {
            "pending": [{"id": "draft-1", "subject": "Today", "body": "Save"}],
        },
        "/api/sending-mode": {"mode": "approval"},
        "/api/calendar": {"days": [], "meetings": []},
        "/api/sellbird/status": {"running": False},
    }

    def serve(route):
        target = urlsplit(route.request.url).path
        if target == "/":
            route.fulfill(path=WEB / "index.html")
        elif target.startswith("/static/") and (WEB / target.removeprefix("/static/")).is_file():
            route.fulfill(path=WEB / target.removeprefix("/static/"))
        elif route.request.method == "GET" and target in replies:
            route.fulfill(json=replies[target])
        else:
            route.fulfill(status=404, json={})

    page.route(f"{ORIGIN}/**", serve)
    yield page
    page.close()


def test_french_outbox_preserves_drafts_and_translates_live_attributes(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.goto(f"{ORIGIN}/#outbox")
    expect(page.locator("html")).to_have_attribute("lang", "fr")
    expect(page.locator("#outbox h1")).to_have_text("Prospection")
    expect(page.locator("#outbox-desk .subject")).to_have_text("Today")
    expect(page.locator("#outbox-desk .body")).to_have_text("Save")
    expect(page.locator("#header-status")).to_have_attribute(
        "title", "Sellbird est arrêté. Ouvrir les commandes du moteur."
    )

    page.evaluate("deskEdit('draft-1')")
    page.locator("#desk-subject").fill("")
    page.locator("#outbox-desk .draft-acts button").first.click()
    expect(page.locator(".toast")).to_have_text("L’objet et le corps de l’e-mail sont obligatoires.")
    page.locator("#desk-subject").fill("Unsaved subject")
    page.locator("#lang-toggle").click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#desk-subject")).to_have_value("Unsaved subject")
    expect(page.locator("#header-status")).to_have_attribute(
        "title", "Sellbird is stopped. Open the engine controls."
    )

    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#outbox-desk .subject")).to_have_text("Today")


def test_calendar_refreshes_its_language_without_reloading(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.goto(f"{ORIGIN}/#calendar")
    expect(page.locator("#calendar .answer")).to_contain_text("Aucun rendez-vous cette semaine")
    expect(page.get_by_role("button", name="Semaine", exact=True)).to_be_visible()
    title = page.locator(".cal-title").inner_text()

    page.locator("#lang-toggle").click()
    expect(page.locator("#calendar .answer")).to_contain_text("No meetings this week")
    expect(page.get_by_role("button", name="Week", exact=True)).to_be_visible()
    assert page.locator(".cal-title").inner_text() != title
