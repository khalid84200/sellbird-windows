"""A single person may have several current jobs. Exercise the actual UI against test responses."""
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_gemini06_quality_ui import EMP_ID, PERSON_ID, _person_card, _status_payload
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def test_current_role_proofs_and_refresh_after_reordering(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr")
    page.set_default_timeout(8000)
    q = page.locator
    replies = _base_replies(_status_payload())
    prefix = "/api/shared-catalog/"
    other_id = "66666666-6666-4666-8666-666666666666"
    edits = []
    requests = []
    new_title = "Responsable maintenance de nuit"

    def collect(route):
        current = _person_card(title=new_title if edits else "Responsable maintenance")
        other = _person_card(employment_id=other_id, title="Responsable achats")
        rows = [other, current] if edits else [current, other]
        route.fulfill(json={"search": {"page": 1, "page_size": 25, "total": 2, "items": rows,
                                       "search_id": "roles", "has_more": False}, "collection": None})

    def proof(route):
        requests.append(route.request.url)
        route.fulfill(json={"items": [
            {"entity_type": "employment", "entity_id": other_id, "field_name": "title",
             "field_value": "Responsable achats", "revision": 8},
            {"entity_type": "employment", "entity_id": EMP_ID, "field_name": "title",
             "field_value": new_title if edits else "Responsable maintenance",
             "revision": 3 if edits else 2, "locked_by_human": bool(edits), "source_code": "manual_entry"},
        ]})

    def correct(route):
        edits.append(route.request.post_data_json)
        route.fulfill(json={**edits[-1], "revision": 3, "locked_by_human": True})

    replies[prefix + "collections/run"] = collect
    replies[prefix + f"entities/person/{PERSON_ID}/proofs"] = proof
    replies[prefix + "corrections"] = correct
    replies[prefix + "connectors"] = {"items": []}
    errors, blocked = _setup_routes(page, replies)
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("setTheme('light'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus()")
        q("#scope-shared").click()
        q("#sc-f-country").select_option("MA")
        q("#sc-search-btn").click()
        q("[data-sc-view-person]").first.click()
        assert not requests
        q("#sc-drawer-proofs").click()
        expect(q("#sc-proofs-body")).to_contain_text("Responsable maintenance")
        expect(q("#sc-proofs-body")).not_to_contain_text("Responsable achats")
        q('[data-proof-correct="employment:0"]').click()
        q("#sc-corr-value").fill(new_title)
        q("#sc-corr-submit").click()
        expect(q("#sc-proofs-body")).to_contain_text(new_title)
        page.keyboard.press("Escape")
        expect(q("#sc-drawer-body")).to_contain_text(new_title)
        expect(q("#sc-drawer-body")).not_to_contain_text("Responsable achats")
        assert len(edits) == 1 and edits[0]["entity_id"] == EMP_ID
        assert edits[0]["expected_revision"] == 2 and edits[0]["field_name"] == "title"
        assert not errors and not blocked
    finally:
        page.close()
