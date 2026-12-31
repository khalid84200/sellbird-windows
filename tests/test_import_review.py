"""Checks at the boundaries between Windows imports, browser and watched folder."""
import hashlib
from pathlib import Path
import pytest
from playwright.sync_api import expect

from sellbird import directory
from tests.test_dashboard_signals import client  # noqa: F401
from tests.test_card_host import browser  # noqa: F401
from tests.test_gemini04_import_ui import ORIGIN, _mount


def test_automatic_direct_phone_stays_compatible(tmp_path):
    raw = (b"Name,Email,Company,Work Direct Phone,Mobile Phone\n"
           b"Salma Test,salma@qa.test,Atlas,0522112233,0666334455\n")
    path = tmp_path / directory.FILE
    # The guided mapper must explicitly resolve this overlap.
    assert not directory.inspect_csv(path, raw)["auto_ready"]
    directory.ingest(path, raw, "auto.csv")
    assert directory.search(path, {})["items"][0]["phone"] == "0522112233"


def test_delimiter_ignores_punctuation_inside_header(tmp_path):
    raw = b'Company;"Notes, remarks, comments";Email\nAtlas;Note;atlas@qa.test\n'
    info = directory.inspect_csv(tmp_path / directory.FILE, raw)
    assert info["column_count"] == 3
    assert next(directory.parse_csv(raw, mapping=["company", "notes", "email"]))["notes"] == "Note"


def test_ambiguous_mapping_indices_rejected(client):
    body = {"filename": "custom.csv", "text": "X,Y\nAtlas,atlas@qa.test\n",
            "mapping": {"0": "notes", "00": "company", "1": "email"}}
    assert client.post("/api/directory/preview", json=body).status_code == 400


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp1252"])
def test_manual_file_matches_watched_bytes(browser, tmp_path, client, encoding):
    raw = "Company;City;Email\r\nAtelier;Kénitra;test@qa.test\r\n".encode(encoding)
    page = browser.new_page(viewport={"width": 1093, "height": 614})
    try:
        _mount(page, tmp_path)
        # Route the actual browser payload into the application API.
        replies = []
        def send(route):
            response = client.post(route.request.url.removeprefix(ORIGIN), json=route.request.post_data_json)
            replies.append(response.json())
            route.fulfill(status=response.status_code, json=replies[-1])
        page.route("**/api/directory/inspect", send)
        page.route("**/api/directory/preview", send)
        page.route("**/api/directory/import", send)
        page.goto(ORIGIN + "/#directory")
        # Isolated regression coverage for the legacy CSV reader.
        page.evaluate("sellbirdProspection.chooseScope(false); localDirectory.openImport()")
        page.locator("#dir-file").set_input_files({"name":"test.csv","mimeType":"text/csv","buffer":raw})
        confirm = page.locator("#dir-confirm")
        expect(confirm).to_be_enabled()
        assert replies[0]["digest"] == hashlib.sha256(raw).hexdigest()
        assert confirm.evaluate("""b => b.getBoundingClientRect().bottom <=
            document.querySelector('#dir-uploader').getBoundingClientRect().bottom""")
        confirm.click()
        expect(page.locator("#dir-import-done")).to_be_visible()
        from sellbird import dashboard
        path = Path(dashboard.DB_PATH).with_name(directory.FILE)
        assert directory.ingest(path, raw, "auto.csv")["known"]
        assert directory.search(path, {})["items"][0]["city"] == "Kénitra"
    finally:
        page.close()


def test_excel_direct_picker_cancel_and_reselect(browser, tmp_path, client):
    from sellbird.import_parser import build_xlsx_bytes
    raw = build_xlsx_bytes({"Contacts": [["First Name", "Email"], ["Test", "one@example.test"]]})
    workbook = {"name": "contacts.xlsx", "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": raw}
    page = browser.new_page(viewport={"width": 1093, "height": 614})
    try:
        _, _, _, external = _mount(page, tmp_path)
        page.route("**/api/shared-catalog/status", lambda r: r.fulfill(json={
            "authenticated": True, "enabled": True, "context_epoch": 2,
            "session": {"user_id": "reader", "active_team_id": "team", "teams": []}}))
        requests = []

        def analyze(route):
            requests.append(route.request.url.removeprefix(ORIGIN))
            response = client.post(requests[-1], json=route.request.post_data_json)
            route.fulfill(status=response.status_code, json=response.json())

        page.route("**/api/imports/batch/**", analyze)
        page.goto(ORIGIN + "/#directory")
        page.evaluate("sellbirdI18n.setLang('fr')")
        with page.expect_file_chooser() as picker:
            page.locator("#sc-open-import-btn").press("Enter")
        assert picker.value.is_multiple()
        assert ".xlsx" in picker.value.element.get_attribute("accept")
        picker.value.set_files([])
        expect(page.locator("#import-choice")).to_be_hidden()
        expect(page.locator("#dir-uploader")).to_be_hidden()
        assert not requests
        for button in ("#sc-open-import-btn", "#dir-import"):
            with page.expect_file_chooser() as picker:
                page.locator(button).click()
            picker.value.set_files(workbook)
            expect(page.locator(".ib-file-meta")).to_contain_text("Excel (.xlsx)")
            expect(page.locator("[data-ib-commit-only]")).to_be_disabled()
            page.keyboard.press("Escape")
            expect(page.locator("#dir-uploader")).to_be_hidden()
        assert requests == ["/api/imports/batch/analyze"] * 2
        assert not external
    finally:
        page.close()


def test_mixed_company_and_unknown_headers_require_review(tmp_path):
    raw = b"Identite,Adresse pro,Company\nNora QA,nora@qa.test,Atlas\n"
    assert not directory.inspect_csv(tmp_path / directory.FILE, raw)["auto_ready"]


def test_french_surname_and_first_name_and_legacy_encoding(tmp_path):
    path = tmp_path / directory.FILE
    text = "Nom;Prénom;Courriel\nTest;Inès;test@qa.test\n"
    info = directory.inspect_csv(path, text.encode())
    assert info["auto_ready"]
    assert [c["detected"] for c in info["columns"]] == ["last_name","first_name","email"]
    directory.ingest(path, text.encode(), "initial.csv")
    assert directory.search(path, {})["items"][0]["name"] == "Inès Test"
    for encoding in ("utf-8-sig", "cp1252"):
        assert directory.inspect_csv(path, text.encode(encoding))["known"]
        assert directory.ingest(path, text.encode(encoding), "watched.csv")["known"]


def test_mapping_accessibility_and_keyboard_at_200_percent(browser, tmp_path):
    page = browser.new_page(viewport={"width": 1093, "height": 614})
    try:
        _, calls, _, external = _mount(page, tmp_path)
        page.goto(ORIGIN + "/#directory")
        page.evaluate("sellbirdI18n.setLang('fr'); document.documentElement.style.fontSize='200%'")
        page.evaluate("sellbirdProspection.chooseScope(false); localDirectory.openImport()")
        page.locator("#dir-file").set_input_files({
            "name": "sample.csv", "mimeType": "text/csv",
            "buffer": b"Company,Email,Email\nAtlas,atlas@qa.test,autre@qa.test\n",
        })
        conflict = page.get_by_role("combobox", name="Correspondance pour colonne 2: Email")
        expect(conflict).to_be_focused()
        expect(conflict).to_have_accessible_description(
            "Plusieurs colonnes pointent vers le même champ. Choisissez une seule colonne ou sélectionnez Ignorer."
        )
        assert conflict.evaluate("s => s.clientWidth > s.closest('.dir-map-row').clientWidth * 0.85")
        conflict.press("Home")
        expect(page.locator("#dir-run-preview")).to_be_enabled()
        page.locator("#dir-run-preview").press("Enter")
        expect(page.locator("#dir-confirm")).to_be_enabled()
        page.locator("#dir-back-columns").press("Enter")
        expect(page.locator("#dir-mapping-list select").first).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.locator("#dir-uploader")).to_be_hidden()
        assert not external and not any(call[0] == "import" for call in calls)
    finally:
        page.close()
