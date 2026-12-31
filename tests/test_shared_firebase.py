"""Windows login flow with fictional accounts. No Firebase Admin or PostgreSQL in the client."""

import json
from dataclasses import replace

import httpx
import pytest
from playwright.sync_api import expect
from starlette.testclient import TestClient

from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.shared_catalog import (
    SharedCatalogClient, SharedCatalogConfig, SharedCatalogConflictError, SharedCatalogValidationError,
    SharedCatalogTransportError, save_admin_catalog_config,
)
from tests.test_card_host import browser  # noqa: F401
from tests.test_helium04_finish import ORIGIN, _filled_replies, _mount
from tests.test_shared_catalog_client import _build_isolated_profile_app


SERVICE = "https://catalog.example.test"
WEB_KEY = "public-test-config-00000001"
INPUT = {"email": "private@example.test", "password": "test-password-only", "service_url": SERVICE}
INFO = {
    "session_id": "session", "user_id": "account", "display_name": "Test", "email": INPUT["email"],
    "active_team_id": "team-1", "active_team_role": "member", "expires_at": "2030-02-03T12:00:00Z",
    "teams": [{"team_id": "team-1", "team_slug": "alpha", "team_name": "Alpha", "role": "member"}],
}


def config(handler):
    return SharedCatalogConfig(enabled=True, service_url=SERVICE, firebase_web_key=WEB_KEY,
                               http_transport=httpx.MockTransport(handler))


def test_firebase_only_owner_separate_tokens_and_offline_logout(tmp_path):
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.host == "identitytoolkit.googleapis.com":
            assert request.url.path == "/v1/accounts:signInWithPassword"
            assert request.url.params["key"] == WEB_KEY
            assert "Authorization" not in request.headers
            assert json.loads(request.content) == {"email": INPUT["email"], "password": INPUT["password"],
                                                   "returnSecureToken": True}
            return httpx.Response(200, json={"idToken": "temporary-id", "refreshToken": "never-save"})
        assert str(request.url).startswith(SERVICE + "/")
        assert not request.content
        if request.url.path == "/auth/firebase/session":
            assert request.headers["Authorization"] == "Bearer temporary-id"
            return httpx.Response(200, json={"session_token": "catalog-only", "session": INFO})
        assert request.headers["Authorization"] == "Bearer catalog-only"
        if request.url.path == "/auth/logout":
            raise httpx.ConnectError("offline")
        assert request.url.path == "/auth/session"
        return httpx.Response(200, json=INFO)

    cfg = config(handle)
    app, home, owner, agent, panes, backend = _build_isolated_profile_app(tmp_path, "firebase", cfg)
    headers = {"Authorization": f"Bearer {owner}"}
    path = "/api/shared-catalog/login/firebase"
    with TestClient(app, base_url="http://127.0.0.1") as c:
        status = c.get("/api/shared-catalog/status", headers=headers)
        assert status.json()["auth_mode"] == "firebase" and WEB_KEY not in status.text
        for unauthorized in (agent, panes.redeem(panes.mint())):
            assert c.post(path, json=INPUT, headers={"Authorization": f"Bearer {unauthorized}"}).status_code == 403
        assert c.post(path, json={**INPUT, "service_url": "https://other.test"}, headers=headers).status_code == 409
        assert not calls
        login = c.post(path, json=INPUT, headers=headers)
        assert login.status_code == 200 and login.json()["session"]["active_team_id"] == "team-1"
        assert login.headers["cache-control"] == "no-store"
        assert all(s not in login.text for s in (WEB_KEY, INPUT["password"], "temporary-id", "never-save", "catalog-only"))
        assert c.post(path, json=INPUT, headers=headers).status_code == 409
    store = SecretStore(backend=backend)
    assert not SharedCatalogClient(cfg, profile_root=tmp_path/"other", store=store).status()["authenticated"]
    changed = replace(cfg, firebase_web_key=WEB_KEY + "-other")
    assert not SharedCatalogClient(changed, profile_root=home.root, store=store).status()["authenticated"]
    restarted = SharedCatalogClient(cfg, profile_root=home.root, store=store)
    assert restarted.status()["authenticated"]
    restarted.logout()
    assert not restarted.status()["authenticated"]
    assert calls == ["/v1/accounts:signInWithPassword", "/auth/firebase/session", "/auth/session", "/auth/logout"]
    for f in home.root.rglob("*"):
        if f.is_file():
            assert all(secret.encode() not in f.read_bytes() for secret in
                       (INPUT["password"], "temporary-id", "never-save", "catalog-only"))


def test_distribution_settings_and_late_login(tmp_path):
    path = tmp_path / "sellbird-catalog.json"
    path.write_text(json.dumps(dict(enabled=True, service_url=SERVICE, firebase_web_key=WEB_KEY)))
    assert SharedCatalogConfig.resolve(env={}, distribution_dir=tmp_path).firebase_web_key == WEB_KEY
    profile = tmp_path / "profile"
    for enabled, url, expected in [(False, SERVICE, ""), (True, SERVICE + "/", WEB_KEY),
                                   (True, "https://other.test", "")]:
        save_admin_catalog_config(profile, enabled=enabled, service_url=url)
        current = SharedCatalogConfig.resolve(env={}, profile_root=profile, distribution_dir=tmp_path)
        assert current.enabled == enabled and current.firebase_web_key == expected
    with pytest.raises(SharedCatalogValidationError):
        SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1", firebase_web_key=WEB_KEY)

    def handle(request):
        if request.url.host == "identitytoolkit.googleapis.com":
            return httpx.Response(200, json={"idToken": "temporary"})
        client.clear_search_context()
        return httpx.Response(200, json={"session_token": "late-token", "session": INFO})

    client = SharedCatalogClient(config(handle), profile_root=tmp_path, store=SecretStore(backend=MemorySecretBackend()))
    with pytest.raises(SharedCatalogConflictError):
        client.login_firebase(**INPUT)
    assert not client.status()["authenticated"]


@pytest.mark.parametrize("redirect_at", ["identitytoolkit.googleapis.com", "catalog.example.test"])
def test_no_redirection_or_browser_callback_for_firebase(tmp_path, redirect_at):
    hosts = []

    def handle(request):
        hosts.append(request.url.host)
        if request.url.host == redirect_at:
            return httpx.Response(307, headers={"Location": "https://other.test/next"})
        assert request.url.host == "identitytoolkit.googleapis.com"
        return httpx.Response(200, json={"idToken": "temporary"})

    client = SharedCatalogClient(config(handle), profile_root=tmp_path, store=SecretStore(backend=MemorySecretBackend()))
    with pytest.raises(SharedCatalogConflictError):
        client.start_login(redirect_uri="http://127.0.0.1/callback")
    with pytest.raises(SharedCatalogConflictError):
        client.start_browser_login(open_browser=False)
    with pytest.raises(SharedCatalogTransportError):
        client.login_firebase(**INPUT)
    assert not client.status()["authenticated"]
    assert hosts == (["identitytoolkit.googleapis.com"] if redirect_at == "identitytoolkit.googleapis.com"
                     else ["identitytoolkit.googleapis.com", "catalog.example.test"])


def test_windows_firebase_dialog_preserves_filters_and_clears_password(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    state = _filled_replies()
    status = {"enabled": True, "service_url": SERVICE, "authenticated": False,
              "auth_mode": "firebase", "state_kind": "session_expired", "context_epoch": 1}
    state["/api/shared-catalog/status"] = status
    submitted = []

    def submit(route):
        submitted.append(route.request.post_data_json)
        if len(submitted) == 1:
            route.fulfill(status=400, json={"error": "invalid_credentials"})
        else:
            status.update(authenticated=True, state_kind="connected", session=INFO, context_epoch=2)
            route.fulfill(json=status)

    state["/api/shared-catalog/login/firebase"] = submit
    errors, blocked = _mount(page, state)
    page.goto(f"{ORIGIN}/#directory")
    page.locator("#scope-local").click()
    page.locator("#dir-role").fill("Responsable maintenance")
    page.locator('.navitem[data-place="prospection"]').click()
    login = page.locator("#sc-connect-lodege-btn")
    login.click()
    email, password = page.locator("#sc-email"), page.locator("#sc-password")
    expect(email).to_be_focused()
    password.fill(INPUT["password"])
    page.keyboard.press("Escape")
    expect(password).to_have_value("")
    expect(login).to_be_focused()
    assert not submitted
    login.click()
    email.fill(INPUT["email"])
    password.fill(INPUT["password"])
    password.press("Enter")
    expect(page.locator("#sc-sign-in-error")).to_contain_text("Vérifiez")
    expect(password).to_have_value("")
    password.fill(INPUT["password"])
    password.press("Enter")
    expect(page.locator("#sc-logout-btn")).to_be_visible()
    expect(password).to_have_value("")
    page.locator("#scope-local").click()
    expect(page.locator("#dir-role")).to_have_value("Responsable maintenance")
    assert submitted == [INPUT, INPUT] and not errors and not blocked
    page.close()
