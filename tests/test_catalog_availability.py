"""A remote catalogue outage and a local dashboard refusal have distinct scopes."""

import pytest
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


@pytest.mark.parametrize("status,body,locked", [
    (503, {"success": False, "error": "service_down", "message": "Catalogue indisponible"}, False),
    (401, {"success": False, "error": "unauthorized", "message": "Session expirée"}, False),
    (503, {"error": "token_unavailable", "message": "Jeton local absent"}, True),
    (401, {"error": "unauthorized", "message": "Jeton local refusé"}, True),
    (503, {}, True),
])
def test_catalog_status_preserves_local_lock_boundary(browser, status, body, locked):
    page = browser.new_page(locale="fr")
    page.set_default_timeout(6000)
    replies = _base_replies()
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("sellbirdProspection.refreshStatus()")
    replies["/api/shared-catalog/status"] = lambda route: route.fulfill(status=status, json=body)
    page.evaluate("sellbirdProspection.refreshStatus()")
    if locked:
        expect(page.locator("#lock-screen")).to_be_visible()
    else:
        expect(page.locator("#lock-screen")).to_be_hidden()
        page.locator("#scope-shared").click()
        expect(page.locator("#sc-results-area")).to_be_visible()
        page.locator("#scope-local").click()
        expect(page.locator("#private-space")).to_be_visible()
    assert not errors and not blocked
    page.close()
