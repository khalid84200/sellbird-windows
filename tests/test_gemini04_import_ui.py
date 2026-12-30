"""Mission 04 browser tests: guided 4-step CSV import, column correction, safety, async invalidation & captures."""
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from sellbird import directory as book
from tests.test_card_host import browser  # noqa: F401
from tests.test_prospecting_browser import ORIGIN, WEB


HOMEMADE_CSV = (
    "MonPrenom;MonNom;MaFonction;MaSociete;MonMail;VillePoste;VilleSiege;PaysPoste;TelDirect;StandardTel\n"
    "Salma;Benani;Directrice d’usine;Atlas Auto;salma@atlas.test;Kénitra;Casablanca;MA;+212600112233;+212500112200\n"
    "سلمى;العلمي;Responsable RH;Med Pièces;salma2@med.test;Tanger;Rabat;MA;+212600445566;+212500334400\n"
)

APOLLO_CSV = (
    "First Name,Last Name,Title,Company Name,Email,Email Status,City,Country,Company City,Company Country,Corporate Phone\n"
    "Nadia,Chraibi,Directrice technique,Nord Ind,nadia@nord.test,Verified,Kénitra,Morocco,Rabat,Morocco,+212500778899\n"
    "Karim,Tazi,Plant Manager,Sud Auto,karim@sud.test,Extrapolated,Tanger,Morocco,Tanger,Morocco,+212500990011\n"
)

XSS_CSV = (
    "<img src=x onerror=\"window.__xss=1\">,<script>window.__xss=2</script>,Company,Email\n"
    "<b>Raw</b>,<svg onload=\"window.__xss=3\">,Safe Co,safe@safe.test\n"
)


def _mount(page, tmp_path, *, delay_preview_match=None, delay_import_s=0.0):
    db_path = tmp_path / book.FILE
    calls = []
    shared_calls = []
    external = []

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
        elif path.startswith("/api/shared-catalog/"):
            shared_calls.append(path)
            route.fulfill(json={"enabled": False, "authenticated": False, "state_kind": "server_absent"})
        elif path == "/api/settings":
            route.fulfill(json={"brain_provider": "off", "ai_enabled": False})
        elif path == "/api/sellbird/status":
            route.fulfill(json={"running": False, "ai_enabled": False})
        elif path == "/api/directory/metadata":
            route.fulfill(json={"inbox": str(tmp_path / book.INBOX)})
        elif path == "/api/directory/titles":
            route.fulfill(json={"titles": book.saved_titles(db_path)})
        elif path == "/api/directory/search":
            body = json.loads(route.request.post_data or "{}")
            calls.append(("search", body))
            route.fulfill(json=book.search(db_path, body))
        elif path == "/api/directory/inspect":
            body = json.loads(route.request.post_data or "{}")
            calls.append(("inspect", body))
            try:
                route.fulfill(json=book.inspect_csv(db_path, body["text"].encode("utf-8")))
            except ValueError as exc:
                route.fulfill(status=400, json={"success": False, "message": str(exc)})
        elif path == "/api/directory/preview":
            body = json.loads(route.request.post_data or "{}")
            calls.append(("preview", body))
            if delay_preview_match and delay_preview_match(body):
                time.sleep(0.35)
            try:
                route.fulfill(json=book.ingest(
                    db_path, body["text"].encode("utf-8"), body["filename"],
                    preview=True, modified=body.get("modified"), mapping=body.get("mapping"),
                ))
            except ValueError as exc:
                route.fulfill(status=400, json={"success": False, "message": str(exc)})
        elif path == "/api/directory/import":
            body = json.loads(route.request.post_data or "{}")
            calls.append(("import", body))
            if delay_import_s > 0:
                time.sleep(delay_import_s)
            try:
                route.fulfill(json=book.ingest(
                    db_path, body["text"].encode("utf-8"), body["filename"],
                    preview=False, modified=body.get("modified"), mapping=body.get("mapping"),
                ))
            except ValueError as exc:
                route.fulfill(status=400, json={"success": False, "message": str(exc)})
        else:
            route.fulfill(json={})

    page.route("**/*", handle)
    return db_path, calls, shared_calls, external


def test_guided_mapping_error_recovery_i18n_theme_and_search(browser, tmp_path):
    page = browser.new_page(locale="fr-FR", viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    db_path, calls, shared_calls, external = _mount(page, tmp_path, delay_import_s=0.15)
    try:
        # Start with the import options on the initial search tab.
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
        page.locator("#sc-import-options").click()
        expect(page.locator("#import-choice")).to_be_visible()
        page.locator("#import-local").click()
        expect(page.locator("#dir-uploader")).to_be_visible()
        expect(page.locator("#dir-uploader .dir-import-dest")).to_contain_text("Base privée")

        # Load homemade CSV with unknown headers -> goes directly to Step 2 (Colonnes).
        page.locator("#dir-file").set_input_files({
            "name": "maison.csv", "mimeType": "text/csv", "buffer": HOMEMADE_CSV.encode("utf-8"),
        })
        expect(page.locator("#dir-mapping-panel")).to_be_visible()
        expect(page.locator('#dir-import-steps li[data-step="2"]')).to_have_attribute("aria-current", "step")
        expect(page.locator("#dir-run-preview")).to_be_disabled()
        expect(page.locator("#dir-confirm")).to_be_disabled()

        # Intentionally map two columns to 'email' -> duplicate error shown, preview blocked, valid choices preserved.
        sels = page.locator("#dir-mapping-list select")
        sels.nth(0).select_option("first_name")
        sels.nth(1).select_option("last_name")
        sels.nth(2).select_option("title")
        sels.nth(3).select_option("company")
        sels.nth(4).select_option("email")
        sels.nth(5).select_option("email")
        expect(page.locator("#dir-mapping-list .dir-map-row.has-issue")).to_have_count(2)
        expect(page.locator("#dir-run-preview")).to_be_disabled()

        # Switch language to EN and theme to light mid-mapping -> all selections preserved!
        page.evaluate("sellbirdI18n.setLang('en'); setTheme('light');")
        expect(sels.nth(0)).to_have_value("first_name")
        expect(sels.nth(3)).to_have_value("company")
        expect(sels.nth(4)).to_have_value("email")
        expect(sels.nth(5)).to_have_value("email")
        expect(page.locator("#dir-mapping-list")).to_contain_text("Multiple columns map to the same field")

        # Back to FR + dark, fix remaining columns.
        page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
        sels.nth(5).select_option("city")
        sels.nth(6).select_option("company_city")
        sels.nth(7).select_option("country")
        sels.nth(8).select_option("phone")
        sels.nth(9).select_option("company_phone")
        expect(page.locator("#dir-mapping-list .dir-map-row.has-issue")).to_have_count(0)
        expect(page.locator("#dir-run-preview")).to_be_enabled()

        # Preview writes zero records.
        page.locator("#dir-run-preview").click()
        expect(page.locator('#dir-import-steps li[data-step="3"]')).to_have_attribute("aria-current", "step")
        expect(page.locator("#dir-preview")).to_contain_text("Lignes de données")
        expect(page.locator("#dir-preview")).to_contain_text("ne prouve pas un doublon")
        assert not db_path.exists() or book.search(db_path, {})["total"] == 0

        # Confirm with rapid double click -> only ONE import request!
        page.evaluate("() => { const b = document.getElementById('dir-confirm'); b.click(); b.click(); }")
        expect(page.locator("#dir-import-done")).to_be_visible()
        expect(page.locator('#dir-import-steps li[data-step="4"]')).to_have_attribute("aria-current", "step")
        expect(page.locator("#dir-done-summary")).to_contain_text("Import terminé sur ce PC")
        assert len([c for c in calls if c[0] == "import"]) == 1

        # Return to Prospecting and verify imported records (including Arabic name).
        page.locator("#dir-done-search").click()
        expect(page.locator("#dir-uploader")).to_be_hidden()
        page.locator("#dir-search-btn").click()
        expect(page.locator("#dir-list .dir-record")).to_have_count(2)
        assert "سلمى العلمي" in page.locator("#dir-list").inner_text()

        # Reopen & re-import same file -> detected as already imported (known).
        page.locator("#dir-import-options").click()
        page.locator("#import-local").click()
        page.locator("#dir-file").set_input_files({
            "name": "maison.csv", "mimeType": "text/csv", "buffer": HOMEMADE_CSV.encode("utf-8"),
        })
        expect(page.locator("#dir-preview")).to_contain_text("déjà été importé")
        expect(page.locator("#dir-confirm")).to_be_disabled()
        # No shared catalog calls & no JS errors or external requests.
        assert not [c for c in shared_calls if "import" in c]
        assert not errors, f"JS errors: {errors}"
        assert not external, f"Unexpected external requests: {external}"
    finally:
        page.close()


def test_xss_plain_text_cancel_and_delayed_preview_invalidation(browser, tmp_path):
    page = browser.new_page(locale="fr-FR", viewport={"width": 1093, "height": 614})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    db_path, _, _, external = _mount(
        page, tmp_path,
        delay_preview_match=lambda b: b.get("filename") == "slow.csv",
    )
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr');")
        page.locator("#sc-import-options").click()
        page.locator("#import-local").click()

        # HTML-like headers and values must render strictly as plain text with zero XSS.
        page.locator("#dir-file").set_input_files({
            "name": "xss.csv", "mimeType": "text/csv", "buffer": XSS_CSV.encode("utf-8"),
        })
        expect(page.locator("#dir-back-columns")).to_be_visible()
        page.locator("#dir-back-columns").click()
        expect(page.locator("#dir-mapping-panel")).to_be_visible()
        assert page.evaluate("() => window.__xss || 0") == 0
        expect(page.locator("#dir-mapping-list")).to_contain_text("<img src=x onerror=")
        expect(page.locator("#dir-mapping-list")).to_contain_text("<b>Raw</b>")

        # Cancel via Escape writes zero cards and zero import records.
        page.keyboard.press("Escape")
        expect(page.locator("#dir-uploader")).to_be_hidden()
        assert book.search(db_path, {})["total"] == 0
        with book.connect(db_path) as db:
            assert db.execute("SELECT count(*) FROM imports").fetchone()[0] == 0

        # File replacement mid-preview ignores delayed response from slow.csv.
        page.locator("#dir-import-options").click()
        page.locator("#import-local").click()
        page.locator("#dir-file").set_input_files({
            "name": "slow.csv", "mimeType": "text/csv", "buffer": APOLLO_CSV.encode("utf-8"),
        })
        page.wait_for_timeout(50)
        page.locator("#dir-file").set_input_files({
            "name": "fast.csv", "mimeType": "text/csv",
            "buffer": b"Company,Email\nFastCo,fast@fast.test\n",
        })
        page.wait_for_timeout(450)
        expect(page.locator("#dir-preview .dir-preview-stat strong").first).to_have_text("1")
        assert "Nadia" not in page.locator("#dir-preview").inner_text()
        assert not errors, f"JS errors: {errors}"
        assert not external, f"Unexpected external requests: {external}"
    finally:
        page.close()


def test_after_captures_mapping_preview_and_responsive(browser, tmp_path):
    captures = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", tmp_path)) / "apres"
    captures.mkdir(parents=True, exist_ok=True)
    errors = []
    cases = [
        ("apres-mapping-1366x768-fr-dark.png", 1366, 768, "fr", "dark", 100, HOMEMADE_CSV, "mapping"),
        ("apres-mapping-768x512-en-light.png", 768, 512, "en", "light", 100, HOMEMADE_CSV, "mapping"),
        ("apres-preview-1093x614-fr-dark.png", 1093, 614, "fr", "dark", 100, APOLLO_CSV, "preview"),
        ("apres-done-1093x614-fr-light.png", 1093, 614, "fr", "light", 100, APOLLO_CSV, "done"),
        ("apres-mapping-1093x614-fr-dark-200pct.png", 1093, 614, "fr", "dark", 200, HOMEMADE_CSV, "mapping"),
    ]
    for name, w, h, lang, theme, zoom, csv_data, stage in cases:
        page = browser.new_page(locale="fr-MA" if lang == "fr" else "en-US", viewport={"width": w, "height": h})
        page.on("pageerror", lambda e: errors.append(f"{name}: {e}"))
        _, _, _, external = _mount(page, tmp_path / name.replace(".", "_"))
        try:
            page.goto(f"{ORIGIN}/#directory")
            page.evaluate(f"sellbirdI18n.setLang('{lang}'); setTheme('{theme}');")
            if zoom == 200:
                page.evaluate("document.documentElement.style.fontSize = '200%'")
            page.locator("#sc-import-options").click()
            page.locator("#import-local").click()
            page.locator("#dir-file").set_input_files({
                "name": "sample.csv", "mimeType": "text/csv", "buffer": csv_data.encode("utf-8"),
            })
            if stage == "mapping":
                expect(page.locator("#dir-mapping-panel")).to_be_visible()
            elif stage == "preview":
                expect(page.locator("#dir-confirm")).to_be_enabled()
            elif stage == "done":
                expect(page.locator("#dir-confirm")).to_be_enabled()
                page.locator("#dir-confirm").click()
                expect(page.locator("#dir-import-done")).to_be_visible()
            if zoom == 100:
                overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                assert overflow <= 2, f"{name}: horizontal overflow {overflow}px"
            page.wait_for_timeout(150)
            page.screenshot(path=str(captures / name), full_page=False)
            assert not external, f"{name}: unexpected external requests {external}"
        finally:
            page.close()
    assert not errors, f"JS errors in captures: {errors}"
