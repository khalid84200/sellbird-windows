import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from playwright.sync_api import expect

from sellbird.signals import SIGNAL_CATALOG
from tests.test_card_host import browser  # noqa: F401
from tests.test_dashboard_signals import client  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def _rich_replies(shared_status="server_absent", leads_reply=None, outbox_reply=None,
                  companies_reply=None, usage_reply=None, signals_reply=None, texting_reply=None):
    replies = _base_replies()
    replies["/api/shared-catalog/status"] = {
        "enabled": shared_status != "server_absent",
        "authenticated": shared_status == "authenticated",
        "state_kind": shared_status,
        "session": (
            {
                "email": "qa@example.test",
                "active_team_id": "team-1",
                "active_team_role": "team_admin",
                "teams": [{"team_id": "team-1", "team_name": "Équipe QA"}],
            }
            if shared_status == "authenticated"
            else {}
        ),
    }
    replies["/api/shared-catalog/overview"] = {
        "companies": 12,
        "decision_makers": 24,
        "establishments": 12,
        "conflicts": 0,
    }
    replies["/api/leads"] = leads_reply or {
        "leads": [],
        "inbox_address": "",
        "inbox_configured": False,
        "inbox_placeholder": False,
        "last_form_lead": None,
        "needs_you": 0,
        "config_file": "sellbird.yaml",
    }
    replies["/api/outbox"] = outbox_reply or {
        "pending": [],
        "pending_total": 0,
        "approved": [],
        "sent": [],
        "paused": "",
    }
    replies["/api/companies"] = companies_reply or [
        {
            "id": "c1",
            "name": "Atelier Industriel International Casablanca Nord SAS",
            "domain": "atelier-industriel-international-casablanca.example.test",
            "fit": 50,
            "fit_reasons": ["Industry match", "Has website"],
            "register_status": "Not contacted",
            "register_why": "No campaign sent yet",
            "industry": "Maintenance industrielle & mécanique de précision",
            "location": "Casablanca, Maroc",
            "contact_count": 3,
            "created_at": "2026-12-20T10:00:00Z",
        }
    ]
    replies["/api/usage"] = usage_reply or {
        "provider": "codex",
        "quota": None,
        "quota_provider": "codex",
        "quota_status": "unavailable",
        "totals": {"today": {}, "week": {}, "month": {}},
        "by_day": [],
        "by_agent": [],
        "by_task": [],
        "by_model": [],
        "by_provider": [],
    }
    replies["/api/signals"] = signals_reply or {
        "summary": {"confirmed": 0, "proposed": 0, "rejected": 2},
        "total": 2,
        "groups": [
            {
                "label": "Recherche",
                "blurb": "",
                "signals": [
                    dict(SIGNAL_CATALOG[0], status="rejected", cost_note="Included in search"),
                    dict(SIGNAL_CATALOG[1], status="rejected", cost_note="Included in search"),
                ],
            }
        ],
    }
    replies["/api/texting"] = texting_reply or {
        "enabled": False,
        "connected": False,
        "problem": "not configured",
        "pending": [],
        "texts": [],
        "consents": [],
        "blocked": [],
    }
    replies["/api/discover/providers"] = {
        "active": "osm",
        "providers": [
            {"key": "osm", "label": "OpenStreetMap", "configured": True, "free": True, "summary": "Free"},
        ],
    }
    replies["/api/discover/estimate"] = {
        "provider": "osm",
        "queries": ["maintenance Casablanca"],
        "query_count": 1,
        "provider_calls": 1,
        "used_default_cities": True,
        "used_default_industries": True,
        "effective_cities": ["Casablanca"],
        "effective_industries": ["maintenance"],
        "estimated_cost": 0.0,
        "free": True,
        "titles": [],
        "people_site_limit": 0,
    }
    replies["/api/prospects"] = [
        {
            "id": "p1",
            "first_name": "Salma",
            "last_name": "Bennani",
            "title": "Responsable maintenance",
            "company_name": "Atelier QA",
            "company_location": "Casablanca, Maroc",
            "email": "salma@example.test",
            "source": "discover:serper",
            "status": "new",
            "stage": "new",
        }
    ]
    replies["/api/contact-search"] = {
        "items": replies["/api/prospects"],
        "total": 1,
        "page": 1,
        "page_size": 25,
    }
    replies["/api/campaigns"] = [
        {
            "id": "camp1",
            "name": "Campagne Test",
            "status": "active",
            "prospect_ids": ["p1"],
            "sequence": [{"step": 1, "subject": "Bonjour", "body": "Test"}],
            "recipients": [],
            "created_at": "2026-12-20T10:00:00Z",
        }
    ]
    replies["/api/pipeline"] = {"sequence_length": 3, "source_labels": {}}
    return replies


@pytest.mark.parametrize("lang,width,height,theme", [
    ("fr", 1024, 576, "light"),
    ("en", 1366, 768, "dark"),
    ("fr", 1366, 768, "dark"),
])
def test_unified_prospection_nav_and_signals_return(browser, lang, width, height, theme):
    page = browser.new_page(viewport={"width": width, "height": height})
    replies = _rich_replies(shared_status="server_absent")
    errors, blocked = _setup_routes(page, replies)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("l => window.sellbirdI18n.setLang(l)", lang)
    page.evaluate("t => setTheme(t)", theme)

    if lang == "fr" and theme == "dark" and os.getenv("LODEGE_QA_CAPTURE_DIR"):
        page.click("#scope-local")
        page.screenshot(path=Path(os.environ["LODEGE_QA_CAPTURE_DIR"]) / "local.png", animations="disabled")
        page.locator('.navitem[data-place="prospection"]').click()
    # Switch explicitly to shared catalog (server_absent) and measure bar positions
    page.click("#scope-shared")
    expect(page.locator("#sc-workspace")).to_be_visible()
    expect(page.locator("#scope-shared")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#sc-manual-btn")).to_be_disabled()
    page.evaluate("window.scrollTo(0, 0)")
    box_before = {
        sid: page.locator(f"#{sid}").bounding_box()
        for sid in ("scope-local", "scope-shared", "scope-external")
    }

    if lang == "fr" and theme == "dark" and os.getenv("LODEGE_QA_CAPTURE_DIR"):
        page.screenshot(path=Path(os.environ["LODEGE_QA_CAPTURE_DIR"]) / "catalogue.png", animations="disabled")
    # Switch to External sources (#discover)
    page.click("#scope-external")
    expect(page.locator("#discover.active")).to_be_visible()
    expect(page.locator("#prospection-head")).to_be_visible()
    expect(page.locator("#scope-external")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#scope-shared")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#scope-local")).to_have_attribute("aria-pressed", "false")
    # Legacy competing screen-nav bar must stay empty
    expect(page.locator("#screen-nav")).to_be_empty()
    box_after = {
        sid: page.locator(f"#{sid}").bounding_box()
        for sid in ("scope-local", "scope-shared", "scope-external")
    }
    for sid in ("scope-local", "scope-shared", "scope-external"):
        assert abs(box_before[sid]["x"] - box_after[sid]["x"]) <= 2
        assert abs(box_before[sid]["y"] - box_after[sid]["y"]) <= 2

    if lang == "fr" and theme == "dark" and os.getenv("LODEGE_QA_CAPTURE_DIR"):
        page.screenshot(path=Path(os.environ["LODEGE_QA_CAPTURE_DIR"]) / "sources.png", animations="disabled")
    # Open Signals from External sources and return via #signals-back
    page.click("#prospection-signals-link")
    expect(page.locator("#signals.active")).to_be_visible()
    expect(page.locator("#screen-nav")).to_be_empty()
    expect(page.locator("#prospection-head")).to_be_visible()
    expect(page.locator(".sb-scope [aria-current=page]")).to_have_id("prospection-signals-link")
    expect(page.locator(".sb-scope [aria-pressed=true]")).to_have_count(1)
    if lang == "fr" and theme == "dark" and os.getenv("LODEGE_QA_CAPTURE_DIR"):
        page.screenshot(path=Path(os.environ["LODEGE_QA_CAPTURE_DIR"]) / "signaux.png", animations="disabled")
    page.click("#signals-back")
    expect(page.locator("#discover.active")).to_be_visible()

    # Click back to Shared catalog -> restores server_absent workspace
    page.click("#scope-shared")
    expect(page.locator("#directory.active")).to_be_visible()
    expect(page.locator("#sc-workspace")).to_be_visible()
    expect(page.locator("#scope-shared")).to_have_attribute("aria-pressed", "true")

    # Direct #discover hash navigation shows unified bar
    page.goto(ORIGIN + "/#discover")
    expect(page.locator("#discover.active")).to_be_visible()
    expect(page.locator("#prospection-head")).to_be_visible()
    expect(page.locator("#scope-external")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#screen-nav")).to_be_empty()

    assert not errors and not blocked
    page.close()


def test_local_reset_clears_chips_and_country_synchronously(browser):
    page = browser.new_page(viewport={"width": 1024, "height": 576})
    replies = _rich_replies(shared_status="server_absent")
    replies["/api/directory/search"] = {
        "items": [], "total": 0, "companies": 0, "page": 1, "page_size": 25,
        "countries": {"MA": 3, "FR": 2}, "missing": 0, "cities": 0, "industries": 0,
        "replies": 0, "audit": {},
    }
    errors, blocked = _setup_routes(page, replies)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-local")
    page.fill("#dir-role", "Maintenance")
    page.click("#dir-role-add")
    expect(page.locator("#dir-active-chips")).to_contain_text("Maintenance")
    page.click("#dir-search-btn")
    expect(page.locator("#dir-results-head")).to_be_visible()
    page.select_option("#dir-country", "FR")
    page.click('#dir-filters button[type="reset"]')
    expect(page.locator("#dir-active-chips")).not_to_contain_text("Maintenance")
    expect(page.locator("#dir-country")).to_have_value("")
    expect(page.locator("#dir-results-head")).to_be_hidden()
    expect(page.locator("#dir-start")).to_be_visible()
    assert not errors and not blocked
    page.close()


def test_manual_entry_scrolls_and_focuses_first_invalid_field(browser):
    page = browser.new_page(viewport={"width": 1024, "height": 576})
    replies = _rich_replies(shared_status="authenticated")
    errors, blocked = _setup_routes(page, replies)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    expect(page.locator("#sc-manual-btn")).to_be_enabled()
    page.click("#sc-manual-btn")
    expect(page.locator("#sc-manual-dialog")).to_be_visible()
    # Scroll down to bottom of modal before submitting empty form
    page.evaluate("document.getElementById('sc-manual-form').scrollTop = 9999")
    page.click('#sc-manual-form button[type="submit"]')
    expect(page.locator("#sc-manual-error")).to_contain_text("obligatoire")
    expect(page.locator("#sc-man-company")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#sc-man-company")).to_be_focused()
    # Verify label and input sit cleanly below sticky modal head
    head_box = page.locator("#sc-manual-dialog .sc-modal-head").bounding_box()
    input_box = page.locator("#sc-man-company").bounding_box()
    assert input_box["y"] >= head_box["y"] + head_box["height"] - 1
    assert not errors and not blocked
    page.close()


def test_inbound_outbox_quota_signals_companies_sources_and_brand(browser):
    page = browser.new_page(viewport={"width": 1024, "height": 576})
    replies = _rich_replies(shared_status="server_absent")
    errors, blocked = _setup_routes(page, replies)

    # Point 3: Inbound prospects unconfigured must NOT claim "Toutes les réponses sont traitées"
    page.goto(ORIGIN + "/#leads")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    expect(page.locator("#leads")).to_contain_text("Boîte non configurée")
    expect(page.locator("#leads")).not_to_contain_text("Toutes les réponses sont traitées")

    # Point 10: Outbox empty queue uses neutral "Aucun élément à valider"
    page.evaluate("goTab('outbox')")
    expect(page.locator("#outbox")).to_contain_text("Aucun élément à valider")
    expect(page.locator("#outbox")).not_to_contain_text("Tout est validé")

    # Point 4 & 7: Quota unavailable localized in FR with zero "Sellbird"
    page.evaluate("goTab('usage')")
    expect(page.locator("#usage-quota")).to_contain_text("Quota indisponible")
    expect(page.locator("#usage-quota")).not_to_contain_text("Sellbird")

    # Point 8 & 11: Companies table at 1024x576 readable without vertical collapse + "Non contactée"
    page.evaluate("goTab('companies')")
    comp_cell = page.locator("#companies-list table.companies-table td.col-company").first.bounding_box()
    assert comp_cell["width"] >= 180
    expect(page.locator("#companies-list")).to_contain_text("Non contactée")

    # Point 8 & 11: Contacts card has single "Nouveau" badge and readable source "Recherche web (Serper)"
    page.evaluate("goTab('prospects')")
    card = page.locator(".contact-result").first
    expect(card).to_contain_text("Recherche web (Serper)")
    assert card.locator(".contact-tags .tag").count() >= 1
    nouveau_count = card.locator(".contact-tags").inner_text().count("Nouveau")
    assert nouveau_count == 1, f"Expected 1 Nouveau badge, got {nouveau_count}"

    # Point 9: Signals uses "Désactivé" consistently and clarifies "Included in search"
    page.evaluate("goTab('signals')")
    expect(page.locator("#signals-groups")).to_contain_text("Désactivé")
    expect(page.locator("#signals-groups")).not_to_contain_text("Rejeté")

    # Point 10: SMS Twilio banner offers direct Settings link
    page.evaluate("goTab('texts')")
    expect(page.locator("#texts-body")).to_contain_text("Ouvrir Configuration")

    # Point 11: Campaigns summary punctuation clean (no missing period)
    page.evaluate("goTab('campaigns')")
    expect(page.locator("#campaigns-list")).to_contain_text("3 e-mails. Il n’y a")

    # Point 5: Discover estimate displays ICP defaults provenance and provider calls
    page.evaluate("goTab('discover')")
    page.click('button[onclick="estimateDiscovery()"]')
    expect(page.locator("#discover-estimate")).to_contain_text("Critères ICP par défaut")
    expect(page.locator("#discover-estimate")).to_contain_text("appel fournisseur")

    assert not errors and not blocked
    page.close()


def test_discover_estimate_api_reports_defaults_without_network(client, monkeypatch):
    from sellbird import config

    fixture = config.load_config()
    monkeypatch.setattr(config, "load_config", lambda: fixture)
    resp = client.post("/api/discover/estimate", json={
        "provider": "osm",
        "cities": [],
        "industries": [],
        "limit": 10,
        "depth": 10,
        "max_spend": 0,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["used_default_cities"] is True
    assert data["used_default_industries"] is True
    assert data["provider_calls"] == data["query_count"]
    assert data["free"] is True
