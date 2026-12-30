"""Shared directory filters, including the payload produced by the dashboard."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from sellbird.shared_catalog import (
    SharedCatalogValidationError, _validate_search_criteria_locally, suggest_local_roles,
)
from tests.test_card_host import browser  # noqa: F401
from tests.test_helium04_finish import ORIGIN, _filled_replies, _mount


def test_client_validates_each_value():
    assert suggest_local_roles("rh")[:2] == ["Responsable RH", "Directeur RH"]
    criteria = {"city": "Tanger; Kénitra", "industry": "Food production; Automobile"}
    assert _validate_search_criteria_locally(criteria, kind="companies") == criteria
    for invalid in ("Tanger; **", "Tanger; --", "a" * 257, "Casa\x00"):
        with pytest.raises(SharedCatalogValidationError):
            _validate_search_criteria_locally({"city": invalid}, kind="companies")


@pytest.mark.parametrize("width,theme", [(1366, "dark"), (960, "light"), (768, "dark")])
def test_shared_filters(browser, width, theme):
    page = browser.new_page(viewport={"width": width, "height": 768})
    page.set_default_timeout(5000)
    q = page.locator
    data = _filled_replies()
    requests = []

    def search(route):
        requests.append(route.request.post_data_json)
        route.fulfill(json={"search": {"items": [], "page": 1, "page_size": 25,
                                        "total": 0, "has_more": False},
                            "matching_companies_count": 0, "collection": None})

    def suggest(route):
        prefix = parse_qs(urlsplit(route.request.url).query)["prefix"][0]
        route.fulfill(json={"titles": suggest_local_roles(prefix)})

    data["/api/shared-catalog/collections/run"] = search
    data["/api/shared-catalog/suggestions/roles"] = suggest
    errors, blocked = _mount(page, data)
    page.goto(f"{ORIGIN}/#directory")
    page.evaluate("theme => setTheme(theme)", theme)
    if width == 768:
        page.evaluate("sellbirdI18n.setLang('en')")
    q("#scope-shared").click()
    expect(q("#sc-team-select")).to_be_visible()
    role = q("#sc-f-role")
    if not role.is_visible() and q("#sc-filters-toggle").is_visible():
        q("#sc-filters-toggle").click()
    role.fill("rh")
    expect(q("#sc-role-pop [role=option]").first).to_have_text("Responsable RH")
    role.press("ArrowDown")
    role.press("Enter")
    expect(role).to_have_value("Responsable RH")
    q("[data-sc-add=role]").click()
    expect(role).to_have_value("")
    role.press("Backspace")
    expect(role).to_have_value("Responsable RH")
    q("[data-sc-add=role]").click()
    role.fill("Directeur d’usine")
    q("#sc-f-country").select_option("MA")
    q("#sc-more summary").click()
    q("#sc-f-city").fill("Kénitra")
    q("[data-sc-add=city]").click()
    q("#sc-f-city").fill("KENITRA; Tanger")
    q("#sc-f-industry").fill("Automobile; ***")
    submit = q("#sc-search-btn")
    bottom = q("#sc-search-bottom")
    expect(submit).to_be_disabled()
    expect(bottom).to_be_disabled()
    expect(q("#sc-filter-error")).to_be_visible()
    q("#sc-f-industry").fill("Automobile; Logistique")
    expect(q("#sc-filter-error")).to_be_hidden()
    expect(q("[data-clear-filter=city]")).to_have_count(2)
    expect(submit).to_be_enabled()
    expect(bottom).to_be_enabled()
    expect(bottom).to_have_text("Search" if width == 768 else "Rechercher")
    expect(q("#sc-mode-hint")).to_contain_text("for free" if width == 768 else "Recherche gratuite")
    assert bottom.evaluate("btn => btn.form.id === 'sc-search-form' && btn === btn.form.lastElementChild")
    if width == 768:
        expect(q("#sc-active-chips")).to_contain_text("Industry")
        expect(q("#sc-active-chips")).to_contain_text("Morocco")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not requests
    page.evaluate("window.scrollTo(0, 0)")
    page.evaluate("document.fonts.ready")
    if folder := os.getenv("LODEGE_QA_CAPTURE_DIR"):
        page.screenshot(path=str(Path(folder) / f"multi-{width}.png"), full_page=True)
    with page.expect_response("**/api/shared-catalog/collections/run"):
        bottom.click()
    assert len(requests) == 1
    sent = requests[0]
    assert sent["source_mode"] == "internal" and not sent["confirm_paid"]
    assert sent["criteria"] == {"country": "MA", "role": "Responsable RH; Directeur d’usine",
                                 "city": "Kénitra; Tanger", "industry": "Automobile; Logistique"}
    q("[data-clear-filter=city]").first.click()
    expect(q("#sc-f-city")).to_have_value("Tanger")
    q("#sc-tab-companies").click()
    expect(q("[data-clear-filter=role]")).to_have_count(0)
    with page.expect_response("**/api/shared-catalog/collections/run"):
        submit.click()
    assert requests[-1]["criteria"] == {"country": "MA", "city": "Tanger",
                                       "industry": "Automobile; Logistique"}
    q("#sc-tab-people").click()
    expect(q("[data-clear-filter=role]")).to_have_count(2)
    q("#sc-clear-filters").click()
    expect(q("#sc-active-chips .sc-chip")).to_have_count(0)
    expect(submit).to_be_disabled()
    expect(bottom).to_be_disabled()
    assert len(requests) == 2 and not errors and not blocked
    page.close()
