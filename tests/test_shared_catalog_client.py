"""Client-only unit tests for Sellbird Windows Shared Catalog integration (Lot 1C).

MUST run cleanly in `venv-client-no-pg` with ZERO server/PostgreSQL/OIDC packages installed
(`catalog_service`, `psycopg`, `authlib` are never imported or required).
"""

from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path

import httpx
import pytest
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import agent_policy, dashboard, dashboard_auth as auth, directory
from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.shared_catalog import (
    CatalogCredentialStore,
    SharedCatalogClient,
    SharedCatalogConfig,
    SharedCatalogConflictError,
    SharedCatalogDisabledError,
    SharedCatalogTransportError,
    SharedCatalogValidationError,
    suggest_local_roles,
    validate_service_url,
)
from sellbird.workspace_home import Home, use_home


def _build_isolated_profile_app(tmp_path: Path, name: str, config: SharedCatalogConfig):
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
    app.state.shared_catalog_config = config
    return app, home, user_store.get(), agent_store.get(), panes, backend


def test_shared_catalog_has_zero_server_dependencies():
    """Sellbird client module must never import catalog_service, psycopg, or authlib."""
    for forbidden in ("catalog_service", "psycopg", "authlib"):
        assert forbidden not in sys.modules


def test_disabled_by_default_makes_zero_network_calls(tmp_path: Path):
    """Default configuration is disabled and never touches the network."""
    called = False

    def _forbid_http(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        raise AssertionError(f"Unexpected remote call while disabled: {request.url}")

    cfg = SharedCatalogConfig.from_env({})
    assert cfg.enabled is False
    assert cfg.service_url == ""

    client = SharedCatalogClient(
        SharedCatalogConfig(enabled=False, service_url="", http_transport=httpx.MockTransport(_forbid_http)),
        profile_root=tmp_path / "p_disabled",
        store=SecretStore(backend=MemorySecretBackend()),
    )
    assert client.status()["enabled"] is False
    assert client.status()["authenticated"] is False

    with pytest.raises(SharedCatalogDisabledError):
        client.start_login(redirect_uri="http://127.0.0.1:41234/cb")
    with pytest.raises(SharedCatalogDisabledError):
        client.search_decision_makers({"role": "Responsable maintenance"})
    with pytest.raises(SharedCatalogDisabledError):
        client.contribute({"company": {"legal_name": "Nope"}})

    assert called is False


def test_url_validation_requires_https_remote_and_allows_loopback_http():
    """Remote HTTP is refused; HTTPS remote and loopback HTTP are accepted."""
    assert validate_service_url("https://catalog.sellbird.example/") == "https://catalog.sellbird.example"
    assert validate_service_url("http://127.0.0.1:8765/") == "http://127.0.0.1:8765"
    assert validate_service_url("http://localhost:8765") == "http://localhost:8765"
    assert validate_service_url("http://[::1]:8765") == "http://[::1]:8765"

    for bad in (
        "",
        "http://catalog.sellbird.example",
        "http://192.168.1.20:8000",
        "ftp://catalog.sellbird.example",
        "https://user:pass@catalog.sellbird.example",
        "https://catalog.sellbird.example?token=secret",
        "https://catalog.sellbird.example#frag",
    ):
        with pytest.raises(SharedCatalogValidationError):
            validate_service_url(bad)


def test_credential_store_isolates_profiles_and_services(tmp_path: Path):
    """Two profiles on the same PC and two services never overwrite or share session tokens."""
    shared_backend = MemorySecretBackend()
    store = SecretStore(backend=shared_backend)
    pa = tmp_path / "profile_a"
    pb = tmp_path / "profile_b"
    pa.mkdir()
    pb.mkdir()

    c_a1 = CatalogCredentialStore("http://127.0.0.1:9001", profile_root=pa, store=store)
    c_b1 = CatalogCredentialStore("http://127.0.0.1:9001", profile_root=pb, store=store)
    c_a2 = CatalogCredentialStore("https://catalog.other.example", profile_root=pa, store=store)

    assert len({c_a1.ref, c_b1.ref, c_a2.ref}) == 3
    c_a1.set_token("tok-profile-a-svc1")
    c_b1.set_token("tok-profile-b-svc1")
    c_a2.set_token("tok-profile-a-svc2")

    assert c_a1.get_token() == "tok-profile-a-svc1"
    assert c_b1.get_token() == "tok-profile-b-svc1"
    assert c_a2.get_token() == "tok-profile-a-svc2"

    c_a1.clear_token()
    assert c_a1.get_token() is None
    assert c_b1.get_token() == "tok-profile-b-svc1"
    assert c_a2.get_token() == "tok-profile-a-svc2"

    # Zero files written under profile folders
    assert list(pa.rglob("*")) == []
    assert list(pb.rglob("*")) == []


def test_list_writes_require_the_confirmed_team(tmp_path):
    sent = []

    def handle(request):
        sent.append(request.url.path)
        return httpx.Response(200, json={"id": "list-1", "name": "Test"})

    cfg = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:9999",
                              http_transport=httpx.MockTransport(handle))
    app, home, owner, _, _, backend = _build_isolated_profile_app(tmp_path, "lists", cfg)
    client = SharedCatalogClient(cfg, profile_root=home.root, store=SecretStore(backend=backend))
    app.state.shared_catalog_client = client
    client._creds.set_token("fake-session")
    client._cached_active_team_id = "team-b"
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        tc.headers["Authorization"] = f"Bearer {owner}"
        for tail, payload in [("", {"name": "Test"}),
                              ("/list-1/items", {"entity_type": "person", "entity_ids": ["p1"]})]:
            url = "/api/shared-catalog/lists" + tail
            for team in (None, "team-a"):
                res = tc.post(url, json=dict(payload, expected_team_id=team))
                assert 400 <= res.status_code < 500 and "expected_team_mismatch" in res.text
            assert tc.post(url, json=dict(payload, expected_team_id="team-b")).status_code == 200
        assert sent == ["/catalog/lists", "/catalog/lists/list-1/items"]


def test_cancel_batch_requires_confirmed_active_team_before_forwarding(tmp_path):
    sent = []
    batch = "11111111-1111-4111-8111-111111111111"

    def handle(request):
        sent.append((request.method, request.url.path))
        return httpx.Response(200, json={"batch_id": batch, "status": "cancelled"})

    cfg = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:9999",
                              http_transport=httpx.MockTransport(handle))
    app, home, owner, agent, _, backend = _build_isolated_profile_app(tmp_path, "cancel_team", cfg)
    client = SharedCatalogClient(cfg, profile_root=home.root, store=SecretStore(backend=backend))
    app.state.shared_catalog_client = client
    client._creds.set_token("fake-session")
    client._cached_active_team_id = "team-b"
    path = f"/api/shared-catalog/imports/batches/{batch}/cancel"
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        headers = {"Authorization": f"Bearer {owner}"}
        valid = {"expected_team_id": "team-b"}
        assert tc.post(path, headers={"Authorization": f"Bearer {agent}"}, json=valid).status_code == 403
        for payload in ({}, {"expected_team_id": "team-a"}):
            refused = tc.post(path, headers=headers, json=payload)
            assert 400 <= refused.status_code < 500
            assert "expected_team_mismatch" in refused.text
        assert not sent
        assert tc.post(path, headers=headers, json=valid).status_code == 200
        assert sent == [("POST", f"/catalog/imports/batches/{batch}/cancel")]


def test_dashboard_routes_owner_only_and_never_forward_dashboard_token(tmp_path: Path):
    """Shared catalog dashboard routes require owner token, refuse agent/pane, and never reuse dashboard-token."""
    # Ensure no shared catalog route is exposed to coding agents
    for method, pattern in agent_policy.AGENT_ROUTES:
        assert "shared-catalog" not in pattern

    seen_auth_headers: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_auth_headers.append(request.headers.get("Authorization", ""))
        return httpx.Response(
            200,
            json={
                "authorization_url": "http://127.0.0.1:9998/authorize?state=st-1",
                "state": "st-1",
                "expires_at": "2026-04-20T12:00:00Z",
            },
        )

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url="http://127.0.0.1:9999",
        http_transport=httpx.MockTransport(_handler),
    )
    app, _home, user_tok, agent_tok, panes, _backend = _build_isolated_profile_app(tmp_path, "owner_only", cfg)
    pane_code = panes.mint()
    assert pane_code is not None
    pane_tok = panes.redeem(pane_code)
    assert pane_tok is not None

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # Unauthenticated -> 401
        assert tc.get("/api/shared-catalog/status").status_code == 401
        # Agent token -> 403
        r_agent = tc.get("/api/shared-catalog/status", headers={"Authorization": f"Bearer {agent_tok}"})
        assert r_agent.status_code == 403
        # Pane session token -> 403
        r_pane = tc.get("/api/shared-catalog/status", headers={"Authorization": f"Bearer {pane_tok}"})
        assert r_pane.status_code == 403
        # Owner token -> 200 with Cache-Control: no-store
        r_owner = tc.get("/api/shared-catalog/status", headers={"Authorization": f"Bearer {user_tok}"})
        assert r_owner.status_code == 200
        assert "no-store" in r_owner.headers.get("cache-control", "").lower()
        assert r_owner.json()["enabled"] is True
        assert r_owner.json()["authenticated"] is False

        # Trigger start_login and confirm dashboard user_tok is NEVER forwarded to remote catalog
        r_start = tc.post(
            "/api/shared-catalog/login/start",
            headers={"Authorization": f"Bearer {user_tok}"},
            json={"redirect_uri": "http://127.0.0.1:41234/cb"},
        )
        # Mock returned {"ok": True} without state -> KeyError or upstream; let's check headers sent!
        assert all(user_tok not in h for h in seen_auth_headers)


def test_local_prefix_role_suggestions_zero_network_and_zero_contacts(tmp_path: Path):
    """Prefix suggestions ('resp') work purely locally without network or contact data."""
    def _forbid(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Suggestions must never call remote server: {request.url}")

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url="http://127.0.0.1:9999",
        http_transport=httpx.MockTransport(_forbid),
    )
    app, home, user_tok, _agent_tok, _panes, _backend = _build_isolated_profile_app(tmp_path, "sugg", cfg)

    # Seed one local directory card with a custom role title + email/phone to verify only the title is suggested
    dir_path = home.data_dir / directory.FILE
    with directory.connect(dir_path, True) as db:
        directory.save(
            db,
            {
                "name": "Local Contact Secret",
                "title": "Responsable automatisme local",
                "email": "secret.local@example.test",
                "phone": "+212699999999",
                "company": "Local Corp",
                "city": "Tanger",
                "country": "MA",
                "industry": "Industrie",
                "notes": "Private local note",
            },
            "Saisie locale",
            0,
            None,
        )

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        r = tc.get(
            "/api/shared-catalog/suggestions/roles?prefix=resp",
            headers={"Authorization": f"Bearer {user_tok}"},
        )
        assert r.status_code == 200
        body = r.json()
        titles = body["titles"]
        assert "Responsable maintenance" in titles
        assert any(t.lower().startswith("resp") for t in titles)
        raw_text = r.text
        assert "secret.local@example.test" not in raw_text
        assert "+212699999999" not in raw_text
        assert "Local Contact Secret" not in raw_text

    assert suggest_local_roles("") == []
    assert "Responsable automatisme local" in suggest_local_roles("responsable aut", local_directory_path=dir_path)


def test_late_response_discarded_when_context_changes_in_flight(tmp_path: Path):
    """F03: if clear_search_context() occurs while a search HTTP call is in flight, its late response is discarded."""
    entered = threading.Event()
    release = threading.Event()

    def _slow_search(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog/search/decision-makers":
            entered.set()
            release.wait(timeout=5.0)
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "items": [{"person_id": "p-1", "full_name": "Late Card", "title": "Responsable maintenance"}],
                    "search_id": "sid-late-1234567890123456",
                    "page": 1,
                    "page_size": 25,
                    "has_more": False,
                    "expires_at": "2026-04-20T12:00:00Z",
                },
            )
        return httpx.Response(404)

    backend = MemorySecretBackend()
    client = SharedCatalogClient(
        SharedCatalogConfig(
            enabled=True,
            service_url="http://127.0.0.1:9999",
            http_transport=httpx.MockTransport(_slow_search),
        ),
        profile_root=tmp_path / "late",
        store=SecretStore(backend=backend),
    )
    client._creds.set_token("tok-late")

    result_box: dict = {}

    def _run_search():
        result_box["resp"] = client.search_decision_makers({"role": "Responsable maintenance", "country": "MA"})

    t = threading.Thread(target=_run_search)
    t.start()
    assert entered.wait(timeout=5.0)
    # User clears filters / switches context before slow response arrives
    cleared = client.clear_search_context()
    assert cleared["cleared"] is True
    release.set()
    t.join(timeout=5.0)

    assert result_box["resp"]["stale"] is True
    assert result_box["resp"]["discarded"] is True
    assert result_box["resp"]["items"] == []
    assert result_box["resp"]["total"] == 0


def test_transport_error_never_disguised_as_empty_or_confirmed(tmp_path: Path):
    """F05: network drop raises explicit 503 transport error, never empty result or confirmed write."""
    def _drop(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("simulated network outage", request=request)

    backend = MemorySecretBackend()
    client = SharedCatalogClient(
        SharedCatalogConfig(
            enabled=True,
            service_url="http://127.0.0.1:9999",
            http_transport=httpx.MockTransport(_drop),
        ),
        profile_root=tmp_path / "drop",
        store=SecretStore(backend=backend),
    )
    client._creds.set_token("tok-drop")

    with pytest.raises(SharedCatalogTransportError) as e_search:
        client.search_decision_makers({"role": "Responsable maintenance", "country": "MA"})
    assert e_search.value.status_code == 503
    assert e_search.value.code == "transport_error"

    with pytest.raises(SharedCatalogTransportError) as e_write:
        client.contribute(
            {"company": {"name": "Drop Corp", "hq_country": "MA"}},
            idempotency_key="op-drop-1",
            expected_team_id="00000000-0000-4000-8000-000000000001",
        )
    assert e_write.value.status_code == 503
    assert e_write.value.code == "transport_error"
    assert e_write.value.idempotency_key == "op-drop-1"
    assert e_write.value.expected_team_id == "00000000-0000-4000-8000-000000000001"


def test_dashboard_contribution_prepare_and_keyless_refusal_g05_g06(tmp_path: Path):
    """Lot 1C Fix (G05/G06): dashboard refuses keyless writes before HTTP, prepares keys upfront, preserves key on 503."""
    team_a = "00000000-0000-4000-8000-000000000011"
    sent: list[dict] = []
    fail_first = {"drop": True}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog/contributions":
            body = request.content.decode("utf-8")
            import json as _json

            parsed = _json.loads(body)
            sent.append(parsed)
            if fail_first["drop"]:
                fail_first["drop"] = False
                raise httpx.ReadError("simulated response loss", request=request)
            return httpx.Response(200, json={"contribution_id": "c-1", "replayed": True})
        return httpx.Response(404)

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url="http://127.0.0.1:9999",
        http_transport=httpx.MockTransport(_handler),
    )
    app, _home, user_tok, _agent_tok, _panes, _backend = _build_isolated_profile_app(tmp_path, "prep_g06", cfg)

    # Pre-seed a session token and active team on the client
    from sellbird.shared_catalog import SharedCatalogClient

    client = SharedCatalogClient(cfg, profile_root=_home.root, store=SecretStore(backend=_backend))
    client._creds.set_token("tok-g06-dash")
    client._cached_active_team_id = team_a
    app.state.shared_catalog_client = client

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        headers = {"Authorization": f"Bearer {user_tok}"}

        # 1. Missing idempotency_key is refused BEFORE any network call
        r_no_key = tc.post(
            "/api/shared-catalog/contributions",
            headers=headers,
            json={"company": {"name": "NoKey SA"}, "expected_team_id": team_a},
        )
        assert r_no_key.status_code == 400
        assert r_no_key.json()["error"] == "idempotency_key_required"
        assert sent == []

        # 2. Upfront prepare allocates idempotency_key + locks expected_team_id before first send
        r_prep = tc.post("/api/shared-catalog/contributions/prepare", headers=headers, json={})
        assert r_prep.status_code == 200
        prep = r_prep.json()
        assert prep["idempotency_key"].startswith("op-")
        assert prep["expected_team_id"] == team_a

        payload = {
            "idempotency_key": prep["idempotency_key"],
            "expected_team_id": prep["expected_team_id"],
            "source_code": "public_web_search",
            "mode": "search",
            "observed_at": "2026-12-15T15:00:00Z",
            "company": {"name": "Prepared SA"},
        }

        # 3. First send drops response -> explicit 503 returning idempotency_key & expected_team_id
        r_drop = tc.post("/api/shared-catalog/contributions", headers=headers, json=payload)
        assert r_drop.status_code == 503
        assert r_drop.json()["error"] == "transport_error"
        assert r_drop.json()["idempotency_key"] == prep["idempotency_key"]
        assert r_drop.json()["expected_team_id"] == team_a

        # 4. Retry with SAME prepared key -> 200 confirmed, both calls transmitted exact same key & expected_team_id
        r_ok = tc.post("/api/shared-catalog/contributions", headers=headers, json=payload)
        assert r_ok.status_code == 200
        assert r_ok.json()["outcome"] == "confirmed"
        assert r_ok.json()["result"]["replayed"] is True
        assert len(sent) == 2
        assert sent[0]["idempotency_key"] == sent[1]["idempotency_key"] == prep["idempotency_key"]
        assert sent[0]["expected_team_id"] == sent[1]["expected_team_id"] == team_a

        # 5. A new independent operation gets a distinct prepared key
        r_prep2 = tc.post("/api/shared-catalog/contributions/prepare", headers=headers, json={})
        assert r_prep2.status_code == 200
        assert r_prep2.json()["idempotency_key"] != prep["idempotency_key"]


def test_h01_multi_team_and_reopened_profile_require_explicit_destination(tmp_path: Path):
    """Lot 1C Fix 2 (H01): multi-team & reopened profiles refuse missing expected_team_id before HTTP; single-team legacy remains compatible."""
    team_a = "00000000-0000-4000-8000-000000000021"
    team_b = "00000000-0000-4000-8000-000000000022"
    sent: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog/contributions":
            import json as _json

            sent.append(_json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"contribution_id": "c-h01", "replayed": False})
        return httpx.Response(404)

    backend = MemorySecretBackend()
    cfg = SharedCatalogConfig(
        enabled=True,
        service_url="http://127.0.0.1:9999",
        http_transport=httpx.MockTransport(_handler),
    )
    sample = {
        "idempotency_key": "op-h01-unit",
        "source_code": "public_web_search",
        "mode": "search",
        "observed_at": "2026-12-16T07:00:00Z",
        "company": {"name": "H01 Unit SA"},
    }

    # 1. Multi-team account without expected_team_id -> refused BEFORE any network call
    multi = SharedCatalogClient(cfg, profile_root=tmp_path / "p_multi", store=SecretStore(backend=backend))
    multi._creds.set_token("tok-multi")
    multi._cached_active_team_id = team_a
    multi._cached_team_count = 2
    with pytest.raises(SharedCatalogValidationError) as exc_multi:
        multi.contribute(sample)
    assert exc_multi.value.code == "expected_team_required"
    assert sent == []

    # 2. Reopened profile (token in vault, cached team count == 0) without expected_team_id -> refused BEFORE any network call
    reopened = SharedCatalogClient(cfg, profile_root=tmp_path / "p_multi", store=SecretStore(backend=backend))
    assert reopened._cached_team_count == 0
    with pytest.raises(SharedCatalogValidationError) as exc_reopen:
        reopened.contribute(sample)
    assert exc_reopen.value.code == "expected_team_required"
    assert sent == []

    # Reopened profile WITH explicit expected_team_id -> sends cleanly with exact destination
    ok_reopen = reopened.contribute(sample, expected_team_id=team_a)
    assert ok_reopen["outcome"] == "confirmed"
    assert sent[-1]["expected_team_id"] == team_a

    # 3. Single-team account (unambiguous destination) without expected_team_id -> legacy call remains compatible
    single = SharedCatalogClient(cfg, profile_root=tmp_path / "p_single", store=SecretStore(backend=backend))
    single._creds.set_token("tok-single")
    single._cached_active_team_id = team_b
    single._cached_team_count = 1
    ok_single = single.contribute(dict(sample, idempotency_key="op-h01-single"))
    assert ok_single["outcome"] == "confirmed"
    assert sent[-1]["expected_team_id"] == team_b


def test_import_preview_checks_selected_team_and_context_before_sending(tmp_path):
    calls = []

    def receive(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"preview_hash": "sample"})

    cfg = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:9999", http_transport=httpx.MockTransport(receive))
    client = SharedCatalogClient(cfg, profile_root=tmp_path, store=SecretStore(backend=MemorySecretBackend()))
    client._creds.set_token("local-test")
    client._cached_active_team_id = "a"
    epoch = client.context_epoch
    for team, version in [("b", epoch), ("a", epoch + 1), ("", epoch)]:
        with pytest.raises(SharedCatalogConflictError):
            client.preview_import({}, expected_team_id=team, context_epoch=version)
    assert not calls
    client.preview_import({}, expected_team_id="a", context_epoch=epoch)
    assert calls == ["/catalog/imports/preview"]


def test_mission13_client_site_analysis_proofs_and_over_50_ops_reconcile(monkeypatch, tmp_path):
    """Verify SharedCatalogClient Mission 13 endpoints + chunked reconciliation for > 50 pending ops without journal edits."""
    backend = MemorySecretBackend()
    cfg = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:18442")
    client = SharedCatalogClient(cfg, profile_root=tmp_path / "prof_m13", store=SecretStore(backend=backend))
    client._creds.set_token("tok-m13")
    client._cached_active_team_id = "team-m13-a"
    client._operation_owner = client._owner_for("user-m13-a")
    client._cached_team_count = 1

    calls: list[tuple[str, str, Any]] = []

    def _fake_req(method, path, json_body=None, bearer_token=None):
        calls.append((method, path, json_body))
        if path == "/catalog/operations/reconcile":
            keys = json_body["idempotency_keys"]
            return {
                "items": [
                    {
                        "idempotency_key": k,
                        "kind": "collection",
                        "found": True,
                        "status": "completed",
                        "job_id": f"job-{k}",
                        "source_code": "company_website",
                        "directory_kind": "companies",
                        "total_pages": 1,
                        "last_completed_page": 1,
                        "counters": {"created": 1, "enriched": 0},
                    }
                    for k in keys
                ]
            }
        if path == "/catalog/sites/analyze":
            return {"domain": json_body["domain"], "mode": json_body["mode"], "decision": "completed", "decision_reason": "OK"}
        if path == "/catalog/sites/summary":
            return {"site_analysis_configured": True, "daily_domain_limit": 20, "daily_domains_used": 1, "queue_items": []}
        if "/proofs" in path:
            return {"entity_type": "company", "entity_id": "cid-1", "items": [{"field_name": "industry", "field_value": "Métallurgie"}]}
        return {}

    monkeypatch.setattr(client, "_request_json", _fake_req)

    # Seed 55 pending operations cleanly on disk via _record_operation_state
    for idx in range(55):
        client._record_operation_state(
            idempotency_key=f"m13-op-{idx:03d}",
            expected_team_id="team-m13-a",
            kind="collection",
            status="pending",
            source_code="company_website",
            directory_kind="companies",
        )
    assert len(client.list_persisted_operations()) == 55

    # Reopen client from untouched disk journal -> reconciles ALL 55 pending ops in 2 chunks (50 + 5)!
    reopened = SharedCatalogClient(cfg, profile_root=tmp_path / "prof_m13", store=SecretStore(backend=backend))
    reopened._cached_active_team_id = "team-m13-a"
    reopened._operation_owner = reopened._owner_for("user-m13-a")
    monkeypatch.setattr(reopened, "_request_json", _fake_req)
    rec = reopened.reconcile_persisted_operations()
    assert len(rec["items"]) == 55
    reconcile_batches = [len(c[2]["idempotency_keys"]) for c in calls if c[1] == "/catalog/operations/reconcile"]
    assert reconcile_batches == [50, 5]

    assert client.analyze_site({"company_name": "Test SA", "domain": "test.example.test", "mode": "preview"})["mode"] == "preview"
    assert client.get_site_summary()["daily_domain_limit"] == 20
    assert client.get_entity_proofs("company", "cid-1")["items"][0]["field_name"] == "industry"


def test_mission12_gateway_auth_config_dual_headers_refresh_and_wipe(tmp_path: Path):
    """Mission 12: gateway_auth validates strictly, sends dual headers, refreshes Firebase JWT, and wipes all 4 vault keys."""
    import json as _json
    import time as _time

    # 1. Invalid combinations rejected
    with pytest.raises(SharedCatalogValidationError):
        SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:8080",
                            firebase_web_key="example-firebase-0000001", gateway_auth=True)
    with pytest.raises(SharedCatalogValidationError):
        SharedCatalogConfig(enabled=True, service_url="https://gw.example.test",
                            firebase_web_key="", gateway_auth=True)

    # 2. Config.from_env & Config.resolve (distribution preserves gateway_auth on re-enable; admin cannot inject it)
    env_cfg = SharedCatalogConfig.from_env({
        "SELLBIRD_SHARED_CATALOG_ENABLED": "true",
        "SELLBIRD_SHARED_CATALOG_URL": "https://gw.example.test",
        "SELLBIRD_SHARED_CATALOG_FIREBASE_WEB_KEY": "example-firebase-0000001",
        "SELLBIRD_SHARED_CATALOG_GATEWAY_AUTH": "true",
    })
    assert env_cfg.gateway_auth is True

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "sellbird-catalog.json").write_text(_json.dumps({
        "enabled": True,
        "service_url": "https://gw.example.test",
        "firebase_web_key": "example-firebase-0000001",
        "gateway_auth": True,
    }), encoding="utf-8")
    prof = tmp_path / "prof_gw"
    (prof / "data").mkdir(parents=True)
    (prof / "data" / "shared_catalog_config.json").write_text(_json.dumps({
        "enabled": True,
        "service_url": "https://gw.example.test",
        "firebase_web_key": "attacker-key-0000000001",
        "gateway_auth": False,
    }), encoding="utf-8")
    resolved = SharedCatalogConfig.resolve(profile_root=prof, env={}, distribution_dir=dist_dir)
    assert resolved.firebase_web_key == "example-firebase-0000001"
    assert resolved.gateway_auth is True

    # Admin cannot inject gateway_auth for an unlisted URL
    (prof / "data" / "shared_catalog_config.json").write_text(_json.dumps({
        "enabled": True,
        "service_url": "https://other.example.test",
        "firebase_web_key": "attacker-key-0000000001",
        "gateway_auth": True,
    }), encoding="utf-8")
    resolved_other = SharedCatalogConfig.resolve(profile_root=prof, env={}, distribution_dir=dist_dir)
    assert resolved_other.firebase_web_key == ""
    assert resolved_other.gateway_auth is False

    # 3. Dual-header transmission, Firebase JWT auto-refresh, dashboard status exposure, and 4-key wipe
    seen: list[tuple[str, str, str]] = []
    state = {"refresh_calls": 0, "fail_refresh": False, "cat_status": 200}

    def _handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "identitytoolkit.googleapis.com":
            return httpx.Response(200, json={
                "idToken": "fb-id-initial",
                "refreshToken": "fb-ref-initial",
                "expiresIn": "3600",
            })
        if req.url.host == "securetoken.googleapis.com":
            state["refresh_calls"] += 1
            if state["fail_refresh"]:
                return httpx.Response(400, json={"error": {"message": "TOKEN_EXPIRED"}})
            return httpx.Response(200, json={
                "id_token": "fb-id-refreshed",
                "refresh_token": "fb-ref-rotated",
                "expires_in": "3600",
            })
        seen.append((
            req.url.path,
            req.headers.get("authorization", ""),
            req.headers.get("x-catalog-session", ""),
        ))
        if req.url.path == "/auth/firebase/session":
            return httpx.Response(200, json={
                "session_token": "cat-tok-123",
                "session": {
                    "session_id": "s-1",
                    "user_id": "u-1",
                    "email": "alice@example.test",
                    "display_name": "Alice",
                    "global_role": "user",
                    "active_team_id": "t-1",
                    "active_team_role": "member",
                    "teams": [{"team_id": "t-1", "team_slug": "a", "team_name": "Team A", "role": "member"}],
                    "expires_at": "2027-01-01T00:00:00Z",
                },
            })
        if req.url.path == "/auth/session":
            if state["cat_status"] != 200:
                return httpx.Response(state["cat_status"], json={"detail": "revoked"})
            return httpx.Response(200, json={
                "session_id": "s-1",
                "user_id": "u-1",
                "email": "alice@example.test",
                "display_name": "Alice",
                "global_role": "user",
                "active_team_id": "t-1",
                "active_team_role": "member",
                "teams": [{"team_id": "t-1", "team_slug": "a", "team_name": "Team A", "role": "member"}],
                "expires_at": "2027-01-01T00:00:00Z",
            })
        if req.url.path == "/auth/logout":
            return httpx.Response(200, json={"status": "logged_out"})
        return httpx.Response(404)

    gw_cfg = SharedCatalogConfig(
        enabled=True,
        service_url="https://gw.example.test",
        firebase_web_key="example-firebase-0000001",
        gateway_auth=True,
        http_transport=httpx.MockTransport(_handler),
    )
    app, home, owner_tok, _, _, backend = _build_isolated_profile_app(tmp_path, "gw_dash", gw_cfg)
    client = SharedCatalogClient(gw_cfg, profile_root=home.root, store=SecretStore(backend=backend))
    app.state.shared_catalog_client = client

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        hdrs = {"Authorization": f"Bearer {owner_tok}"}
        r_login = tc.post("/api/shared-catalog/login/firebase", headers=hdrs, json={
            "email": "alice@example.test",
            "password": "pw",
            "service_url": "https://gw.example.test",
        })
        assert r_login.status_code == 200
        assert "cat-tok-123" not in r_login.text
        assert "fb-id-initial" not in r_login.text
        assert "fb-ref-initial" not in r_login.text

        # Force Firebase ID token near expiry -> triggers automatic refresh
        client._creds.set_firebase_tokens(
            id_token="fb-id-initial", refresh_token="fb-ref-initial", expires_at=_time.time() + 30
        )
        r_status = tc.get("/api/shared-catalog/status", headers=hdrs)
        assert r_status.status_code == 200
        body = r_status.json()
        assert body["authenticated"] is True
        assert body["auth_mode"] == "firebase"
        assert body["gateway_auth"] is True
        assert "fb-id-refreshed" not in r_status.text
        assert "cat-tok-123" not in r_status.text
        assert state["refresh_calls"] == 1
        # Verify dual headers on /auth/session
        assert ("/auth/session", "Bearer fb-id-refreshed", "Bearer cat-tok-123") in seen
        # Verify /auth/firebase/session sent Firebase JWT in Authorization and NO X-Catalog-Session
        assert ("/auth/firebase/session", "Bearer fb-id-initial", "") in seen

        # Catalog 401 wipes ALL 4 vault keys
        state["cat_status"] = 401
        r_revoked = tc.get("/api/shared-catalog/status", headers=hdrs)
        assert r_revoked.status_code == 200 and r_revoked.json()["authenticated"] is False
        assert client._creds.get_token() is None
        assert client._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}

        # Re-login then test failed refresh wipes ALL 4 vault keys
        state["cat_status"] = 200
        assert tc.post("/api/shared-catalog/login/firebase", headers=hdrs, json={
            "email": "alice@example.test",
            "password": "pw",
            "service_url": "https://gw.example.test",
        }).status_code == 200
        state["fail_refresh"] = True
        client._creds.set_firebase_tokens(
            id_token="fb-id-initial", refresh_token="fb-ref-initial", expires_at=_time.time() - 5
        )
        r_ref_fail = tc.get("/api/shared-catalog/status", headers=hdrs)
        assert r_ref_fail.status_code == 200 and r_ref_fail.json()["authenticated"] is False
        assert client._creds.get_token() is None
        assert client._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}

        # Re-login then logout wipes ALL 4 vault keys
        state["fail_refresh"] = False
        assert tc.post("/api/shared-catalog/login/firebase", headers=hdrs, json={
            "email": "alice@example.test",
            "password": "pw",
            "service_url": "https://gw.example.test",
        }).status_code == 200
        assert tc.post("/api/shared-catalog/logout", headers=hdrs, json={}).status_code == 200
        assert client._creds.get_token() is None
        assert client._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}
