from urllib.parse import urlsplit

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_dashboard_signals import client  # noqa: F401
from tests.test_prospecting_browser import ORIGIN, WEB


def test_local_roles_are_distinct_and_have_no_contact_fields(client):
    url = "/api/directory/"
    assert client.post(url+"titles").json()["titles"] == []
    body = {"filename": "demo.csv", "text": "Name,Email,Title\n"
            "Demo,a@example.test,Responsable énergie\nDemo,b@example.test,Responsable energie\n"
            "Demo,c@example.test,c@example.test\nDemo,d@example.test,"}
    assert client.post(url+"import", json=body).json()["added"] == 4
    data = client.post(url+"titles").json()
    assert len(data["titles"]) == 1
    assert data["titles"][0] in ("Responsable énergie", "Responsable energie")
    assert "@" not in str(data)


def test_role_picker_handles_multiple_choices_custom_titles_and_free_text(browser):
    page = browser.new_page(locale="fr-MA", color_scheme="dark", viewport={"width": 1150, "height": 800})

    def route_api(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            return route.fulfill(path=WEB / "index.html")
        if path.startswith("/static/"):
            return route.fulfill(path=WEB / path.removeprefix("/static/"))
        if path == "/api/directory/titles":
            return route.fulfill(json={"titles": ["Responsable énergie", "responsable technique"]})
        return route.fulfill(json={})

    page.route(f"{ORIGIN}/**", route_api)
    try:
        page.goto(ORIGIN + "/#discover")
        field = page.locator("#disc-titles")
        options = page.locator("#job-title-list [role=option]")
        field.fill("resp")
        expect(options.first).to_have_text("Responsable maintenance")
        expect(options.nth(1)).to_have_text("Responsable technique")
        options.first.click()
        field.press_sequentially("; RESP")
        expect(options.first).to_have_text("Responsable technique")
        assert all(t.lower().startswith("resp") for t in options.all_inner_texts())
        field.press("ArrowDown")
        field.press("Enter")
        expect(field).to_have_value("Responsable maintenance; Responsable technique")
        field.fill("Responsable ene")
        expect(options.first).to_have_text("Responsable énergie")
        field.press("Escape")
        expect(field).to_have_attribute("aria-expanded", "false")
        field.fill("Poste libre")
        expect(field).to_have_value("Poste libre")
        expect(page.locator("#job-title-list")).not_to_be_visible()
    finally:
        page.close()
