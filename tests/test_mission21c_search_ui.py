"""Mission 21C — Multilingual suggestions, advanced filters, saved searches diff, 3-way error/empty/quota & visuals."""

from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def _capture(page, name: str) -> None:
    d = os.getenv("LODEGE_QA_CAPTURE_DIR")
    if not d:
        return
    out = Path(d)
    out.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=out / f"{name}.png", animations="disabled")


def test_21c_multilingual_saved_searches_coverage_and_visual_matrix(browser):
    saved_searches: list[dict] = []
    trial_calls: list[dict] = []
    seq = {"n": 0, "run": 0}

    def dir_handler(route):
        action = route.request.url.rsplit("/", 1)[-1].split("?", 1)[0]
        body = route.request.post_data_json or {}
        if action == "search":
            seq["run"] += 1
            items = [
                {"id": 1, "name": "Nadia Benali", "title": "Responsable RH", "company": "Alpha SA", "city": "Tanger", "country": "MA", "industry": "Automobile", "email": "nadia@alpha.example.test", "state": "unknown", "locked": [], "updated": "2026-12-01T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
                {"id": 2, "name": "Karim Mansouri", "title": "Directeur technique", "company": "Beta Corp", "city": "Casablanca", "country": "MA", "industry": "Aéronautique", "email": "karim@beta.example.test", "state": "unknown", "locked": [], "updated": "2026-12-01T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
            ]
            resp = {
                "total": len(items), "companies": 2, "replies": 0, "missing": 0, "cities": 2, "industries": 2,
                "countries": {"MA": 2}, "page": 1, "page_size": 25, "items": items,
                "favorites_count": 0, "personal_lists": [], "personal_tags": [],
                "field_coverage": {"total_cards": 2, "with_role": 2, "with_size": 1, "with_email": 2, "with_verified_email": 1, "with_observed_or_updated": 2, "with_technologies": 0},
                "audit": {},
            }
            resp.update(page=body.get("page", 1), page_size=1)
            resp["items"] = items[resp["page"] - 1:resp["page"]]
            if body.get("saved_search_id"):
                seq["record"] = seq.get("record", 0) + 1
                ss = next((s for s in saved_searches if s["id"] == body["saved_search_id"]), None)
                if ss:
                    if not ss["last_run_at"]:
                        ss["last_run_at"] = "2027-01-02T10:00:00+00:00"
                        ss["last_total"] = 2
                        resp["saved_search_diff"] = {"search": ss, "is_first_run": True, "new_ids": [], "updated_ids": [], "new_count": 0, "updated_count": 0, "unchanged_count": 2}
                    else:
                        resp["saved_search_diff"] = {"search": ss, "is_first_run": False, "new_ids": ["2"], "updated_ids": ["1"], "new_count": 1, "updated_count": 1, "unchanged_count": 0}
            route.fulfill(json=resp)
            return
        if action == "saved_searches":
            sc = body.get("scope")
            route.fulfill(json={"searches": [s for s in saved_searches if not sc or s["scope"] == sc]})
            return
        if action == "saved_search_create":
            seq["n"] += 1
            s = {"id": f"ssrch-{seq['n']}", "scope": body.get("scope", "local"), "name": body.get("name", "Test"), "criteria": body.get("criteria") or {}, "revision": 1, "last_run_at": "", "last_total": 0}
            saved_searches.append(s)
            route.fulfill(json={"search": s})
            return
        if action == "saved_search_record_run":
            ss = next((s for s in saved_searches if s["id"] == body.get("id")), None)
            if ss:
                if not ss["last_run_at"]:
                    ss["last_run_at"] = "2027-01-02T10:00:00+00:00"
                    ss["last_total"] = len(body.get("items") or [])
                    route.fulfill(json={"search": ss, "is_first_run": True, "new_ids": [], "updated_ids": [], "new_count": 0, "updated_count": 0, "unchanged_count": ss["last_total"]})
                else:
                    route.fulfill(json={"search": ss, "is_first_run": False, "new_ids": ["v2"], "updated_ids": ["v1"], "new_count": 1, "updated_count": 1, "unchanged_count": 0})
            else:
                route.fulfill(status=404, json={"success": False, "message": "Introuvable"})
            return
        if action == "saved_search_delete":
            saved_searches[:] = [s for s in saved_searches if s["id"] != body.get("id")]
            route.fulfill(json={"deleted_id": body.get("id")})
            return
        route.fulfill(json={"titles": ["Responsable RH", "HR Manager"]})

    def trial_handler(route):
        body = route.request.post_data_json or {}
        trial_calls.append(body)
        if body.get("role") == "EMPTY":
            route.fulfill(json={"items": [], "remaining": 15, "account_required": False})
            return
        if body.get("role") == "ERROR":
            route.fulfill(status=503, json={"success": False, "error": "trial_timeout", "message": "Serveur temporairement indisponible"})
            return
        if body.get("role") == "QUOTA":
            route.fulfill(json={"items": [], "remaining": 0, "account_required": True})
            return
        route.fulfill(json={
            "items": [{"person_id": "v1", "full_name": "Nadia Benali", "title": "Responsable RH", "company_name": "Alpha SA", "work_country": "MA", "work_city": "Tanger", "shared_emails": ["nadia@alpha.example.test"], "shared_linkedin": []}],
            "remaining": 14, "account_required": False,
        })

    def suggest_handler(route):
        route.fulfill(json={"titles": ["Responsable RH", "HR Manager", "Directeur RH"]})

    replies = _base_replies({"enabled": True, "authenticated": False, "state_kind": "unauthenticated", "trial_remaining": 15, "trial_limit": 20})
    replies["/api/today"] = {"items": [], "paused": "", "stats": {"prospects": 2, "outbox_pending": 0, "outbox_approved": 0, "needs_human": 0}}
    replies["/api/setup-status"] = {"ai_enabled": False, "checks": []}
    replies["/api/sellbird/status"] = {"running": False, "ai_enabled": False}
    replies["/api/agent/report"] = {"day": {}, "log": [], "engine_running": False}
    replies["/api/campaigns"] = []

    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors, external = _setup_routes(page, replies)
    page.route("**/api/directory/*", dir_handler)
    page.route("**/api/shared-catalog/trial/search", trial_handler)
    page.route("**/api/shared-catalog/suggestions/roles*", suggest_handler)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.evaluate("setTheme('light')")

    # 1. Prospection: multilingual suggestions + save search (ZERO background calls)
    page.fill("#sc-f-role", "الموارد")
    expect(page.locator("#sc-role-pop")).to_be_visible()
    expect(page.locator("#sc-role-pop")).to_contain_text("HR Manager")
    page.keyboard.press("Escape")

    # Save catalog search without executing it
    page.click("#sc-save-search-btn")
    expect(page.locator("#sc-saved-searches-dialog")).to_be_visible()
    page.fill("#sc-saved-search-name", "RH Tanger")
    page.click("#sc-saved-search-save-submit")
    expect(page.locator("#sc-saved-searches-items")).to_contain_text("RH Tanger")
    assert not trial_calls  # zero background execution or quota debit!
    page.locator("[data-sc-ss-run]").click()
    expect(page.locator("#sc-saved-search-diff")).to_be_visible()
    assert len(trial_calls) == 1

    # Distinct states: empty vs provider error vs quota exhausted (100% free)
    page.fill("#sc-f-role", "EMPTY")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Aucun résultat pour ces critères")

    expect(page.locator("#sc-saved-search-diff")).to_be_hidden()
    page.fill("#sc-f-role", "ERROR")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Délai")

    page.fill("#sc-f-role", "QUOTA")
    page.click("#sc-search-bottom")
    expect(page.locator(".sc-trial-banner.is-exhausted")).to_be_visible()
    body_txt = page.locator("body").inner_text().lower()
    for banned in ("abonnement", "offre payante", "paiement", "upgrade", "billing"):
        assert banned not in body_txt

    _capture(page, "prospection_quota_fr_1366_standard")

    # 2. Contacts > Fiches enregistrées: Arabic role autocomplete, coverage hint, bottom Search, saved search diff
    page.locator('.navitem[data-place="contacts"]').click()
    expect(page.locator("#dir-list")).to_contain_text("Nadia Benali")
    page.locator("#dir-more summary").click()
    expect(page.locator("#dir-field-coverage")).to_contain_text("Technologies 0")
    expect(page.locator("#dir-technology-wrap")).to_be_hidden()
    expect(page.locator("#dir-search-bottom")).to_be_visible()

    page.fill("#dir-role", "الصيانة")
    expect(page.locator("#dir-role-suggestions")).to_be_visible()
    expect(page.locator("#dir-role-suggestions")).to_contain_text("Responsable maintenance")
    page.keyboard.press("Escape")
    page.fill("#dir-role", "")

    # Save local search, relaunch twice -> first baseline, second shows Nouveau + Mis à jour badges
    page.click("#dir-save-search-btn")
    page.fill("#dir-saved-search-name", "Équipe Maroc")
    page.click("#dir-saved-search-save-submit")
    expect(page.locator("#dir-saved-searches-items")).to_contain_text("Équipe Maroc")
    page.locator("#dir-saved-searches-items [data-ss-run]").click()
    expect(page.locator("#dir-saved-search-diff")).to_contain_text("mémorisées comme référence")

    page.click("#dir-saved-searches-btn")
    page.locator("#dir-saved-searches-items [data-ss-run]").click()
    expect(page.locator("#dir-saved-search-diff")).to_contain_text("1 nouvelle(s)")
    expect(page.locator("#dir-saved-search-diff")).to_contain_text("1 mise(s) à jour")
    expect(page.locator("#dir-list")).to_contain_text("Mis à jour")
    page.click("#dir-next")
    expect(page.locator("#dir-page")).to_contain_text("2 / 2")
    assert seq["record"] == 2
    expect(page.locator("#dir-saved-search-diff")).to_contain_text("1 nouvelle(s)")
    expect(page.locator("#dir-list")).to_contain_text("Nouveau")

    _capture(page, "contacts_filtres_21c_fr_1366_standard")

    # Visual matrix: EN / Premium / 1093x614 / 100% & 200% zoom
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("() => { window.sellbirdI18n.setLang('en'); setTheme('dark'); document.documentElement.style.fontSize='100%'; }")
    _capture(page, "contacts_filtres_21c_en_1093_premium_100")

    page.evaluate("() => { document.documentElement.style.fontSize='200%'; }")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 2
    _capture(page, "contacts_filtres_21c_en_1093_premium_200")

    assert not errors and not external
    page.close()
