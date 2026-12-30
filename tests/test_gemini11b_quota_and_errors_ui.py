"""Mission 11B Chrome UI & relay tests:
- HTTP 429 on GET /api/shared-catalog/lists/{id}/items shows honest FR/EN quota refusal,
  displays zero page data, keeps #lock-screen hidden, preserves search/lists context,
  and performs ZERO automatic retries.
- Relay refuses POST /api/shared-catalog/lists and /items without expected_team_id (400).
- Zero text halo, zero horizontal overflow, zero external requests.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect

from sellbird import dashboard as dash
from sellbird.shared_catalog import SharedCatalogClient, SharedCatalogConfig
from tests.test_card_host import browser  # noqa: F401
from tests.test_gemini11_lists_exploit_ui import _assert_no_h_overflow, _assert_zero_halo, _attach_base_routes


def test_list_members_429_preserves_context_no_retry_no_lock(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    member_gets: list[str] = []
    mode = {"state": "normal"}

    def handler(route, path, qs):
        if path == "/api/shared-catalog/lists":
            route.fulfill(json={
                "items": [{"id": "list-q", "name": "Liste Quota 11B", "item_count": 2, "created_at": "2026-12-26T10:00:00Z"}],
                "total": 1,
                "page": 1,
                "page_size": 25,
                "has_more": False,
            })
            return True
        if path == "/api/shared-catalog/lists/list-q/items":
            member_gets.append(route.request.url)
            if mode["state"] == "429":
                route.fulfill(status=429, json={
                    "success": False,
                    "error": "quota_exceeded",
                    "message": "Short-window account distinct-card limit exceeded.",
                })
                return True
            route.fulfill(json={
                "list_id": "list-q",
                "name": "Liste Quota 11B",
                "total": 1,
                "page": 1,
                "page_size": 25,
                "has_more": False,
                "items": [{
                    "item_id": "i1",
                    "entity_type": "person",
                    "entity_id": "p1",
                    "available": True,
                    "person_id": "p1",
                    "full_name": "Karim Confidentiel",
                    "shared_emails": ["k@example.test"],
                }],
            })
            return True
        return False

    errors, blocked = _attach_base_routes(page, handler)
    page.goto("http://sellbird.test/#directory", wait_until="networkidle")
    page.select_option("#sc-f-country", "MA")
    page.fill("#sc-f-role", "Responsable maintenance")
    page.click("#sc-open-lists-btn")
    expect(page.locator("#sc-lists-dialog")).to_be_visible()
    expect(page.locator("#sc-lists-body")).to_contain_text("Liste Quota 11B")

    # Simulate 429 on opening members
    mode["state"] = "429"
    page.click("[data-open-list-members='0']")
    expect(page.locator("#sc-list-members-dialog")).to_be_visible()
    expect(page.locator("#sc-list-members-errors")).to_contain_text("429")
    expect(page.locator("#sc-list-members-body")).to_contain_text("Quota de consultation atteint")
    expect(page.locator("#sc-list-members-body")).not_to_contain_text("Karim Confidentiel")
    expect(page.locator("#lock-screen")).not_to_be_visible()
    _assert_zero_halo(page, "#sc-list-members-dialog")
    _assert_no_h_overflow(page, "#sc-list-members-dialog")

    # Wait briefly to confirm ZERO automatic retry happens
    page.wait_for_timeout(600)
    assert len(member_gets) == 1

    # Language toggle updates quota message cleanly without re-fetching
    page.evaluate("() => { if (window.sellbirdI18n) window.sellbirdI18n.setLang('en'); }")
    expect(page.locator("#sc-list-members-errors")).to_contain_text("429")
    expect(page.locator("#sc-list-members-body")).to_contain_text("Consultation quota reached")
    assert len(member_gets) == 1

    # Closing preserves search filters and lists panel intact
    page.keyboard.press("Escape")
    expect(page.locator("#sc-list-members-dialog")).not_to_be_visible()
    expect(page.locator("#sc-lists-dialog")).to_be_visible()
    expect(page.locator("#sc-f-country")).to_have_value("MA")
    expect(page.locator("#sc-f-role")).to_have_value("Responsable maintenance")
    assert not errors and not blocked
    page.close()


def test_relay_refuses_list_writes_without_expected_team_id(tmp_path: Path):
    old_client = getattr(dash.app.state, "shared_catalog_client", None)
    old_cfg = getattr(dash.app.state, "shared_catalog_config", None)
    old_path = dash.token_store.path
    dash.token_store.configure(tmp_path / "dashboard-token")
    token = dash.token_store.get()
    cfg = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:9")
    dash.app.state.shared_catalog_config = cfg
    dash.app.state.shared_catalog_client = SharedCatalogClient(cfg, profile_root=tmp_path)
    try:
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(dash.app, base_url="http://127.0.0.1:8000") as tc:
            r1 = tc.post("/api/shared-catalog/lists", headers=headers, json={"name": "Sans Équipe"})
            assert r1.status_code == 400
            assert r1.json()["error"] == "expected_team_mismatch"

            r2 = tc.post(
                "/api/shared-catalog/lists/list-1/items",
                headers=headers,
                json={"entity_type": "person", "entity_ids": ["p1"]},
            )
            assert r2.status_code == 400
            assert r2.json()["error"] == "expected_team_mismatch"
    finally:
        dash.token_store.configure(old_path)
        dash.app.state.shared_catalog_client = old_client
        dash.app.state.shared_catalog_config = old_cfg
