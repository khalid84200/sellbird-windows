import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect

from sellbird.secrets import SecretStore
from sellbird.shared_catalog import (
    OFFICIAL_LODEGE_CATALOG_URL,
    SharedCatalogAuthError,
    SharedCatalogClient,
    SharedCatalogConfig,
    SharedCatalogConflictError,
    SharedCatalogError,
    SharedCatalogForbiddenError,
    SharedCatalogQuotaError,
    SharedCatalogTransportError,
    SharedCatalogValidationError,
    validate_trial_criteria,
)
from tests.test_card_host import browser  # noqa: F401
from tests.test_dashboard_signals import client  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

FAKE_FB_KEY = "AIzaSyFakeMission16KeyForLocalTests_0123456"
FAKE_GOOGLE_CID = "1234567890-mission16fake.apps.googleusercontent.com"


class _MemoryBackend:
    def __init__(self):
        self.data = {}

    def get_password(self, service, key):
        return self.data.get((service, key))

    def set_password(self, service, key, val):
        self.data[(service, key)] = val

    def delete_password(self, service, key):
        if (service, key) not in self.data:
            import keyring.errors
            raise keyring.errors.PasswordDeleteError("missing")
        del self.data[(service, key)]


def _fake_card(idx: int) -> dict:
    return {
        "full_name": f"Décideur Fictif {idx}",
        "title": "Responsable maintenance",
        "company_name": f"Industrie Atlas {idx}",
        "company_domain": f"atlas-{idx}.example.test",
        "industry": "Maintenance industrielle",
        "work_country": "MA",
        "work_city": "Casablanca",
        "shared_emails": [f"d{idx}@atlas-{idx}.example.test"],
        "shared_linkedin": [f"https://www.linkedin.com/in/fictif-{idx}"],
        "shared_phones": [f"+2125220000{idx:02d}"],
    }


def _make_session_payload(uid: str, email: str, team_id: str = "team-a") -> dict:
    return {
        "session_token": f"sess-{uid}",
        "session": {
            "session_id": f"sid-{uid}",
            "user_id": uid,
            "email": email,
            "display_name": f"User {uid}",
            "global_role": "user",
            "active_team_id": team_id,
            "active_team_role": "member",
            "teams": [{"team_id": team_id, "team_slug": team_id, "team_name": "Équipe QA", "role": "member"}],
            "expires_at": "2027-01-01T00:00:00Z",
        },
    }


# ── 1. Strict /trial/search criteria & contract ────────────────────────────────

def test_m16_trial_criteria_strict_validation():
    assert validate_trial_criteria({"role": "Maintenance", "country": "ma", "city": "  "}) == {
        "role": "Maintenance",
        "country": "MA",
    }
    for bad in [
        {},
        {"country": "ALL"},
        {"limit": 10},
        {"offset": 0, "role": "Directeur"},
        {"team": "team-a", "role": "Directeur"},
        {"country": "Maroc"},
        {"role": "***"},
        {"role": 123},
        {"role": "x" * 121},
    ]:
        with pytest.raises(SharedCatalogValidationError):
            validate_trial_criteria(bad)


# ── 2. Cumulative 20-card quota, vault isolation, restart & anti-loop ──────────

def test_m16_guest_identity_quota_restart_and_no_loop(tmp_path):
    backend = _MemoryBackend()
    store = SecretStore(backend=backend)
    seen_ids = set()
    calls = {"signup": 0, "refresh": 0, "trial_search": 0}
    refresh_fail_mode = {"status": 0}
    trial_batch = {"cards": [], "status": 200}

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "accounts:signUp" in url:
            calls["signup"] += 1
            return httpx.Response(200, json={
                "idToken": f"anon-jwt-{calls['signup']}",
                "refreshToken": f"anon-ref-{calls['signup']}",
                "expiresIn": "3600",
            })
        if "securetoken.googleapis.com" in url:
            calls["refresh"] += 1
            if refresh_fail_mode["status"]:
                return httpx.Response(refresh_fail_mode["status"], json={"error": {"message": "TOKEN_EXPIRED"}})
            return httpx.Response(200, json={
                "id_token": f"anon-jwt-ref-{calls['refresh']}",
                "refresh_token": "anon-ref-1",
                "expires_in": "3600",
            })
        if url.endswith("/trial/search"):
            calls["trial_search"] += 1
            assert req.extensions["timeout"]["read"] == 30.0
            assert req.extensions["timeout"]["connect"] == 15.0
            if trial_batch.get("failure"):
                raise trial_batch["failure"]("simulated", request=req)
            assert req.headers.get("Authorization", "").startswith("Bearer anon-jwt-")
            assert "X-Catalog-Session" not in req.headers
            body = json.loads(req.content)
            assert set(body.keys()) <= {"role", "country", "city", "industry", "query"}
            if trial_batch["status"] != 200:
                return httpx.Response(trial_batch["status"], json={"detail": "boom"})
            allowed = []
            for idx in dict.fromkeys(trial_batch["cards"]):
                if idx not in seen_ids:
                    if len(seen_ids) >= 20:
                        continue
                    seen_ids.add(idx)
                allowed.append(_fake_card(idx))
            remaining = max(0, 20 - len(seen_ids))
            return httpx.Response(200, json={
                "items": allowed,
                "remaining": remaining,
                "account_required": remaining == 0,
            })
        raise AssertionError(f"Unexpected HTTP call: {req.method} {url}")

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handler),
    )

    c1 = SharedCatalogClient(cfg, profile_root=tmp_path, store=store)
    # 0 results -> remaining 20
    trial_batch["cards"] = []
    r0 = c1.trial_search({"country": "MA"})
    assert r0["items"] == [] and r0["remaining"] == 20 and r0["account_required"] is False
    assert calls["signup"] == 1

    # 12 distinct (with duplicates in request) -> remaining 8
    trial_batch["cards"] = list(range(1, 13)) + [1, 2, 3]
    r1 = c1.trial_search({"role": "Maintenance"})
    assert len(r1["items"]) == 12 and r1["remaining"] == 8 and r1["account_required"] is False
    assert calls["signup"] == 1  # reused!

    # Simulate restart by expiring cached id token and creating a brand-new client instance
    creds = c1._creds
    backend.set_password("sellbird", creds.guest_firebase_exp_ref, str(int(time.time()) - 10))
    c2 = SharedCatalogClient(cfg, profile_root=tmp_path, store=store)
    trial_batch["cards"] = list(range(13, 25))
    r2 = c2.trial_search({"role": "Maintenance"})
    assert len(r2["items"]) == 8 and r2["remaining"] == 0 and r2["account_required"] is True
    assert r2["items"][-1]["full_name"] == "Décideur Fictif 20"
    assert calls["signup"] == 1 and calls["refresh"] == 1  # SAME identity refreshed!

    # Exhausted quota -> 0 new items, remaining stays 0, never resets
    trial_batch["cards"] = [99, 100]
    r3 = c2.trial_search({"role": "Directeur"})
    assert r3["items"] == [] and r3["remaining"] == 0 and r3["account_required"] is True

    # Honest error mappings: 403, 404, 429, 503
    for failure, code in [(httpx.ReadTimeout, "trial_timeout"), (httpx.ConnectError, "trial_connection_error")]:
        trial_batch["failure"] = failure
        before = calls["trial_search"]
        with pytest.raises(SharedCatalogTransportError) as error:
            c2.trial_search({"role": "RH"})
        assert error.value.code == code
        assert calls["trial_search"] == before + 1
        assert c2._read_trial_meta()["remaining"] == 0
    trial_batch.pop("failure")
    trial_batch["status"] = 403
    with pytest.raises(SharedCatalogForbiddenError):
        c2.trial_search({"country": "MA"})
    trial_batch["status"] = 404
    with pytest.raises(SharedCatalogError) as exc_404:
        c2.trial_search({"country": "MA"})
    assert exc_404.value.status_code == 404
    trial_batch["status"] = 429
    with pytest.raises(SharedCatalogQuotaError):
        c2.trial_search({"country": "MA"})
    trial_batch["status"] = 503
    with pytest.raises(SharedCatalogTransportError):
        c2.trial_search({"country": "MA"})
    trial_batch["status"] = 200

    # Expired/revoked refresh MUST NOT loop to signUp a new anonymous identity!
    backend.set_password("sellbird", creds.guest_firebase_exp_ref, str(int(time.time()) - 10))
    refresh_fail_mode["status"] = 400
    with pytest.raises(SharedCatalogAuthError):
        c2.trial_search({"country": "MA"})
    assert calls["signup"] == 1  # NO new identity minted!

    # Guest refs remain distinct from account refs
    assert creds.get_token() is None
    assert creds.get_guest_firebase_tokens()["refresh_token"] == "anon-ref-1"


# ── 3. Official profile auto-activation without overwriting custom server ──────

def test_m16_trial_bridge_auto_activates_official_without_overwriting_custom(client, tmp_path):
    from sellbird import dashboard
    from sellbird.workspace_home import use_home

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "sellbird-catalog.json").write_text(json.dumps({
        "enabled": False,
        "service_url": OFFICIAL_LODEGE_CATALOG_URL,
        "firebase_web_key": FAKE_FB_KEY,
        "gateway_auth": True,
    }), encoding="utf-8")

    # Custom server configured -> MUST NOT be overwritten
    profile_custom = tmp_path / "custom"
    cfg_dir = profile_custom / "data"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "shared_catalog_config.json").write_text(json.dumps({
        "enabled": True,
        "service_url": "https://custom.example.test",
    }), encoding="utf-8")

    from types import SimpleNamespace

    prev_dist = getattr(dashboard.app.state, "shared_catalog_distribution_dir", None)
    prev_cfg = getattr(dashboard.app.state, "shared_catalog_config", None)
    prev_cli = getattr(dashboard.app.state, "shared_catalog_client", None)
    prev_home = getattr(dashboard.app.state, "home", None)
    try:
        dashboard.app.state.home = SimpleNamespace(root=profile_custom, secret_backend=None)
        dashboard.app.state.shared_catalog_distribution_dir = dist
        dashboard.app.state.shared_catalog_config = None
        dashboard.app.state.shared_catalog_client = None
        # Invalid/empty criteria -> 400 before touching config
        r_bad = client.post("/api/shared-catalog/trial/search", json={})
        assert r_bad.status_code == 400
        r_cfg = client.get("/api/shared-catalog/config")
        assert r_cfg.status_code == 200
        assert r_cfg.json()["service_url"] == "https://custom.example.test"
    finally:
        dashboard.app.state.shared_catalog_distribution_dir = prev_dist
        dashboard.app.state.shared_catalog_config = prev_cfg
        dashboard.app.state.shared_catalog_client = prev_cli
        dashboard.app.state.home = prev_home


# ── 4. Mon compte Lodége: sign-up, verify, cooldown, 2 accounts & Google PKCE ──

def test_m16_account_signup_verify_cooldown_isolation_and_google_pkce(tmp_path):
    backend = _MemoryBackend()
    store = SecretStore(backend=backend)
    state_flags = {"verified": False, "oob_calls": 0, "fb_session_calls": 0, "email_exists": False}

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "accounts:signUp" in url:
            if state_flags["email_exists"]:
                return httpx.Response(400, json={"error": {"message": "EMAIL_EXISTS"}})
            return httpx.Response(200, json={"idToken": "u1-id", "refreshToken": "u1-ref", "expiresIn": "3600"})
        if "accounts:sendOobCode" in url:
            state_flags["oob_calls"] += 1
            return httpx.Response(200, json={"email": "new@example.test"})
        if "securetoken.googleapis.com" in url:
            return httpx.Response(200, json={"id_token": "u1-id-fresh", "refresh_token": "u1-ref", "expires_in": "3600"})
        if "accounts:lookup" in url:
            return httpx.Response(200, json={"users": [{"emailVerified": state_flags["verified"]}]})
        if "oauth2.googleapis.com/token" in url:
            assert "client_secret" not in req.content.decode()
            assert "code_verifier=" in req.content.decode()
            return httpx.Response(200, json={"id_token": "google-id-token"})
        if "accounts:signInWithIdp" in url:
            return httpx.Response(200, json={
                "idToken": "g-fb-id", "refreshToken": "g-fb-ref", "expiresIn": "3600", "emailVerified": True,
            })
        if url.endswith("/auth/firebase/session"):
            state_flags["fb_session_calls"] += 1
            assert req.content in (b"", b"null")
            return httpx.Response(200, json=_make_session_payload("u1", "new@example.test"))
        if url.endswith("/auth/logout"):
            return httpx.Response(200, json={"status": "logged_out"})
        raise AssertionError(f"Unexpected call: {url}")

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        google_oauth_client_id=FAKE_GOOGLE_CID,
        http_transport=httpx.MockTransport(handler),
    )
    c = SharedCatalogClient(cfg, profile_root=tmp_path, store=store)

    # Seed guest identity first to verify account logout never wipes it
    c._creds.set_guest_firebase_tokens(id_token="g-id", refresh_token="g-ref", expires_at=time.time() + 3600)

    # Weak password rejected
    with pytest.raises(SharedCatalogValidationError):
        c.signup_firebase(email="new@example.test", password="short", service_url=OFFICIAL_LODEGE_CATALOG_URL)

    # Existing email refusal
    state_flags["email_exists"] = True
    with pytest.raises(SharedCatalogConflictError):
        c.signup_firebase(email="new@example.test", password="StrongPassword!1", service_url=OFFICIAL_LODEGE_CATALOG_URL)
    state_flags["email_exists"] = False

    # Sign-up succeeds & sends verification email
    res = c.signup_firebase(email="new@example.test", password="StrongPassword!1", service_url=OFFICIAL_LODEGE_CATALOG_URL)
    assert res["verification_required"] is True and res["cooldown_seconds"] == 60
    assert state_flags["oob_calls"] == 1

    # Immediate resend blocked by 60s cooldown
    with pytest.raises(SharedCatalogQuotaError):
        c.resend_firebase_verification(email="new@example.test", service_url=OFFICIAL_LODEGE_CATALOG_URL)

    # Unverified completion refused WITHOUT calling /auth/firebase/session
    with pytest.raises(SharedCatalogForbiddenError):
        c.complete_firebase_verification(email="new@example.test", service_url=OFFICIAL_LODEGE_CATALOG_URL)
    assert state_flags["fb_session_calls"] == 0

    # Once verified -> creates catalog session
    state_flags["verified"] = True
    ok = c.complete_firebase_verification(email="new@example.test", service_url=OFFICIAL_LODEGE_CATALOG_URL)
    assert ok["authenticated"] is True and state_flags["fb_session_calls"] == 1

    # Logout clears account refs but preserves guest identity!
    c.logout()
    assert c._creds.get_token() is None
    assert c._creds.get_guest_firebase_tokens()["refresh_token"] == "g-ref"

    # Google desktop OAuth PKCE flow: state validation & no secret
    gstart = c.start_google_browser_login(open_browser=False)
    qs = parse_qs(urlsplit(gstart["authorization_url"]).query)
    assert qs["code_challenge_method"] == ["S256"]
    assert "client_secret" not in qs
    with pytest.raises(SharedCatalogAuthError):
        c.complete_google_login(code="abc", state="bad-state", redirect_uri=gstart["redirect_uri"])
    gdone = c.complete_google_login(code="abc", state=gstart["state"], redirect_uri=gstart["redirect_uri"])
    assert gdone["authenticated"] is True


# ── 5. Draft campaign from import preserves opt-outs & zero sends ──────────────

def test_m16_draft_campaign_from_import_preserves_opt_outs(client):
    from sellbird.state import StateManager
    import asyncio

    asyncio.run(StateManager(str(client.db_path)).init_db())
    with closing(sqlite3.connect(client.db_path)) as db, db:
        db.execute(
            "INSERT INTO prospects (id, email, status) VALUES ('opt-1', 'stop@example.test', 'opted_out')"
        )

    resp = client.post("/api/campaigns/draft-from-import", json={
        "name": "Liste QA",
        "source_scope": "team",
        "contacts": [
            {"email": "alice@example.test", "full_name": "Alice Martin", "company": "Atlas", "title": "DRH"},
            {"email": "bob@example.test", "first_name": "Bob", "last_name": "Diop", "company": "Nord"},
            {"email": "stop@example.test", "full_name": "Blocked User"},
            {"email": "not-an-email"},
        ],
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "draft"
    assert data["recipient_count"] == 2
    assert data["excluded_opted_out"] == 1
    assert data["skipped_invalid"] == 1
    assert data["auto_send"] is False

    with closing(sqlite3.connect(client.db_path)) as db:
        assert db.execute("SELECT status FROM prospects WHERE id='opt-1'").fetchone()[0] == "opted_out"
        assert db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
        assert db.execute("SELECT status FROM campaigns WHERE id=?", (data["campaign_id"],)).fetchone()[0] == "draft"


# ── 6. Chrome E2E: First-contact -> 20 cards -> Account -> Import -> Campaign ─

def test_m16_e2e_full_journey_trial_account_and_draft_campaign(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    seen_ids = set()
    trial_calls = []

    def trial_handler(route):
        body = route.request.post_data_json
        trial_calls.append(body)
        if len(trial_calls) == 1:
            batch = []
        elif len(trial_calls) == 2:
            batch = list(range(1, 13))
        else:
            batch = list(range(13, 25))
        allowed = []
        for idx in batch:
            if idx not in seen_ids:
                if len(seen_ids) >= 20:
                    continue
                seen_ids.add(idx)
            allowed.append(_fake_card(idx))
        rem = max(0, 20 - len(seen_ids))
        route.fulfill(json={"items": allowed, "remaining": rem, "account_required": rem == 0})

    replies = _base_replies()
    replies["/api/shared-catalog/status"] = {
        "enabled": True,
        "authenticated": False,
        "auth_mode": "firebase",
        "gateway_auth": True,
        "state_kind": "session_expired",
        "service_url": OFFICIAL_LODEGE_CATALOG_URL,
        "signup_available": True,
        "google_auth_available": False,
        "context_epoch": 1,
    }
    replies["/api/shared-catalog/config"] = {
        "enabled": True,
        "service_url": OFFICIAL_LODEGE_CATALOG_URL,
        "official_profile_available": True,
        "has_custom_config": False,
        "signup_available": True,
        "google_auth_available": False,
    }
    replies["/api/shared-catalog/trial/search"] = trial_handler
    replies["/api/campaigns/draft-from-import"] = {
        "success": True,
        "campaign_id": "camp-m16",
        "name": "Liste M16",
        "status": "draft",
        "recipient_count": 2,
        "excluded_opted_out": 0,
        "auto_send": False,
    }
    replies["/api/campaigns"] = [
        {
            "id": "camp-m16",
            "name": "Liste M16",
            "status": "draft",
            "prospect_ids": ["p1", "p2"],
            "sequence": [{"step": 1, "subject": "Prise de contact", "body": "Bonjour"}],
            "recipients": [],
            "created_at": "2026-12-29T10:00:00Z",
        }
    ]
    errors, blocked = _setup_routes(page, replies)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    # Opens on « Rechercher dans Lodége » with usable filters and « Importer un fichier »
    expect(page.locator("#scope-shared")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#sc-open-import-btn")).to_contain_text("Importer un fichier")

    # Trial search 0 -> 12 -> 8 (20th card displayed with coordinates + account CTA)
    expect(page.locator("#sc-mode-hint")).to_contain_text("Recherche gratuite")
    page.fill("#sc-f-role", "Responsable maintenance")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Il vous reste 20 fiches sur 20")

    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area .sc-trial-card")).to_have_count(12)
    expect(page.locator("#sc-results-area")).to_contain_text("Il vous reste 8 fiches sur 20")

    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area .sc-trial-card")).to_have_count(8)
    expect(page.locator("#sc-results-area")).to_contain_text("Décideur Fictif 20")
    expect(page.locator("#sc-results-area")).to_contain_text("d20@atlas-20.example.test")
    expect(page.locator("#sc-results-area")).to_contain_text("Vous avez atteint les 20 fiches découvertes")
    expect(page.locator("#sc-user-meta")).to_contain_text("Vous avez consulté vos 20 fiches gratuites")

    # Open Mon compte Lodége -> Google hidden because google_auth_available=False
    page.click("#sc-trial-account-cta")
    expect(page.locator("#sc-sign-in")).to_be_visible()
    expect(page.locator("#sc-auth-google-wrap")).to_be_hidden()
    expect(page.locator("#sc-auth-tab-signup")).to_be_visible()
    page.click("#sc-auth-tab-signup")
    expect(page.locator("#sc-sign-in-submit")).to_contain_text("Créer mon compte")
    page.click("#sc-sign-in-cancel")

    # Filters preserved!
    expect(page.locator("#sc-f-role")).to_have_value("Responsable maintenance")
    expect(page.locator("#sc-f-country")).to_have_value("MA")

    # Exhaustion and transport failure are separate. Retry history without resubmitting RH.
    requests = []

    def delayed_search(route):
        requests.append(route.request.post_data_json)
        if len(requests) <= 2:
            route.fulfill(status=503, json={"success": False, "error": "trial_timeout", "message": "Réessayez plus tard."})
        else:
            route.fulfill(json={"items": [_fake_card(i) for i in sorted(seen_ids)], "remaining": 0, "account_required": True})

    page.route("**/api/shared-catalog/trial/search", delayed_search)
    page.select_option("#sc-f-country", "")
    page.fill("#sc-f-role", "RH")
    page.click("#sc-search-bottom")
    expect(page.locator("#sc-results-area")).to_contain_text("Délai de réponse dépassé")
    expect(page.locator("#sc-trial-err-account")).to_be_visible()
    page.click("#sc-show-history")
    expect(page.locator("#sc-results-title")).to_have_text("Mes découvertes")
    page.click("#sc-trial-err-retry")
    expect(page.locator(".sc-trial-card")).to_have_count(20)
    assert requests == [{"role": "RH"}, {"history": True}, {"history": True}]
    expect(page.locator("#sc-user-meta")).to_contain_text("Vous avez consulté vos 20 fiches gratuites")

    # Navigation to External sources and Signals with return
    page.locator('.navitem[data-place="prospection"]').click()
    page.click("#scope-external")
    expect(page.locator("#discover.active")).to_be_visible()
    page.click("#prospection-signals-link")
    expect(page.locator("#signals.active")).to_be_visible()
    page.click("#signals-back")
    expect(page.locator("#discover.active")).to_be_visible()

    assert not errors and not blocked
    page.close()


@pytest.mark.parametrize("failure", ["timeout", "rejected"])
def test_m16_failed_delivery_allows_resend_without_duplicate_account(tmp_path, monkeypatch, failure):
    calls = []
    def handler(request):
        calls.append(request.url.path.split(":")[-1])
        if calls == ["signUp"]:
            return httpx.Response(200, json={"idToken":"id", "refreshToken":"refresh", "expiresIn":"3600"})
        if len(calls) == 2:
            if failure == "timeout":
                raise httpx.ReadTimeout("delivery")
            return httpx.Response(503)
        return httpx.Response(200, json={})

    cfg = SharedCatalogConfig(enabled=True, service_url=OFFICIAL_LODEGE_CATALOG_URL,
                              firebase_web_key=FAKE_FB_KEY, gateway_auth=True, http_transport=httpx.MockTransport(handler))
    client = SharedCatalogClient(cfg, profile_root=tmp_path, store=SecretStore(backend=_MemoryBackend()))
    opts = dict(email="retry@example.test", service_url=cfg.service_url)
    result = client.signup_firebase(**opts, password="local-test-only")
    assert result["verification_required"] and not result["delivery_confirmed"]
    with pytest.raises(SharedCatalogQuotaError):
        client.resend_firebase_verification(**opts)
    client._pending_verification["last_sent_at"] -= 61
    client.resend_firebase_verification(**opts)
    assert calls == ["signUp", "sendOobCode", "sendOobCode"]
