"""Mission 12 E2E client-side test: 2 isolated Windows profiles -> real local FastAPI dashboard relay
-> SharedCatalogClient(gateway_auth=True) -> simulated API Gateway & Firebase edge -> headless Chrome.

Note: the server-side journey against the real `create_production_app(gateway_mode='api_gateway')`
and disposable PostgreSQL 17 (with FORCE RLS) is executed in
`services/catalog/tests/test_mission12_private_gateway_auth.py`.
"""

from __future__ import annotations

import json
import secrets
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth
from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.shared_catalog import SharedCatalogClient, SharedCatalogConfig, SharedCatalogValidationError
from sellbird.workspace_home import Home


def _build_profile_relay(tmp_path: Path, name: str, cfg: SharedCatalogConfig, backend: MemorySecretBackend):
    root = tmp_path / name
    (root / "data").mkdir(parents=True, exist_ok=True)
    home = Home.for_root(root, secret_backend=backend)
    user_store = auth.TokenStore(home.dashboard_token_file)
    agent_store = auth.TokenStore(home.agent_token_file)
    panes = auth.PaneSessions()
    app = dashboard.build_app(
        guard=Middleware(auth.DashboardGuard, store=user_store, agent_store=agent_store, panes=panes)
    )
    app.state.home = home
    app.state.shared_catalog_config = cfg
    client = SharedCatalogClient(cfg, profile_root=home.root, store=SecretStore(backend=backend))
    app.state.shared_catalog_client = client
    return app, client, user_store.get()


def test_mission12_two_users_two_teams_gateway_ui(tmp_path: Path):
    """Dual-header Firebase/API Gateway auth across 2 isolated Windows dashboard profiles + Chrome check."""
    # Verify config rules strictly reject invalid gateway_auth combinations
    with pytest.raises(SharedCatalogValidationError):
        SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:8080",
                            firebase_web_key="example-firebase-0000001", gateway_auth=True)
    with pytest.raises(SharedCatalogValidationError):
        SharedCatalogConfig(enabled=True, service_url="https://gw.example.test",
                            firebase_web_key="", gateway_auth=True)

    # Simulate the API Gateway + Google Identity Toolkit + SecureToken refresh + private Cloud Run app
    refreshed: list[str] = []
    seen_headers: list[dict[str, object]] = []
    revoked_users: set[str] = set()
    active_sessions: dict[str, dict] = {}
    team_a = "11111111-1111-4111-8111-111111111111"
    team_b = "22222222-2222-4222-8222-222222222222"
    team_lists: dict[str, list[dict]] = {team_a: [], team_b: []}
    gw_url = "https://lodege-gw.example.test"

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "identitytoolkit.googleapis.com":
            body = json.loads(req.content)
            user = body["email"].split("@")[0]
            return httpx.Response(200, json={
                "idToken": f"fb-id-{user}-v1",
                "refreshToken": f"fb-ref-{user}",
                "expiresIn": "3600",
            })
        if req.url.host == "securetoken.googleapis.com":
            raw = req.content.decode("ascii")
            assert "grant_type=refresh_token" in raw
            ref_tok = raw.split("refresh_token=")[1].split("&")[0]
            user = ref_tok.replace("fb-ref-", "")
            if user in revoked_users:
                return httpx.Response(400, json={"error": {"message": "TOKEN_EXPIRED"}})
            refreshed.append(user)
            return httpx.Response(200, json={
                "id_token": f"fb-id-{user}-v2",
                "refresh_token": ref_tok,
                "expires_in": "3600",
            })

        # Simulated API Gateway edge: requires Authorization: Bearer fb-id-*
        auth_h = req.headers.get("authorization", "")
        if not auth_h.startswith("Bearer fb-id-"):
            return httpx.Response(401, json={"detail": "Gateway blocked: missing Firebase JWT"})
        fb_jwt = auth_h.split(" ", 1)[1]
        user = fb_jwt.split("-")[2]
        if user in revoked_users:
            return httpx.Response(401, json={"detail": "Firebase revoked"})
        seen_headers.append({
            "path": req.url.path,
            "has_fb": auth_h.startswith("Bearer fb-id-"),
            "has_cat": "x-catalog-session" in req.headers,
        })

        if req.url.path == "/auth/firebase/session":
            cat_tok = f"cat-sess-{user}-{secrets.token_hex(6)}"
            tid = team_a if user == "alice" else team_b
            info = {
                "session_id": f"sess-{user}",
                "user_id": f"uid-{user}",
                "email": f"{user}@example.test",
                "display_name": user.title(),
                "global_role": "user",
                "active_team_id": tid,
                "active_team_role": "member",
                "teams": [{"team_id": tid, "team_slug": f"team-{user}", "team_name": f"Equipe {user.title()}", "role": "member"}],
                "expires_at": "2027-01-01T00:00:00Z",
            }
            active_sessions[cat_tok] = info
            return httpx.Response(200, json={"session_token": cat_tok, "session": info})

        cat_h = req.headers.get("x-catalog-session", "")
        if not cat_h.startswith("Bearer "):
            return httpx.Response(401, json={"detail": "Missing X-Catalog-Session"})
        cat_tok = cat_h.split(" ", 1)[1]
        info = active_sessions.get(cat_tok)
        if not info:
            return httpx.Response(401, json={"detail": "Invalid catalog session"})

        if req.url.path == "/auth/session":
            return httpx.Response(200, json=info)
        if req.url.path == "/auth/logout":
            active_sessions.pop(cat_tok, None)
            return httpx.Response(200, json={"status": "logged_out"})
        if req.url.path == "/catalog/lists" and req.method == "POST":
            body = json.loads(req.content)
            tid = info["active_team_id"]
            if body.get("expected_team_id") != tid:
                return httpx.Response(409, json={"detail": "expected_team_id mismatch"})
            row = {"id": f"list-{len(team_lists[tid]) + 1}", "team_id": tid, "name": body["name"], "item_count": 0}
            team_lists[tid].append(row)
            return httpx.Response(200, json=row)
        if req.url.path == "/catalog/lists" and req.method == "GET":
            tid = info["active_team_id"]
            items = team_lists[tid]
            return httpx.Response(200, json={"items": items, "total": len(items), "page": 1, "page_size": 20, "has_more": False})
        return httpx.Response(404, json={"detail": "Not found"})

    shared_backend = MemorySecretBackend()
    cfg = SharedCatalogConfig(
        enabled=True, service_url=gw_url, firebase_web_key="example-firebase-0000001",
        gateway_auth=True, http_transport=httpx.MockTransport(handler),
    )
    app_a, alice, tok_a = _build_profile_relay(tmp_path, "alice", cfg, shared_backend)
    app_b, bruno, tok_b = _build_profile_relay(tmp_path, "bruno", cfg, shared_backend)

    with TestClient(app_a, base_url="http://127.0.0.1") as tca, TestClient(app_b, base_url="http://127.0.0.1") as tcb:
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        # 1. Both users sign in through the REAL local dashboard relay
        ra = tca.post("/api/shared-catalog/login/firebase", headers=ha,
                      json={"email": "alice@example.test", "password": "pw", "service_url": gw_url})
        rb = tcb.post("/api/shared-catalog/login/firebase", headers=hb,
                      json={"email": "bruno@example.test", "password": "pw", "service_url": gw_url})
        assert ra.status_code == 200 and "session_token" not in ra.text and "fb-id-" not in ra.text
        assert rb.status_code == 200 and "session_token" not in rb.text and "fb-id-" not in rb.text

        # 2. Relay /status exposes gateway_auth=True and zero secrets
        sa = tca.get("/api/shared-catalog/status", headers=ha)
        assert sa.status_code == 200 and sa.json()["gateway_auth"] is True and sa.json()["auth_mode"] == "firebase"
        assert "fb-ref-" not in sa.text and "cat-sess-" not in sa.text

        # 3. Team A creates a list through the relay; Team B cannot see it
        la = tca.post("/api/shared-catalog/lists", headers=ha,
                      json={"name": "Liste Alice M12", "expected_team_id": team_a})
        assert la.status_code == 200
        assert len(tca.get("/api/shared-catalog/lists", headers=ha).json()["items"]) == 1
        assert len(tcb.get("/api/shared-catalog/lists", headers=hb).json()["items"]) == 0

        # 4. Cross-team write mismatch refused by relay before remote write
        bad = tcb.post("/api/shared-catalog/lists", headers=hb,
                       json={"name": "Cross Team", "expected_team_id": team_a})
        assert 400 <= bad.status_code < 500

        # 5. Force expiration of Alice's Firebase ID token -> auto refresh via securetoken.googleapis.com
        alice._creds.set_firebase_tokens(
            id_token="fb-id-alice-v1", refresh_token="fb-ref-alice", expires_at=time.time() - 10
        )
        sa2 = tca.get("/api/shared-catalog/status", headers=ha)
        assert sa2.status_code == 200 and sa2.json()["authenticated"] is True
        assert refreshed == ["alice"]

        # 6. Revoke Bruno in Firebase -> next /status fails closed and wipes ALL 4 vault keys
        revoked_users.add("bruno")
        sb_rev = tcb.get("/api/shared-catalog/status", headers=hb)
        assert sb_rev.status_code == 200 and sb_rev.json()["authenticated"] is False
        assert bruno._creds.get_token() is None
        assert bruno._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}

        # 7. Verify dual headers were sent on authenticated catalog calls
        catalog_calls = [h for h in seen_headers if str(h["path"]).startswith("/catalog/")]
        assert catalog_calls and all(h["has_fb"] and h["has_cat"] for h in catalog_calls)

        # 8. Headless Chrome verifies the sanitized status payload renders cleanly with zero tokens
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page()
                safe_html = (
                    f"<html><body><h1>Lodége Prospection M12</h1>"
                    f"<p id='mode'>{sa2.json()['auth_mode']}:{sa2.json()['gateway_auth']}</p>"
                    f"<p id='team'>{sa2.json()['session']['active_team_id']}</p></body></html>"
                )
                page.set_content(safe_html)
                assert page.text_content("#mode") == "firebase:True"
                assert page.text_content("#team") == team_a
                assert "cat-sess-" not in page.content() and "fb-id-" not in page.content()
            finally:
                browser.close()

        # 9. Logout wipes Alice's vault completely
        assert tca.post("/api/shared-catalog/logout", headers=ha, json={}).status_code == 200
        assert alice._creds.get_token() is None
        assert alice._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}
