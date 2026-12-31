"""Mission 04 (Helium) — Global Premium finish, controls reflection, routes, viewports & flows."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "sellbird" / "web"
ORIGIN = "http://sellbird.test"

LONG_COMPANY = "Compagnie Internationale de Maintenance Industrielle et Robotique du Nord-Ouest Atlantique SA"
LONG_EMAIL = "responsable.maintenance.industrielle.tangier.zone@atelier-robotique-atlantique-exemple.test"

ALL_SCREENS = [
    "today", "stat", "log",
    "directory", "discover", "signals",
    "prospects", "companies", "person",
    "outbox", "conversations", "leads", "texts", "mentions", "mentionsetup",
    "campaigns", "social",
    "calendar",
    "numbers", "usage",
    "setup", "suite", "company", "inboxes", "settings", "controls",
    "activity", "events", "texting", "records", "neveremail", "limits", "agent", "help",
]

ALIASES = {
    "outbound": "outbox",
    "inbound": "leads",
    "inbox": "conversations",
    "people": "prospects",
    "contacts": "prospects",
    "replies": "conversations",
}


def _filled_replies():
    return {
        "/api/sending-mode": {"mode": "approval"},
        "/api/sellbird/status": {"running": False, "pid": None},
        "/api/settings": {"email_provider": "gmail", "brain": "off", "ai_enabled": False, "codex_version_required": "0.159.3"},
        "/api/today": {
            "ai_enabled": False,
            "counts": {"outbox": 1, "conversations": 1, "leads": 0, "signals": 1, "texts": 0, "mentions": 0, "social": 0, "setup": 1},
            "stats": {"found": 12, "companies": 4, "sent": 5, "replied": 1, "meetings": 0, "bounced": 0},
            "needs": [],
        },
        "/api/setup-status": {"ai_enabled": False, "done": 3, "total": 4, "checks": []},
        "/api/pipeline": {
            "sequence_length": 3,
            "stage_labels": {"new": "New", "talking": "Talking", "meeting_booked": "Meeting booked", "proposal": "Proposal", "won": "Won", "lost": "Lost"},
            "source_labels": {"cold_email": "Cold email", "inbound": "Inbound"},
        },
        "/api/outbox": {
            "paused": False,
            "pending": [
                {"id": "d-1", "to_email": LONG_EMAIL, "to_name": "Salma Idrissi", "company": LONG_COMPANY,
                 "subject": "Diagnostic maintenance", "body": "Bonjour Salma.", "step": 1},
                {"id": "d-2", "to_email": "nabil@atlas.test", "to_name": "Nabil Amrani", "company": "Atlas",
                 "subject": "Suite robotique", "body": "Bonjour Nabil.", "step": 2},
            ],
            "approved": [],
            "sent": [],
            "failed": [],
        },
        "/api/conversations": [
            {"id": "c-1", "prospect_id": "p-1", "name": "Salma Idrissi", "email": LONG_EMAIL, "company": LONG_COMPANY,
             "status": "needs_human", "emails": [{"step": 1, "sent_at": "2026-12-18T09:00:00Z", "subject": "Test", "body": "Bonjour"}],
             "thread": [{"timestamp": "2026-12-19T10:00:00Z", "sender": "prospect", "content": "Disponible mardi"}],
             "draft": {"subject": "Re: Test", "body": "Parfait mardi."}},
        ],
        "/api/campaigns": [
            {"id": "cmp-1", "name": "Industrie Maroc", "status": "active", "created_at": "2026-12-01T08:00:00Z",
             "recipients": [{"id": "r1", "email": "salma@alpha.test", "status": "replied", "email_status": "verified", "can_send_by_hand": True}],
             "sequence": [{"step": 1, "delay_days": 0, "subject": "Maintenance", "body": "Bonjour."}]},
        ],
        "/api/companies": [
            {"id": "co-1", "name": LONG_COMPANY, "domain": "atelier-robotique-atlantique-exemple.test",
             "fit": 85, "register_status": "active", "industry": "Robotique", "location": "Tanger, MA", "contact_count": 3, "created_at": "2026-12-10T09:00:00Z"},
        ],
        "/api/prospects/search": {
            "total": 1, "page": 1, "size": 25,
            "items": [{"id": "p-1", "name": "Salma Idrissi", "title": "Resp maintenance", "company": LONG_COMPANY, "email": LONG_EMAIL, "email_status": "verified", "stage": "talking"}],
        },
        "/api/directory/search": {
            "total": 1, "companies": 1, "page": 1, "page_size": 25, "countries": {"MA": 1},
            "items": [{"id": 1, "name": "Salma Idrissi", "title": "Responsable maintenance", "company": "Ateliers Alpha",
                       "country": "MA", "city": "Tanger", "email": "salma@alpha.test", "state": "unknown", "locked": [],
                       "personal": {"saved": False, "draft": "Brouillon test", "revision": 1}, "source": "import.csv", "updated": "2026-12-20T10:00:00Z"}],
        },
        "/api/calendar": {"month": "2026-12", "days": [], "meetings": [], "scheduled": []},
        "/api/numbers": {
            "range": 30, "has_previous": True,
            "days": ["2026-12-19", "2026-12-20", "2026-12-21"],
            "series": {
                "found": {"total": 12, "previous": 8, "values": [4, 4, 4]},
                "sent": {"total": 5, "previous": 3, "values": [2, 1, 2]},
                "replies": {"total": 1, "previous": 1, "values": [0, 1, 0]},
                "meetings": {"total": 0, "previous": 0, "values": [0, 0, 0]},
            },
            "campaigns": [], "funnel": [], "breakdown": {"sources": [], "campaigns": []},
        },
        "/api/discover/providers": {
            "selected": "osm",
            "providers": [
                {"key": "osm", "label": "OpenStreetMap", "configured": True, "cost_note": "free", "blurb": "Local OSM"},
                {"key": "apollo", "label": "Apollo", "configured": False, "cost_note": "49 USD/mo", "blurb": "B2B"},
            ],
        },
        "/api/signals": {"signals": []},
        "/api/inboxes": {"provider": "gmail", "inboxes": [], "campaigns": [], "pools": {}, "connect_problems": {}},
        "/api/shared-catalog/config": {"enabled": True, "service_url": "https://catalog.test", "config_source": "admin"},
        "/api/shared-catalog/status": {
            "enabled": True, "authenticated": True, "context_epoch": 1,
            "session": {"email": "recette@exemple.test", "active_team_id": "t1", "active_team_role": "team_admin",
                        "teams": [{"team_id": "t1", "team_name": "Équipe Recette", "role": "team_admin"}]},
        },
        "/api/shared-catalog/overview": {"shared_decision_makers": 10, "shared_companies": 4, "open_conflicts": 0, "team_import_batches": 1, "team_collection_jobs": 0},
        "/api/shared-catalog/lists": {"items": []},
        "/api/shared-catalog/connectors": {"items": []},
        "/api/shared-catalog/operations/reconcile": {"items": []},
        "/api/usage": {"totals": {"calls": 0, "tokens": 0}, "daily": [], "tables": []},
        "/api/suite": {"on": 3, "total": 5, "groups": []},
    }


def _mount(page, replies=None):
    data = replies if replies is not None else _filled_replies()
    errors, blocked = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def serve(route):
        url = route.request.url
        if not url.startswith((ORIGIN + "/", "data:", "blob:")):
            blocked.append(url)
            route.abort()
            return
        path = urlsplit(url).path
        if path == "/":
            route.fulfill(path=WEB / "index.html")
        elif path.startswith("/static/") and (WEB / path.removeprefix("/static/")).is_file():
            route.fulfill(path=WEB / path.removeprefix("/static/"))
        elif path in data:
            val = data[path]
            val(route) if callable(val) else route.fulfill(json=val)
        elif path.startswith("/api/prospects"):
            route.fulfill(json=data["/api/prospects/search"])
        elif path.startswith("/api/stat/"):
            route.fulfill(json={"range": 30, "total": 12, "previous": 8, "days": ["2026-12-20", "2026-12-21"], "values": [6, 6], "rows": [], "campaigns": [], "sources": []})
        else:
            route.fulfill(json={"items": []})

    page.route("**/*", serve)
    return errors, blocked


def test_all_34_screens_and_6_aliases_zero_js_or_external_errors(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    errors, blocked = _mount(page)
    page.goto(f"{ORIGIN}/#today")
    page.locator("#today.active").wait_for()
    page.evaluate("setTheme('dark')")

    for screen in ALL_SCREENS:
        if screen == "person":
            page.evaluate("showTab('person')")
            assert page.locator("#person.active, #prospects.active").count() >= 1
            continue
        page.evaluate(f"goTab('{screen}')")
        expect(page.locator(f"#{screen}.active")).to_be_visible()

    for alias, target in ALIASES.items():
        page.goto(f"{ORIGIN}/#{alias}")
        expect(page.locator(f"#{target}.active")).to_be_visible()

    assert not errors, errors
    assert not blocked, blocked
    page.close()


def test_premium_pointer_reflection_extended_controls_and_guards(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    errors, blocked = _mount(page)
    page.goto(f"{ORIGIN}/#outbox")
    page.locator("#outbox.active").wait_for()
    page.evaluate("setTheme('dark')")

    # Check pointer reflection tracks 15% and 85% across visible controls inside each active screen
    for tab, selector in [
        ("outbox", "#screen-nav .pill:not(.on)"),
        ("outbox", "#outbox .btn-primary:not(:disabled)"),
        ("outbox", "#outbox .btn-secondary:not(:disabled)"),
        ("conversations", "#conversations .chip-btn"),
        ("settings", "#settings .prov-card"),
    ]:
        page.evaluate(f"goTab('{tab}')")
        page.wait_for_timeout(120)
        loc = page.locator(selector).first
        expect(loc).to_be_visible()
        loc.scroll_into_view_if_needed()
        box = loc.bounding_box()
        assert box is not None
        before_y = box["y"]
        page.mouse.move(box["x"] + box["width"] * 0.15, box["y"] + box["height"] * 0.5)
        page.wait_for_timeout(80)
        x1 = loc.evaluate("e => parseFloat(e.style.getPropertyValue('--ruby-x'))")
        page.mouse.move(box["x"] + box["width"] * 0.85, box["y"] + box["height"] * 0.5)
        page.wait_for_timeout(80)
        x2 = loc.evaluate("e => parseFloat(e.style.getPropertyValue('--ruby-x'))")
        after_box = loc.bounding_box()
        assert x1 < 35 and x2 > 65, (tab, selector, x1, x2)
        assert abs(after_box["y"] - before_y) < 1, (tab, selector, before_y, after_box["y"])

    # Disabled button must NOT receive --ruby-x
    page.evaluate("goTab('discover')")
    disc_run = page.locator("#disc-run")
    expect(disc_run).to_be_disabled()
    b = disc_run.bounding_box()
    page.mouse.move(b["x"] + b["width"] * 0.5, b["y"] + b["height"] * 0.5)
    page.wait_for_timeout(80)
    assert disc_run.evaluate("e => e.style.getPropertyValue('--ruby-x')") == ""

    # Reduced motion and forced colors disable reflection tracking
    page.emulate_media(reduced_motion="reduce")
    page.evaluate("goTab('outbox')")
    p = page.locator(".pill:not(.on)").first
    pb = p.bounding_box()
    page.mouse.move(pb["x"] + pb["width"] * 0.5, pb["y"] + pb["height"] * 0.5)
    page.wait_for_timeout(80)
    assert p.evaluate("e => e.style.getPropertyValue('--ruby-x')") == ""
    page.emulate_media(reduced_motion="no-preference")

    # Standard light keeps --sb-finish unset (no ruby finish)
    page.evaluate("setTheme('light')")
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--sb-finish').trim()") == ""

    # Auto tracks system dark
    page.emulate_media(color_scheme="dark")
    page.evaluate("setTheme('auto')")
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--sb-finish').trim()") == "ruby"

    assert not errors and not blocked
    page.close()


@pytest.mark.parametrize(
    "width,height",
    [(768, 512), (959, 640), (960, 640), (1093, 614), (1199, 720), (1200, 720), (1366, 768), (1536, 864)],
)
def test_viewports_and_thresholds_no_horizontal_overflow(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, locale="fr-FR")
    errors, blocked = _mount(page)
    page.goto(f"{ORIGIN}/#today")
    page.evaluate("setTheme('dark')")
    for screen in ["today", "directory", "prospects", "companies", "outbox", "conversations", "campaigns", "settings", "discover"]:
        page.evaluate(f"goTab('{screen}'); window.scrollTo(0, 0);")
        page.wait_for_timeout(80)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (screen, width, height)
    assert not errors and not blocked
    page.close()


def test_200_percent_text_and_bottom_controls_reachable(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    errors, blocked = _mount(page)
    page.goto(f"{ORIGIN}/#settings")
    page.evaluate("setTheme('dark'); document.documentElement.style.fontSize='200%';")
    page.wait_for_timeout(150)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    # Bottom form control inside Advanced opens, settles into view, and passes hit-test
    page.evaluate("document.documentElement.style.fontSize=''; goFix('settings', 'cf-account-id');")
    cf = page.locator("#cf-account-id")
    expect(cf).to_be_visible()
    expect(cf).to_be_focused()
    page.wait_for_timeout(700)
    cf.scroll_into_view_if_needed()
    assert cf.evaluate("e => { const r = e.getBoundingClientRect(); const t = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2); return e === t || e.contains(t); }")
    assert not errors and not blocked
    page.close()


def test_statistics_translation_and_scrollable_local_import_at_large_text(browser):
    page = browser.new_page(viewport={"width": 960, "height": 640}, locale="fr-FR")
    replies = _filled_replies()
    series = replies["/api/numbers"]["series"]
    series["found"].update(total=42, previous=30)
    series["meetings"].update(total=1, previous=0)
    errors, blocked = _mount(page, replies)
    page.goto(f"{ORIGIN}/#numbers")
    stats = page.locator("#numbers")
    expect(stats).to_contain_text("+40 % par rapport aux 30 jours précédents (30)")
    expect(stats).to_contain_text("Contre 3 les 30 jours précédents")
    expect(stats).to_contain_text("Aucun sur les 30 jours précédents")
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(stats).to_contain_text("+40% vs the 30 days before (30)")
    page.evaluate("sellbirdI18n.setLang('fr'); goTab('directory')")
    page.locator("#scope-local").click()
    page.evaluate("document.documentElement.style.fontSize='200%'")
    page.locator("#dir-import-options").click()
    expect(page.locator("#import-local")).to_have_count(0)
    dialog = page.locator("#import-choice")
    expect(dialog).to_be_visible()
    assert dialog.evaluate("e => getComputedStyle(e).overflowY === 'auto'")
    last = dialog.locator("button:visible:enabled").last
    last.scroll_into_view_if_needed()
    last.click(trial=True)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    assert not errors and not blocked
    page.close()


@pytest.mark.parametrize(("lang", "theme"), [("fr-FR", "dark"), ("fr-FR", "light"), ("en-US", "light")])
def test_catalog_team_bar_keeps_session_actions_together(browser, lang, theme):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale=lang, reduced_motion="reduce")
    data = _filled_replies()
    session = data["/api/shared-catalog/status"]["session"]
    session["teams"].append({"team_id": "t2", "team_name": LONG_COMPANY, "role": "member"})
    attempts = []

    def switch(route):
        attempts.append(route.request.post_data_json["team_id"])
        if len(attempts) == 1:
            route.fulfill(status=403, json={"message": "Access denied"})
            return
        session.update(active_team_id="t2", active_team_role="member", email=LONG_EMAIL)
        data["/api/shared-catalog/status"]["context_epoch"] = 2
        route.fulfill(json={"context_epoch": 2})

    data["/api/shared-catalog/team"] = switch
    errors, blocked = _mount(page, data)
    page.goto(f"{ORIGIN}/#directory")
    page.evaluate("theme => setTheme(theme)", theme)
    page.locator("#scope-shared").click()
    picker = page.locator("#sc-team-select")
    expect(picker).to_be_visible()
    page.evaluate("document.fonts.ready")

    def check_alignment():
        centers = page.locator(".sc-bar-right :is(button,select):visible").evaluate_all(
            "els => els.map(el => {const r = el.getBoundingClientRect(); return r.y + r.height / 2;})"
        )
        assert len(centers) == 4 and max(centers) - min(centers) <= 1
        page.locator("#sc-logout-btn").click(trial=True)

    check_alignment()
    picker.focus()
    picker.select_option("t2")
    expect(page.locator("#sc-banner")).to_contain_text("Access denied")
    expect(picker).to_have_value("t1")
    expect(picker).to_be_focused()
    expect(picker).to_have_attribute("title", "Équipe Recette")
    picker.select_option("t2")
    expect(picker).to_have_attribute("title", LONG_COMPANY)
    expect(picker).to_have_value("t2")
    expect(picker).to_be_focused()
    expect(page.locator("#sc-user-meta")).to_contain_text(LONG_EMAIL)
    check_alignment()
    page.set_viewport_size({"width": 768, "height": 512})
    page.evaluate("document.documentElement.style.fontSize='200%'")
    assert page.locator(".sc-bar").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert page.locator("#sc-user-meta").evaluate(
        "el => parseFloat(getComputedStyle(el).lineHeight) >= parseFloat(getComputedStyle(el).fontSize)"
    )
    for selector in ("#sc-team-select", "#sc-refresh-btn", "#sc-go-settings-btn", "#sc-logout-btn"):
        page.locator(selector).click(trial=True)
    assert attempts == ["t2", "t2"] and not errors and not blocked
    page.close()


def test_empty_filled_unavailable_and_fr_en_theme_preservation(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _filled_replies()
    errors, blocked = _mount(page, replies)
    page.goto(f"{ORIGIN}/#companies")
    page.evaluate("setTheme('dark')")
    expect(page.locator("#companies-list")).to_contain_text("sur 1 entreprise")

    # Unavailable / error state on Outbox
    page.route("**/api/outbox", lambda route: route.fulfill(status=500, json={"error": "Service indisponible"}))
    page.evaluate("goTab('outbox')")
    expect(page.locator("#outbox-desk")).to_contain_text("Réessayer")

    # FR/EN + theme switch preserves criteria on Mes contacts
    page.evaluate("goTab('directory')")
    page.locator("#scope-local").click()
    page.locator("#dir-role").fill("Responsable maintenance")
    page.evaluate("sellbirdI18n.setLang('en'); setTheme('light');")
    expect(page.locator("#dir-role")).to_have_value("Responsable maintenance")
    expect(page.locator("#scope-local")).to_have_text("My contacts")
    page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark');")
    expect(page.locator("#dir-role")).to_have_value("Responsable maintenance")
    expect(page.locator("#main-nav .logo")).to_contain_text("Lodége")

    # Escape closes #import-choice cleanly
    page.evaluate("goTab('prospects')")
    opener = page.locator("#contacts-import-options")
    opener.click()
    expect(page.locator("#import-choice")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#import-choice")).to_be_hidden()

    assert not errors and not blocked
    page.close()
