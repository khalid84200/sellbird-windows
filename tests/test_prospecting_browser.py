from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401


WEB = Path(__file__).resolve().parents[1] / "sellbird" / "web"
ORIGIN = "http://sellbird.test"


def test_contact_search_selection_and_french_mobile_layout(browser):
    page = browser.new_page(locale="fr-MA", viewport={"width": 390, "height": 844}, accept_downloads=True)
    exported = []
    searches = []

    def route_api(route):
        target = urlsplit(route.request.url)
        if target.path == "/":
            return route.fulfill(path=WEB / "index.html")
        if target.path.startswith("/static/"):
            return route.fulfill(path=WEB / target.path.removeprefix("/static/"))
        if target.path == "/api/contact-search":
            params = parse_qs(target.query)
            searches.append(params)
            page_num = int(params["page"][0])
            card = {
                "id": f"p{page_num}", "first_name": ("Inès" if page_num == 1 else "Karim"),
                "company_name": "Atelier Démo", "company_location": "Kénitra, Maroc",
                "company_industry": "Métallurgie", "title": "Responsable maintenance",
                "email": "contact@example.test", "email_status": "verified", "status": "new",
                "company_evidence": {"label": "Site industriel", "evidence_url": "https://example.test/site",
                                     "observed_at": "2026-11-01"},
            }
            return route.fulfill(json={"items": [card], "page": page_num, "page_size": 1, "total": 2})
        if target.path == "/api/export/selected-prospects.csv":
            exported.extend(route.request.post_data_json["ids"])
            return route.fulfill(content_type="text/csv", body="email\ncontact@example.test\n",
                                 headers={"X-Sellbird-Exported": "2"})
        return route.fulfill(json={})

    page.route(f"{ORIGIN}/**", route_api)
    try:
        page.goto(f"{ORIGIN}/#prospects")
        expect(page.locator("#contact-rows")).to_contain_text("Atelier Démo")
        expect(page.locator("#contact-rows")).to_contain_text("Kénitra, Maroc")
        expect(page.get_by_role("link", name="Voir la preuve")).to_have_attribute("href", "https://example.test/site")
        page.locator("#contact-title").fill("Responsable maintenance")
        page.locator("#contact-location").fill("Kénitra")
        submit = page.get_by_role("button", name="Rechercher des contacts")
        submit.evaluate("(button) => button.scrollIntoView({block: 'center'})")
        with page.expect_response(lambda response: "/api/contact-search?" in response.url
                                  and "title=Responsable" in response.url) as filtered:
            submit.click()
        assert filtered.value.ok
        expect(page.locator("#contact-next")).to_be_enabled()
        assert searches[-1]["title"] == ["Responsable maintenance"]
        assert searches[-1]["location"] == ["Kénitra"]

        page.get_by_role("checkbox", name="Sélectionner le contact").check()
        page.get_by_role("button", name="Page suivante").click()
        expect(page.locator("#contact-rows")).to_contain_text("Karim")
        page.get_by_role("checkbox", name="Sélectionner le contact").check()
        expect(page.locator("#contact-selected")).to_have_text("2")
        # Mission 10 anti-export: prospecting selection export button must be absent
        assert page.locator("#contact-export-selection").count() == 0
        assert not exported
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#lang-toggle").click()
        expect(page.get_by_role("button", name="Search contacts")).to_be_visible()
    finally:
        page.close()


def test_editing_search_criteria_requires_a_new_estimate(browser):
    page = browser.new_page(locale="en-US")
    requests = []
    result = {}
    providers = [{"key": "osm", "label": "OpenStreetMap", "configured": True, "needs_key": False}]

    def route_api(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            return route.fulfill(path=WEB / "index.html")
        if path.startswith("/static/"):
            return route.fulfill(path=WEB / path.removeprefix("/static/"))
        if path == "/api/discover/providers":
            return route.fulfill(json={"providers": providers, "default": "osm",
                                       "last_report": result.get("report")})
        if path in ("/api/discover/estimate", "/api/discover/run"):
            body = route.request.post_data_json
            requests.append((path, body))
            if path.endswith("/run"):
                result["report"] = {"people": {
                    "id": "search-1", "titles": body["titles"],
                    "sites_available": 1, "sites_read": 1, "sites_attempted": 1,
                    "candidates": [{
                        "id": 0, "first_name": "Alice", "last_name": "Durand",
                        "title": body["titles"][0], "company": "Atelier",
                        "location": "Casablanca", "industry": "Metalwork",
                        "source_url": "https://example.test/team", "saved": False,
                    }],
                }}
                return route.fulfill(json={"success": True, "queries": 1})
            return route.fulfill(json={"free": True, "estimated_cost": 0, "query_count": 1,
                                       "queries": [f"{body['industries'][0]}: {body['cities'][0]}"],
                                       "titles": body["titles"], "people_site_limit": 24})
        if path == "/api/discover/contacts":
            requests.append((path, route.request.post_data_json))
            result["report"]["people"]["candidates"][0]["saved"] = True
            return route.fulfill(json={"success": True})
        return route.fulfill(json={})

    page.route(f"{ORIGIN}/**", route_api)
    try:
        page.goto(f"{ORIGIN}/#outbox")
        page.locator("#outbox").get_by_role("link", name="Find prospects").click()
        expect(page.get_by_role("heading", name="Find prospects")).to_be_visible()
        page.get_by_label("Target job titles").fill("Maintenance manager")
        expect(page.locator("#discover-providers")).to_contain_text("OpenStreetMap")
        page.locator("#disc-industries").fill("Metalwork")
        page.locator("#disc-cities").fill("Kenitra")
        page.locator("#disc-cap").fill("0")
        page.get_by_role("button", name="Estimate cost").click()
        expect(page.locator("#disc-run")).to_be_enabled()
        assert requests[-1][1]["max_spend"] == 0
        page.locator("#disc-cities").fill("Casablanca")
        page.get_by_label("Target job titles").fill("Technical director; Maintenance manager")
        expect(page.locator("#disc-run")).to_be_disabled()
        assert all(path.endswith("/estimate") for path, _ in requests)
        page.get_by_role("button", name="Estimate cost").click()
        expect(page.locator("#discover-estimate")).to_contain_text("Casablanca")
        expect(page.locator("#discover-estimate")).to_contain_text("Technical director")
        page.locator("#disc-run").click()
        expect(page.get_by_text("Discovery started: 1 queries.")).to_be_visible()
        assert requests[-1][0].endswith("/run")
        assert requests[-2][1] == requests[-1][1]
        assert requests[-1][1]["titles"] == ["Technical director", "Maintenance manager"]
        checkbox = page.get_by_role("checkbox", name="Select contact Alice Durand")
        checkbox.check()
        page.get_by_role("button", name="Save selected contacts").click()
        expect(checkbox).to_be_disabled()
        assert requests[-1] == ("/api/discover/contacts", {"run_id": "search-1", "ids": [0]})
    finally:
        page.close()
