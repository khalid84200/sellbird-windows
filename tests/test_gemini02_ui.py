"""Mission 02 browser tests: explicit role chips, RH autocomplete, dual drafts, async isolation & responsive checks."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from sellbird import directory as book
from tests.test_card_host import browser  # noqa: F401
from tests.test_prospecting_browser import ORIGIN, WEB



SEED_CSV = """Name,Email,Company,Job title,City,Country,Industry,Do Not Call,Unsubscribed
Salma Benani,salma@auto-k.test,Usine Kenitra SA,Directeur d’usine,Kenitra,Morocco,automotive,no,no
Karim Tazi,karim@auto-t.test,Pieces Tanger,Directeur technique,Tangier,MA,Automobile,no,no
Nadia Chraibi,nadia@auto-k.test,Usine Kenitra SA,Responsable RH,Kénitra,MA,Automobile,no,no
Mourad Kabbaj,mourad@auto-k.test,Usine Kenitra SA,Directeur technique,Kénitra,MA,Automobile,yes,yes
,,Atelier Tanger Only,,Tanger,MA,Automobile,no,no
"""


def _mount_real_directory(page, tmp_path, *, delay_personal_for=None, force_conflict_once=False):
    db_path = tmp_path / book.FILE
    book.ingest(db_path, SEED_CSV.encode("utf-8"), "fictif-mission02.csv")
    requests = []
    external = []
    conflict_state = {"pending": force_conflict_once}

    def handle(route):
        url = route.request.url
        parsed = urlsplit(url)
        if f"{parsed.scheme}://{parsed.netloc}" != ORIGIN:
            external.append(url)
            route.abort()
            return
        path = parsed.path
        if path == "/":
            route.fulfill(path=WEB / "index.html")
            return
        if path.startswith("/static/") and (WEB / path.removeprefix("/static/")).is_file():
            route.fulfill(path=WEB / path.removeprefix("/static/"))
            return
        if path == "/api/settings":
            route.fulfill(json={"brain_provider": "off", "ai_enabled": False})
            return
        if path == "/api/sellbird/status":
            route.fulfill(json={"running": False, "ai_enabled": False})
            return
        if path == "/api/directory/titles":
            route.fulfill(json={"titles": book.saved_titles(db_path)})
            return
        if path == "/api/directory/metadata":
            route.fulfill(json={"inbox": str(tmp_path / book.INBOX)})
            return
        if path == "/api/directory/search":
            body = json.loads(route.request.post_data or "{}")
            requests.append(("search", body))
            route.fulfill(json=book.search(db_path, body))
            return
        if path == "/api/directory/personal":
            body = json.loads(route.request.post_data or "{}")
            requests.append(("personal", body))
            if conflict_state["pending"] and body.get("draft_kind"):
                conflict_state["pending"] = False
                route.fulfill(status=400, json={
                    "success": False,
                    "message": "Ce brouillon a changé entre-temps. Conservez votre texte et rouvrez la fiche.",
                })
                return
            if delay_personal_for and delay_personal_for(body):
                import time
                time.sleep(0.35)
            try:
                res = book.save_private_work(db_path, body)
                route.fulfill(json=res)
            except ValueError as exc:
                route.fulfill(status=400, json={"success": False, "message": str(exc)})
            return
        route.fulfill(json={})

    page.route("**/*", handle)
    return db_path, requests, external


def test_role_label_autocomplete_chips_and_multicriteria_search(browser, tmp_path):
    page = browser.new_page(locale="fr-MA", viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    _, requests, external = _mount_real_directory(page, tmp_path)

    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
        role_label = page.locator("#dir-role-wrap label")
        expect(role_label).to_contain_text("Fonction du contact")

        role = page.locator("#dir-role")
        # Suggestions on resp, dir, tech (via job-titles.js) and rh (via directory.js fallback).
        role.click()
        role.press_sequentially("resp")
        expect(page.locator("#job-title-list")).to_be_visible()
        expect(page.locator("#job-title-list [role=option]").first).to_contain_text("Responsable")

        role.fill("")
        role.press_sequentially("dir")
        expect(page.locator("#job-title-list")).to_be_visible()
        role.press("ArrowDown")
        role.press("ArrowDown")
        expect(role).to_have_attribute("aria-activedescendant", "job-title-1")

        role.fill("")
        role.press_sequentially("tech")
        expect(page.locator("#job-title-list")).to_be_visible()

        role.fill("")
        role.press_sequentially("rh")
        expect(page.locator("#dir-role-suggestions")).to_be_visible()
        expect(page.locator("#dir-role-suggestions [role=option]").first).to_contain_text("RH")
        role.press("ArrowDown")
        role.press("Enter")  # Adds Responsable RH as chip WITHOUT launching a search.
        expect(page.locator("#dir-active-chips")).to_contain_text("Responsable RH")
        expect(role).to_have_value("")
        assert not [r for r in requests if r[0] == "search"]

        # Add two more roles via + button (including free text, never restricted).
        role.fill("Directeur d’usine")
        page.locator("#dir-role-add").click()
        role.fill("Directeur technique")
        page.locator("#dir-role-add").click()
        expect(page.locator("#dir-active-chips")).to_contain_text("Directeur d’usine")
        expect(page.locator("#dir-active-chips")).to_contain_text("Directeur technique")

        # Add two cities without knowing semicolons.
        city = page.locator("#dir-city")
        city.fill("Kénitra")
        page.locator("#dir-city-add").click()
        city.fill("Tanger")
        page.locator("#dir-city-add").click()

        # Add industry inside More filters.
        page.locator("#dir-more summary").click()
        page.locator("#dir-industry").fill("Automobile")
        page.locator("#dir-industry-add").click()

        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-stats")).to_contain_text("4 personnes")
        expect(page.locator("#dir-list .dir-record")).to_have_count(4)

        # Unit removal of a single chip works without dropping others.
        page.locator('button[data-dir-rm="role"]').filter(has_text="×").first.click()
        expect(page.locator("#dir-active-chips")).not_to_contain_text("Responsable RH")
        expect(page.locator("#dir-active-chips")).to_contain_text("Directeur d’usine")

        # Switch to Companies: no invisible role filter (all 3 companies across 5 records match).
        page.locator("#dir-tab-companies").click()
        expect(page.locator("#dir-role-wrap")).to_be_hidden()
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-stats")).to_contain_text("3 entreprises")

        # Switch language to EN: explicit role label updates cleanly.
        page.locator("#dir-tab-people").click()
        page.evaluate("sellbirdI18n.setLang('en')")
        expect(role_label).to_contain_text("Contact role")
        expect(page.locator("#dir-active-chips")).to_contain_text("Contact role")

        # Reset clears all committed chips.
        page.locator(".dir-reset-btn").click()
        expect(page.locator("#dir-active-chips .sc-chip")).to_have_count(1)  # Default country only (MA).
        assert not errors, f"JS errors: {errors}"
        assert not external, f"Unexpected external requests: {external}"
    finally:
        page.close()


def test_dual_drafts_template_conflict_favorite_and_async_isolation(browser, tmp_path):
    page = browser.new_page(locale="fr-MA", viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # First save is delayed so we can navigate rapidly from contact A to contact B.
    delay_once = {"armed": True}

    def should_delay(body):
        if delay_once["armed"] and body.get("draft_kind") == "commercial" and "LENT_A" in body.get("draft", ""):
            delay_once["armed"] = False
            return True
        return False

    db_path, requests, external = _mount_real_directory(page, tmp_path, delay_personal_for=should_delay)
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-list .dir-record")).to_have_count(4)

        # Open Mourad (blocked / no_call) and confirm opposition warning in draft view.
        page.locator("#dir-list .dir-record").filter(has_text="Mourad Kabbaj").click()
        page.locator("#dir-compose").click()
        expect(page.locator("#dir-draft-warning")).to_be_visible()
        expect(page.locator("#dir-draft-warning")).to_contain_text("désinscrit")
        expect(page.locator("#dir-draft-warning")).to_contain_text("Ne pas appeler")
        page.locator("#dir-editor [data-close]").click()

        # Open Salma, test both draft tabs, short templates, and unsaved tab switching.
        page.locator("#dir-list .dir-record").filter(has_text="Salma Benani").click()
        page.locator("#dir-compose").click()
        expect(page.locator("#dir-draft-kind-commercial")).to_have_attribute("aria-selected", "true")
        page.locator("#dir-draft-template").click()
        comm_text = page.locator("#dir-draft").input_value()
        assert "Salma Benani" in comm_text and "Usine Kenitra SA" in comm_text
        assert "CV" not in comm_text and "poste ouvert" not in comm_text.lower()

        # Switch to application tab without saving commercial yet; text is preserved across tabs.
        page.locator("#dir-draft-kind-application").click()
        expect(page.locator("#dir-draft-label")).to_contain_text("Candidature spontanée")
        page.locator("#dir-draft-template").click()
        app_text = page.locator("#dir-draft").input_value()
        assert "candidature spontanée" in app_text.lower() and "Usine Kenitra SA" in app_text
        assert "pièce jointe" not in app_text.lower() and "années d’expérience" not in app_text.lower()

        # Save application draft, then switch back and save commercial draft.
        page.locator("#dir-save-personal").click()
        expect(page.locator("#dir-saved-state")).to_contain_text("Enregistré sur ce PC")
        page.locator("#dir-draft-kind-commercial").click()
        expect(page.locator("#dir-draft")).to_have_value(comm_text)
        page.locator("#dir-save-personal").click()
        expect(page.locator("#dir-mode")).to_contain_text("Lecture")

        # Toggle favorite: must not erase either draft.
        page.locator("#dir-bookmark").click()
        expect(page.locator("#dir-bookmark")).to_have_text("Retirer de ma liste")
        page.locator("#dir-compose").click()
        expect(page.locator("#dir-draft")).to_have_value(comm_text)
        page.locator("#dir-draft-kind-application").click()
        expect(page.locator("#dir-draft")).to_have_value(app_text)

        # Late response guard: trigger delayed save on Salma, close immediately, open Karim.
        page.once("dialog", lambda d: d.accept())
        page.locator("#dir-draft-kind-commercial").click()
        page.locator("#dir-draft").fill("LENT_A brouillon prive Salma")
        page.locator("#dir-save-personal").click()
        page.evaluate("document.getElementById('dir-editor').close()")
        page.locator("#dir-list .dir-record").filter(has_text="Karim Tazi").click()
        page.locator("#dir-compose").click()
        page.wait_for_timeout(500)
        expect(page.locator("#dir-draft")).to_have_value("")
        expect(page.locator("#dir-draft")).not_to_contain_text("LENT_A")
        assert "LENT_A" not in page.url
        assert not errors, f"JS errors: {errors}"
        assert not external, f"Unexpected external requests: {external}"
    finally:
        page.close()


def test_draft_conflict_preserves_user_text(browser, tmp_path):
    page = browser.new_page(locale="fr-MA", viewport={"width": 1093, "height": 614})
    _mount_real_directory(page, tmp_path, force_conflict_once=True)
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.locator("#dir-search-btn").click()
        page.locator("#dir-list .dir-record").filter(has_text="Salma Benani").click()
        page.locator("#dir-compose").click()
        text = "Mon texte a conserver en cas de conflit"
        page.locator("#dir-draft").fill(text)
        page.locator("#dir-save-personal").click()
        expect(page.locator("#dir-saved-state")).to_contain_text("changé entre-temps")
        expect(page.locator("#dir-draft")).to_have_value(text)
    finally:
        page.close()


def test_responsive_themes_languages_and_200pct_captures(browser, tmp_path):
    out = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", tmp_path / "captures"))
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    matrix = [
        ("search-1366x768-fr-dark.png", 1366, 768, "fr", "dark", 100, False),
        ("search-1093x614-en-light.png", 1093, 614, "en", "light", 100, False),
        ("search-768x512-fr-dark.png", 768, 512, "fr", "dark", 100, False),
        ("search-1093x614-fr-dark-200pct.png", 1093, 614, "fr", "dark", 200, False),
        ("draft-application-1093x614-fr-dark.png", 1093, 614, "fr", "dark", 100, True),
        ("draft-commercial-768x512-en-light.png", 768, 512, "en", "light", 100, True),
    ]
    for name, w, h, lang, theme, zoom, open_draft in matrix:
        page = browser.new_page(locale="fr-MA" if lang == "fr" else "en-US", viewport={"width": w, "height": h})
        page.on("pageerror", lambda e: errors.append(f"{name}: {e}"))
        _, _, external = _mount_real_directory(page, tmp_path)
        try:
            page.goto(f"{ORIGIN}/#directory")
            page.evaluate(f"sellbirdI18n.setLang('{lang}'); setTheme('{theme}');")
            if zoom == 200:
                page.evaluate("document.documentElement.style.fontSize = '200%'")
            page.locator("#dir-role").fill("Directeur d’usine")
            page.locator("#dir-role-add").click()
            page.locator("#dir-role").fill("Responsable RH")
            page.locator("#dir-role-add").click()
            page.locator("#dir-city").fill("Kénitra")
            page.locator("#dir-city-add").click()
            page.locator("#dir-search-btn").click()
            expect(page.locator("#dir-list .dir-record")).to_have_count(2)
            # No horizontal page overflow at normal sizes.
            if zoom == 100:
                overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                assert overflow <= 2, f"{name}: horizontal overflow {overflow}px"
            if open_draft:
                page.locator("#dir-list .dir-record").first.click()
                page.locator("#dir-compose").click()
                if "application" in name:
                    page.locator("#dir-draft-kind-application").click()
                page.locator("#dir-draft-template").click()
            page.wait_for_timeout(150)
            page.screenshot(path=str(out / name), full_page=False)
            if zoom == 200:
                for selector in ("#dir-role", "#dir-city", "#dir-country"):
                    assert page.locator(selector).evaluate(
                        "e => e.clientWidth / parseFloat(getComputedStyle(e).fontSize)") >= 8
            assert not external, f"{name}: unexpected external requests {external}"
        finally:
            page.close()
    assert not errors, f"JS errors across captures: {errors}"
