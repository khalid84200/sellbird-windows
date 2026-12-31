"""Integration checks for concurrent clients and Windows text enlargement."""
import pytest
from playwright.sync_api import expect
from sellbird import directory as book
from tests.test_card_host import browser  # noqa: F401
from tests.test_dashboard_signals import client  # noqa: F401
from tests.test_gemini02_ui import _mount_real_directory, SEED_CSV, ORIGIN


def test_same_clock_tick_rejects_stale_card_and_draft(tmp_path, monkeypatch):
    db = tmp_path / book.FILE
    monkeypatch.setattr(book, "timestamp", lambda: "2026-12-21T18:00:00.000000+00:00")
    book.ingest(db, SEED_CSV.encode(), "sample.csv")
    def read():
        return book.search(db, {"keywords": "salma@auto-k.test"})["items"][0]
    first = read()
    current = first
    for city in ("Tanger", "Rabat"):
        with book.connect(db, True) as conn:
            book.save(conn, dict(current, city=city), "", current["id"], current["updated"])
        latest = read()
        assert latest["updated"] > current["updated"]
        current = latest
    with book.connect(db, True) as conn, pytest.raises(ValueError):
        book.save(conn, first, "", first["id"], first["updated"])
    with pytest.raises(ValueError):
        book.save_private_work(db, dict(id=first["id"], updated=first["updated"],
                                        draft_kind="application", draft_revision=0, draft="Stale"))
    assert read()["city"] == "Rabat"


def test_stale_combined_edit_cannot_overwrite_new_draft(tmp_path):
    db = tmp_path / book.FILE
    book.ingest(db, SEED_CSV.encode(), "sample.csv")
    def read():
        return book.search(db, {"keywords": "salma@auto-k.test"})["items"][0]
    row = read()
    card = {"id": row["id"], "updated": row["updated"]}
    old = dict(card, revision=0, saved=True, draft="Earlier")
    book.save_private_work(db, dict(card, draft_kind="commercial", draft_revision=0, draft="New"))
    with pytest.raises(ValueError, match="changé"):
        book.save_private_work(db, old)
    assert read()["personal"]["draft"] == "New"
    assert not read()["personal"]["saved"]
    old["revision"] = read()["personal"]["revision"]
    book.save_private_work(db, old)
    assert read()["personal"]["drafts"]["commercial"]["draft"] == "Earlier"
    with pytest.raises(ValueError, match="changé"):
        book.save_private_work(db, dict(card, draft_kind="commercial", draft_revision=1, draft="Stale"))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_enlarged_fields_and_chip_selection(browser, tmp_path, theme):
    page = browser.new_page(viewport={"width": 1093, "height": 614})
    try:
        _, requests, external = _mount_real_directory(page, tmp_path)
        page.goto(f"{ORIGIN}/#directory")
        page.locator("#scope-local").click()
        page.evaluate("(t) => {sellbirdI18n.setLang('fr'); setTheme(t); document.documentElement.style.fontSize='200%'}", theme)
        expect(page.locator("#dir-results-head")).to_be_visible()
        initial_requests = list(requests)
        assert len(initial_requests) == 1 and initial_requests[0][0] == "search"
        assert initial_requests[0][1]["country"] == ""
        role = page.locator("#dir-role")
        role.press_sequentially("resp")
        page.locator("#job-title-list [role=option]").first.click()
        expect(role).to_have_value("")
        expect(page.locator("#dir-active-chips")).to_contain_text("Responsable maintenance")
        assert page.locator(".dir-chip-edit").first.evaluate(
            "e=>getComputedStyle(e).fontSize === getComputedStyle(e.parentElement).fontSize")
        assert requests == initial_requests and not external
        for selector in ("#dir-role", "#dir-city", "#dir-country"):
            assert page.locator(selector).evaluate("e=>e.clientWidth/parseFloat(getComputedStyle(e).fontSize)") >= 8
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 2
    finally:
        page.close()


def test_resume_application_after_reload_and_toggle_favorite(browser, client):
    """Drive the UI through the dashboard's authenticated directory routes."""
    from urllib.parse import urlsplit
    from tests.test_prospecting_browser import WEB
    assert client.post("/api/directory/import", json={"filename": "qa.csv", "text": SEED_CSV}).status_code == 200
    page = browser.new_page(viewport={"width": 1093, "height": 614})
    external, errors = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            external.append(url.netloc)
            route.abort()
        elif url.path == "/":
            route.fulfill(path=WEB / "index.html")
        elif url.path.startswith("/static/") and (WEB / url.path[8:]).is_file():
            route.fulfill(path=WEB / url.path[8:])
        elif url.path.startswith("/api/directory/"):
            res = client.request(req.method, url.path, content=req.post_data or "",
                                 headers={"Content-Type": "application/json"})
            route.fulfill(status=res.status_code, content_type="application/json", body=res.content)
        else:
            route.fulfill(json={})

    page.route("**/*", serve)
    q = page.locator
    try:
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdI18n.setLang('fr')")
        for visit in range(2):
            if visit:
                page.reload()
            else:
                q('.navitem[data-place="contacts"]').click()
            q(".dir-record").filter(has_text="Salma Benani").click()
            q("#dir-compose").click()
            if not visit:
                q("#dir-draft-kind-application").click()
                q("#dir-draft").fill("Candidature privée")
                q("#dir-save-personal").click()
                expect(q("#dir-mode")).to_contain_text("Lecture")
                q("#dir-editor [data-close]").click()
        expect(q("#dir-draft-kind-application")).to_have_attribute("aria-selected", "true")
        expect(q("#dir-draft")).to_have_value("Candidature privée")
        q("#dir-draft-kind-commercial").click()
        expect(q("#dir-draft")).to_have_value("")
        q("#dir-draft").fill("Présentation commerciale")
        q("#dir-save-personal").click()
        expect(q("#dir-mode")).to_contain_text("Lecture")
        q("#dir-bookmark").click()
        expect(q("#dir-bookmark")).to_have_attribute("aria-pressed", "true")
        item = client.post("/api/directory/search", json={"saved": True}).json()["items"][0]
        drafts = item["personal"]["drafts"]
        assert drafts["commercial"]["draft"] == "Présentation commerciale"
        assert drafts["application"]["draft"] == "Candidature privée"
        assert not external and not errors
    finally:
        page.close()
