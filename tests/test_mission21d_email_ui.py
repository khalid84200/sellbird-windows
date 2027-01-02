"""Mission 21D — Email finder/verifier modal, 5 honest statuses, paid confirmation gate & visuals."""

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


def test_21d_email_tools_five_statuses_paid_gate_and_visual_matrix(browser):
    cards = [
        {"id": 1, "name": "Nadia Benali", "title": "Responsable RH", "company": "Alpha", "domain": "alpha.ma", "city": "Tanger", "country": "MA", "email": "nadia.benali@alpha.ma", "email_quality": "verified", "email_source": "Base communautaire", "email_checked": "2026-12-10T10:00:00+00:00", "state": "unknown", "locked": [], "updated": "2026-12-10T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
        {"id": 2, "name": "Contact Beta", "title": "Accueil", "company": "Beta", "domain": "beta.fr", "city": "Lyon", "country": "FR", "email": "contact@beta.fr", "email_quality": "risky", "state": "unknown", "locked": [], "updated": "2026-12-10T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
        {"id": 3, "name": "Claire Dubois", "title": "Production Manager", "company": "Alpha", "domain": "alpha.ma", "city": "Tanger", "country": "MA", "email": "claire.dubois@alpha.ma", "email_quality": "guess", "state": "unknown", "locked": [], "updated": "2026-12-10T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
        {"id": 4, "name": "Paul Invalide", "title": "Achats", "company": "Gamma", "domain": "gamma.ma", "city": "Rabat", "country": "MA", "email": "paul@invalid.example", "email_quality": "invalid", "state": "unknown", "locked": [], "updated": "2026-12-10T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
        {"id": 5, "name": "Karim NonVerif", "title": "Directeur technique", "company": "Alpha", "domain": "alpha.ma", "city": "Rabat", "country": "MA", "email": "karim.mansouri@alpha.ma", "email_quality": "", "state": "unknown", "locked": [], "updated": "2026-12-10T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
        {"id": 6, "name": "Youssef SansMail", "title": "Maint", "company": "Alpha", "domain": "alpha.ma", "city": "Tanger", "country": "MA", "email": "", "email_quality": "", "state": "unknown", "locked": [], "updated": "2026-12-10T10:00:00+00:00", "source": "seed.csv", "lists": [], "tags": []},
    ]
    paid_calls = []

    def dir_handler(route):
        action = route.request.url.rsplit("/", 1)[-1].split("?", 1)[0]
        body = route.request.post_data_json or {}
        if action == "search":
            route.fulfill(json={
                "total": len(cards), "companies": 3, "replies": 0, "missing": 0, "cities": 3, "industries": 0,
                "countries": {"MA": 5, "FR": 1}, "page": 1, "page_size": 25, "items": cards,
                "favorites_count": 0, "personal_lists": [], "personal_tags": [],
                "field_coverage": {"total_cards": 6, "with_role": 6, "with_size": 0, "with_email": 5, "with_verified_email": 1, "with_observed_or_updated": 6, "with_technologies": 0},
                "audit": {},
            })
            return
        if action == "email_find_domain":
            route.fulfill(json={
                "success": True, "domain": "alpha.ma", "pattern": "{f}.{l}", "pattern_source": "known_email",
                "reused_count": 1, "cost_note": "0 € (réutilisation locale et communautaire)",
                "items": [{"email": "nadia.benali@alpha.ma", "name": "Nadia Benali", "company": "Alpha", "status": "verified", "source": "Base communautaire", "verified_at": "2026-12-10T10:00:00+00:00", "uncertainty": "Boîte confirmée par vérification récente."}],
            })
            return
        if action == "email_find_person":
            if body.get("use_paid_provider") and not body.get("confirm_paid"):
                route.fulfill(json={
                    "success": True, "requires_paid_confirmation": True, "provider_names": ["Reoon"],
                    "estimated_cost_note": "1 vérification via Reoon (clé externe configurée par vous).",
                    "uncertainty": "Consomme potentiellement un crédit externe.",
                })
                return
            if body.get("confirm_paid"):
                paid_calls.append(body)
                route.fulfill(json={"success": True, "email": "youssef.haddad@alpha.ma", "status": "verified", "source": "Vérification (Reoon)", "verified_at": "2027-01-02T12:00:00+00:00", "cost_note": "Fournisseur externe (Reoon)", "uncertainty": "Boîte confirmée."})
                return
            route.fulfill(json={"success": True, "email": "youssef.haddad@alpha.ma", "status": "guess", "source": "Modèle déduit des collègues locaux ({f}.{l})", "verified_at": "", "cost_note": "0 € (déduction locale)", "uncertainty": "Non confirmée techniquement."})
            return
        if action == "email_verify":
            route.fulfill(json={"success": True, "email": body.get("email"), "status": "risky", "source": "Contrôle syntaxique local (boîte de fonction)", "verified_at": "", "cost_note": "0 € (hors ligne)", "uncertainty": "Adresse générique."})
            return
        if action == "email_complete_missing":
            if body.get("preview"):
                route.fulfill(json={"success": True, "preview": True, "proposed_count": 1, "skipped_count": 0, "cost_note": "0 €", "items": [{"card_id": 6, "name": "Youssef SansMail", "company": "Alpha", "candidate_email": "youssef.sansmail@alpha.ma", "status": "guess", "source": "Modèle déduit ({f}.{l})", "uncertainty": "Non confirmée."}]})
            else:
                cards[5]["email"] = "youssef.sansmail@alpha.ma"
                cards[5]["email_quality"] = "guess"
                route.fulfill(json={"success": True, "preview": False, "applied_count": 1, "skipped_count": 0})
            return
        if action == "email_verify_bulk":
            cards[4]["email_quality"] = "unverified"
            cards[4]["email_source"] = "Contrôle syntaxique local"
            route.fulfill(json={"success": True, "preview": False, "verified_emails_count": 1, "reused_count": 1, "missing_count": 0, "status_counts": {"verified": 0, "risky": 0, "guess": 0, "invalid": 0, "unverified": 1}, "results": [{"email": "karim.mansouri@alpha.ma", "status": "unverified", "source": "Contrôle syntaxique local", "verified_at": "2027-01-02T12:00:00+00:00", "uncertainty": "Hors ligne."}]})
            return
        route.fulfill(json={"titles": []})

    replies = _base_replies({"enabled": True, "authenticated": False, "state_kind": "unauthenticated", "trial_remaining": 0, "trial_limit": 20})
    replies["/api/today"] = {"items": [], "paused": "", "stats": {"prospects": 6, "outbox_pending": 0, "outbox_approved": 0, "needs_human": 0}}
    replies["/api/setup-status"] = {"ai_enabled": False, "checks": []}
    replies["/api/sellbird/status"] = {"running": False, "ai_enabled": False}
    replies["/api/agent/report"] = {"day": {}, "log": [], "engine_running": False}
    replies["/api/campaigns"] = []

    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors, external = _setup_routes(page, replies)
    page.route("**/api/directory/*", dir_handler)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.evaluate("setTheme('light')")

    page.locator('.navitem[data-place="contacts"]').click()
    expect(page.locator("#dir-list")).to_contain_text("Vérifié")
    expect(page.locator("#dir-list")).to_contain_text("Risqué")
    expect(page.locator("#dir-list")).to_contain_text("Supposé")
    expect(page.locator("#dir-list")).to_contain_text("Invalide")
    expect(page.locator("#dir-list")).to_contain_text("Non vérifié")

    # Free-only check (no paid Lodége offers)
    txt = page.locator("body").inner_text().lower()
    for banned in ("abonnement", "offre payante", "passer pro", "upgrade", "billing"):
        assert banned not in txt

    _capture(page, "contacts_emails_5statuts_fr_1366_standard")

    # Bulk verify from Contacts selection bar
    page.locator('input.dir-row-chk[data-chk-id="5"]').check()
    page.click("#dir-bulk-verify-emails")
    expect(page.locator("#dir-bulk-feedback")).to_contain_text("Vérification terminée (0 €)")

    # Open Email Tools dialog: Domain tab
    page.click("#dir-email-tools-btn")
    expect(page.locator("#dir-email-tools-dialog")).to_be_visible()
    page.fill("#dir-et-domain-input", "alpha.ma")
    page.click("#dir-et-domain-submit")
    expect(page.locator("#dir-et-results")).to_contain_text("nadia.benali@alpha.ma")
    expect(page.locator("#dir-et-results")).to_contain_text("{f}.{l}")

    # Person tab: paid confirmation gate BEFORE any external call
    page.click("#dir-et-tab-person")
    page.fill("#dir-et-first", "Youssef")
    page.fill("#dir-et-last", "Haddad")
    page.fill("#dir-et-person-domain", "alpha.ma")
    page.check("#dir-et-person-paid")
    page.click("#dir-et-person-submit")
    expect(page.locator("#dir-et-confirm-box")).to_be_visible()
    expect(page.locator("#dir-et-confirm-box")).to_contain_text("Reoon")
    assert not paid_calls
    _capture(page, "email_tools_confirm_fr_1366_standard")

    page.click("#dir-et-confirm-yes")
    expect(page.locator("#dir-et-results")).to_contain_text("Vérifié")
    assert len(paid_calls) == 1

    # Complete missing tab: preview -> apply
    page.click("#dir-et-tab-complete")
    page.click("#dir-et-complete-preview-btn")
    expect(page.locator("#dir-et-results")).to_contain_text("youssef.sansmail@alpha.ma")
    expect(page.locator("#dir-et-results")).to_contain_text("Supposé")
    page.click("#dir-et-complete-apply-btn")
    expect(page.locator("#dir-et-results")).to_contain_text("1 fiche(s) complétée(s)")

    page.keyboard.press("Escape")
    expect(page.locator("#dir-email-tools-dialog")).to_be_hidden()

    # Visual matrix: EN / Premium / 1093x614 / 100% & 200% zoom
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("() => { window.sellbirdI18n.setLang('en'); setTheme('dark'); document.documentElement.style.fontSize='100%'; }")
    _capture(page, "contacts_emails_en_1093_premium_100")

    page.evaluate("() => { document.documentElement.style.fontSize='200%'; }")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 2
    _capture(page, "contacts_emails_en_1093_premium_200")

    assert not errors and not external
    page.close()
