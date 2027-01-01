"""Mission 21A — Reliable manual entry (2A-2D), simplified navigation, and visual QA."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def _member_replies(*, role: str = "member", team_id: str = "team-alpha", user_id: str = "u-1",
                    outbox_pending: int = 0, outbox_approved: int = 0, paused: str = "") -> dict:
    replies = _base_replies({
        "enabled": True,
        "authenticated": True,
        "state_kind": "authenticated",
        "service_url": "https://catalog.example.test",
        "session": {
            "session_id": "sid-1",
            "user_id": user_id,
            "email": "alice@example.test",
            "display_name": "Alice Fictive",
            "global_role": "user",
            "active_team_id": team_id,
            "active_team_role": role,
            "teams": [
                {"team_id": "team-alpha", "team_slug": "alpha", "team_name": "Équipe Alpha", "role": role},
                {"team_id": "team-beta", "team_slug": "beta", "team_name": "Équipe Bêta", "role": "member"},
            ],
        },
    })
    replies["/api/today"] = {
        "items": [],
        "paused": paused,
        "stats": {
            "prospects": 2,
            "outbox_pending": outbox_pending,
            "outbox_approved": outbox_approved,
            "needs_human": 0,
            "leads_needing_you": 0,
            "mentions_new": 0,
            "social_waiting": 0,
            "open_conversations": 0,
        },
    }
    replies["/api/shared-catalog/overview"] = {
        "shared_companies": 4,
        "shared_decision_makers": 6,
        "open_conflicts": 0,
        "team_lists": 1,
    }
    replies["/api/setup-status"] = {"ai_enabled": False, "checks": []}
    replies["/api/sellbird/status"] = {"running": False, "ai_enabled": False}
    replies["/api/agent/report"] = {"day": {}, "log": [], "engine_running": False}
    replies["/api/sending-mode"] = {"mode": "approval"}
    replies["/api/suite"] = {"on": 3, "total": 8, "parts": []}
    replies["/api/directory/search"] = {
        "total": 1,
        "companies": 1,
        "page": 1,
        "page_size": 25,
        "countries": {"MA": 1},
        "items": [
            {
                "id": 10,
                "name": "Nadia Benali",
                "company": "Industrie Méditerranée",
                "title": "Responsable maintenance",
                "city": "Tanger",
                "country": "MA",
                "email": "nadia@indus-med.example.test",
                "locked": [],
                "personal": {"saved": False, "revision": 0, "draft": "", "drafts": {}},
            }
        ],
    }
    replies["/api/contact-search"] = {
        "total": 1,
        "page": 1,
        "page_size": 25,
        "items": [
            {"id": "p1", "first_name": "Nadia", "last_name": "Benali", "title": "Responsable maintenance",
             "company_name": "Industrie Méditerranée", "email": "nadia@indus-med.example.test", "status": "new"}
        ],
    }
    replies["/api/campaigns"] = []
    replies["/api/outbox"] = {"pending": [], "pending_total": outbox_pending, "approved": [], "sent": [], "paused": paused}
    replies["/api/leads"] = {"leads": [], "inbox_configured": False, "needs_you": 0}
    replies["/api/signals"] = {"groups": [], "summary": {"confirmed": 0, "proposed": 0, "rejected": 0}}
    replies["/api/texting"] = {"enabled": False, "connected": False, "pending": [], "texts": [], "consents": [], "blocked": []}
    replies["/api/numbers"] = {
        "days": [],
        "range": {"days": 14},
        "has_previous": False,
        "campaigns": [],
        "funnel": [],
        "by_campaign": [],
        "by_inbox": [],
        "series": {
            "found": {"total": 0, "previous": 0, "values": []},
            "sent": {"total": 0, "previous": 0, "values": []},
            "replies": {"total": 0, "previous": 0, "values": []},
            "meetings": {"total": 0, "previous": 0, "values": []},
        },
    }
    return replies


def _visitor_replies(remaining: int | None = 14) -> dict:
    st = {
        "enabled": True,
        "authenticated": False,
        "state_kind": "server_absent",
        "trial_limit": 20,
    }
    if remaining is not None:
        st["trial_remaining"] = remaining
    replies = _base_replies(st)
    replies["/api/today"] = {
        "items": [],
        "paused": "",
        "stats": {
            "prospects": 0,
            "outbox_pending": 0,
            "outbox_approved": 0,
            "needs_human": 0,
            "leads_needing_you": 0,
            "mentions_new": 0,
            "social_waiting": 0,
            "open_conversations": 0,
        },
    }
    replies["/api/setup-status"] = {"ai_enabled": False, "checks": []}
    replies["/api/sellbird/status"] = {"running": False, "ai_enabled": False}
    replies["/api/agent/report"] = {"day": {}, "log": [], "engine_running": False}
    replies["/api/sending-mode"] = {"mode": "approval"}
    replies["/api/suite"] = {"on": 2, "total": 8, "parts": []}
    replies["/api/directory/search"] = {
        "total": 1,
        "companies": 1,
        "page": 1,
        "page_size": 25,
        "countries": {"MA": 1},
        "items": [
            {
                "id": 1,
                "name": "Salma Benani",
                "company": "Atlas Auto",
                "title": "Responsable RH",
                "city": "Tanger",
                "country": "MA",
                "email": "salma@atlas-auto.example.test",
                "locked": [],
                "personal": {"saved": False, "revision": 0, "draft": "", "drafts": {}},
            }
        ],
    }
    replies["/api/contact-search"] = {"total": 0, "page": 1, "page_size": 25, "items": []}
    replies["/api/signals"] = {"groups": [], "summary": {"confirmed": 0, "proposed": 0, "rejected": 0}}
    return replies


def _capture(page, name: str) -> None:
    d = os.getenv("LODEGE_QA_CAPTURE_DIR")
    if not d:
        return
    out = Path(d)
    out.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=out / f"{name}.png", animations="disabled")


def _open_manual(page):
    page.locator("#sc-manual-btn").click()
    expect(page.locator("#sc-manual-dialog")).to_be_visible()


def _fill_base_manual(page, *, company="Industrie Méditerranée", hq="", work_country="", work_city="",
                      industry="", full_name="Nadia Benali", email="nadia@indus-med.example.test",
                      phone="+212600112233", notes="Note privée test"):
    page.fill("#sc-man-company", company)
    page.fill("#sc-man-hq-country", hq)
    page.fill("#sc-man-work-country", work_country)
    page.fill("#sc-man-work-city", work_city)
    page.fill("#sc-man-industry", industry)
    page.fill("#sc-man-name", full_name)
    page.fill("#sc-man-email", email)
    page.fill("#sc-man-phone", phone)
    page.fill("#sc-man-notes", notes)


# ── Preuve 2A : Idempotence, double clic, réponse perdue, reprise, refresh ────

def test_21a_manual_entry_idempotence_double_click_lost_response_and_retry(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _member_replies()
    prepared: list[dict] = []
    submitted: list[dict] = []
    corrections: list[dict] = []
    seen_keys: dict[str, dict] = {}
    seq = {"n": 0, "mode": "lose_after_write", "overview_fail": False}

    def prepare(route):
        body = route.request.post_data_json or {}
        prepared.append(body)
        seq["n"] += 1
        key = f"op-sim-{seq['n']:04d}"
        route.fulfill(json={"idempotency_key": key, "expected_team_id": body.get("expected_team_id")})

    def contribute(route):
        body = route.request.post_data_json or {}
        submitted.append(body)
        key = body.get("idempotency_key")
        if key not in seen_keys:
            seen_keys[key] = body
        if seq["mode"] == "lose_after_write":
            # Server wrote the row, then the HTTP response is lost on the wire
            seq["mode"] = "ok"
            route.abort("failed")
            return
        if seq["mode"] == "refuse_400":
            route.fulfill(status=400, json={"success": False, "error": "validation_error", "message": "Champ refusé"})
            return
        route.fulfill(json={"outcome": "confirmed", "idempotency_key": key, "expected_team_id": body.get("expected_team_id"),
                            "result": {"person_id": "p-new", "replayed": len(submitted) > 1}})

    def overview(route):
        if seq["overview_fail"]:
            route.fulfill(status=503, json={"success": False, "error": "service_down", "message": "Indisponible"})
            return
        route.fulfill(json=replies["/api/shared-catalog/overview"])

    def corr(route):
        corrections.append(route.request.post_data_json)
        route.fulfill(status=500, json={"message": "Should never be called"})

    errors, external = _setup_routes(page, replies)
    page.route("**/api/shared-catalog/contributions/prepare", prepare)
    page.route("**/api/shared-catalog/contributions", contribute)
    page.route("**/api/shared-catalog/overview", overview)
    page.route("**/api/shared-catalog/corrections", corr)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    expect(page.locator("#sc-manual-btn")).to_be_enabled()

    # Capture initial state when requested
    if os.getenv("LODEGE_QA_CAPTURE_DIR"):
        _capture(page, "prospection_fr_1366_standard")

    _open_manual(page)
    _fill_base_manual(page, hq="FR", work_country="MA", work_city="Tanger", industry="Automobile")

    # 1. Double click + Enter must trigger ONLY ONE prepare and ONE contribute call
    page.evaluate("""() => {
      const form = document.getElementById('sc-manual-form');
      const btn = form.querySelector('button[type="submit"]');
      btn.click();
      btn.click();
      form.dispatchEvent(new Event('submit', {bubbles: true, cancelable: true}));
    }""")
    expect(page.locator("#sc-manual-recovery")).to_be_visible()
    assert len(prepared) == 1
    assert len(submitted) == 1
    first_key = submitted[0]["idempotency_key"]
    first_ts = submitted[0]["observed_at"]
    assert first_key == "op-sim-0001"
    assert prepared[0]["expected_team_id"] == "team-alpha"

    # Zero sensitive fields stored in browser storage
    storage_dump = page.evaluate("() => JSON.stringify({...localStorage}) + '|' + JSON.stringify({...sessionStorage})")
    assert "Note privée test" not in storage_dump
    assert "+212600112233" not in storage_dump

    # Closing and reopening the dialog preserves the pending uncertainty alert (no silent second create)
    page.click('#sc-manual-dialog [data-sc-close]')
    _open_manual(page)
    expect(page.locator("#sc-manual-recovery")).to_be_visible()
    expect(page.locator("#sc-man-company")).to_have_value("Industrie Méditerranée")

    # Explicit retry reuses EXACT same idempotency_key, observed_at, and payload (1 logical write)
    seq["overview_fail"] = True
    page.click("#sc-manual-retry-btn")
    expect(page.locator("#sc-manual-dialog")).to_be_hidden()
    assert len(prepared) == 1
    assert len(submitted) == 2
    assert submitted[1]["idempotency_key"] == first_key
    assert submitted[1]["observed_at"] == first_ts
    assert submitted[1] == submitted[0]
    assert len(seen_keys) == 1

    # Confirmed success with failed refresh must NOT re-submit the contribution
    expect(page.locator("#sc-banner")).to_contain_text("enregistr")
    assert len(submitted) == 2

    # 2. Second distinct record allocates a brand-new key
    seq["overview_fail"] = False
    _open_manual(page)
    _fill_base_manual(page, company="Usine Deux", hq="MA", work_country="MA", work_city="Kénitra", email="u2@deux.example.test")
    page.click('#sc-manual-form button[type="submit"]')
    expect(page.locator("#sc-manual-dialog")).to_be_hidden()
    assert len(prepared) == 2
    assert submitted[2]["idempotency_key"] == "op-sim-0002"
    assert submitted[2]["idempotency_key"] != first_key

    # 3. Confirmed 4xx refusal clears pending key so modified submit gets a fresh key
    seq["mode"] = "refuse_400"
    _open_manual(page)
    _fill_base_manual(page, company="Usine Trois", hq="FR", email="u3@trois.example.test")
    page.click('#sc-manual-form button[type="submit"]')
    expect(page.locator("#sc-manual-error")).to_contain_text("Champ refusé")
    expect(page.locator("#sc-manual-recovery")).to_be_hidden()
    seq["mode"] = "ok"
    page.fill("#sc-man-company", "Usine Trois Corrigée")
    page.click('#sc-manual-form button[type="submit"]')
    expect(page.locator("#sc-manual-dialog")).to_be_hidden()
    assert submitted[-1]["idempotency_key"] != submitted[-2]["idempotency_key"]

    assert not corrections
    assert not errors and not external
    page.close()


def test_21a_manual_entry_prepare_refused_incomplete_and_session_change(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _member_replies()
    submitted: list[dict] = []
    prep_mode = {"kind": "incomplete"}

    def prepare(route):
        if prep_mode["kind"] == "incomplete":
            route.fulfill(json={"idempotency_key": "", "expected_team_id": "team-alpha"})
        elif prep_mode["kind"] == "wrong_team":
            route.fulfill(json={"idempotency_key": "op-wrong", "expected_team_id": "team-beta"})
        elif prep_mode["kind"] == "refused":
            route.fulfill(status=403, json={"success": False, "message": "Préparation refusée"})
        else:
            route.fulfill(json={"idempotency_key": "op-ok-1", "expected_team_id": "team-alpha"})

    def contribute(route):
        body = route.request.post_data_json or {}
        submitted.append(body)
        route.fulfill(json={
            "outcome": "confirmed",
            "idempotency_key": body.get("idempotency_key"),
            "expected_team_id": body.get("expected_team_id"),
            "result": {},
        })

    errors, external = _setup_routes(page, replies)
    page.route("**/api/shared-catalog/contributions/prepare", prepare)
    page.route("**/api/shared-catalog/contributions", contribute)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    _open_manual(page)
    _fill_base_manual(page, company="Test Préparation", hq="FR")

    for kind in ("incomplete", "wrong_team", "refused"):
        prep_mode["kind"] = kind
        page.click('#sc-manual-form button[type="submit"]')
        expect(page.locator("#sc-manual-error")).not_to_be_empty()
        assert len(submitted) == 0

    # Session/team switch during /prepare must abort with ZERO /contributions call
    prep_mode["kind"] = "ok_switch"
    def prepare_with_switch(route):
        page.evaluate("() => { const sel = document.getElementById('sc-team-select'); if (sel) { sel.value = 'team-beta'; sel.dispatchEvent(new Event('change')); } }")
        route.fulfill(json={"idempotency_key": "op-switched", "expected_team_id": "team-alpha"})
    page.unroute("**/api/shared-catalog/contributions/prepare")
    page.route("**/api/shared-catalog/contributions/prepare", prepare_with_switch)
    page.click('#sc-manual-form button[type="submit"]')
    expect(page.locator("#sc-manual-error")).not_to_be_empty()
    assert len(submitted) == 0

    assert not errors and not external
    page.close()


# ── Preuve 2B, 2C, 2D : Siège/travail, override false, secteur entreprise ────

@pytest.mark.parametrize("role", ["member", "team_admin"])
def test_21a_manual_entry_separates_hq_work_industry_and_override(browser, role):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _member_replies(role=role)
    submitted: list[dict] = []
    corrections: list[dict] = []
    n = {"i": 0}

    def prepare(route):
        body = route.request.post_data_json or {}
        n["i"] += 1
        route.fulfill(json={"idempotency_key": f"op-{role}-{n['i']}", "expected_team_id": body.get("expected_team_id")})

    def contribute(route):
        body = route.request.post_data_json or {}
        submitted.append(body)
        route.fulfill(json={"outcome": "confirmed", "idempotency_key": body["idempotency_key"], "expected_team_id": body["expected_team_id"], "result": {}})

    def corr(route):
        corrections.append(route.request.post_data_json)
        route.fulfill(status=500, json={})

    errors, external = _setup_routes(page, replies)
    page.route("**/api/shared-catalog/contributions/prepare", prepare)
    page.route("**/api/shared-catalog/contributions", contribute)
    page.route("**/api/shared-catalog/corrections", corr)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")

    # Check FR & EN label for Company industry (2D)
    _open_manual(page)
    expect(page.locator('label[for="sc-man-industry"]')).to_have_text("Secteur de l’entreprise")
    page.evaluate("window.sellbirdI18n.setLang('en')")
    expect(page.locator('label[for="sc-man-industry"]')).to_have_text("Company industry")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click('#sc-manual-dialog [data-sc-close]')

    cases = [
        # (hq, work_country, work_city, industry, expected_hq, expected_est, expected_work_country)
        ("", "MA", "Tanger", "Automobile", None, {"country": "MA", "city": "Tanger"}, "MA"),
        ("FR", "MA", "Tanger", "Aéronautique", "FR", {"country": "MA", "city": "Tanger"}, "MA"),
        ("FR", "", "", "", "FR", None, None),
        ("", "", "", "", None, None, None),
    ]
    for idx, (hq, wc, city, ind, exp_hq, exp_est, exp_wc) in enumerate(cases):
        _open_manual(page)
        _fill_base_manual(page, company=f"Société {idx}", hq=hq, work_country=wc, work_city=city, industry=ind)
        page.click('#sc-manual-form button[type="submit"]')
        expect(page.locator("#sc-manual-dialog")).to_be_hidden()
        body = submitted[-1]
        # 2B: Strict separation HQ vs establishment vs work_country
        assert body["company"]["hq_country"] == exp_hq
        assert body["establishment"] == exp_est
        assert body["person"]["work_country"] == exp_wc
        # 2C: Never request human override on ordinary creation
        assert body.get("is_human_override", False) is False
        # 2D: Industry strictly on company, never copied to establishment
        assert body["company"]["industry"] == (ind or None)
        if body["establishment"] is not None:
            assert not body["establishment"].get("industry")

    # City without work country -> validation error, zero request sent
    count_before = len(submitted)
    _open_manual(page)
    _fill_base_manual(page, company="Sans Pays", hq="FR", work_country="", work_city="Tanger")
    page.click('#sc-manual-form button[type="submit"]')
    expect(page.locator("#sc-man-work-country")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#sc-manual-error")).not_to_be_empty()
    assert len(submitted) == count_before
    assert not corrections
    assert not errors and not external
    page.close()


# ── Étape 3 : Navigation, réglages, visibilité, parcours sans IA & captures ──

def test_21a_navigation_order_hidden_tabs_legacy_links_and_setup_groups(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _member_replies(outbox_pending=2, outbox_approved=1)
    errors, external = _setup_routes(page, replies)
    # Match real dashboard HTML rendering when AI is disabled
    web_index = (Path(__file__).resolve().parents[1] / "sellbird" / "web" / "index.html").read_text(encoding="utf-8")
    ai_off_html = web_index.replace('<html lang="en">', '<html lang="en" data-ai="off">', 1)
    page.route(ORIGIN + "/", lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=ai_off_html))

    page.goto(ORIGIN + "/")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    # AI off -> direct startup on Prospection (#directory)
    expect(page.locator("#directory.active")).to_be_visible()

    # Accueil is FIRST in #main-nav
    places = page.locator("#main-nav .navitem").evaluate_all("els => els.map(e => e.dataset.place)")
    assert places[0] == "today"
    assert places[1] == "prospection"
    assert places[2] == "contacts"
    assert "setup" in places

    # Global pause button visible when sends are queued/scheduled
    expect(page.locator("#btn-pause-sending")).to_be_visible()

    # Harmonized action labels in Prospection
    page.click("#scope-shared")
    expect(page.locator("#sc-manual-btn")).to_contain_text("Nouvelle fiche")
    expect(page.locator("#sc-open-import-btn")).to_contain_text("Importer un fichier")

    # Desktop displays the logo inside the left rail; click Accueil nav item to open #today
    expect(page.locator("#main-nav .nav-drawer-head .logo")).to_be_visible()
    page.locator('.navitem[data-place="today"]').click()
    expect(page.locator("#today.active")).to_be_visible()
    expect(page.locator("#today")).to_contain_text("Rechercher")
    expect(page.locator("#today")).to_contain_text("Importer")
    expect(page.locator("#today")).to_contain_text("Brouillons")
    _capture(page, "accueil_fr_1366_standard")

    # Hidden-by-default tabs not in default pill bars for Messages / Campaigns / Numbers
    page.locator('.navitem[data-place="messages"]').click()
    msg_pills = page.locator("#screen-nav .pill").all_inner_texts()
    for hidden_lbl in ("SMS", "Texts", "Mentions", "Leads", "Prospects entrants"):
        assert hidden_lbl not in msg_pills

    page.locator('.navitem[data-place="campaigns"]').click()
    camp_pills = page.locator("#screen-nav .pill").all_inner_texts()
    assert "Social" not in camp_pills

    page.locator('.navitem[data-place="numbers"]').click()
    expect(page.locator("#numbers.active")).to_be_visible()
    num_pills = page.locator("#screen-nav .pill").all_inner_texts()
    assert "Model usage" not in num_pills and "Utilisation du modèle" not in num_pills

    # Legacy deep links still open cleanly
    for alias, expected_id in [
        ("outbound", "outbox"),
        ("inbound", "leads"),
        ("inbox", "conversations"),
        ("people", "prospects"),
        ("contacts", "prospects"),
        ("replies", "conversations"),
        ("texts", "texts"),
        ("mentions", "mentions"),
        ("social", "social"),
        ("usage", "usage"),
    ]:
        page.goto(f"{ORIGIN}/#{alias}")
        expect(page.locator(f"#{expected_id}.active")).to_be_visible()

    # Configuration groups reorganized (6 groups covering all settings)
    page.locator('.navitem[data-place="setup"]').click()
    expect(page.locator("#setup.active")).to_be_visible()
    expect(page.locator("#setup .su-index a")).to_have_count(6)
    group_texts = page.locator("#setup .su-index a").all_inner_texts()
    assert len(group_texts) == 6
    _capture(page, "configuration_fr_1366_standard")

    # Contacts 0.5.38 views preserved + no forced country on first local open
    page.locator('.navitem[data-place="contacts"]').click()
    expect(page.locator("#dir-country")).to_have_value("")
    expect(page.get_by_role("tab", name="Fiches enregistrées")).to_be_visible()
    expect(page.get_by_role("tab", name="Mes découvertes")).to_be_visible()
    expect(page.get_by_role("tab", name="Suivi des contacts")).to_be_visible()

    assert not errors and not external
    page.close()


def test_21a_visitor_quota_no_ai_search_to_draft_and_visual_matrix(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614})
    replies = _visitor_replies(remaining=14)
    trial_calls: list[dict] = []

    def trial_search(route):
        body = route.request.post_data_json or {}
        trial_calls.append(body)
        if body.get("role") == "ZZZ":
            route.fulfill(json={"items": [], "remaining": 14, "account_required": False})
            return
        if body.get("city") == "Err":
            route.fulfill(status=503, json={"success": False, "error": "trial_timeout", "message": "Service temporairement indisponible"})
            return
        route.fulfill(json={
            "items": [
                {"person_id": "v1", "full_name": "Nadia Benali", "title": "Responsable maintenance",
                 "company_name": "Industrie Méditerranée", "work_country": "MA", "work_city": "Tanger",
                 "shared_emails": ["nadia@indus-med.example.test"], "shared_linkedin": []},
            ],
            "remaining": 13,
            "account_required": False,
        })

    errors, external = _setup_routes(page, replies)
    page.route("**/api/shared-catalog/trial/search", trial_search)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.evaluate("setTheme('light')")

    # Known visitor balance displayed BEFORE any search (no background search triggered!)
    expect(page.locator("#sc-user-meta")).to_contain_text("14 fiches gratuites sur 20")
    assert not trial_calls

    # Empty result vs transport error vs real search
    page.fill("#sc-f-role", "ZZZ")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Aucun résultat pour ces critères")

    page.fill("#sc-f-role", "RH")
    page.select_option("#sc-f-country", "MA")
    page.evaluate("() => { const d = document.getElementById('sc-f-city')?.closest('details'); if (d) d.open = true; }")
    page.fill("#sc-f-city", "Err")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Délai")

    page.fill("#sc-f-role", "Responsable maintenance")
    page.fill("#sc-f-city", "Tanger")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Nadia Benali")
    expect(page.locator("#sc-user-meta")).to_contain_text("13 fiches gratuites sur 20")

    # Capture FR / Standard / 1093x614 / 100%
    _capture(page, "visiteur_fr_1093_standard_100")

    # EN / Premium / 1093x614 / 200% overflow and non-overlap check
    page.evaluate("() => { window.sellbirdI18n.setLang('en'); setTheme('dark'); document.documentElement.style.fontSize='200%'; }")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 2
    layout_check = page.evaluate("""() => {
      const f = document.getElementById('sc-filters-panel')?.getBoundingClientRect();
      const r = document.getElementById('sc-results-area')?.getBoundingClientRect();
      if (!f || !r) return { ok: false, reason: 'missing panels' };
      const noOverlap = f.bottom <= r.top + 2 || r.bottom <= f.top + 2 || f.right <= r.left + 2 || r.right <= f.left + 2;
      const inBounds = f.right <= window.innerWidth + 2 && r.right <= window.innerWidth + 2;
      return {
        ok: noOverlap && inBounds,
        noOverlap,
        inBounds,
        innerWidth: window.innerWidth,
        f: { left: Math.round(f.left), right: Math.round(f.right), top: Math.round(f.top), bottom: Math.round(f.bottom) },
        r: { left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), bottom: Math.round(r.bottom) },
      };
    }""")
    assert layout_check["ok"], f"200% zoom overlap/overflow: {layout_check}"
    _capture(page, "visiteur_en_1093_premium_200")

    # Reset zoom and prepare a draft from Contacts without losing selection
    page.evaluate("() => { window.sellbirdI18n.setLang('fr'); setTheme('dark'); document.documentElement.style.fontSize='100%'; }")
    page.locator('.navitem[data-place="contacts"]').click()
    expect(page.locator("#dir-list")).to_contain_text("Salma Benani")
    page.locator(".dir-record").filter(has_text="Salma Benani").click()
    page.click("#dir-compose")
    page.click("#dir-draft-kind-application")
    page.fill("#dir-draft", "Candidature spontanée Tanger")
    expect(page.locator("#dir-draft")).to_have_value("Candidature spontanée Tanger")

    assert not errors and not external
    page.close()


def test_21a_visitor_offline_does_not_invent_balance(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _visitor_replies(remaining=None)
    errors, external = _setup_routes(page, replies)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    expect(page.locator("#sc-user-meta")).not_to_contain_text("Il vous reste")
    expect(page.locator("#sc-user-meta")).to_contain_text("20")
    expect(page.locator("#btn-pause-sending")).to_be_hidden()
    assert not errors and not external
    page.close()


@pytest.mark.parametrize("bad_case", [
    "empty_object",
    "unreadable_text",
    "missing_ids",
    "wrong_outcome",
    "mismatched_key",
    "mismatched_team",
])
def test_21a_manual_entry_rejects_empty_unreadable_incomplete_or_mismatched_200(browser, bad_case):
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _member_replies()
    prepared: list[dict] = []
    submitted: list[dict] = []
    mode = {"invalid": True}

    def prepare(route):
        body = route.request.post_data_json or {}
        prepared.append(body)
        route.fulfill(json={"idempotency_key": "op-strict-0001", "expected_team_id": body.get("expected_team_id")})

    def contribute(route):
        body = route.request.post_data_json or {}
        submitted.append(body)
        if mode["invalid"]:
            mode["invalid"] = False
            if bad_case == "empty_object":
                route.fulfill(status=200, json={})
                return
            if bad_case == "unreadable_text":
                route.fulfill(status=200, content_type="text/plain; charset=utf-8", body="<html>ok</html>")
                return
            if bad_case == "missing_ids":
                route.fulfill(status=200, json={"outcome": "confirmed"})
                return
            if bad_case == "wrong_outcome":
                route.fulfill(status=200, json={
                    "outcome": "pending",
                    "idempotency_key": body.get("idempotency_key"),
                    "expected_team_id": body.get("expected_team_id"),
                })
                return
            if bad_case == "mismatched_key":
                route.fulfill(status=200, json={
                    "outcome": "confirmed",
                    "idempotency_key": "op-other-key",
                    "expected_team_id": body.get("expected_team_id"),
                })
                return
            if bad_case == "mismatched_team":
                route.fulfill(status=200, json={
                    "outcome": "confirmed",
                    "idempotency_key": body.get("idempotency_key"),
                    "expected_team_id": "team-beta",
                })
                return
        route.fulfill(status=200, json={
            "outcome": "confirmed",
            "idempotency_key": body.get("idempotency_key"),
            "expected_team_id": body.get("expected_team_id"),
            "result": {"person_id": "p-strict"},
        })

    errors, external = _setup_routes(page, replies)
    page.route("**/api/shared-catalog/contributions/prepare", prepare)
    page.route("**/api/shared-catalog/contributions", contribute)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    _open_manual(page)
    _fill_base_manual(page, company="Strict Co", hq="FR", work_country="MA", work_city="Tanger")

    page.click('#sc-manual-form button[type="submit"]')
    # Must NOT treat invalid HTTP 200 as confirmed
    expect(page.locator("#sc-manual-dialog")).to_be_visible()
    expect(page.locator("#sc-manual-recovery")).to_be_visible()
    expect(page.locator("#sc-man-company")).to_have_value("Strict Co")
    assert len(prepared) == 1
    assert len(submitted) == 1

    # Explicit retry must reuse exact same key, observed_at, and payload without calling /prepare again
    page.click("#sc-manual-retry-btn")
    expect(page.locator("#sc-manual-dialog")).to_be_hidden()
    assert len(prepared) == 1
    assert len(submitted) == 2
    assert submitted[1] == submitted[0]
    assert submitted[1]["idempotency_key"] == "op-strict-0001"
    expect(page.locator("#sc-banner")).to_contain_text("enregistr")

    assert not errors and not external
    page.close()


def test_21a_free_only_no_paid_offer_including_exhausted_quota(browser):
    forbidden_terms = (
        "abonnement",
        "payer",
        "paiement",
        "passer pro",
        "upgrade",
        "subscribe",
        "billing",
        "facturation",
        "€/mois",
        "$/mo",
        "offre payante",
        "paid plan",
        "tarif",
    )
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    replies = _visitor_replies(remaining=0)
    errors, external = _setup_routes(page, replies)
    web_index = (Path(__file__).resolve().parents[1] / "sellbird" / "web" / "index.html").read_text(encoding="utf-8")
    ai_off_html = web_index.replace('<html lang="en">', '<html lang="en" data-ai="off">', 1)
    page.route(ORIGIN + "/", lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=ai_off_html))

    def trial_search(route):
        route.fulfill(json={"items": [], "remaining": 0, "account_required": True})

    page.route("**/api/shared-catalog/trial/search", trial_search)

    page.goto(ORIGIN + "/")
    for lang, expected_discoveries, expected_account in [
        ("fr", "Voir mes découvertes", "Mon compte Lodége"),
        ("en", "View my discoveries", "Your Lodége account"),
    ]:
        page.evaluate(f"window.sellbirdI18n.setLang('{lang}')")
        page.locator('.navitem[data-place="prospection"]').click()
        expect(page.locator("#directory.active")).to_be_visible()
        # Normal Prospection view
        text_normal = page.locator("body").inner_text().lower()
        for term in forbidden_terms:
            assert term not in text_normal, f"Unexpected paid term '{term}' in {lang} Prospection view"

        # Exhausted 20/20 quota view
        page.fill("#sc-f-role", "RH")
        page.select_option("#sc-f-country", "MA")
        page.click("#sc-search-bottom")
        expect(page.locator(".sc-trial-banner.is-exhausted")).to_be_visible()
        expect(page.locator("#sc-show-history")).to_contain_text(expected_discoveries)
        expect(page.locator("#sc-trial-account-cta")).to_contain_text(expected_account)
        text_exhausted = page.locator("body").inner_text().lower()
        for term in forbidden_terms:
            assert term not in text_exhausted, f"Unexpected paid term '{term}' in {lang} exhausted quota view"

        # Accueil view
        page.locator('.navitem[data-place="today"]').click()
        expect(page.locator("#today.active")).to_be_visible()
        text_today = page.locator("body").inner_text().lower()
        for term in forbidden_terms:
            assert term not in text_today, f"Unexpected paid term '{term}' in {lang} Accueil view"

    assert not errors and not external
    page.close()
