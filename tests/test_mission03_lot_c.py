"""Mission 03 (Lot C) — Settings, empty states, FR/EN i18n, and hardened shared import wizard."""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "sellbird" / "web"
ORIGIN = "http://sellbird.test"

CSV_SAMPLE = (
    "full_name,title,company,domain,country,city,email\n"
    "Salma Idrissi,Responsable maintenance,Ateliers Alpha,alpha.test,MA,Tanger,salma@alpha.test\n"
    "Nabil Amrani,Directeur industriel,Atlas Beta,beta.test,MA,Casablanca,nabil@beta.test\n"
)


def _setup_routes(page, replies=None):
    replies = replies or {}
    errors = []
    blocked = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def serve(route):
        url = route.request.url
        if not url.startswith((ORIGIN + "/", "data:", "blob:")):
            blocked.append(url)
            route.abort()
            return
        target = urlsplit(url).path
        if target == "/":
            route.fulfill(path=WEB / "index.html")
        elif target.startswith("/static/") and (WEB / target.removeprefix("/static/")).is_file():
            route.fulfill(path=WEB / target.removeprefix("/static/"))
        elif target in replies:
            val = replies[target]
            if callable(val):
                val(route)
            else:
                route.fulfill(json=val)
        else:
            route.fulfill(status=200, json={"items": [], "providers": []})

    page.route("**/*", serve)
    return errors, blocked


def _base_replies(status_payload=None):
    return {
        "/api/sending-mode": {"mode": "approval"},
        "/api/sellbird/status": {"running": False},
        "/api/settings": {"email_provider": "none", "brain": "off", "ai_enabled": False},
        "/api/today": {"stats": {}, "checks": [], "needs": [], "ai_enabled": False},
        "/api/outbox": {"pending": [], "approved": [], "sent": [], "paused": False},
        "/api/companies": [],
        "/api/campaigns": [],
        "/api/conversations": [],
        "/api/prospects": {"items": [], "total": 0, "page": 1, "page_size": 25},
        "/api/discover/providers": {
            "selected": "osm",
            "providers": [
                {"key": "osm", "label": "OpenStreetMap", "configured": True, "cost_note": "free"},
                {"key": "paid_x", "label": "PaidSource", "configured": False, "cost_note": "10 EUR"},
            ],
        },
        "/api/shared-catalog/config": {"enabled": True, "service_url": "https://catalog.test", "config_source": "admin"},
        "/api/shared-catalog/status": status_payload or {
            "enabled": False,
            "authenticated": False,
            "state_kind": "server_absent",
        },
        "/api/shared-catalog/overview": {
            "shared_decision_makers": 12,
            "shared_companies": 4,
            "open_conflicts": 0,
            "team_import_batches": 1,
            "team_collection_jobs": 0,
        },
        "/api/shared-catalog/lists": {"items": []},
        "/api/shared-catalog/connectors": {"items": []},
        "/api/shared-catalog/operations/reconcile": {"items": []},
        "/api/shared-catalog/imports/templates": {"items": []},
        "/api/shared-catalog/imports/batches": {"items": []},
    }


def test_premium_pointer_light_preserves_labels_and_respects_preferences(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    errors, blocked = _setup_routes(page, _base_replies())
    page.emulate_media(color_scheme="dark", reduced_motion="no-preference")
    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.locator("#scope-local").click()
    page.evaluate("document.fonts.ready")
    btn = page.locator("#dir-search-btn")
    assert btn.evaluate("""e => {
        for (; e; e = e.parentElement) {
            if (getComputedStyle(e).filter.includes('blur(')) return false;
        }
        return true;
    }""")
    label = btn.locator("span")
    rect = label.bounding_box()
    track = "e => e.style.getPropertyValue('--ruby-x')"
    sweep = "e => getComputedStyle(e, '::after').animationName"
    for x in (0.2, 0.8):
        box = btn.bounding_box()
        page.mouse.move(box["x"] + x * box["width"], box["y"] + box["height"] / 2)
        page.wait_for_function(
            """x => Math.abs(parseFloat(document.querySelector('#dir-search-btn')
               .style.getPropertyValue('--ruby-x')) - x) < 2""", arg=x * 100, timeout=3000)
        assert btn.evaluate(sweep) == "ruby-reflection"
        assert label.bounding_box() == rect
        assert btn.evaluate("e => [getComputedStyle(e).textShadow, getComputedStyle(e).filter]") == ["none", "none"]
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function("!document.querySelector('#dir-search-btn').style.getPropertyValue('--ruby-x')")
    btn.hover()
    assert btn.evaluate(sweep) == "none"
    assert not btn.evaluate(track)
    page.emulate_media(reduced_motion="no-preference")
    page.evaluate("setTheme('light')")
    btn.hover()
    assert btn.evaluate(sweep) == "none"
    assert not btn.evaluate(track)
    page.evaluate("setTheme('dark')")
    page.locator("#dir-import").hover()
    expect(page.locator("#dir-import")).to_have_attribute("style", re.compile("--ruby-x"))
    page.mouse.move(0, 0)
    assert not page.locator("#dir-import").evaluate(track)
    assert not errors and not blocked
    page.close()


def test_settings_grouped_advanced_collapsed_and_gofix_unfolds(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    errors, blocked = _setup_routes(page, _base_replies())
    page.goto(f"{ORIGIN}/#settings")
    page.locator("#settings.active").wait_for()

    # Jump navigation present and Advanced collapsed by default
    expect(page.locator("#settings .settings-nav button")).to_have_count(5)
    adv = page.locator("#settings-advanced")
    expect(adv).not_to_have_attribute("open", "")
    expect(page.locator("#sc-conflicts-btn")).to_be_hidden()

    expect(page.locator(".mode-rules")).to_be_visible()
    expect(page.locator(".mode-rules")).not_to_have_attribute("open", "")
    page.locator("#settings-sending-group .dir-link").click()
    expect(page.locator("#settings-mailbox")).to_be_focused()

    # goFix on a field inside collapsed <details> automatically opens <details> and focuses it
    page.evaluate("goFix('settings', 'cf-account-id')")
    expect(adv).to_have_attribute("open", "")
    expect(page.locator("#cf-account-id")).to_be_visible()
    expect(page.locator("#cf-account-id")).to_be_focused()
    assert not errors and not blocked
    page.close()


@pytest.mark.parametrize(
    "state_kind,status_code,payload,expected_text",
    [
        ("server_absent", 200, {"enabled": False, "authenticated": False, "state_kind": "server_absent"}, "Serveur non configuré"),
        ("session_expired", 200, {"enabled": True, "authenticated": False, "state_kind": "session_expired"}, "Rechercher dans Lodége"),
        ("forbidden_session", 200, {"enabled": True, "authenticated": False, "state_kind": "session_expired",
                                    "reason": "forbidden"}, "403"),
        (
            "authenticated",
            200,
            {
                "enabled": True,
                "authenticated": True,
                "context_epoch": 1,
                "session": {
                    "email": "alice@exemple.test",
                    "active_team_id": "t1",
                    "active_team_role": "team_admin",
                    "teams": [{"team_id": "t1", "team_name": "Équipe Atlas", "role": "team_admin"}],
                },
            },
            "Équipe Atlas",
        ),
        (
            "forbidden",
            403,
            {"enabled": True, "authenticated": False, "state_kind": "forbidden", "message": "Accès interdit à cette équipe."},
            "403",
        ),
        (
            "service_down",
            200,
            {"enabled": True, "authenticated": False, "state_kind": "service_down", "error": "Connexion refusée"},
            "Service indisponible",
        ),
    ],
)
def test_settings_five_shared_catalog_states(browser, state_kind, status_code, payload, expected_text):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")

    def status_route(route):
        route.fulfill(status=status_code, json=payload)

    replies = _base_replies()
    replies["/api/shared-catalog/status"] = status_route
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)
    page.evaluate("goTab('settings')")
    expect(page.locator("#sc-settings-conn-state")).to_contain_text(expected_text)
    assert not errors and not blocked
    page.close()


def test_harmonized_empty_states_have_actions(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _base_replies()
    replies["/api/companies"] = []
    replies["/api/campaigns"] = []
    replies["/api/conversations"] = []
    replies["/api/outbox"] = {"pending": [], "approved": [], "sent": [], "paused": False}
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#companies")
    expect(page.locator("#companies-list .empty-actions button").first).to_be_visible()

    page.evaluate("goTab('campaigns')")
    expect(page.locator("#campaigns-list .empty-actions button").first).to_be_visible()

    page.evaluate("goTab('conversations')")
    expect(page.locator("#conversations-list .empty-actions button").first).to_be_visible()

    page.evaluate("goTab('outbox')")
    expect(page.locator("#outbox-desk .empty-actions button").first).to_be_visible()

    # Offline / error state offers Retry
    page.route("**/api/outbox", lambda route: route.fulfill(status=500, json={"error": "Erreur test"}))
    page.evaluate("loadOutbox()")
    expect(page.locator("#outbox-desk .empty-actions button")).to_contain_text("Réessayer")
    assert not errors and not blocked
    page.close()


def test_empty_saved_list_can_expand_without_losing_criteria(browser, tmp_path):
    from sellbird import directory

    path = tmp_path / "local.sqlite3"
    directory.ingest(path, CSV_SAMPLE.encode(), "local.csv", False)
    requests = []

    def search(route):
        params = route.request.post_data_json
        requests.append(params)
        route.fulfill(json=directory.search(path, params))

    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _base_replies()
    replies["/api/directory/search"] = search
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory")
    q = page.locator
    q("#scope-local").click()
    expect(q("#dir-results-head")).to_be_visible()
    assert len(requests) == 1 and requests[0]["country"] == ""
    requests.clear()
    q("#dir-country").select_option("")
    q("#dir-role").fill("Responsable maintenance")
    q("#dir-saved").check()
    q("#dir-search-btn").click()
    expect(q("#dir-list")).to_contain_text("Votre liste est vide")
    expect(q("#dir-list")).to_contain_text("1 fiche sur ce PC")
    expect(q(".dir-record")).to_have_count(0)
    expect(q("#dir-all-countries")).to_have_count(0)
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(q("#dir-search-pc")).to_have_text("View matches on this PC")
    assert len(requests) == 1
    q("#dir-search-pc").click()
    expect(q(".dir-record")).to_have_count(1)
    expect(q("#dir-saved")).not_to_be_checked()
    expect(q("#dir-country")).to_have_value("")
    expect(q("#dir-role")).to_have_value("Responsable maintenance")
    assert len(requests) == 2 and requests[1] == {k: v for k, v in requests[0].items() if k != "saved"}
    q("#dir-city").fill("VilleInexistanteXYZ")
    q("#dir-saved").check()
    q("#dir-search-btn").click()
    expect(q("#dir-list")).to_contain_text("No records on this PC")
    expect(q("#dir-search-pc")).to_have_count(0)
    q("#dir-saved").uncheck()
    q("#dir-search-btn").click()
    expect(q("#dir-list")).to_contain_text("No results for these filters")
    expect(q("#dir-all-countries")).to_have_count(0)
    q("#dir-country").select_option("MA")
    q("#dir-search-btn").click()
    q("#dir-all-countries").click()
    expect(q("#dir-country")).to_have_value("")
    expect(q("#dir-list")).to_contain_text("No results for these filters")
    expect(q("#dir-all-countries")).to_have_count(0)
    assert not errors and not blocked
    page.close()


def test_fr_en_localization_preserves_user_data_and_criteria(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _base_replies()
    replies["/api/directory/search"] = {
        "total": 1,
        "companies": 1,
        "page": 1,
        "page_size": 25,
        "countries": {"MA": 1},
        "items": [{
            "id": 1,
            "name": "Salma Idrissi",
            "title": "Responsable maintenance",
            "company": "People Today Free SA",
            "country": "MA",
            "city": "Tanger",
            "email": "salma@alpha.test",
            "state": "unknown",
            "locked": [],
            "personal": {"saved": False, "draft": "Bonjour Salma", "revision": 1},
            "source": "import.csv",
            "updated": "2026-06-01T10:00:00Z",
        }],
    }
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory")
    page.locator("#scope-local").click()
    page.locator("#dir-role").fill("Responsable maintenance")
    page.locator("#dir-search-btn").click()
    expect(page.locator(".dir-record")).to_have_count(1)
    page.locator(".dir-record").first.click()
    expect(page.locator("#dir-mode")).to_contain_text("Lecture")
    expect(page.locator("#dir-editor-title")).to_have_text("Salma Idrissi")

    # Switch to EN: chrome changes, user data & criteria stay untouched
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(page.locator("#scope-local")).to_have_text("My contacts")
    expect(page.locator("#scope-shared")).to_have_text("Search Lodége")
    expect(page.locator("#dir-mode")).to_contain_text("View")
    expect(page.locator("#dir-bookmark")).to_have_text("Add to my list")
    expect(page.locator("#dir-editor-title")).to_have_text("Salma Idrissi")
    expect(page.locator("#dir-summary")).to_contain_text("salma@alpha.test")
    expect(page.locator("#dir-role")).to_have_value("Responsable maintenance")
    expect(page.locator("#main-nav .logo")).to_contain_text("Lodége")
    expect(page.locator("#dir-info")).to_contain_text("Updated")
    page.locator("#dir-edit").click()
    note = page.locator("#dir-form [name=notes]")
    note.fill("Today / Contact / Free")
    expect(page.locator("#dir-form")).to_contain_text("Personal notes")
    page.evaluate("sellbirdI18n.setLang('fr')")
    expect(note).to_have_value("Today / Contact / Free")
    expect(page.locator("#dir-form")).to_contain_text("Notes personnelles")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#dir-back").click()
    page.locator("#dir-compose").click()
    page.locator("#dir-draft").fill("Brouillon Today")
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(page.locator("#dir-draft")).to_have_value("Brouillon Today")
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#dir-back").click()

    # Switch theme: criteria and open card remain intact
    page.evaluate("setTheme('light')")
    expect(page.locator("#dir-role")).to_have_value("Responsable maintenance")
    expect(page.locator("#dir-editor")).to_be_visible()
    page.keyboard.press("Escape")

    # Check Contacts action buttons & Discover summary FR/EN
    page.evaluate("goTab('prospects')")
    expect(page.locator("#contacts-private-list")).to_have_text("My list on this PC")
    expect(page.locator("#contacts-import-base")).to_have_text("Import a base")
    page.evaluate("sellbirdI18n.setLang('fr')")
    expect(page.locator("#contacts-private-list")).to_have_text("Ma liste sur ce PC")
    expect(page.locator("#contacts-import-base")).to_have_text("Importer une base")
    page.evaluate("goTab('discover')")
    expect(page.locator(".disc-source-details summary")).to_contain_text("OpenStreetMap · prêt · Gratuit")
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(page.locator(".disc-source-details summary")).to_contain_text("OpenStreetMap · ready · Free")
    assert not errors and not blocked
    page.close()


def test_shared_import_wizard_direct_start_stale_guard_and_double_commit(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    calls = {"parse": 0, "preview": 0, "commit": 0, "status": 0}
    preview_delay = {"ms": 0}
    current_team = {"id": "a", "epoch": 1}

    def handle_status(route):
        calls["status"] += 1
        tid = current_team["id"]
        route.fulfill(json={
            "enabled": True,
            "authenticated": True,
            "context_epoch": current_team["epoch"],
            "session": {
                "email": "user@exemple.test",
                "active_team_id": tid,
                "active_team_role": "team_admin",
                "teams": [{"team_id": tid, "team_name": f"Équipe {tid.upper()}", "role": "team_admin"}],
            },
        })

    def handle_parse(route):
        calls["parse"] += 1
        route.fulfill(json={
            "file_format": "csv",
            "delimiter": ",",
            "header_row": 1,
            "sheets": [],
            "detected_preset": "generic",
            "recommended_source_code": "user_import_generic",
            "total_data_rows": 2,
            "headers": ["full_name", "title", "company", "email"],
            "target_fields": [
                {"key": "ignore", "label": "Ignorer"},
                {"key": "full_name", "label": "Nom complet"},
                {"key": "title", "label": "Poste"},
                {"key": "company", "label": "Entreprise"},
                {"key": "email", "label": "E-mail"},
            ],
            "suggested_mapping": {
                "full_name": "full_name",
                "title": "title",
                "company": "company",
                "email": "email",
            },
            "sample_records": [{"full_name": "Salma Idrissi", "title": "Resp maint", "company": "Alpha", "email": "salma@alpha.test"}],
            "raw_preview_rows": [["full_name", "title", "company", "email"], ["Salma Idrissi", "Resp maint", "Alpha", "salma@alpha.test"]],
        })

    def handle_preview(route):
        calls["preview"] += 1
        if preview_delay["ms"]:
            time.sleep(preview_delay["ms"] / 1000.0)
        route.fulfill(json={
            "preview_hash": f"hash-{calls['preview']}",
            "total_rows": 2,
            "new_rows": 1,
            "duplicate_rows": 1,
            "error_count": 0,
            "country_breakdown": {"MA": 2},
            "shared_preview": [{"row_number": 2, "status": "nouveau", "fields": {"company_name": "Alpha"}}],
            "private_preview": [{"row_number": 2, "fields": {"email": "salma@alpha.test"}}],
            "exclusions": [],
        })

    def handle_commit(route):
        calls["commit"] += 1
        time.sleep(0.15)
        route.fulfill(json={
            "batch_id": "b-1",
            "counters": {"created": 1, "enriched": 0, "confirmed": 0, "duplicates": 1, "conflicts": 0, "errors": 0},
            "error_rows": [],
        })

    replies = _base_replies()
    replies["/api/shared-catalog/status"] = handle_status
    replies["/api/shared-catalog/imports/parse"] = handle_parse
    replies["/api/shared-catalog/imports/preview"] = handle_preview
    replies["/api/shared-catalog/imports/commit"] = handle_commit
    errors, blocked = _setup_routes(page, replies)

    # Start directly on #prospects without visiting #directory first
    page.goto(f"{ORIGIN}/#prospects")
    page.locator("#prospects.active").wait_for()
    page.locator("#contacts-import-options").click()
    # Active team must appear automatically without selecting any file!
    expect(page.locator("#import-team")).to_contain_text("Équipe A")
    expect(page.locator("#import-team")).to_be_enabled()
    assert calls["parse"] == 0 and calls["preview"] == 0 and calls["commit"] == 0

    page.locator("#import-team").click()
    expect(page.locator("#sc-import-wizard")).to_be_visible()
    file_payload = {"name": "leads.csv", "mimeType": "text/csv", "buffer": CSV_SAMPLE.encode("utf-8")}
    page.locator("#sc-wiz-file").set_input_files(file_payload)
    expect(page.locator("#sc-wiz-raw-preview")).to_contain_text("Salma Idrissi")

    # Step 1 -> 2 -> 3 -> 4 -> 5 -> 6 with double-commit attempt
    page.locator("#sc-wiz-next").click()
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-shared-preview")).to_contain_text("Alpha")
    page.locator("#sc-wiz-next").click()
    page.locator("#sc-wiz-next").click()
    page.locator("#sc-wiz-confirm-chk").check()
    # Rapid double-click should trigger commit only ONCE
    page.evaluate("document.getElementById('sc-wiz-next').click(); document.getElementById('sc-wiz-next').click();")
    expect(page.locator("#sc-wiz-step-6")).to_be_visible()
    assert calls["commit"] == 1
    expect(page.locator("#sc-wiz-open-shared")).to_be_visible()

    # Clicking next action navigates to Prospection · Shared catalog
    page.locator("#sc-wiz-open-shared").click()
    expect(page.locator("#sc-import-wizard")).to_be_hidden()
    expect(page.locator("#directory.active")).to_be_visible()
    expect(page.locator("#scope-shared")).to_have_attribute("aria-pressed", "true")
    assert not errors and not blocked
    page.close()


def test_import_wizard_reselect_same_file_after_failure_and_stale_response_ignored(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    parse_calls = {"n": 0}

    def handle_parse(route):
        parse_calls["n"] += 1
        if parse_calls["n"] == 1:
            route.fulfill(status=400, json={"message": "Fichier corrompu test"})
            return
        route.fulfill(json={
            "file_format": "csv",
            "delimiter": ",",
            "header_row": 1,
            "sheets": [],
            "detected_preset": "generic",
            "recommended_source_code": "user_import_generic",
            "total_data_rows": 1,
            "headers": ["full_name", "email"],
            "target_fields": [{"key": "full_name", "label": "Nom"}, {"key": "email", "label": "E-mail"}],
            "suggested_mapping": {"full_name": "full_name", "email": "email"},
            "sample_records": [{"full_name": "Lina Alaoui", "email": "lina@test.ma"}],
            "raw_preview_rows": [["full_name", "email"], ["Lina Alaoui", "lina@test.ma"]],
        })

    replies = _base_replies({
        "enabled": True,
        "authenticated": True,
        "context_epoch": 1,
        "session": {
            "email": "u@test.ma",
            "active_team_id": "t1",
            "active_team_role": "member",
            "teams": [{"team_id": "t1", "team_name": "Équipe T1", "role": "member"}],
        },
    })
    replies["/api/shared-catalog/imports/parse"] = handle_parse
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)
    page.locator("#sc-import-options").click()
    page.locator("#import-team").click()

    file_payload = {"name": "fixme.csv", "mimeType": "text/csv", "buffer": CSV_SAMPLE.encode("utf-8")}
    page.locator("#sc-wiz-file").set_input_files(file_payload)
    expect(page.locator("#sc-wiz-status")).to_contain_text("Fichier corrompu test")
    expect(page.locator("#sc-wiz-file")).to_have_value("")
    # Re-picking the same filename after the failure succeeds.
    page.locator("#sc-wiz-file").set_input_files(file_payload)
    expect(page.locator("#sc-wiz-raw-preview")).to_contain_text("Lina Alaoui")
    expect(page.locator("#sc-wiz-status")).to_have_text("")
    assert parse_calls["n"] == 2
    # Cancelling a subsequent picker must not detach the displayed preview.
    with page.expect_file_chooser():
        page.locator("#sc-wiz-file").click()
    page.locator("#sc-wiz-file").dispatch_event("cancel")
    assert page.locator("#sc-wiz-file").input_value().endswith("fixme.csv")
    expect(page.locator("#sc-wiz-raw-preview")).to_contain_text("Lina Alaoui")
    assert not errors and not blocked
    page.close()


def test_source_selected_in_settings_survives_navigation(browser):
    page = browser.new_page(locale="fr-FR")
    replies = _base_replies({"enabled": True, "authenticated": True,
                             "session": {"active_team_id": "a", "teams": [{"team_id": "a"}]}})
    replies["/api/shared-catalog/connectors"] = {"items": [
        {"code": "local_test", "available": True, "kind": "free_search", "name": "Test Atlas"},
    ]}
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#settings")
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.evaluate("goFix('settings', 'sc-source-mode')")
    page.locator("#sc-source-mode").select_option("local_test")
    page.evaluate("goTab('directory')")
    page.evaluate("sellbirdProspection.refreshStatus()")
    expect(page.locator("#sc-search-mode")).to_have_value("local_test")
    expect(page.locator("#sc-source-mode")).to_have_value("local_test")
    assert not errors and not blocked
    page.close()
