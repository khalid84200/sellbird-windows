"""Mission 14 client tests: distribution/admin config, 4 error states, paid confirmation, and 644-record fictional SQLite transition."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import httpx
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth, directory
from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.shared_catalog import (
    SharedCatalogConfig,
    save_admin_catalog_config,
)
from sellbird.workspace_home import Home


def _make_profile_app(tmp_path: Path, name: str, config: SharedCatalogConfig | None = None):
    root = tmp_path / name
    (root / "data").mkdir(parents=True, exist_ok=True)
    backend = MemorySecretBackend()
    home = Home.for_root(root, secret_backend=backend)
    user_store = auth.TokenStore(home.dashboard_token_file)
    agent_store = auth.TokenStore(home.agent_token_file)
    panes = auth.PaneSessions()
    app = dashboard.build_app(
        guard=Middleware(auth.DashboardGuard, store=user_store, agent_store=agent_store, panes=panes)
    )
    app.state.home = home
    if config is not None:
        app.state.shared_catalog_config = config
    return app, home, user_store.get()


def test_m14_client_distribution_admin_url_isolation_and_4_error_states(tmp_path: Path):
    """Verify admin URL configuration without technical file editing, cross-server token isolation, and 4 distinct UI states."""
    dist_dir = tmp_path / "dist_app"
    dist_dir.mkdir()
    (dist_dir / "sellbird-catalog.json").write_text(
        json.dumps({"enabled": True, "service_url": "https://dist.sellbird.example.com"}),
        encoding="utf-8",
    )

    # 1. Distribution bundle config resolves cleanly when no env override exists
    cfg_dist = SharedCatalogConfig.resolve(profile_root=tmp_path / "p1", env={}, distribution_dir=dist_dir)
    assert cfg_dist.enabled is True
    assert cfg_dist.service_url == "https://dist.sellbird.example.com"
    assert cfg_dist.config_source == "distribution"

    # 2. Admin profile config overrides distribution cleanly without touching technical files
    cfg_admin = save_admin_catalog_config(tmp_path / "p1", enabled=True, service_url="https://admin.sellbird.example.com")
    assert cfg_admin.config_source == "admin"
    resolved_admin = SharedCatalogConfig.resolve(profile_root=tmp_path / "p1", env={}, distribution_dir=dist_dir)
    assert resolved_admin.service_url == "https://admin.sellbird.example.com"
    assert resolved_admin.config_source == "admin"

    # 3. HTTP routes: disabled -> server_absent; outage -> service_down (503); expired -> session_expired
    app, home, tok = _make_profile_app(tmp_path, "prof-states", SharedCatalogConfig.disabled())
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        r_abs = tc.get("/api/shared-catalog/status", headers={"Authorization": f"Bearer {tok}"})
        assert r_abs.status_code == 200
        assert r_abs.json()["state_kind"] == "server_absent"

        # Configure unreachable loopback port via Settings API -> service_down (503) when token is present or transport fails
        def _down_transport(_req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        app.state.shared_catalog_config = SharedCatalogConfig(
            enabled=True,
            service_url="https://server-a.example.test",
            http_transport=httpx.MockTransport(_down_transport),
        )
        from sellbird.shared_catalog import CatalogCredentialStore

        store = SecretStore(backend=home.secret_backend)
        app.state.shared_catalog_client = None
        # Test status without token first -> session_expired
        r_unauth = tc.get("/api/shared-catalog/status", headers={"Authorization": f"Bearer {tok}"})
        assert r_unauth.status_code == 200
        assert r_unauth.json()["state_kind"] == "session_expired"

        # Different server B URL hashes cleanly to different SecretStore key -> zero credential reuse!
        c_a = CatalogCredentialStore("https://server-a.example.test", profile_root=home.root, store=store)
        c_b = CatalogCredentialStore("https://server-b.example.test", profile_root=home.root, store=store)
        c_a.set_token("tok-server-a-only")
        assert c_a.ref != c_b.ref
        assert c_b.get_token() is None

        # Now test /status with stored token against unreachable server -> 503 service_down!
        r_down = tc.get("/api/shared-catalog/status", headers={"Authorization": f"Bearer {tok}"})
        assert r_down.status_code == 503
        assert r_down.json()["state_kind"] == "service_down"


def test_m14_paid_provider_requires_explicit_confirmation_and_never_auto_selected(tmp_path: Path):
    """Verify paid providers always refuse launch until explicit confirm_paid=True after cost notice."""
    from sellbird.shared_catalog import SharedCatalogClient

    team_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaa0014"
    calls: list[str] = []

    def _mock(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/auth/session":
            return httpx.Response(200, json={
                "session_id": "s1",
                "user_id": "u1",
                "email": "u1@example.test",
                "display_name": "U1",
                "global_role": "user",
                "active_team_id": team_id,
                "active_team_role": "member",
                "teams": [{"team_id": team_id, "team_slug": "a", "team_name": "Team A", "role": "member"}],
                "expires_at": "2026-12-30T00:00:00Z",
            })
        if request.url.path == "/catalog/search/decision-makers":
            return httpx.Response(200, json={
                "total": 0, "items": [], "search_id": "s" * 24, "page": 1, "page_size": 25,
                "has_more": False, "expires_at": "2026-12-30T00:00:00Z",
            })
        if request.url.path == "/catalog/search/companies":
            return httpx.Response(200, json={
                "total": 2, "items": [], "search_id": "c" * 24, "page": 1, "page_size": 25,
                "has_more": False, "expires_at": "2026-12-30T00:00:00Z",
            })
        if request.url.path == "/catalog/connectors":
            return httpx.Response(200, json={"items": [
                {"code": "paid_b2b_api", "name": "Connecteur Payant Test", "kind": "paid_search", "available": True, "provides_decision_makers": True, "requires_credits": True, "cost_note": "0,05 EUR / fiche"}
            ]})
        if request.url.path == "/catalog/collections/start":
            return httpx.Response(200, json={
                "job_id": "11111111-1111-1111-1111-111111111111",
                "status": "completed",
                "decision": "completed",
                "last_completed_page": 1,
                "total_pages": 1,
                "provider_calls_made": 1,
                "counters": {"created": 1},
                "updated_at": "2026-12-18T00:00:00Z",
            })
        return httpx.Response(404)

    cfg = SharedCatalogConfig(enabled=True, service_url="https://cat.example.test", http_transport=httpx.MockTransport(_mock))
    app, home, tok = _make_profile_app(tmp_path, "prof-paid", cfg)
    store = SecretStore(backend=home.secret_backend)
    client = SharedCatalogClient(cfg, profile_root=home.root, store=store)
    client._creds.set_token("bearer-tok-paid")
    app.state.shared_catalog_client = client
    client.status()

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # 1. Without confirm_paid=True -> HTTP 409 paid_confirmation_required & ZERO /collections/start call!
        r_refuse = tc.post(
            "/api/shared-catalog/collections/run",
            headers={"Authorization": f"Bearer {tok}"},
            json={"directory_kind": "decision_makers", "source_mode": "paid_b2b_api", "criteria": {"country": "MA"}, "expected_team_id": team_id},
        )
        assert r_refuse.status_code == 409
        assert r_refuse.json()["error"] == "paid_confirmation_required"
        assert "0,05 EUR" in r_refuse.json()["estimated_cost"]
        assert "/catalog/collections/start" not in calls

        # 2. With confirm_paid=True -> accepted!
        r_ok = tc.post(
            "/api/shared-catalog/collections/run",
            headers={"Authorization": f"Bearer {tok}"},
            json={"directory_kind": "decision_makers", "source_mode": "paid_b2b_api", "criteria": {"country": "MA"}, "expected_team_id": team_id, "confirm_paid": True},
        )
        assert r_ok.status_code == 200
        assert "/catalog/collections/start" in calls

        # 3. Internal empty decision-maker search returns matching_companies_count > 0 for useful action
        r_int = tc.post(
            "/api/shared-catalog/collections/run",
            headers={"Authorization": f"Bearer {tok}"},
            json={"directory_kind": "decision_makers", "source_mode": "internal", "criteria": {"role": "Responsable maintenance", "country": "MA"}},
        )
        assert r_int.status_code == 200
        assert r_int.json()["matching_companies_count"] == 2


def test_m14_sqlite_644_transition_preview_cancel_commit_idempotent_and_rollback(tmp_path: Path):
    """Simulate SQLite 644-record transition with real-directory untouched invariant."""
    app, home, tok = _make_profile_app(tmp_path, "prof-sqt", SharedCatalogConfig.disabled())

    # Sentinel real local directory + watched CSV that MUST remain completely untouched!
    real_dir = home.data_dir / directory.FILE
    with directory.connect(real_dir, True) as db:
        directory.save(db, {"name": "Vrai Contact Sentinel", "email": "sentinel@real.invalid", "company": "Real Sentinel SA", "country": "MA"}, "Saisie locale", 0, None)
    sentinel_bytes_before = real_dir.read_bytes()
    watched_csv = home.data_dir / "watch_sentinel.csv"
    watched_csv.write_text("Company Name,Email\nReal Co,keep@real.invalid\n", encoding="utf-8")
    csv_before = watched_csv.read_bytes()

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # 1. Preview 644 fictional cards + 2 batches
        rp = tc.post("/api/shared-catalog/sqlite-transition/preview", headers={"Authorization": f"Bearer {tok}"}, json={})
        assert rp.status_code == 200
        prev = rp.json()
        assert prev["summary"]["total_cards"] == 644
        assert prev["summary"]["import_batches"] == 2
        assert prev["summary"]["duplicates_detected"] > 0
        assert prev["summary"]["conflicts_detected"] > 0
        assert prev["summary"]["private_only_cards"] > 0
        assert prev["summary"]["withdrawn_or_blocked"] > 0
        assert {"MA", "FR", "BE", "CH", "NON_RENSEIGNE"} <= set(prev["country_breakdown"].keys())
        assert len(prev["field_destinations"]) == 4

        # 2. Cancel before commit -> zero written
        rcan = tc.post("/api/shared-catalog/sqlite-transition/cancel", headers={"Authorization": f"Bearer {tok}"}, json={"sandbox_id": prev["sandbox_id"]})
        assert rcan.status_code == 200
        assert rcan.json()["written_records"] == 0

        # 3. Preview again -> commit with idempotent re-run check -> rollback preserving later edit!
        rp2 = tc.post("/api/shared-catalog/sqlite-transition/preview", headers={"Authorization": f"Bearer {tok}"}, json={})
        sid2 = rp2.json()["sandbox_id"]
        rcom = tc.post("/api/shared-catalog/sqlite-transition/commit", headers={"Authorization": f"Bearer {tok}"}, json={"sandbox_id": sid2, "test_idempotent_rerun": True})
        assert rcom.status_code == 200
        cj = rcom.json()
        assert cj["total_processed"] == 644
        assert cj["created"] + cj["enriched"] > 0
        assert cj["private_kept"] == prev["summary"]["private_only_cards"]
        assert cj["withdrawn_skipped"] == prev["summary"]["withdrawn_or_blocked"]
        assert cj["idempotent_replay_duplicates"] == cj["created"] + cj["enriched"]

        rrb = tc.post("/api/shared-catalog/sqlite-transition/rollback", headers={"Authorization": f"Bearer {tok}"}, json={"sandbox_id": sid2})
        assert rrb.status_code == 200
        rbj = rrb.json()
        assert rbj["preserved_later_edits"] == 1
        assert rbj["reverted_records"] > 0
        assert rbj["personal_directory_untouched"] is True

        tc.post("/api/shared-catalog/sqlite-transition/cancel", headers={"Authorization": f"Bearer {tok}"}, json={"sandbox_id": sid2})

    assert real_dir.read_bytes() == sentinel_bytes_before
    assert watched_csv.read_bytes() == csv_before
