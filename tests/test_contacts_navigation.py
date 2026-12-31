from playwright.sync_api import expect

from tests.test_card_host import browser
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def test_contacts_sidebar_groups_saved_discovered_and_follow_up(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _base_replies({
        "enabled": True, "authenticated": False, "state_kind": "unauthenticated",
        "trial_remaining": 0, "trial_limit": 20,
    })
    replies["/api/directory/search"] = {
        "total": 1, "companies": 1, "page": 1, "page_size": 25,
        "countries": {"MA": 1},
        "items": [{"id": 1, "name": "Fiche importée", "company": "Alpha", "country": "MA", "locked": []}],
    }
    replies["/api/contact-search"] = {"total": 1, "page": 1, "page_size": 25, "items": [
        {"id": "old", "first_name": "Ancienne", "last_name": "Fiche", "email": "qa@example.test"},
    ]}
    history_requests = []

    def history(route):
        history_requests.append(route.request.post_data_json)
        route.fulfill(json={"items": [
            {"person_id": "discovered", "full_name": "Fiche découverte", "company_name": "Beta"},
        ], "remaining": 0, "account_required": True})

    replies["/api/shared-catalog/trial/search"] = history
    errors, external_requests = _setup_routes(page, replies)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    contacts = page.locator('.navitem[data-place="contacts"]')
    contacts.click()
    expect(contacts).to_have_attribute("aria-current", "page")
    expect(page.locator("#dir-list")).to_contain_text("Fiche importée")
    expect(page.locator("#dir-country")).to_have_value("")
    assert not history_requests

    page.get_by_role("tab", name="Mes découvertes").click()
    expect(contacts).to_have_attribute("aria-current", "page")
    expect(page.locator("#sc-results-area")).to_contain_text("Fiche découverte")
    expect(page.locator("#sc-filters-panel")).to_be_hidden()
    assert history_requests == [{"history": True}]

    page.get_by_role("tab", name="Suivi des contacts").click()
    expect(contacts).to_have_attribute("aria-current", "page")
    expect(page.locator("#contact-rows")).to_contain_text("Ancienne Fiche")
    page.go_back()
    expect(page.get_by_role("tab", name="Mes découvertes")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#sc-results-area")).to_contain_text("Fiche découverte")
    page.get_by_role("tab", name="Fiches enregistrées").click()
    expect(page.locator("#dir-list")).to_contain_text("Fiche importée")
    page.locator('.navitem[data-place="prospection"]').click()
    expect(page.locator("#sc-filters-panel")).to_be_visible()
    expect(page.locator("#sc-results-area")).not_to_contain_text("Fiche découverte")
    assert not errors and not external_requests
    page.close()
