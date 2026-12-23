"""Exercise the shared-search controls against a deterministic pilot response."""
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_helium04_finish import ORIGIN, _filled_replies, _mount


def test_pilot_search_keeps_incomplete_filters_internal(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-MA")
    page.set_default_timeout(6000)
    q = page.locator
    data = _filled_replies()
    data["/api/shared-catalog/connectors"] = {"items": [{
        "code": "osm_overpass", "name": "OpenStreetMap", "kind": "free_search",
        "available": True, "provides_companies": True, "provides_decision_makers": False,
        "required_filters": ["country", "city"],
    }]}
    sent = []
    limited = False

    def collect(route):
        sent.append(route.request.post_data_json)
        if limited:
            route.fulfill(json={
                "search": {"total": 0, "items": [], "page": 1, "page_size": 25, "has_more": False},
                "collection": {"status": "completed", "decision": "unavailable",
                               "decision_reason": "Limite atteinte sur 24 heures.", "source_code": "internal",
                               "provider_calls_made": 0, "counters": {}},
            })
            return
        route.fulfill(json={
            "search": {"total": 0, "items": [], "page": 1, "page_size": 25, "has_more": False},
            "collection": ({"status": "completed", "decision": "launched", "source_code": "osm_overpass",
                            "discovered_companies_count": 1, "counters": {"created": 1, "enriched": 0},
                            "provider_calls_made": 1} if sent[-1]["source_mode"] == "auto" else None),
            "matching_companies_count": 0,
        })

    data["/api/shared-catalog/collections/run"] = collect
    errors, blocked = _mount(page, data)
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr');setTheme('dark')")
        q("#scope-shared").click()
        mode = q("#sc-search-mode")
        expect(q("#sc-search-mode option[value=auto]")).to_have_count(1)
        expect(mode).to_have_value("internal")
        mode.select_option("auto")
        expect(q("#sc-mode-hint")).to_contain_text("OpenStreetMap")
        q("#sc-f-country").select_option("MA")
        with page.expect_response("**/api/shared-catalog/collections/run"):
            q("#sc-search-btn").click()
        expect(q("#sc-banner")).to_contain_text("Catalogue uniquement")
        assert sent[0]["source_mode"] == "internal" and "idempotency_key" not in sent[0]
        expect(q("#sc-f-city")).to_be_visible()
        q("#sc-f-city").fill("Tanger")
        q("#sc-f-query").fill("Atelier")
        with page.expect_response("**/api/shared-catalog/collections/run"):
            q("#sc-search-btn").click()
        expect(q("#sc-banner")).to_contain_text("Entreprise")
        assert sent[1]["source_mode"] == "internal"
        q("#sc-f-query").fill("")
        with page.expect_response("**/api/shared-catalog/collections/run"):
            q("#sc-search-btn").click()
        expect(q("#sc-collection-summary")).to_contain_text("Collecte terminée")
        assert sent[2]["criteria"]["city"] == "Tanger" and sent[2]["idempotency_key"]
        with page.expect_response("**/api/shared-catalog/collections/run"):
            q("#sc-jump-companies-btn").click()
        assert [s["source_mode"] for s in sent] == ["internal", "internal", "auto", "internal"]
        limited = True
        mode.select_option("auto")
        with page.expect_response("**/api/shared-catalog/collections/run"):
            q("#sc-search-btn").click()
        expect(q("#sc-collection-summary")).to_contain_text("Catalogue uniquement")
        expect(q("#sc-collection-summary")).to_contain_text("24 heures")
        expect(q("#sc-collection-summary")).not_to_contain_text("Collecte terminée")
        assert not any(s["confirm_paid"] for s in sent)
        assert not errors and not blocked
    finally:
        page.close()
