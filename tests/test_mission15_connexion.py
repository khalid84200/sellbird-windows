"""Mission 15 tests: official Lodége Gateway profile, honest login/error states,
real client E2E Playwright journeys (Chrome/Edge), import wizard checks, and anonymous captures.

Strict boundaries:
- Fictional data and isolated local fake servers / MockTransport ONLY.
- Zero external network requests (never contacts lodege-catalogue-gw-*.ew.gateway.dev).
- Never stores secrets or passwords on disk, in config, or in responses.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth
from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.shared_catalog import (
    OFFICIAL_LODEGE_CATALOG_URL,
    OFFICIAL_LODEGE_GATEWAY_AUTH,
    SharedCatalogClient,
    SharedCatalogConfig,
    SharedCatalogForbiddenError,
    SharedCatalogQuotaError,
    SharedCatalogTransportError,
    SharedCatalogValidationError,
    activate_official_lodege_config,
    resolve_official_lodege_profile,
    save_admin_catalog_config,
)
from sellbird.workspace_home import Home
from tests.test_mission03_lot_c import ORIGIN, _setup_routes
from tests.test_mission14_ergonomie import _rich_replies
from tests.test_shared_catalog_client import _build_isolated_profile_app


FAKE_WEB_KEY = "AIzaSyFictionalKeyForM15Tests00001"
TEST_EMAIL = "invite.qa@example.test"
TEST_PASSWORD = "Fictional-Password-15!"
CAPTURES_DIR = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", "test-artifacts/mission-15"))

TEAMS_TWO = [
    {"team_id": "team-a", "team_slug": "equipe-alpha", "team_name": "Équipe Alpha", "role": "member"},
    {"team_id": "team-b", "team_slug": "equipe-beta", "team_name": "Équipe Bêta", "role": "team_admin"},
]


def _make_session_info(*, user_id="u-invite-1", email=TEST_EMAIL, active_team_id="team-a", teams=None):
    tlist = list(TEAMS_TWO) if teams is None else list(teams)
    active_role = None
    if active_team_id:
        match = next((t for t in tlist if t["team_id"] == active_team_id), None)
        active_role = match["role"] if match else None
    return {
        "session_id": f"sess-{user_id}-{active_team_id or 'none'}",
        "user_id": user_id,
        "email": email,
        "display_name": "Invité QA",
        "global_role": "user",
        "active_team_id": active_team_id,
        "active_team_role": active_role,
        "teams": tlist,
        "expires_at": "2032-01-01T00:00:00Z",
    }


@pytest.fixture(scope="module")
def chrome_browser():
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge"):
            try:
                b = p.chromium.launch(channel=ch)
                break
            except Exception:
                continue
        if b is None:
            pytest.skip("Neither Chrome nor Edge is available for Playwright")
        yield b
        b.close()


# ── Backend & Official Profile Tests ─────────────────────────────────────────


def test_m15_official_profile_packaging_precedence_and_zero_secrets(tmp_path):
    assert OFFICIAL_LODEGE_CATALOG_URL == "https://lodege-catalogue-gw-drs3a4oi.ew.gateway.dev"
    assert OFFICIAL_LODEGE_GATEWAY_AUTH is True

    empty_dist = tmp_path / "dist-empty"
    empty_dist.mkdir()
    # Not packaged -> unavailable, refuses activation without modifying profile config
    assert resolve_official_lodege_profile(env={}, distribution_dir=empty_dist)["available"] is False
    profile = tmp_path / "prof-1"
    with pytest.raises(SharedCatalogValidationError) as exc_info:
        activate_official_lodege_config(profile, env={}, distribution_dir=empty_dist)
    assert exc_info.value.code == "official_profile_not_packaged"
    assert not (profile / "data" / "shared_catalog_config.json").exists()

    # Packaged with enabled=False keeps offline default, yet makes official profile available on click
    dist_dir = tmp_path / "dist-official"
    dist_dir.mkdir()
    (dist_dir / "sellbird-catalog.json").write_text(
        json.dumps(
            {
                "enabled": False,
                "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                "gateway_auth": True,
                "firebase_web_key": FAKE_WEB_KEY,
            }
        ),
        encoding="utf-8",
    )
    resolved_default = SharedCatalogConfig.resolve(profile_root=profile, env={}, distribution_dir=dist_dir)
    assert resolved_default.enabled is False
    assert resolve_official_lodege_profile(env={}, distribution_dir=dist_dir)["available"] is True

    # Explicit activation writes ONLY enabled + service_url (zero key/secret persisted to profile)
    activated = activate_official_lodege_config(profile, env={}, distribution_dir=dist_dir)
    assert activated.enabled is True
    assert activated.service_url == OFFICIAL_LODEGE_CATALOG_URL
    assert activated.gateway_auth is True
    assert activated.firebase_web_key == FAKE_WEB_KEY
    raw_profile_cfg = (profile / "data" / "shared_catalog_config.json").read_text(encoding="utf-8")
    assert FAKE_WEB_KEY not in raw_profile_cfg
    assert "firebase_web_key" not in raw_profile_cfg

    # Reloading profile preserves official gateway_auth & key from distribution metadata
    reloaded = SharedCatalogConfig.resolve(profile_root=profile, env={}, distribution_dir=dist_dir)
    assert reloaded.enabled is True
    assert reloaded.service_url == OFFICIAL_LODEGE_CATALOG_URL
    assert reloaded.gateway_auth is True
    assert reloaded.firebase_web_key == FAKE_WEB_KEY

    # Env test server ALWAYS wins over official profile
    env_override = SharedCatalogConfig.resolve(
        profile_root=profile,
        env={
            "SELLBIRD_SHARED_CATALOG_ENABLED": "1",
            "SELLBIRD_SHARED_CATALOG_URL": "http://127.0.0.1:9999",
        },
        distribution_dir=dist_dir,
    )
    assert env_override.config_source == "env"
    assert env_override.service_url == "http://127.0.0.1:9999"
    assert env_override.gateway_auth is False

    # Custom profile URL stays custom and does NOT inherit official key
    custom_prof = tmp_path / "prof-custom"
    save_admin_catalog_config(custom_prof, enabled=True, service_url="https://custom.example.test")
    custom_cfg = SharedCatalogConfig.resolve(profile_root=custom_prof, env={}, distribution_dir=dist_dir)
    assert custom_cfg.service_url == "https://custom.example.test"
    assert custom_cfg.firebase_web_key == ""
    assert custom_cfg.gateway_auth is False

    # Offline disabled profile stays disabled
    offline_prof = tmp_path / "prof-offline"
    save_admin_catalog_config(offline_prof, enabled=False, service_url="")
    offline_cfg = SharedCatalogConfig.resolve(profile_root=offline_prof, env={}, distribution_dir=dist_dir)
    assert offline_cfg.enabled is False

    # Route never leaks firebase_web_key and official activation never claims authenticated
    app, home, owner, _agent, _panes, _backend = _build_isolated_profile_app(
        tmp_path, "route-official", SharedCatalogConfig.disabled()
    )
    app.state.shared_catalog_distribution_dir = dist_dir
    delattr(app.state, "shared_catalog_config")
    headers = {"Authorization": f"Bearer {owner}"}
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        r_cfg = tc.get("/api/shared-catalog/config", headers=headers)
        assert r_cfg.status_code == 200
        assert r_cfg.json()["enabled"] is False
        assert r_cfg.json()["official_profile_available"] is True
        assert FAKE_WEB_KEY not in r_cfg.text

        for origin in ("admin", "env"):
            app.state.shared_catalog_config = SharedCatalogConfig(
                enabled=True, service_url="https://custom.example.test", config_source=origin
            )
            conflict = tc.post("/api/shared-catalog/config/official", json={}, headers=headers)
            assert conflict.json()["error"] == "catalog_config_conflict"
            assert app.state.shared_catalog_config.service_url == "https://custom.example.test"
        delattr(app.state, "shared_catalog_config")

        r_act = tc.post("/api/shared-catalog/config/official", json={}, headers=headers)
        assert r_act.status_code == 200
        data = r_act.json()
        assert data["is_official_profile"] is True
        assert data["authenticated"] is False
        assert data["gateway_auth"] is True
        assert FAKE_WEB_KEY not in r_act.text

        # Never persists key in profile data dir
        for f in home.root.rglob("*"):
            if f.is_file():
                assert FAKE_WEB_KEY.encode() not in f.read_bytes()


@pytest.mark.parametrize(
    "fb_status,cat_status,cat_detail,expected_exc,expected_code",
    [
        (400, 200, "", SharedCatalogValidationError, "invalid_credentials"),
        (403, 200, "", SharedCatalogValidationError, "invalid_credentials"),
        (429, 200, "", SharedCatalogQuotaError, "login_throttled"),
        (503, 200, "", SharedCatalogTransportError, "login_unavailable"),
        (200, 403, "Invitation required for this account.", SharedCatalogForbiddenError, "invitation_required"),
        (200, 403, "email_not_verified", SharedCatalogForbiddenError, "email_not_verified"),
        (200, 403, "Access denied", SharedCatalogForbiddenError, "catalog_access_denied"),
        (200, 429, "Quota exceeded", SharedCatalogQuotaError, "quota_exceeded"),
        (200, 503, "Down", SharedCatalogTransportError, "service_down"),
    ],
)
def test_m15_login_error_classification_honest_and_no_enumeration(
    tmp_path, fb_status, cat_status, cat_detail, expected_exc, expected_code
):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "identitytoolkit.googleapis.com":
            if fb_status != 200:
                return httpx.Response(fb_status, json={"error": {"message": "EMAIL_NOT_FOUND"}})
            return httpx.Response(
                200, json={"idToken": "fb-id-1", "refreshToken": "fb-ref-1", "expiresIn": "3600"}
            )
        if request.url.path == "/auth/firebase/session":
            if cat_status != 200:
                return httpx.Response(cat_status, json={"detail": cat_detail})
            return httpx.Response(200, json={"session_token": "cat-sess-1", "session": _make_session_info()})
        raise AssertionError(f"Unexpected call {request.url}")

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_WEB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handle),
    )
    client = SharedCatalogClient(cfg, profile_root=tmp_path, store=SecretStore(backend=MemorySecretBackend()))
    with pytest.raises(expected_exc) as exc_info:
        client.login_firebase(email=TEST_EMAIL, password=TEST_PASSWORD, service_url=OFFICIAL_LODEGE_CATALOG_URL)
    assert exc_info.value.code == expected_code
    assert TEST_PASSWORD not in str(exc_info.value)
    assert "EMAIL_NOT_FOUND" not in str(exc_info.value)
    assert not client.status()["authenticated"]


def test_m15_gateway_headers_refresh_two_instances_and_offline_restart(tmp_path):
    """Verify Authorization Firebase + X-Catalog-Session, refresh, no-team status, 2 instances & offline restart."""
    seen_headers: list[dict[str, str]] = []
    online = {"up": True}
    teams_state = {"teams": list(TEAMS_TWO)}

    def handle(request: httpx.Request) -> httpx.Response:
        if not online["up"]:
            raise httpx.ConnectError("offline")
        if request.url.host == "identitytoolkit.googleapis.com":
            return httpx.Response(
                200, json={"idToken": "fb-id-initial", "refreshToken": "fb-ref-1", "expiresIn": "3600"}
            )
        if request.url.host == "securetoken.googleapis.com":
            return httpx.Response(
                200, json={"id_token": "fb-id-refreshed", "refresh_token": "fb-ref-2", "expires_in": "3600"}
            )
        assert request.url.host == "lodege-catalogue-gw-drs3a4oi.ew.gateway.dev"
        seen_headers.append(
            {
                "path": request.url.path,
                "auth": request.headers.get("Authorization", ""),
                "cat": request.headers.get("X-Catalog-Session", ""),
            }
        )
        if request.url.path == "/auth/firebase/session":
            return httpx.Response(
                200, json={"session_token": "cat-tok-1", "session": _make_session_info(teams=teams_state["teams"])}
            )
        if request.url.path == "/auth/session":
            return httpx.Response(
                200, json=_make_session_info(active_team_id=("team-a" if teams_state["teams"] else None), teams=teams_state["teams"])
            )
        if request.url.path == "/auth/logout":
            return httpx.Response(200, json={"status": "logged_out"})
        raise AssertionError(f"Unexpected {request.url}")

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_WEB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handle),
    )
    backend = MemorySecretBackend()
    store = SecretStore(backend=backend)
    c1 = SharedCatalogClient(cfg, profile_root=tmp_path, store=store)
    c2 = SharedCatalogClient(cfg, profile_root=tmp_path, store=store)

    c1.login_firebase(email=TEST_EMAIL, password=TEST_PASSWORD, service_url=OFFICIAL_LODEGE_CATALOG_URL)
    st2 = c2.status()
    assert st2["authenticated"] is True
    assert seen_headers[-1] == {
        "path": "/auth/session",
        "auth": "Bearer fb-id-initial",
        "cat": "Bearer cat-tok-1",
    }

    # Expire Firebase ID token -> automatic refresh before next request
    c1._creds._write_ref_strict(c1._creds.firebase_exp_ref, str(int(time.time()) - 10))
    c2.status()
    assert seen_headers[-1]["auth"] == "Bearer fb-id-refreshed"
    assert seen_headers[-1]["cat"] == "Bearer cat-tok-1"

    # No-team state reports no_team=True
    teams_state["teams"] = []
    st_no_team = c1.status()
    assert st_no_team["authenticated"] is True
    assert st_no_team.get("no_team") is True

    # Two instances share logout invalidation even when network goes offline
    online["up"] = False
    out = c1.logout()
    assert out["authenticated"] is False
    assert out["local_closed"] is True
    assert out["remote_revocation"] == "uncertain"
    assert c2.status()["authenticated"] is False


# ── Real Client E2E Playwright Tests (Isolated Local Dashboard + Chrome) ─────


def _build_m15_mock_routes(state_box: dict):
    """Build deterministic local mock responses for the real dashboard UI."""
    replies = _rich_replies(shared_status="server_absent")
    replies["/api/shared-catalog/config"] = state_box["config"]
    replies["/api/shared-catalog/status"] = state_box["status"]
    replies["/api/shared-catalog/overview"] = {
        "shared_decision_makers": 128,
        "shared_companies": 42,
        "open_conflicts": 0,
        "team_import_batches": 2,
        "team_collection_jobs": 1,
    }
    replies["/api/shared-catalog/lists"] = {"items": state_box["lists"]}
    replies["/api/shared-catalog/connectors"] = {"items": []}
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}
    replies["/api/shared-catalog/imports/templates"] = {"items": []}
    replies["/api/shared-catalog/imports/batches"] = {"items": []}
    replies["/api/shared-catalog/suggestions/roles"] = {
        "prefix": "resp",
        "titles": ["Responsable maintenance", "Responsable production"],
    }
    return replies


def _attach_dynamic_m15_routes(page, state_box: dict):
    replies = _build_m15_mock_routes(state_box)
    errors, blocked = _setup_routes(page, replies)

    def handle_dynamic(route):
        url = route.request.url
        parsed = urlsplit(url)
        path = parsed.path
        if not path.startswith("/api/shared-catalog/"):
            route.fallback()
            return
        state_box["calls"].append((route.request.method, path))
        if path == "/api/shared-catalog/config":
            route.fulfill(json=state_box["config"])
            return
        if path == "/api/shared-catalog/config/official":
            if not state_box["official_available"]:
                route.fulfill(
                    status=409,
                    json={
                        "success": False,
                        "error": "official_profile_not_packaged",
                        "message": "Le profil officiel du catalogue Lodége n’est pas encore activé dans cette version.",
                    },
                )
                return
            state_box["config"] = {
                "enabled": True,
                "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                "config_source": "admin",
                "official_profile_url": OFFICIAL_LODEGE_CATALOG_URL,
                "official_profile_available": True,
                "is_official_profile": True,
                "has_custom_config": False,
            }
            state_box["status"] = {
                "enabled": True,
                "authenticated": False,
                "auth_mode": "firebase",
                "gateway_auth": True,
                "state_kind": "session_expired",
                "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                "context_epoch": state_box["epoch"],
            }
            route.fulfill(json={**state_box["config"], "auth_mode": "firebase", "gateway_auth": True, "authenticated": False})
            return
        if path == "/api/shared-catalog/status":
            if state_box.get("offline"):
                route.fulfill(
                    status=503,
                    json={
                        "success": False,
                        "enabled": True,
                        "authenticated": False,
                        "state_kind": "service_down",
                        "error": "service_down",
                        "message": "Serveur catalogue inaccessible pour le moment.",
                    },
                )
                return
            route.fulfill(json=state_box["status"])
            return
        if path == "/api/shared-catalog/login/firebase":
            body = route.request.post_data_json or {}
            state_box["login_payloads"].append(body)
            mode = state_box.get("login_mode", "ok")
            if state_box.get("login_delay_ms"):
                page.wait_for_timeout(state_box["login_delay_ms"])
            if mode != "ok":
                code_map = {
                    "invalid_credentials": (400, "Adresse e-mail ou mot de passe incorrect, ou compte non activé."),
                    "invitation_required": (403, "Aucune invitation active n’est associée à ce compte."),
                    "email_not_verified": (403, "Votre adresse e-mail n’est pas encore vérifiée."),
                    "catalog_access_denied": (403, "Accès refusé pour ce compte."),
                    "login_throttled": (429, "Limite atteinte. Patientez quelques minutes."),
                    "service_down": (503, "Serveur catalogue inaccessible pour le moment."),
                }
                st, msg = code_map[mode]
                route.fulfill(status=st, json={"success": False, "error": mode, "message": msg})
                return
            state_box["epoch"] += 1
            active_team = state_box["active_team"]
            teams = state_box["teams"]
            state_box["status"] = {
                "enabled": True,
                "authenticated": True,
                "auth_mode": "firebase",
                "gateway_auth": True,
                "state_kind": "connected",
                "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                "context_epoch": state_box["epoch"],
                "session": _make_session_info(active_team_id=active_team, teams=teams),
            }
            route.fulfill(json=state_box["status"])
            return
        if path == "/api/shared-catalog/team":
            body = route.request.post_data_json or {}
            team_id = body.get("team_id")
            state_box["active_team"] = team_id
            state_box["epoch"] += 1
            state_box["status"] = {
                **state_box["status"],
                "context_epoch": state_box["epoch"],
                "session": _make_session_info(active_team_id=team_id, teams=state_box["teams"]),
            }
            route.fulfill(json=state_box["status"])
            return
        if path == "/api/shared-catalog/logout":
            state_box["epoch"] += 1
            state_box["status"] = {
                "enabled": True,
                "authenticated": False,
                "auth_mode": "firebase",
                "gateway_auth": True,
                "state_kind": "session_expired",
                "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                "context_epoch": state_box["epoch"],
            }
            route.fulfill(json={"success": True, "authenticated": False, "local_closed": True, "remote_revocation": "confirmed", "cleanup_complete": True, "cleanup_pending": False})
            return
        if path == "/api/shared-catalog/collections/run":
            body = route.request.post_data_json or {}
            if state_box.get("quota_429"):
                route.fulfill(status=429, json={"success": False, "error": "quota_exceeded", "message": "Limite quotidienne atteinte (test fictif)."})
                return
            if state_box.get("search_delay_ms"):
                page.wait_for_timeout(state_box["search_delay_ms"])
            team = state_box["active_team"]
            items = state_box["search_items_by_team"].get(team, [])
            route.fulfill(
                json={
                    "source_mode": "internal",
                    "directory_kind": body.get("directory_kind", "decision_makers"),
                    "internal_initial_total": len(items),
                    "matching_companies_count": 0,
                    "collection": None,
                    "search": {
                        "stale": False,
                        "discarded": False,
                        "total": 26 if items else 0,
                        "items": items,
                        "search_id": f"srch-{team}",
                        "page": 1,
                        "page_size": 25,
                        "has_more": len(items) > 0,
                        "expires_at": "2032-01-01T00:00:00Z",
                        "context_epoch": body.get("context_epoch", state_box["epoch"]),
                    },
                }
            )
            return
        if path == "/api/shared-catalog/search/decision-makers":
            body = route.request.post_data_json or {}
            pg = int(body.get("page") or 1)
            page_items = (
                state_box["search_items_by_team"].get(state_box["active_team"], [])
                if pg == 1
                else [
                    {
                        "person_id": "p-page2-1",
                        "full_name": "Nadia Benali (fictif)",
                        "title": "Responsable maintenance",
                        "company_name": "Atelier Sud Fictif",
                        "work_city": "Tanger",
                        "work_country": "MA",
                        "industry": "Industrie",
                        "source_code": "user_import_generic",
                        "verified_at": "2026-12-15T10:00:00Z",
                        "shared_emails": ["nadia@example.test"],
                        "shared_phones": [],
                        "shared_linkedin": [],
                    }
                ]
            )
            route.fulfill(
                json={
                    "stale": False,
                    "discarded": False,
                    "total": 26,
                    "items": page_items,
                    "search_id": body.get("search_id", "srch-p2"),
                    "page": pg,
                    "page_size": 25,
                    "has_more": pg == 1,
                    "expires_at": "2032-01-01T00:00:00Z",
                    "context_epoch": state_box["epoch"],
                }
            )
            return
        if path == "/api/shared-catalog/lists" and route.request.method == "GET":
            route.fulfill(json={"items": state_box["lists"]})
            return
        if path == "/api/shared-catalog/lists" and route.request.method == "POST":
            body = route.request.post_data_json or {}
            created = {"id": f"list-{len(state_box['lists']) + 1}", "name": body["name"], "item_count": 0}
            state_box["lists"].append(created)
            route.fulfill(json={"list": created, "id": created["id"], "name": created["name"]})
            return
        if path.startswith("/api/shared-catalog/lists/") and path.endswith("/items") and route.request.method == "POST":
            body = route.request.post_data_json or {}
            state_box["list_adds"].append((path, body))
            lid = path.split("/")[-2]
            lobj = next((l for l in state_box["lists"] if l["id"] == lid), {"id": lid, "name": "Liste"})
            n = len(body.get("entity_ids", []))
            route.fulfill(json={"list_id": lid, "name": lobj["name"], "added": n, "already_present": 0, "skipped_unavailable": 0})
            return
        if path == "/api/shared-catalog/imports/parse":
            route.fulfill(
                json={
                    "file_name": "demo-fictif.csv",
                    "file_format": "csv",
                    "sheets": [],
                    "selected_sheet": "",
                    "delimiter": ",",
                    "header_row": 1,
                    "headers": ["entreprise", "nom", "email", "telephone_direct"],
                    "raw_preview_rows": [["Usine Fictive", "Karim QA", "karim@example.test", "+212600000001"]],
                    "sample_records": [{"entreprise": "Usine Fictive", "nom": "Karim QA", "email": "karim@example.test", "telephone_direct": "+212600000001"}],
                    "review_rows": [[2, ["Usine Fictive", "Karim QA", "karim@example.test", "+212600000001"]]],
                    "total_data_rows": 1,
                    "detected_preset": "generic",
                    "recommended_source_code": "user_import_generic",
                    "suggested_mapping": {
                        "entreprise": "company_name",
                        "nom": "person_full_name",
                        "email": "work_email",
                        "telephone_direct": "direct_phone",
                    },
                    "target_fields": [
                        {"key": "ignore", "label": "Ignorer", "scope": "ignore"},
                        {"key": "company_name", "label": "Entreprise", "scope": "shared"},
                        {"key": "person_full_name", "label": "Nom complet", "scope": "shared"},
                        {"key": "work_email", "label": "E-mail pro", "scope": "shared"},
                        {"key": "direct_phone", "label": "Téléphone direct", "scope": "private"},
                    ],
                }
            )
            return
        if path == "/api/shared-catalog/imports/preview":
            route.fulfill(
                json={
                    "preview_hash": "hash-m15-1",
                    "total_rows": 1,
                    "new_rows": 1,
                    "duplicate_rows": 0,
                    "error_count": 0,
                    "country_breakdown": {"MA": 1},
                    "shared_preview": [{"row_number": 2, "status": "nouveau", "fields": {"company_name": "Usine Fictive", "person_full_name": "Karim QA"}}],
                    "private_preview": [{"row_number": 2, "fields": {"direct_phone": "+212600000001"}}],
                    "exclusions": [],
                }
            )
            return
        if path == "/api/shared-catalog/imports/commit":
            state_box["import_commits"] += 1
            if state_box.get("import_fail"):
                route.fulfill(status=503, json={"success": False, "error": "service_down", "message": "Import interrompu (panne simulée)."})
                return
            route.fulfill(json={"batch_id": "batch-1", "counters": {"created": 1, "enriched": 0, "confirmed": 0, "duplicates": 0, "conflicts": 0, "errors": 0}, "error_rows": []})
            return
        route.fallback()

    page.route("**/api/shared-catalog/**", handle_dynamic)
    return errors, blocked


def _initial_state_box():
    return {
        "official_available": True,
        "config": {
            "enabled": False,
            "service_url": "",
            "config_source": "disabled",
            "official_profile_url": OFFICIAL_LODEGE_CATALOG_URL,
            "official_profile_available": True,
            "is_official_profile": False,
            "has_custom_config": False,
        },
        "status": {
            "enabled": False,
            "authenticated": False,
            "state_kind": "server_absent",
            "official_profile_url": OFFICIAL_LODEGE_CATALOG_URL,
            "official_profile_available": True,
            "is_official_profile": False,
            "has_custom_config": False,
            "context_epoch": 1,
        },
        "epoch": 1,
        "teams": list(TEAMS_TWO),
        "active_team": "team-a",
        "lists": [{"id": "list-1", "name": "Cibles Maintenance Maroc", "item_count": 3}],
        "calls": [],
        "login_payloads": [],
        "list_adds": [],
        "import_commits": 0,
        "search_items_by_team": {
            "team-a": [
                {
                    "person_id": "p-ma-1",
                    "full_name": "Youssef El Amrani (fictif)",
                    "title": "Responsable maintenance",
                    "company_name": "Industrie Atlas Fictive",
                    "work_city": "Casablanca",
                    "work_country": "MA",
                    "industry": "Industrie",
                    "source_code": "user_import_generic",
                    "verified_at": "2026-12-20T10:00:00Z",
                    "shared_emails": ["youssef@example.test"],
                    "shared_phones": [],
                    "shared_linkedin": ["https://linkedin.example.test/in/youssef"],
                }
            ],
            "team-b": [
                {
                    "person_id": "p-ma-b1",
                    "full_name": "Sara Idrissi (fictif Bêta)",
                    "title": "Responsable maintenance",
                    "company_name": "Usine Bêta Fictive",
                    "work_city": "Rabat",
                    "work_country": "MA",
                    "industry": "Automobile",
                    "source_code": "manual_entry",
                    "verified_at": "2026-12-21T08:00:00Z",
                    "shared_emails": ["sara@example.test"],
                    "shared_phones": [],
                    "shared_linkedin": [],
                }
            ],
        },
    }


def test_m15_e2e_invited_user_login_search_list_team_switch_offline_and_captures(chrome_browser):
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    box = _initial_state_box()
    page = chrome_browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    errors, blocked = _attach_dynamic_m15_routes(page, box)

    # 1. Open Prospection -> Shared catalog (unconfigured initially, offline local mode intact)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    expect(page.locator("#sc-connect-lodege-btn")).to_be_visible()
    expect(page.locator("#sc-connect-lodege-btn")).to_contain_text("Se connecter")
    page.screenshot(path=str(CAPTURES_DIR / "01_invite_fr_1366x768_standard.png"))

    # 2. Verify Signals link & Back button
    page.click("#prospection-signals-link")
    expect(page.locator("#signals.active")).to_be_visible()
    page.click("#signals-back")
    expect(page.locator("#directory.active")).to_be_visible()

    # 3. Click « Se connecter au catalogue Lodége » -> activates official profile and opens login modal
    page.click("#sc-connect-lodege-btn")
    expect(page.locator("#sc-sign-in")).to_be_visible()
    expect(page.locator("#sc-sign-in")).to_contain_text("Mon compte Lodége")
    expect(page.locator("#sc-sign-in-server")).to_be_hidden()
    expect(page.locator("#sc-sign-in-server")).to_have_text(OFFICIAL_LODEGE_CATALOG_URL)

    # Test password show/hide toggle & cancel clearing
    page.fill("#sc-email", TEST_EMAIL)
    page.fill("#sc-password", TEST_PASSWORD)
    expect(page.locator("#sc-password")).to_have_attribute("type", "password")
    page.click("#sc-password-toggle")
    expect(page.locator("#sc-password")).to_have_attribute("type", "text")
    expect(page.locator("#sc-password-toggle")).to_have_text("Masquer")
    page.screenshot(path=str(CAPTURES_DIR / "02_connexion_modal_fr_1366x768.png"))
    page.click("#sc-sign-in-cancel")
    expect(page.locator("#sc-sign-in")).to_be_hidden()

    # Reopen, test honest error messages (invitation_required, email_not_verified, ambiguous 403)
    page.click("#sc-connect-lodege-btn")
    for err_mode, expected_text in [
        ("invitation_required", "Aucune invitation active"),
        ("email_not_verified", "pas encore vérifiée"),
        ("catalog_access_denied", "Accès refusé"),
        ("login_throttled", "Limite atteinte"),
    ]:
        box["login_mode"] = err_mode
        page.fill("#sc-email", TEST_EMAIL)
        page.fill("#sc-password", TEST_PASSWORD)
        page.press("#sc-password", "Enter")
        expect(page.locator("#sc-sign-in-error")).to_contain_text(expected_text)
        expect(page.locator("#sc-password")).to_have_value("")

    # Succeed with Enter key
    box["login_mode"] = "ok"
    page.fill("#sc-email", TEST_EMAIL)
    page.fill("#sc-password", TEST_PASSWORD)
    page.press("#sc-password", "Enter")
    expect(page.locator("#sc-sign-in")).to_be_hidden()
    expect(page.locator("#sc-conn-pill")).to_contain_text("Connecté")
    expect(page.locator("#sc-logout-btn")).to_be_visible()
    expect(page.locator("#sc-connect-lodege-btn")).to_be_hidden()
    # No directory preload before search
    expect(page.locator("#sc-results-area")).to_contain_text("Qui souhaitez-vous trouver")

    # 4. Search « Responsable maintenance » au Maroc + role suggestions
    page.fill("#sc-f-role", "resp")
    expect(page.locator("#sc-role-pop")).to_be_visible()
    page.locator("#sc-role-pop .sc-role-opt").first.click()
    expect(page.locator("#sc-f-role")).to_have_value("Responsable maintenance")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    row = page.locator("#sc-results-area tbody tr").first
    expect(row).to_contain_text("Youssef El Amrani (fictif)")
    expect(row).to_contain_text("Responsable maintenance")
    expect(row).to_contain_text("Industrie Atlas Fictive")
    expect(row).to_contain_text("Casablanca, MA")
    expect(row).to_contain_text("Import fichier")
    expect(row).to_contain_text("Observé")
    page.screenshot(path=str(CAPTURES_DIR / "03_recherche_maroc_fr_1366x768_standard.png"))

    # Separate counts: catalog KPIs vs results vs team lists
    expect(page.locator("#sc-kpis")).to_contain_text("128")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 1 / 2")

    # 5. Pagination
    page.click("#sc-next-page")
    expect(page.locator("#sc-results-area tbody tr").first).to_contain_text("Nadia Benali (fictif)")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2 / 2")

    # 6. Return to page 1 and add selected contact to team list
    page.click("#sc-prev-page")
    expect(page.locator("#sc-results-area tbody tr").first).to_contain_text("Youssef El Amrani (fictif)")
    page.locator("#sc-results-area .sc-row-chk").first.check()
    page.select_option("#sc-target-list-select", "list-1")
    page.click("#sc-add-list-btn")
    expect(page.locator("#sc-add-list-dialog")).to_be_visible()
    page.locator("#sc-add-list-confirm").click()
    expect(page.locator("#sc-add-list-status")).to_contain_text("ajoutée")
    page.locator("#sc-add-list-dialog [data-sc-close]").first.click()
    expect(page.locator("#sc-add-list-dialog")).to_be_hidden()
    assert len(box["list_adds"]) == 1

    # 7. Switch team -> purges results & selections
    page.select_option("#sc-team-select", "team-b")
    expect(page.locator("#sc-results-area")).to_contain_text("Qui souhaitez-vous trouver")
    expect(page.locator("#sc-selection-bar")).to_be_hidden()

    # 8. Quota 429 state clearly separated from empty results
    box["quota_429"] = True
    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area")).to_contain_text("Limite atteinte sur le catalogue partagé")
    box["quota_429"] = False

    # 9. Search on team-b, switch theme to Premium & EN at 1024x576
    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area tbody tr").first).to_contain_text("Sara Idrissi (fictif Bêta)")
    page.set_viewport_size({"width": 1024, "height": 576})
    page.evaluate("setTheme('dark'); window.sellbirdI18n.setLang('en')")
    expect(page.locator("#sc-logout-btn")).to_be_visible()
    expect(page.locator("#sc-results-title")).to_contain_text("decision maker")
    expect(page.locator("#sc-sel-count")).to_contain_text("selected")
    expect(page.locator("#sc-results-area th").nth(1)).to_have_text("Decision maker and role")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator("#sc-target-list-select option").first).to_have_text("Choose an existing list…")
    assert page.locator("#sc-results-head").evaluate("e => e.getBoundingClientRect().right <= document.documentElement.clientWidth")
    page.screenshot(path=str(CAPTURES_DIR / "04_recherche_en_1024x576_premium.png"))

    # 10. Settings shows connected state & visible Logout button
    page.evaluate("goFix('settings', 'sc-settings-catalog-card')")
    expect(page.locator("#sc-settings-logout-btn")).to_be_visible()
    page.locator("#sc-settings-catalog-card").scroll_into_view_if_needed()
    page.screenshot(path=str(CAPTURES_DIR / "05_configuration_en_1024x576_premium.png"))

    # 11. Network outage & recovery
    page.evaluate("goTab('directory'); window.sellbirdI18n.setLang('fr')")
    box["offline"] = True
    page.click("#sc-refresh-btn")
    expect(page.locator("#sc-conn-pill")).to_contain_text("Service indisponible")
    box["offline"] = False
    page.click("#sc-refresh-btn")
    expect(page.locator("#sc-conn-pill")).to_contain_text("Connecté")

    # 12. Logout
    page.click("#sc-logout-btn")
    expect(page.locator("#sc-conn-pill")).to_contain_text("Session expirée ou déconnectée")
    expect(page.locator("#sc-connect-lodege-btn")).to_be_visible()

    assert not errors and not blocked
    page.close()


def test_m15_e2e_no_team_and_import_wizard_guards(chrome_browser):
    box = _initial_state_box()
    box["config"] = {
        "enabled": True,
        "service_url": OFFICIAL_LODEGE_CATALOG_URL,
        "config_source": "admin",
        "official_profile_url": OFFICIAL_LODEGE_CATALOG_URL,
        "official_profile_available": True,
        "is_official_profile": True,
        "has_custom_config": False,
    }
    box["teams"] = []
    box["active_team"] = None
    box["status"] = {
        "enabled": True,
        "authenticated": True,
        "auth_mode": "firebase",
        "gateway_auth": True,
        "state_kind": "connected",
        "no_team": True,
        "service_url": OFFICIAL_LODEGE_CATALOG_URL,
        "context_epoch": 2,
        "session": _make_session_info(active_team_id=None, teams=[]),
    }
    page = chrome_browser.new_page(viewport={"width": 1024, "height": 576}, locale="fr-FR")
    errors, blocked = _attach_dynamic_m15_routes(page, box)

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    expect(page.locator("#sc-conn-pill")).to_contain_text("Connecté · sans équipe")
    expect(page.locator("#sc-results-area")).to_contain_text("aucune équipe attribuée")
    expect(page.locator("#sc-logout-btn")).to_be_visible()
    expect(page.locator("#sc-search-btn")).to_be_disabled()
    page.screenshot(path=str(CAPTURES_DIR / "06_sans_equipe_fr_1024x576_standard.png"))

    # Assign team and verify import wizard destination, field visibility, cancel & failed commit guard
    box["teams"] = list(TEAMS_TWO)
    box["active_team"] = "team-a"
    box["status"] = {
        **box["status"],
        "no_team": False,
        "context_epoch": 3,
        "session": _make_session_info(active_team_id="team-a", teams=TEAMS_TWO),
    }
    page.click("#sc-refresh-btn")
    expect(page.locator("#sc-conn-pill")).to_contain_text("Connecté")
    page.click("#sc-import-options")
    expect(page.locator("#import-choice")).to_be_visible()
    expect(page.locator("#import-team")).to_contain_text("Équipe Alpha")
    page.click("#import-team")
    expect(page.locator("#sc-import-wizard")).to_be_visible()
    page.set_input_files(
        "#sc-wiz-file",
        {
            "name": "demo-fictif.csv",
            "mimeType": "text/csv",
            "buffer": b"entreprise,nom,email,telephone_direct\nUsine Fictive,Karim QA,karim@example.test,+212600000001\n",
        },
    )
    expect(page.locator("#sc-wiz-mapping-body")).to_contain_text("telephone_direct")
    page.click("#sc-wiz-next")
    page.click("#sc-wiz-next")
    expect(page.locator("#sc-wiz-shared-preview")).to_contain_text("Usine Fictive")
    expect(page.locator("#sc-wiz-private-preview")).to_contain_text("+212600000001")
    page.click("#sc-wiz-next")
    page.click("#sc-wiz-next")
    # Failed commit MUST NOT claim success
    box["import_fail"] = True
    page.check("#sc-wiz-confirm-chk")
    page.click("#sc-wiz-next")
    expect(page.locator("#sc-wiz-retry-notice")).to_be_visible()
    expect(page.locator("#sc-wiz-step-6")).to_be_hidden()
    assert box["import_commits"] == 1
    assert not errors and not blocked
    page.close()
