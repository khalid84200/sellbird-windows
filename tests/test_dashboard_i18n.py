"""Exercise language switching with the real dashboard and an isolated API."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from sellbird.integrations.smtp_mail import imap_problem
from sellbird.sending_mode import held_message
from tests.test_card_host import browser  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "sellbird" / "web"
ORIGIN = "http://sellbird.test"


@pytest.fixture
def dashboard_page(browser):
    page = browser.new_page(locale="fr-MA")
    replies = {
        "/api/outbox": {
            "pending": [{"id": "draft-1", "subject": "Today", "body": "Save"}],
        },
        "/api/sending-mode": {"mode": "approval"},
        "/api/calendar": {"days": [], "meetings": []},
        "/api/sellbird/status": {"running": False},
    }

    def serve(route):
        target = urlsplit(route.request.url).path
        if target == "/":
            route.fulfill(path=WEB / "index.html")
        elif target.startswith("/static/") and (WEB / target.removeprefix("/static/")).is_file():
            route.fulfill(path=WEB / target.removeprefix("/static/"))
        elif route.request.method == "GET" and target in replies:
            route.fulfill(json=replies[target])
        else:
            route.fulfill(status=404, json={})

    page.route(f"{ORIGIN}/**", serve)
    yield page
    page.close()


def test_provider_price_labels_follow_language_and_never_guess_free(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.route("**/api/discover/providers", lambda route: route.fulfill(json={
        "selected": "a",
        "providers": [
            {"key": "a", "label": "Alpha", "configured": True, "cost_note": "free"},
            {"key": "b", "label": "Beta", "configured": False, "cost_note": "10 EUR"},
            {"key": "c", "label": "Gamma", "configured": False, "cost_note": "10"},
        ],
    }))
    page.goto(f"{ORIGIN}/#discover")
    summary = page.locator(".disc-source-details summary")
    expect(summary).to_contain_text("Alpha · prêt · Gratuit · Voir ou changer de fournisseur")
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(summary).to_contain_text("Alpha · ready · Free · View or change provider")
    summary.click()
    expect(page.locator(".disc-source-chip .muted")).to_have_text(
        ["Free", "Paid · estimate required", "Price unknown"])
    page.evaluate("sellbirdI18n.setLang('fr')")
    expect(summary).to_contain_text("Alpha · prêt · Gratuit")


def test_theme_shortcut_tracks_system_and_keeps_explicit_choice(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.emulate_media(color_scheme="dark")
    page.goto(f"{ORIGIN}/#calendar")
    choice = page.locator("#nav-appearance")
    mark = page.locator("#main-nav .logo")
    expect(choice).to_have_value("auto")
    expect(mark).to_have_css("color", "rgb(226, 182, 255)")
    choice.select_option("light")
    page.reload()
    expect(choice).to_have_value("light")
    expect(mark).to_have_css("color", "rgb(112, 82, 184)")
    choice.select_option("dark")
    page.emulate_media(color_scheme="light")
    expect(mark).to_have_css("color", "rgb(226, 182, 255)")
    choice.select_option("auto")
    expect(mark).to_have_css("color", "rgb(112, 82, 184)")
    expect(page.locator("#calendar.active")).to_be_visible()


def test_premium_finishes_follow_auto_and_leave_controls_clear(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.set_viewport_size({"width": 1366, "height": 768})
    page.emulate_media(color_scheme="dark")
    page.goto(f"{ORIGIN}/#calendar")
    nav = page.locator("#main-nav")
    landscape = "e => getComputedStyle(e, '::after').backgroundImage.includes('faille.png')"
    assert nav.evaluate(landscape)
    assert nav.evaluate("e => getComputedStyle(e, '::after').pointerEvents === 'none'")
    page.emulate_media(reduced_motion="reduce")
    contacts = page.locator('#main-nav [data-place="contacts"]')
    contacts.hover()
    expect(contacts).to_have_css("transition-duration", "0s")
    assert contacts.evaluate("e => getComputedStyle(e,'::after').animationName === 'none'")
    expect(contacts).to_have_css("filter", "none")
    page.mouse.move(1, 1)
    page.emulate_media(reduced_motion="no-preference")
    assert page.evaluate("""async () => Promise.all(['prisme.svg', 'repere.svg', 'faille.png'].map(async name => {
        const art = new Image();
        art.src = '/static/' + name;
        await art.decode();
        return art.naturalWidth > 0;
    })).then(loaded => loaded.every(Boolean))""")
    page.emulate_media(color_scheme="light")
    assert not nav.evaluate(landscape)
    page.locator("#nav-appearance").select_option("dark")
    assert nav.evaluate(landscape)
    page.emulate_media(forced_colors="active")
    assert not nav.evaluate(landscape)
    page.emulate_media(forced_colors="none")
    page.set_viewport_size({"width": 768, "height": 512})
    page.locator("#nav-toggle").click()
    assert nav.evaluate("e => getComputedStyle(e, '::after').pointerEvents === 'none'")
    page.locator("#main-nav [data-place=setup]").click()
    expect(page.locator("#setup.active")).to_be_visible()


def test_failed_pause_cannot_offer_a_resume(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    actions = []

    def fail(route):
        actions.append(urlsplit(route.request.url).path)
        route.fulfill(json={"success": False, "message": "Failed"})

    page.route("**/api/sending/*", fail)
    page.goto(f"{ORIGIN}/#calendar")
    button = page.locator("#btn-pause-sending")
    initial = button.inner_text()
    for _ in range(2):
        button.click()
        expect(button).to_be_enabled()
        expect(button).to_have_text(initial)
    assert actions == ["/api/sending/pause"] * 2


def test_french_outbox_preserves_drafts_and_translates_live_attributes(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.goto(f"{ORIGIN}/#outbox")
    expect(page.locator("html")).to_have_attribute("lang", "fr")
    expect(page.locator("#outbox h1")).to_have_text("Messages")
    expect(page.locator("#outbox-desk .subject")).to_have_text("Today")
    expect(page.locator("#outbox-desk .body")).to_have_text("Save")
    expect(page.locator("#header-status")).to_have_attribute(
        "title", "Lodége Prospection est arrêté. Ouvrir les commandes du moteur."
    )

    page.evaluate("deskEdit('draft-1')")
    page.locator("#desk-subject").fill("")
    page.locator("#outbox-desk .draft-acts button").first.click()
    expect(page.locator(".toast")).to_have_text("L’objet et le corps de l’e-mail sont obligatoires.")
    page.locator("#desk-subject").fill("Unsaved subject")
    page.locator("#lang-toggle").click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#desk-subject")).to_have_value("Unsaved subject")
    expect(page.locator("#header-status")).to_have_attribute(
        "title", "Lodége Prospection is stopped. Open the engine controls."
    )

    page.reload()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#outbox-desk .subject")).to_have_text("Today")


def test_calendar_refreshes_its_language_without_reloading(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    page.goto(f"{ORIGIN}/#calendar")
    expect(page.locator("#calendar .answer")).to_contain_text("Aucun rendez-vous cette semaine")
    expect(page.get_by_role("button", name="Semaine", exact=True)).to_be_visible()
    title = page.locator(".cal-title").inner_text()

    page.locator("#lang-toggle").click()
    expect(page.locator("#calendar .answer")).to_contain_text("No meetings this week")
    expect(page.get_by_role("button", name="Week", exact=True)).to_be_visible()
    assert page.locator(".cal-title").inner_text() != title


@pytest.mark.parametrize(
    ("reason", "waiting", "expected_reason", "app_password"),
    [
        pytest.param(
            imap_problem("prospection+fr@example.test", Exception(b"Application-specific password required")),
            1,
            "La connexion IMAP pour prospection+fr@example.test exige un mot de passe d’application.",
            True,
            id="app-password",
        ),
        pytest.param(
            imap_problem("", Exception("AUTHENTICATIONFAILED")),
            2,
            "La connexion IMAP a été refusée. Les identifiants sont incorrects.",
            True,
            id="invalid-credentials",
        ),
        pytest.param(
            imap_problem("", Exception("Server error.\n[UNAVAILABLE]  inbox <example.test>")),
            0,
            "Impossible de lire la boîte mail via IMAP (Server error.\n[UNAVAILABLE]  inbox <example.test>).",
            False,
            id="read-error",
        ),
        pytest.param(
            "IMAP search for new mail failed (NO).",
            3,
            "La recherche de nouveaux e-mails via IMAP a échoué (NO).",
            False,
            id="search-failed",
        ),
    ],
)
def test_today_translates_imap_hold_and_restores_english(dashboard_page, reason, waiting, expected_reason, app_password):
    from playwright.sync_api import expect

    page = dashboard_page
    title, detail = held_message({"reason": reason, "since": "2026-12-10T15:03:24+00:00"}, waiting)
    page.route(f"{ORIGIN}/api/today", lambda route: route.fulfill(json={"items": [{
        "key": "sends-held", "tone": "bad", "title": title, "detail": detail, "action": "Open the log",
        "tab": "controls",
    }]}))
    page.goto(f"{ORIGIN}/#today")

    queue = page.locator("#today-queue")
    expect(queue.locator(".t")).to_have_text("Envois suspendus car Lodége Prospection ne peut pas lire votre boîte mail")
    expect(queue.get_by_role("button", name="Ouvrir le journal")).to_be_visible()
    translated = queue.locator(".s").text_content()
    assert translated.startswith(expected_reason + " ")
    if app_password:
        assert "Configuration → Envoi et clés API → Boîte mail SMTP + IMAP" in translated
        assert "Configuration → Boîtes mail → Ajouter une boîte mail" in translated
        assert "sellbird inboxes connect" in translated
    else:
        assert "Si le problème persiste, consultez le journal." in translated
    assert ("1 e-mail est en attente." if waiting == 1 else f"{waiting} e-mails sont en attente.") in translated
    assert translated.endswith(
        "Lodége Prospection lit d’abord les réponses pour annuler toute relance après une désinscription. "
        "Envois suspendus depuis le 2026-12-10 15:03 UTC."
    )

    page.locator("#lang-toggle").click()
    expect(queue.locator(".t")).to_have_text(title.replace("Sellbird", "Lodége Prospection"))
    expect(queue.get_by_role("button", name="Open the log")).to_be_visible()
    assert queue.locator(".s").text_content() == detail.replace("Sellbird", "Lodége Prospection")


def test_french_gemini_form_tests_then_saves_without_disclosing_the_key(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    posted = []
    candidate = "gemini-ui-key-for-tests"
    rejected = "rejected-gemini-ui-key"

    def test_connection(route):
        payload = route.request.post_data_json
        posted.append(("test", payload))
        if payload.get("api_key") == rejected:
            route.fulfill(json={
                "success": False,
                "message": "Google rejected the Gemini API key. Check it in Google AI Studio.",
                "kind": "auth",
            })
        else:
            route.fulfill(json={"success": True})

    def save_connection(route):
        posted.append(("save", route.request.post_data_json))
        route.fulfill(json={"success": True})

    page.route(f"{ORIGIN}/api/settings", lambda route: route.fulfill(
        json={"brain_provider": "antigravity", "gemini_configured": False}
    ))
    page.route(f"{ORIGIN}/api/settings/test-gemini", test_connection)
    page.route(f"{ORIGIN}/api/settings/env", save_connection)
    page.goto(f"{ORIGIN}/#settings")

    field = page.get_by_label("Clé API Gemini")
    expect(field).to_have_attribute("type", "password")
    result = page.locator("#gemini-result")

    field.fill(rejected)
    page.locator("#gemini-test").click()
    expect(result).to_contain_text("Google a refusé la clé API Gemini.")
    field.fill(candidate)
    page.locator("#gemini-test").click()
    expect(result).to_contain_text("Connexion à Gemini vérifiée.")
    expect(field).to_have_value(candidate)
    expect(result).not_to_contain_text(candidate)

    page.locator("#gemini-save").click()
    expect(result).to_contain_text("Clé Gemini enregistrée.")
    expect(field).to_have_value("")
    page.locator("#gemini-test").click()
    expect(result).to_contain_text("Connexion à Gemini vérifiée.")
    assert posted == [("test", {"api_key": rejected}), ("test", {"api_key": candidate}),
                      ("save", {"GEMINI_API_KEY": candidate}), ("test", {})]


def test_french_codex_setup_requires_a_test_and_separate_activation(dashboard_page):
    from playwright.sync_api import expect

    page = dashboard_page
    posted = []
    settings = {
        "brain_provider": "antigravity", "gemini_configured": True,
        "codex_supported": True, "codex_login_available": True, "codex_version_required": "0.159.3",
    }

    def login(route):
        posted.append(("login", route.request.post_data_json))
        route.fulfill(json={"success": True})

    def test_connection(route):
        previously_tested = ("test", {}) in posted
        posted.append(("test", route.request.post_data_json))
        route.fulfill(json={"success": True} if previously_tested else {
            "success": False, "kind": "auth", "message": "Codex could not verify the ChatGPT login.",
        })

    def select_engine(route):
        payload = route.request.post_data_json
        posted.append(("activate", payload))
        settings["brain_provider"] = payload["provider"]
        route.fulfill(json={"success": True})

    page.route(f"{ORIGIN}/api/settings", lambda route: route.fulfill(json=settings))
    page.route(f"{ORIGIN}/api/settings/login-codex", login)
    page.route(f"{ORIGIN}/api/settings/test-codex", test_connection)
    page.route(f"{ORIGIN}/api/settings/brain", select_engine)
    page.goto(f"{ORIGIN}/#settings")

    active = page.locator("#selected-brain")
    codex = page.locator("#codex-use")
    result = page.locator("#codex-result")
    expect(active).to_have_text("Antigravity / Gemini")
    expect(page.locator("#codex-version-required")).to_have_text("0.159.3")
    expect(codex).to_be_disabled()

    page.get_by_role("button", name="Se connecter avec ChatGPT").click()
    expect(result).to_contain_text("Connectez-vous à ChatGPT")
    test = page.get_by_role("button", name="Tester la connexion à Codex")
    test.click()
    expect(result).to_contain_text("Codex n’a pas pu vérifier la connexion à ChatGPT.")
    expect(codex).to_be_disabled()

    test.click()
    expect(result).to_contain_text("Connexion à Codex vérifiée.")
    expect(codex).to_be_enabled()
    expect(active).to_have_text("Antigravity / Gemini")
    codex.click()
    expect(active).to_have_text("Codex / ChatGPT")
    expect(page.locator("#brain-restart")).to_contain_text("Redémarrez le moteur Lodége Prospection")

    page.locator("#lang-toggle").click()
    expect(result).to_contain_text("Codex is ready to use.")
    page.get_by_role("button", name="Use Gemini").click()
    expect(active).to_have_text("Antigravity / Gemini")
    expect(page.locator("#gemini-result")).to_contain_text("Gemini is ready to use.")
    assert posted == [("login", {}), ("test", {}), ("test", {}), ("activate", {"provider": "codex"}),
                      ("activate", {"provider": "antigravity"})]
