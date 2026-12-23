"""Mission 03 browser tests: dense scannable list, honest quality, quick favorites, pagination, focus return & empty states."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from sellbird import directory as book
from tests.test_card_host import browser  # noqa: F401
from tests.test_prospecting_browser import ORIGIN, WEB


HEADER = (
    "Name,Email,Company,Job title,City,Country,Industry,Company City,Company Country,"
    "Domain,Phone,Company Phone,Email Status,Primary Email Last Verified At,LinkedIn,"
    "Do Not Call,Unsubscribed,Bounced,Notes"
)


def _build_30_csv():
    rows = [HEADER]
    # Rich edge cases placed in predictable alpha-by-company order so both pages have real data.
    specials = [
        # Homonym 1 (Atlas Auto Kenitra, HQ Casablanca, Verified)
        ("Youssef Alami", "youssef.k@atlas-auto.test", "Atlas Auto Kenitra", "Directeur d’usine",
         "Kénitra", "MA", "Automobile", "Casablanca", "MA", "atlas-auto.test", "+212600112233", "+212500112200",
         "Verified", "2026-11-20T10:00:00Z", "https://www.linkedin.com/in/youssef-alami-k", "no", "no", "no",
         "NOTE_CONFIDENTIELLE_991"),
        # Homonym 2 + very long job title & company (Med Pieces Tanger, Estimated)
        ("Youssef Alami", "youssef.t@med-pieces.test", "Med Pièces Tanger Systèmes Industriels SA",
         "Directeur technique des systèmes industriels, automatisation et maintenance préventive multi-sites",
         "Tanger", "MA", "Automobile", "Tanger", "MA", "med-pieces.test", "", "",
         "Extrapolated", "", "https://www.linkedin.com/in/youssef-alami-t", "no", "no", "no", ""),
        # Arabic name (Nord Industrie, HQ Rabat != Work Tanger, email to verify)
        ("سلمى بناني", "salma@nord-ind.test", "Nord Industrie SARL", "Responsable RH",
         "Tanger", "MA", "Automobile", "Rabat", "MA", "nord-ind.test", "+212600445566", "",
         "Unavailable", "", "", "no", "no", "no", ""),
        # Arabic name + opposition (blocked + no_call)
        ("كريم التازي", "karim@sud-auto.test", "Sud Auto", "Responsable maintenance",
         "Casablanca", "MA", "Automobile", "Casablanca", "MA", "sud-auto.test", "", "",
         "Unavailable", "", "", "yes", "yes", "no", ""),
        # Missing email + bounced + LinkedIn
        ("Nadia Chraibi", "", "Atelier Sans Email", "Directrice industrielle",
         "Kénitra", "MA", "Automobile", "Kénitra", "MA", "atelier.test", "+212600778899", "",
         "Unavailable", "", "https://www.linkedin.com/in/nadia-chraibi", "no", "no", "yes", ""),
        # Company-only record (missing city & industry)
        ("", "", "Fonderie Incomplète", "", "", "MA", "", "", "", "fonderie.test", "", "+212522001122",
         "Unavailable", "", "", "no", "no", "no", ""),
    ]
    for r in specials:
        rows.append(",".join(f'"{c}"' if "," in c else c for c in r))
    # Fill up to 30 total records (25 on page 1, 5 on page 2)
    for i in range(1, 25):
        rows.append(
            f"Contact {i:02d},c{i:02d}@zen-ind-{i:02d}.test,Zen Industrie {i:02d},"
            f"Responsable production,Kénitra,MA,Automobile,Rabat,MA,zen-ind-{i:02d}.test,"
            f"+21260000{i:04d},,Unavailable,,,no,no,no,"
        )
    return "\n".join(rows) + "\n"


def _mount(page, tmp_path, *, csv_text=None, fail_search=False):
    db_path = tmp_path / book.FILE
    if csv_text:
        book.ingest(db_path, csv_text.encode("utf-8"), "fictif-mission03.csv")
    external = []
    requests = []
    state = {"fail_search": fail_search}

    def handle(route):
        parsed = urlsplit(route.request.url)
        if f"{parsed.scheme}://{parsed.netloc}" != ORIGIN:
            external.append(route.request.url)
            route.abort()
            return
        path = parsed.path
        if path == "/":
            route.fulfill(path=WEB / "index.html")
        elif path.startswith("/static/") and (WEB / path.removeprefix("/static/")).is_file():
            route.fulfill(path=WEB / path.removeprefix("/static/"))
        elif path == "/api/settings":
            route.fulfill(json={"brain_provider": "off", "ai_enabled": False})
        elif path == "/api/sellbird/status":
            route.fulfill(json={"running": False, "ai_enabled": False})
        elif path == "/api/directory/titles":
            route.fulfill(json={"titles": book.saved_titles(db_path)})
        elif path == "/api/directory/metadata":
            route.fulfill(json={"inbox": str(tmp_path / book.INBOX)})
        elif path == "/api/directory/search":
            body = json.loads(route.request.post_data or "{}")
            requests.append(("search", body))
            if state["fail_search"]:
                route.fulfill(status=500, json={"success": False, "message": "Erreur de lecture simulée."})
                return
            route.fulfill(json=book.search(db_path, body))
        elif path == "/api/directory/personal":
            body = json.loads(route.request.post_data or "{}")
            requests.append(("personal", body))
            try:
                route.fulfill(json=book.save_private_work(db_path, body))
            except ValueError as exc:
                route.fulfill(status=400, json={"success": False, "message": str(exc)})
        else:
            route.fulfill(json={})

    page.route("**/*", handle)
    return db_path, requests, external, state


def test_dense_list_honest_quality_no_leaks_and_quick_favorite(browser, tmp_path):
    csv_text = _build_30_csv()
    page = browser.new_page(locale="fr-MA", viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    db_path, requests, external, _ = _mount(page, tmp_path, csv_text=csv_text)

    # Pre-seed favorite + both drafts on Homonym 1 (Atlas Auto Kenitra)
    youssef = book.search(db_path, {"keywords": "youssef.k@atlas-auto.test"})["items"][0]
    book.save_private_work(db_path, {"id": youssef["id"], "updated": youssef["updated"], "revision": 0, "saved": True})
    book.save_private_work(db_path, {
        "id": youssef["id"], "updated": youssef["updated"],
        "draft_kind": "commercial", "draft": "SECRET_COMM_TEXT_771", "draft_revision": 0,
    })
    book.save_private_work(db_path, {
        "id": youssef["id"], "updated": youssef["updated"],
        "draft_kind": "application", "draft": "SECRET_APP_TEXT_882", "draft_revision": 0,
    })

    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-list .dir-record")).to_have_count(25)
        expect(page.locator("#dir-stats")).to_contain_text("29 personnes")
        expect(page.locator("#dir-stats")).to_contain_text("29 entreprises distinctes")
        expect(page.locator("#dir-page")).to_contain_text("Page 1 / 2 · 1–25 sur 29")

        # Neutral badges only: NO draft text, application text, or private notes leaked in table.
        table_text = page.locator("#dir-list").inner_text()
        assert "SECRET_COMM_TEXT_771" not in table_text
        assert "SECRET_APP_TEXT_882" not in table_text
        assert "NOTE_CONFIDENTIELLE_991" not in table_text
        assert "Brouillon" in table_text
        assert "Ma liste" in table_text
        assert "Siège : Casablanca, Maroc" in table_text
        assert "Vérifié selon la source" in table_text
        assert "E-mail estimé" in table_text
        assert "E-mail à vérifier" in table_text
        assert "Rebond signalé" in table_text
        assert "Ne pas appeler" in table_text
        assert "Désinscrit" in table_text
        assert "سلمى بناني" in table_text

        # Zero nested buttons inside .dir-record.
        assert page.locator(".dir-record button").count() == 0

        # Quick favorite button is a distinct sibling: toggling never opens the editor nor wipes drafts.
        fav_btn = page.locator(f'.dir-row-fav[data-fav-id="{youssef["id"]}"]')
        expect(fav_btn).to_have_attribute("aria-pressed", "true")
        fav_btn.click()
        expect(fav_btn).to_have_attribute("aria-pressed", "false")
        expect(page.locator("#dir-editor")).not_to_be_visible()
        reloaded = book.search(db_path, {"keywords": "youssef.k@atlas-auto.test"})["items"][0]
        assert reloaded["personal"]["drafts"]["commercial"]["draft"] == "SECRET_COMM_TEXT_771"
        assert reloaded["personal"]["drafts"]["application"]["draft"] == "SECRET_APP_TEXT_882"
        # Restore favorite for subsequent checks
        fav_btn.click()
        expect(fav_btn).to_have_attribute("aria-pressed", "true")

        # Companies view: domain, industry, HQ vs work location, distinct companies vs records.
        page.locator("#dir-tab-companies").click()
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-stats")).to_contain_text("30 entreprises")
        expect(page.locator("#dir-stats")).to_contain_text("30 fiches")
        comp_text = page.locator("#dir-list").inner_text()
        assert "atlas-auto.test" in comp_text
        assert "Siège : Casablanca, Maroc" in comp_text
        assert "Travail : Kénitra, Maroc" in comp_text
        assert not errors, f"JS errors: {errors}"
        assert not external, f"Unexpected external requests: {external}"
    finally:
        page.close()


def test_pagination_focus_return_and_last_page_removal(browser, tmp_path):
    csv_text = _build_30_csv()
    page = browser.new_page(locale="fr-MA", viewport={"width": 1093, "height": 614})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    db_path, _, external, _ = _mount(page, tmp_path, csv_text=csv_text)

    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-page")).to_contain_text("Page 1 / 2 · 1–25 sur 29")

        # Navigate to page 2, open a row, confirm active indicator & exact focus return on Escape.
        page.locator("#dir-next").click()
        expect(page.locator("#dir-page")).to_contain_text("Page 2 / 2 · 26–29 sur 29")
        target = page.locator("#dir-list .dir-record").nth(2)
        target_id = target.get_attribute("data-card-id")
        target.click()
        expect(page.locator("#dir-editor")).to_be_visible()
        expect(page.locator(f'.dir-item[data-card-id="{target_id}"]')).to_have_class("dir-item is-active")
        page.keyboard.press("Escape")
        expect(page.locator("#dir-editor")).not_to_be_visible()
        expect(page.locator(f'.dir-record[data-card-id="{target_id}"]')).to_be_focused()

        # Modifying a filter invalidates results and never resurrects the old list.
        page.locator("#dir-city").fill("Rabat")
        expect(page.locator("#dir-list")).to_be_empty()
        expect(page.locator("#dir-start")).to_be_visible()

        # Favorite 26 contacts so "Ma liste uniquement" has 2 pages (25 on p1, 1 on p2).
        all_people = book.search(db_path, {"entity": "people", "page": 1})["items"]
        p2_people = book.search(db_path, {"entity": "people", "page": 2})["items"]
        for c in [*all_people, p2_people[0]]:
            book.save_private_work(db_path, {"id": c["id"], "updated": c["updated"], "revision": 0, "saved": True})

        page.locator(".dir-reset-btn").click()
        page.locator("#dir-saved").check()
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-page")).to_contain_text("Page 1 / 2 · 1–25 sur 26")
        page.locator("#dir-next").click()
        expect(page.locator("#dir-page")).to_contain_text("Page 2 / 2 · 26–26 sur 26")

        # Remove sole item on page 2 from inside the editor -> clamps back to page 1 & restores focus to a surviving row.
        sole_row = page.locator("#dir-list .dir-record").first
        sole_row.click()
        page.locator("#dir-bookmark").click()
        expect(page.locator("#dir-page")).to_contain_text("Page 1 / 1 · 1–25 sur 25")
        page.keyboard.press("Escape")
        expect(page.locator("#dir-editor")).not_to_be_visible()
        focused_is_row = page.evaluate("() => Boolean(document.activeElement?.classList?.contains('dir-record'))")
        assert focused_is_row, "Focus must move to a surviving row after last page collapses"
        assert not errors, f"JS errors: {errors}"
        assert not external, f"Unexpected external requests: {external}"
    finally:
        page.close()


def test_five_empty_and_error_states_are_distinct(browser, tmp_path):
    # 1. Empty base
    p_empty = browser.new_page(locale="fr-MA", viewport={"width": 1093, "height": 614})
    _mount(p_empty, tmp_path / "empty")
    try:
        p_empty.goto(f"{ORIGIN}/#directory")
        p_empty.locator("#dir-search-btn").click()
        expect(p_empty.locator("#dir-list")).to_contain_text("Votre base est prête")
        expect(p_empty.locator("#dir-empty-import")).to_be_visible()
    finally:
        p_empty.close()

    # 2–5. Populated base: empty list w/ local matches, restrictive filter (with & without country), error state
    p = browser.new_page(locale="fr-MA", viewport={"width": 1093, "height": 614})
    _, _, _, state = _mount(p, tmp_path / "pop", csv_text=_build_30_csv())
    try:
        p.goto(f"{ORIGIN}/#directory")
        p.locator("#dir-saved").check()
        p.locator("#dir-search-btn").click()
        expect(p.locator("#dir-list")).to_contain_text("Votre liste est vide")
        expect(p.locator("#dir-search-pc")).to_be_visible()

        # Restrictive filter WITH country=MA -> shows "Tous les pays"
        p.locator("#dir-saved").uncheck()
        p.locator("#dir-query").fill("introuvable-xyz-999")
        p.locator("#dir-search-btn").click()
        expect(p.locator("#dir-list")).to_contain_text("Aucun résultat pour ces filtres")
        expect(p.locator("#dir-all-countries")).to_be_visible()

        # Restrictive filter with country="" (already "Tous les pays") -> does NOT offer "Tous les pays"
        p.locator("#dir-country").select_option("")
        p.locator("#dir-search-btn").click()
        expect(p.locator("#dir-list")).to_contain_text("Aucun résultat pour ces filtres")
        expect(p.locator("#dir-all-countries")).to_have_count(0)
        expect(p.locator("#dir-clear-filters")).to_be_visible()

        # Error state with Retry
        state["fail_search"] = True
        p.locator("#dir-search-btn").click()
        expect(p.locator("#dir-list")).to_contain_text("Erreur lors de la recherche")
        expect(p.locator("#dir-retry-btn")).to_be_visible()
        state["fail_search"] = False
        p.locator("#dir-retry-btn").click()
        expect(p.locator("#dir-list")).to_contain_text("Aucun résultat pour ces filtres")
    finally:
        p.close()


def test_after_captures_themes_languages_sizes_and_200pct(browser, tmp_path):
    captures = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", tmp_path)) / "apres"
    captures.mkdir(parents=True, exist_ok=True)
    csv_text = _build_30_csv()
    errors = []
    matrix = [
        ("apres-people-1366x768-fr-dark.png", 1366, 768, "fr", "dark", 100, "people", False),
        ("apres-people-768x512-fr-light.png", 768, 512, "fr", "light", 100, "people", False),
        ("apres-companies-1093x614-en-dark.png", 1093, 614, "en", "dark", 100, "companies", False),
        ("apres-card-read-1093x614-fr-dark.png", 1093, 614, "fr", "dark", 100, "people", True),
        ("apres-people-1093x614-fr-dark-200pct.png", 1093, 614, "fr", "dark", 200, "people", False),
    ]
    for name, w, h, lang, theme, zoom, tab, open_card in matrix:
        page = browser.new_page(locale="fr-MA" if lang == "fr" else "en-US", viewport={"width": w, "height": h})
        page.on("pageerror", lambda e: errors.append(f"{name}: {e}"))
        db_path, _, external, _ = _mount(page, tmp_path / name.replace(".", "_"), csv_text=csv_text)
        youssef = book.search(db_path, {"keywords": "youssef.k@atlas-auto.test"})["items"][0]
        book.save_private_work(db_path, {"id": youssef["id"], "updated": youssef["updated"], "revision": 0, "saved": True})
        book.save_private_work(db_path, {
            "id": youssef["id"], "updated": youssef["updated"],
            "draft_kind": "commercial", "draft": "Brouillon commercial fictif", "draft_revision": 0,
        })
        book.save_private_work(db_path, {
            "id": youssef["id"], "updated": youssef["updated"],
            "draft_kind": "application", "draft": "Candidature spontanée fictive", "draft_revision": 0,
        })
        try:
            page.goto(f"{ORIGIN}/#directory")
            page.evaluate(f"sellbirdI18n.setLang('{lang}'); setTheme('{theme}');")
            if zoom == 200:
                page.evaluate("document.documentElement.style.fontSize = '200%'")
            if tab == "companies":
                page.locator("#dir-tab-companies").click()
            page.locator("#dir-search-btn").click()
            expect(page.locator("#dir-list .dir-record").first).to_be_visible()
            if zoom == 100:
                overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                assert overflow <= 2, f"{name}: horizontal overflow {overflow}px"
            if open_card:
                page.locator("#dir-list .dir-record").filter(has_text="Youssef Alami").first.click()
                expect(page.locator("#dir-editor")).to_be_visible()
                expect(page.locator("#dir-editor-badges")).to_contain_text("Ma liste")
                expect(page.locator("#dir-editor-badges")).to_contain_text("Brouillon commercial")
                expect(page.locator("#dir-editor-badges")).to_contain_text("Candidature spontanée")
            page.wait_for_timeout(150)
            page.screenshot(path=str(captures / name), full_page=False)
            assert not external, f"{name}: unexpected external requests {external}"
        finally:
            page.close()
    assert not errors, f"JS errors across after captures: {errors}"


def test_failed_page_does_not_restore_previous_results_on_language_change(browser, tmp_path):
    page = browser.new_page(locale="fr-MA", viewport={"width": 1093, "height": 614})
    _, _, _, state = _mount(page, tmp_path, csv_text=_build_30_csv())
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.locator("#dir-search-btn").click()
        expect(page.locator(".dir-record")).to_have_count(25)
        state["fail_search"] = True
        page.locator("#dir-next").click()
        expect(page.locator("#dir-retry-btn")).to_be_visible()
        page.evaluate("sellbirdI18n.setLang('en')")
        expect(page.locator(".dir-record")).to_have_count(0, timeout=1200)
        expect(page.locator("#dir-pages")).to_be_hidden()
        expect(page.locator("#dir-retry-btn")).to_have_text("Retry")
        state["fail_search"] = False
        page.locator("#dir-retry-btn").click()
        expect(page.locator("#dir-page")).to_contain_text("Page 2 / 2")
    finally:
        page.close()
