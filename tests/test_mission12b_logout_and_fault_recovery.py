"""Mission 12B regression tests: reliable logout, durable cleanup fencing, partial-write rollback,
deterministic concurrency guards, relay status codes, and Chrome UI failure states.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import keyring.errors
import pytest
from playwright.sync_api import expect
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth
from sellbird.secrets import SERVICE as SECRET_SERVICE, MemorySecretBackend, SecretStore, SecretStoreLocked
from sellbird.shared_catalog import (
    CatalogCredentialStore,
    SharedCatalogAuthError,
    SharedCatalogClient,
    SharedCatalogConfig,
    SharedCatalogConflictError,
    SharedCatalogTransportError,
    SharedCatalogValidationError,
)
from sellbird.workspace_home import Home
from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

CAPTURES_DIR = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", ".qa-captures")) / "mission-12b"
GW_URL = "https://gw.example.test"
DIRECT_URL = "https://direct.example.test"
FB_KEY = "example-firebase-0000001"


class FaultyVault(MemorySecretBackend):
    """In-memory keyring backend with injectable per-operation and per-reference faults."""

    def __init__(self) -> None:
        super().__init__()
        self.block_all_get = False
        self.block_all_set = False
        self.block_all_delete = False
        self.fail_get_suffixes: set[str] = set()
        self.fail_set_suffixes: set[str] = set()
        self.fail_delete_suffixes: set[str] = set()
        self.fail_set_on_call: dict[str, int] = {}
        self.set_counts: dict[str, int] = {}
        self.init_error = False
        self.no_keyring = False
        self.on_set = None

    def _suffix(self, ref: str) -> str:
        return ref.rsplit(":", 1)[-1]

    def _raise_if_unavailable(self) -> None:
        if self.no_keyring:
            raise keyring.errors.NoKeyringError("no keyring")
        if self.init_error:
            raise keyring.errors.InitError("init failed")

    def get_password(self, service: str, ref: str) -> str | None:
        self._raise_if_unavailable()
        if self.block_all_get or self._suffix(ref) in self.fail_get_suffixes:
            raise keyring.errors.KeyringError("read blocked")
        return super().get_password(service, ref)

    def set_password(self, service: str, ref: str, value: str) -> None:
        self._raise_if_unavailable()
        suf = self._suffix(ref)
        self.set_counts[suf] = self.set_counts.get(suf, 0) + 1
        if callable(self.on_set):
            self.on_set(suf, value)
        if (
            self.block_all_set
            or suf in self.fail_set_suffixes
            or self.fail_set_on_call.get(suf) == self.set_counts[suf]
        ):
            raise keyring.errors.KeyringError("write blocked")
        super().set_password(service, ref, value)

    def delete_password(self, service: str, ref: str) -> None:
        self._raise_if_unavailable()
        if self.block_all_delete or self._suffix(ref) in self.fail_delete_suffixes:
            raise keyring.errors.KeyringError("delete blocked")
        super().delete_password(service, ref)

    def raw_keys_for(self, prefix: str) -> dict[str, str]:
        return {ref: val for (svc, ref), val in self._data.items() if svc == SECRET_SERVICE and ref.startswith(prefix)}


def _session_payload(user: str = "alice", team_id: str = "11111111-1111-4111-8111-111111111111",
                     team_name: str = "Equipe A", extra_teams: list[dict[str, str]] | None = None) -> dict[str, Any]:
    teams = [{"team_id": team_id, "team_slug": f"slug-{user}", "team_name": team_name, "role": "member"}]
    if extra_teams:
        teams.extend(extra_teams)
    return {
        "session_id": f"sess-{user}",
        "user_id": f"uid-{user}",
        "email": f"{user}@example.test",
        "display_name": user.title(),
        "global_role": "user",
        "active_team_id": team_id,
        "active_team_role": "member",
        "teams": teams,
        "expires_at": "2027-01-01T00:00:00Z",
    }


def _make_client(tmp_path: Path, vault: FaultyVault, handler, *, gateway_auth: bool = True,
                 service_url: str | None = None, profile_name: str = "prof") -> SharedCatalogClient:
    url = service_url or (GW_URL if gateway_auth else DIRECT_URL)
    prof = tmp_path / profile_name
    prof.mkdir(parents=True, exist_ok=True)
    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=url,
        firebase_web_key=FB_KEY,
        gateway_auth=gateway_auth,
        http_transport=httpx.MockTransport(handler),
    )
    return SharedCatalogClient(cfg, profile_root=prof, store=SecretStore(backend=vault))


def _seed_gateway_session(client: SharedCatalogClient, *, cat: str = "cat-secret-a",
                          fb_id: str = "fb-id-secret-a", fb_ref: str = "fb-ref-secret-a",
                          exp_offset: float = 3000.0) -> None:
    client._creds.set_token(cat)
    client._creds.set_firebase_tokens(id_token=fb_id, refresh_token=fb_ref, expires_at=time.time() + exp_offset)
    client._cached_active_team_id = "11111111-1111-4111-8111-111111111111"
    client._cached_team_count = 1


def _build_relay_app(tmp_path: Path, vault: FaultyVault, handler, *, gateway_auth: bool = True, profile_name: str = "relay"):
    root = tmp_path / profile_name
    (root / "data").mkdir(parents=True, exist_ok=True)
    home = Home.for_root(root, secret_backend=vault)
    user_store = auth.TokenStore(home.dashboard_token_file)
    agent_store = auth.TokenStore(home.agent_token_file)
    panes = auth.PaneSessions()
    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=GW_URL if gateway_auth else DIRECT_URL,
        firebase_web_key=FB_KEY,
        gateway_auth=gateway_auth,
        http_transport=httpx.MockTransport(handler),
    )
    app = dashboard.build_app(
        guard=Middleware(auth.DashboardGuard, store=user_store, agent_store=agent_store, panes=panes)
    )
    app.state.home = home
    app.state.shared_catalog_config = cfg
    client = SharedCatalogClient(cfg, profile_root=home.root, store=SecretStore(backend=vault))
    app.state.shared_catalog_client = client
    return app, client, user_store.get()


def test_codex_repro_offline_locked_vault_blocks_restart_until_cleanup(tmp_path: Path, caplog):
    """Exact Codex 12B reproduction: offline + locked vault MUST NOT report clean logout or reuse tokens on restart."""
    caplog.set_level(logging.INFO)
    vault = FaultyVault()
    calls: list[str] = []

    def offline(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}")
        raise httpx.ConnectError("offline synthetic", request=req)

    c = _make_client(tmp_path, vault, offline, gateway_auth=True)
    _seed_gateway_session(c, cat="SECRET_CAT_1", fb_id="SECRET_FB_1", fb_ref="SECRET_REF_1")

    vault.block_all_set = True
    vault.block_all_delete = True
    out = c.logout()
    assert out["authenticated"] is False
    assert out["local_closed"] is True
    assert out["cleanup_complete"] is False
    assert out["cleanup_pending"] is True
    assert out["remote_revocation"] == "uncertain"
    assert out["persistence_ok"] is True
    assert out["can_retry_cleanup"] is True
    assert out["state_kind"] == "logout_incomplete"
    assert set(out["remaining_ref_kinds"]) == {"session", "firebase_id", "firebase_refresh", "firebase_exp"}

    # Fence file exists (isolated per profile & service) and contains ZERO secrets
    state_file = c._creds._state_path
    assert state_file is not None and state_file.is_file()
    raw_state = state_file.read_text(encoding="utf-8")
    for secret in ("SECRET_CAT_1", "SECRET_FB_1", "SECRET_REF_1"):
        assert secret not in raw_state
        assert secret not in json.dumps(out)
        assert secret not in caplog.text

    # Reopen client while vault is unlocked again -> tokens are STILL blocked by durable fence!
    vault.block_all_set = False
    vault.block_all_delete = False
    reopened = _make_client(tmp_path, vault, offline, gateway_auth=True)
    assert reopened._creds.get_token() is None
    assert reopened._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}
    st = reopened.status()
    assert st["authenticated"] is False
    assert st["state_kind"] == "logout_incomplete"
    assert st["cleanup_pending"] is True
    with pytest.raises(SharedCatalogAuthError) as exc:
        reopened.list_team_lists()
    assert exc.value.code == "logout_incomplete"

    # Explicit cleanup finishes vault deletion cleanly and removes fence file
    cleaned = reopened.complete_pending_cleanup()
    assert cleaned["cleanup_complete"] is True
    assert cleaned["cleanup_pending"] is False
    assert cleaned["remaining_ref_kinds"] == []
    assert vault.raw_keys_for(reopened._creds._prefix) == {}
    assert not state_file.exists()

    # Reopen again -> cleanly disconnected, zero credentials left
    final_client = _make_client(tmp_path, vault, offline, gateway_auth=True)
    assert final_client._creds.get_token() is None
    assert final_client.status()["state_kind"] == "session_expired"


@pytest.mark.parametrize("status", [200, 401, 403, 409, 429, 503])
def test_unconfirmed_logout_still_clears_local_session(tmp_path: Path, status: int):
    vault = FaultyVault()
    def respond(request):
        return httpx.Response(status, json={})
    client = _make_client(tmp_path, vault, respond)
    _seed_gateway_session(client)
    outcome = client.logout()
    assert outcome["remote_revocation"] == "uncertain"
    assert outcome["cleanup_complete"]
    assert not vault.raw_keys_for(client._creds._prefix)
    assert _make_client(tmp_path, vault, respond)._creds.get_token() is None


def test_logout_network_only_vs_vault_only_and_direct_mode(tmp_path: Path):
    """Distinguish network-only (local erased, remote uncertain) vs vault-only (remote confirmed, local pending)."""
    # 1. Network-only outage in gateway mode
    v1 = FaultyVault()
    c1 = _make_client(tmp_path, v1, lambda r: (_ for _ in ()).throw(httpx.ConnectError("down", request=r)),
                      profile_name="net_only")
    _seed_gateway_session(c1)
    r1 = c1.logout()
    assert r1["local_closed"] is True
    assert r1["cleanup_complete"] is True
    assert r1["cleanup_pending"] is False
    assert r1["remote_revocation"] == "uncertain"
    assert r1["state_kind"] == "session_expired"
    assert v1.raw_keys_for(c1._creds._prefix) == {}

    # 2. Vault-only outage in direct mode (no Firebase tokens, remote confirms 200)
    v2 = FaultyVault()
    def ok_logout(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/auth/logout":
            return httpx.Response(200, json={"status": "logged_out"})
        return httpx.Response(404)

    c2 = _make_client(tmp_path, v2, ok_logout, gateway_auth=False, profile_name="vault_only")
    c2._creds.set_token("direct-secret")
    v2.block_all_delete = True
    v2.block_all_set = True
    r2 = c2.logout()
    assert r2["remote_revocation"] == "confirmed"
    assert r2["cleanup_complete"] is False
    assert r2["cleanup_pending"] is True
    assert r2["remaining_ref_kinds"] == ["session", "firebase_id", "firebase_refresh", "firebase_exp"]
    v2.block_all_delete = False
    v2.block_all_set = False
    # Reopen still fenced
    c2_re = _make_client(tmp_path, v2, ok_logout, gateway_auth=False, profile_name="vault_only")
    assert c2_re._creds.get_token() is None
    assert c2_re.status()["state_kind"] == "logout_incomplete"
    r2_done = c2_re.complete_pending_cleanup()
    assert r2_done["cleanup_complete"] is True
    assert r2_done["remote_revocation"] == "confirmed"
    assert v2.raw_keys_for(c2._creds._prefix) == {}


@pytest.mark.parametrize("suffix", ["session", "firebase_id", "firebase_refresh", "firebase_exp"])
def test_per_ref_read_write_delete_faults_and_size_guard(tmp_path: Path, suffix: str):
    """Every single vault reference handles read, write, and delete errors strictly without silent loss."""
    vault = FaultyVault()
    c = _make_client(tmp_path, vault, lambda r: httpx.Response(200, json={"status": "logged_out"}),
                     profile_name=f"ref_{suffix}")
    _seed_gateway_session(c)

    # Read fault -> vault_unavailable (never silent None / session_expired)
    vault.fail_get_suffixes.add(suffix)
    if suffix == "session":
        st = c.status()
        assert st["state_kind"] == "vault_unavailable"
        assert st["authenticated"] is False
    else:
        with pytest.raises(SecretStoreLocked):
            c._creds.get_firebase_tokens()
        assert c.status()["state_kind"] == "vault_unavailable"
    vault.fail_get_suffixes.clear()

    # Delete fault -> logout reports incomplete for that exact ref, blocks restart
    vault.fail_delete_suffixes.add(suffix)
    vault.fail_set_suffixes.add(suffix)
    out = c.logout()
    assert out["cleanup_complete"] is False
    assert suffix in out["remaining_ref_kinds"]
    vault.fail_delete_suffixes.clear()
    vault.fail_set_suffixes.clear()
    reopened = _make_client(tmp_path, vault, lambda r: httpx.Response(200, json={"status": "logged_out"}),
                            profile_name=f"ref_{suffix}")
    assert reopened._creds.get_token() is None
    assert reopened.complete_pending_cleanup()["cleanup_complete"] is True

    # Write fault on set_session_bundle rolls back already-written refs
    vault.fail_set_suffixes.add(suffix)
    with pytest.raises(Exception):
        c._creds.set_session_bundle("new-cat", firebase_id="new-id", firebase_refresh="new-ref", firebase_exp=time.time() + 3600)
    vault.fail_set_suffixes.clear()
    assert vault.raw_keys_for(c._creds._prefix) == {}

    # Windows Credential Manager UTF-16LE blob size guard (< 2560 bytes)
    oversized = "x" * 1300  # 2600 bytes in UTF-16LE
    with pytest.raises(SharedCatalogValidationError):
        c._creds.set_token(oversized)


def test_corrupt_state_file_and_disk_oserror_fail_closed(tmp_path: Path, monkeypatch):
    """Corrupt fence JSON fails closed; OSError persisting fence still blocks session in memory honestly."""
    vault = FaultyVault()
    c = _make_client(tmp_path, vault, lambda r: httpx.Response(200, json={"status": "logged_out"}),
                     profile_name="disk_fail")
    _seed_gateway_session(c)
    state_file = tmp_path / "disk_fail" / "data" / "shared_catalog_auth_state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text("{corrupt-json", encoding="utf-8")
    assert c._creds.get_token() is None
    st_corrupt = c.status()
    assert st_corrupt["state_kind"] == "logout_incomplete"
    assert st_corrupt["persistence_ok"] is False

    # Restore clean state then simulate OSError during fence write + locked vault
    state_file.unlink()
    c2 = _make_client(tmp_path, vault, lambda r: httpx.Response(200, json={"status": "logged_out"}),
                      profile_name="disk_fail")
    _seed_gateway_session(c2)
    vault.block_all_delete = True
    vault.block_all_set = True
    monkeypatch.setattr("sellbird.shared_catalog.os.replace", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    out = c2.logout()
    assert out["cleanup_complete"] is False
    assert out["persistence_ok"] is False
    assert out["local_closed"] is True
    assert c2._creds.get_token() is None
    with pytest.raises(SharedCatalogAuthError) as exc:
        c2.list_team_lists()
    assert exc.value.code == "logout_incomplete"


def test_disk_failure_blocks_other_client_until_recovery(tmp_path, monkeypatch):
    vault = FaultyVault()
    def client():
        return _make_client(tmp_path, vault, lambda req: httpx.Response(200, json={"status": "logged_out"}))
    a, b = client(), client()
    _seed_gateway_session(a)
    vault.block_all_delete = vault.block_all_set = True
    with monkeypatch.context() as mp:
        mp.setattr("sellbird.shared_catalog._atomic_write_json", lambda *args: False)
        assert not a.logout()["persistence_ok"]
        assert b._creds.get_token() is None
        assert client()._creds.get_token() is None
    vault.block_all_delete = vault.block_all_set = False
    assert b.complete_pending_cleanup()["cleanup_complete"]
    assert not a._creds.is_fenced()
    assert not vault.raw_keys_for(a._creds._prefix)


def test_incomplete_service_state_is_not_clearance(tmp_path):
    c = _make_client(tmp_path, FaultyVault(), lambda req: httpx.Response(503))
    _seed_gateway_session(c)
    path = c._creds._state_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    assert c._creds.get_token() is None
    assert c.complete_pending_cleanup()["cleanup_complete"]


def test_two_profiles_and_two_services_fence_isolation(tmp_path: Path):
    """A logout fence for Profile A / Service 1 never affects Profile B or Profile A / Service 2."""
    vault = FaultyVault()
    ok = lambda r: httpx.Response(200, json=_session_payload("bruno"))
    a1 = _make_client(tmp_path, vault, ok, service_url="https://gw1.example.test", profile_name="alice")
    a2 = _make_client(tmp_path, vault, ok, service_url="https://gw2.example.test", profile_name="alice")
    b1 = _make_client(tmp_path, vault, ok, service_url="https://gw1.example.test", profile_name="bruno")
    _seed_gateway_session(a1, cat="cat-a1", fb_id="id-a1", fb_ref="ref-a1")
    _seed_gateway_session(a2, cat="cat-a2", fb_id="id-a2", fb_ref="ref-a2")
    _seed_gateway_session(b1, cat="cat-b1", fb_id="id-b1", fb_ref="ref-b1")

    vault.block_all_delete = True
    vault.block_all_set = True
    assert a1.logout()["cleanup_pending"] is True
    vault.block_all_delete = False
    vault.block_all_set = False

    assert a1._creds.get_token() is None
    assert a2._creds.get_token() == "cat-a2"
    assert b1._creds.get_token() == "cat-b1"


def test_partial_login_rollback_and_rotation_failure_preserve_isolation(tmp_path: Path):
    """Partial write on login rolls back cleanly; partial write on refresh reports vault_unavailable without wiping session."""
    vault = FaultyVault()

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "identitytoolkit.googleapis.com":
            return httpx.Response(200, json={"idToken": "fb-a", "refreshToken": "ref-a", "expiresIn": "3600"})
        if req.url.host == "securetoken.googleapis.com":
            return httpx.Response(200, json={"id_token": "fb-rotated", "refresh_token": "ref-rotated", "expires_in": "3600"})
        if req.url.path == "/auth/firebase/session":
            return httpx.Response(200, json={"session_token": "cat-a", "session": _session_payload("alice")})
        if req.url.path == "/catalog/lists":
            return httpx.Response(200, json={"items": [], "total": 0})
        return httpx.Response(404)

    c = _make_client(tmp_path, vault, handler, profile_name="rollback")
    # Fail writing firebase_refresh during login -> full rollback, vault stays empty
    vault.fail_set_suffixes.add("firebase_refresh")
    with pytest.raises(SharedCatalogTransportError) as exc_login:
        c.login_firebase(email="alice@example.test", password="pw", service_url=GW_URL)
    assert exc_login.value.code == "vault_unavailable"
    assert vault.raw_keys_for(c._creds._prefix) == {}
    vault.fail_set_suffixes.clear()

    # Clean login succeeds
    assert c.login_firebase(email="alice@example.test", password="pw", service_url=GW_URL)["authenticated"] is True
    # Force expiry and fail firebase_id write during rotation -> temporary vault_unavailable, session NOT wiped
    c._creds.set_firebase_tokens(id_token="fb-a", refresh_token="ref-a", expires_at=time.time() - 10)
    vault.fail_set_suffixes.add("firebase_id")
    with pytest.raises(SharedCatalogTransportError) as exc_rot:
        c.list_team_lists()
    assert exc_rot.value.code == "vault_unavailable"
    vault.fail_set_suffixes.clear()
    # Session & old refresh token remain intact so user can recover once vault is unlocked
    assert c._creds.get_token() == "cat-a"
    assert c._creds.get_firebase_tokens()["refresh_token"] == "ref-a"


def test_deterministic_concurrency_refresh_vs_logout_and_new_account(tmp_path: Path):
    """Late refresh 200 or 400 MUST NOT resurrect old account or wipe a newly logged-in Account B."""
    vault = FaultyVault()
    entered_refresh = threading.Event()
    release_refresh = threading.Event()
    mode = {"refresh_status": 200, "refresh_count": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "securetoken.googleapis.com":
            mode["refresh_count"] += 1
            entered_refresh.set()
            release_refresh.wait(timeout=5.0)
            if mode["refresh_status"] == 200:
                return httpx.Response(200, json={"id_token": "fb-stale-A", "refresh_token": "ref-stale-A", "expires_in": "3600"})
            return httpx.Response(400, json={"error": {"message": "TOKEN_EXPIRED"}})
        if req.url.host == "identitytoolkit.googleapis.com":
            return httpx.Response(200, json={"idToken": "fb-B", "refreshToken": "ref-B", "expiresIn": "3600"})
        if req.url.path == "/auth/firebase/session":
            return httpx.Response(200, json={"session_token": "cat-B", "session": _session_payload("bruno", team_id="22222222-2222-4222-8222-222222222222", team_name="Equipe B")})
        if req.url.path == "/auth/logout":
            return httpx.Response(200, json={"status": "logged_out"})
        return httpx.Response(200, json=_session_payload("alice"))

    c = _make_client(tmp_path, vault, handler, profile_name="conc1")
    _seed_gateway_session(c, cat="cat-A", fb_id="fb-A", fb_ref="ref-A", exp_offset=-10)

    # Case 1: Refresh 200 in flight vs Logout -> old tokens MUST NOT be restored
    box: dict[str, Any] = {}
    def run_refresh():
        try:
            box["res"] = c.list_team_lists()
        except Exception as exc:
            box["err"] = exc

    t = threading.Thread(target=run_refresh)
    t.start()
    assert entered_refresh.wait(timeout=5.0)
    assert c.logout()["cleanup_complete"] is True
    release_refresh.set()
    t.join(timeout=5.0)
    assert isinstance(box.get("err"), SharedCatalogAuthError)
    assert vault.raw_keys_for(c._creds._prefix) == {}

    # Case 2: Refresh 400 in flight vs Logout + Login Account B -> Account B MUST NOT be wiped
    entered_refresh.clear()
    release_refresh.clear()
    mode["refresh_status"] = 400
    _seed_gateway_session(c, cat="cat-A2", fb_id="fb-A2", fb_ref="ref-A2", exp_offset=-10)
    box.clear()
    t2 = threading.Thread(target=run_refresh)
    t2.start()
    assert entered_refresh.wait(timeout=5.0)
    assert c.logout()["cleanup_complete"] is True
    assert c.login_firebase(email="bruno@example.test", password="pw", service_url=GW_URL)["authenticated"] is True
    release_refresh.set()
    t2.join(timeout=5.0)
    assert isinstance(box.get("err"), SharedCatalogAuthError)
    assert c._creds.get_token() == "cat-B"
    assert c._creds.get_firebase_tokens()["id_token"] == "fb-B"
    assert c._cached_active_team_id == "22222222-2222-4222-8222-222222222222"


def test_deterministic_single_flight_refresh_and_temp_vs_definitive_errors(tmp_path: Path):
    """Two concurrent callers share one refresh HTTP request; 503 preserves session, 401 with locked vault fences."""
    vault = FaultyVault()
    refresh_calls = 0
    refresh_gate = threading.Event()
    refresh_entered = threading.Event()
    resp_mode = {"refresh_code": 200, "lists_code": 200}

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal refresh_calls
        if req.url.host == "securetoken.googleapis.com":
            refresh_calls += 1
            refresh_entered.set()
            refresh_gate.wait(timeout=5.0)
            if resp_mode["refresh_code"] == 200:
                return httpx.Response(200, json={"id_token": "fb-new", "refresh_token": "ref-new", "expires_in": "3600"})
            return httpx.Response(resp_mode["refresh_code"], json={"error": {"message": "temporary"}})
        if req.url.path == "/catalog/lists":
            return httpx.Response(resp_mode["lists_code"], json={"items": []} if resp_mode["lists_code"] == 200 else {"detail": "denied"})
        return httpx.Response(404)

    c = _make_client(tmp_path, vault, handler, profile_name="single_flight")
    _seed_gateway_session(c, exp_offset=-10)

    # Single-flight: 2 threads call _ensure_gateway_firebase_token concurrently -> 1 HTTP call
    gen = c._session_generation
    out: list[str] = []
    t1 = threading.Thread(target=lambda: out.append(c._ensure_gateway_firebase_token(expected_gen=gen)))
    t2 = threading.Thread(target=lambda: out.append(c._ensure_gateway_firebase_token(expected_gen=gen)))
    t1.start()
    assert refresh_entered.wait(timeout=5.0)
    t2.start()
    time.sleep(0.05)
    refresh_gate.set()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    assert out == ["fb-new", "fb-new"]
    assert refresh_calls == 1

    # Temporary 503 on refresh keeps session & team intact
    c._creds.set_firebase_tokens(id_token="fb-old", refresh_token="ref-new", expires_at=time.time() - 10)
    resp_mode["refresh_code"] = 503
    refresh_gate.set()
    with pytest.raises(SharedCatalogTransportError):
        c.list_team_lists()
    assert c._creds.get_token() == "cat-secret-a"

    # Definitive 401 while vault is locked -> fences durably!
    c._creds.set_firebase_tokens(id_token="fb-valid", refresh_token="ref-new", expires_at=time.time() + 3000)
    resp_mode["lists_code"] = 401
    vault.block_all_delete = True
    vault.block_all_set = True
    with pytest.raises(SharedCatalogAuthError):
        c.list_team_lists()
    vault.block_all_delete = False
    vault.block_all_set = False
    reopened = _make_client(tmp_path, vault, handler, profile_name="single_flight")
    assert reopened._creds.get_token() is None
    assert reopened.status()["state_kind"] == "logout_incomplete"


def test_relay_logout_and_cleanup_http_codes_and_zero_secrets(tmp_path: Path):
    """Relay returns 503 on incomplete logout, exposes /cleanup, and leaks zero tokens."""
    vault = FaultyVault()

    def offline(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    app, client, owner_tok = _build_relay_app(tmp_path, vault, offline)
    _seed_gateway_session(client, cat="RELAY_CAT_SECRET", fb_id="RELAY_FB_SECRET", fb_ref="RELAY_REF_SECRET")

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        hdrs = {"Authorization": f"Bearer {owner_tok}"}
        vault.block_all_delete = True
        vault.block_all_set = True
        r_out = tc.post("/api/shared-catalog/logout", headers=hdrs, json={})
        assert r_out.status_code == 503
        body = r_out.json()
        assert body["error"] == "logout_incomplete"
        assert body["cleanup_pending"] is True
        assert body["local_closed"] is True
        assert body["remote_revocation"] == "uncertain"
        assert body["can_retry_cleanup"] is True
        for secret in ("RELAY_CAT_SECRET", "RELAY_FB_SECRET", "RELAY_REF_SECRET"):
            assert secret not in r_out.text

        # Status reflects logout_incomplete cleanly
        r_st = tc.get("/api/shared-catalog/status", headers=hdrs)
        assert r_st.status_code == 200
        assert r_st.json()["state_kind"] == "logout_incomplete"
        assert r_st.json()["cleanup_pending"] is True

        # Unlock vault and trigger explicit cleanup endpoint
        vault.block_all_delete = False
        vault.block_all_set = False
        r_clean = tc.post("/api/shared-catalog/cleanup", headers=hdrs, json={})
        assert r_clean.status_code == 200
        assert r_clean.json()["cleanup_complete"] is True
        assert vault.raw_keys_for(client._creds._prefix) == {}


def test_ui_failure_states_captures_and_local_contacts_stay_accessible(browser):
    """Chrome Playwright check: FR/EN logout_incomplete, vault_unavailable, remote uncertain, local contacts intact."""
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. FR logout_incomplete (vault locked + remote uncertain)
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr")
    page.set_default_timeout(6000)
    replies = _base_replies({
        "enabled": True,
        "authenticated": False,
        "state_kind": "logout_incomplete",
        "local_closed": True,
        "cleanup_pending": True,
        "cleanup_complete": False,
        "remote_revocation": "uncertain",
        "remaining_ref_kinds": ["session", "firebase_refresh"],
        "persistence_ok": True,
        "can_retry_cleanup": True,
        "service_url": GW_URL,
        "auth_mode": "firebase",
        "gateway_auth": True,
    })
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.locator("#scope-shared").click()
    expect(page.locator("#sc-cleanup-btn")).to_be_visible()
    expect(page.locator("#sc-conn-pill")).to_contain_text("Nettoyage incomplet")
    page.screenshot(path=str(CAPTURES_DIR / "m12b-logout-incomplete-fr.png"), full_page=False)

    # Retry cleanup button calls /api/shared-catalog/cleanup and updates state cleanly
    called_cleanup = {"count": 0}
    def handle_cleanup(route):
        called_cleanup["count"] += 1
        replies["/api/shared-catalog/status"] = {
            "enabled": True, "authenticated": False, "state_kind": "session_expired",
            "service_url": GW_URL, "auth_mode": "firebase", "gateway_auth": True,
        }
        route.fulfill(status=200, json={
            "success": True, "enabled": True, "authenticated": False,
            "local_closed": True, "cleanup_complete": True, "cleanup_pending": False,
            "remote_revocation": "uncertain", "persistence_ok": True,
        })
    replies["/api/shared-catalog/cleanup"] = handle_cleanup
    page.locator("#sc-cleanup-btn").click()
    expect(page.locator("#sc-cleanup-btn")).to_be_hidden()
    expect(page.locator("#sc-banner")).to_contain_text("distante incertaine")
    assert called_cleanup["count"] == 1
    page.screenshot(path=str(CAPTURES_DIR / "m12b-remote-uncertain-fr.png"), full_page=False)

    # Local private contacts stay completely accessible
    page.locator("#scope-local").click()
    expect(page.locator("#private-space")).to_be_visible()
    page.screenshot(path=str(CAPTURES_DIR / "m12b-local-contacts-accessible-fr.png"), full_page=False)
    assert not errors and not blocked
    page.close()

    # 2. EN persistence_ok=false (disk + vault failure)
    page_en = browser.new_page(viewport={"width": 1366, "height": 768}, locale="en")
    page_en.set_default_timeout(6000)
    replies_en = _base_replies({
        "enabled": True,
        "authenticated": False,
        "state_kind": "logout_incomplete",
        "local_closed": True,
        "cleanup_pending": True,
        "cleanup_complete": False,
        "remote_revocation": "uncertain",
        "remaining_ref_kinds": ["session"],
        "persistence_ok": False,
        "can_retry_cleanup": True,
        "service_url": GW_URL,
        "auth_mode": "firebase",
        "gateway_auth": True,
    })
    errors_en, blocked_en = _setup_routes(page_en, replies_en)
    page_en.goto(f"{ORIGIN}/#directory")
    page_en.locator("#directory.active").wait_for()
    page_en.locator("#scope-shared").click()
    expect(page_en.locator("#sc-cleanup-btn")).to_be_visible()
    expect(page_en.locator("#sc-user-meta")).to_contain_text("memory")
    page_en.screenshot(path=str(CAPTURES_DIR / "m12b-persistence-failed-en.png"), full_page=False)

    # 3. vault_unavailable state
    replies_en["/api/shared-catalog/status"] = {
        "enabled": True, "authenticated": False, "state_kind": "vault_unavailable",
        "error": "vault_unavailable", "service_url": GW_URL,
    }
    page_en.evaluate("sellbirdProspection.refreshStatus()")
    expect(page_en.locator("#sc-conn-pill")).to_contain_text("Vault unavailable")
    page_en.screenshot(path=str(CAPTURES_DIR / "m12b-vault-unavailable-en.png"), full_page=False)
    assert not errors_en and not blocked_en
    page_en.close()


def test_inflight_login_late_401_select_team_oidc_rollback_and_relogin(tmp_path: Path):
    """Cover remaining M12B concurrency & fault paths:
    - in-flight login_firebase vs logout (must not commit stale login)
    - late 401 from Account A vs new Account B session (must not wipe B)
    - concurrent select_team vs logout (must not restore cached team)
    - OIDC complete_login partial write / failed rollback fencing
    - voluntary re-login after explicit cleanup succeeds cleanly
    """
    vault = FaultyVault()
    entered = threading.Event()
    release = threading.Event()
    mode = {"scenario": "login_race"}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "identitytoolkit.googleapis.com":
            body = json.loads(req.content)
            user = body["email"].split("@")[0]
            if mode["scenario"] == "login_race" and user == "alice":
                entered.set()
                release.wait(timeout=5.0)
            return httpx.Response(200, json={
                "idToken": f"fb-{user}", "refreshToken": f"ref-{user}", "expiresIn": "3600"
            })
        if req.url.path == "/auth/firebase/session":
            auth_h = req.headers.get("authorization", "")
            user = auth_h.split("fb-", 1)[-1]
            tid = "11111111-1111-4111-8111-111111111111" if user == "alice" else "22222222-2222-4222-8222-222222222222"
            return httpx.Response(200, json={"session_token": f"cat-{user}", "session": _session_payload(user, team_id=tid)})
        if req.url.path == "/auth/logout":
            return httpx.Response(200, json={"status": "logged_out"})
        if req.url.path == "/catalog/lists":
            if mode["scenario"] == "late_401":
                entered.set()
                release.wait(timeout=5.0)
                return httpx.Response(401, json={"detail": "old session revoked"})
            return httpx.Response(200, json={"items": []})
        if req.url.path == "/auth/team":
            entered.set()
            release.wait(timeout=5.0)
            return httpx.Response(200, json=_session_payload("alice", team_id="22222222-2222-4222-8222-222222222222"))
        return httpx.Response(404)

    c = _make_client(tmp_path, vault, handler, profile_name="races2")

    # 1. In-flight login_firebase vs logout -> stale login rejected, vault empty
    box: dict[str, Any] = {}
    def do_login():
        try:
            box["res"] = c.login_firebase(email="alice@example.test", password="pw", service_url=GW_URL)
        except Exception as exc:
            box["err"] = exc

    t = threading.Thread(target=do_login)
    t.start()
    assert entered.wait(timeout=5.0)
    assert c.logout()["cleanup_complete"] is True
    release.set()
    t.join(timeout=5.0)
    assert isinstance(box.get("err"), SharedCatalogConflictError)
    assert vault.raw_keys_for(c._creds._prefix) == {}

    # 2. Late 401 from Account A vs Logout + Login Account B -> B stays intact!
    entered.clear()
    release.clear()
    mode["scenario"] = "late_401"
    _seed_gateway_session(c, cat="cat-old-A", fb_id="fb-old-A", fb_ref="ref-old-A")
    box.clear()
    def do_lists():
        try:
            box["res"] = c.list_team_lists()
        except Exception as exc:
            box["err"] = exc

    t2 = threading.Thread(target=do_lists)
    t2.start()
    assert entered.wait(timeout=5.0)
    assert c.logout()["cleanup_complete"] is True
    assert c.login_firebase(email="bruno@example.test", password="pw", service_url=GW_URL)["authenticated"] is True
    release.set()
    t2.join(timeout=5.0)
    assert isinstance(box.get("err"), SharedCatalogAuthError)
    assert c._creds.get_token() == "cat-bruno"
    assert c._cached_active_team_id == "22222222-2222-4222-8222-222222222222"

    # 3. Concurrent select_team vs logout -> team cache NOT restored
    entered.clear()
    release.clear()
    mode["scenario"] = "team_race"
    box.clear()
    def do_team():
        try:
            box["res"] = c.select_team("22222222-2222-4222-8222-222222222222")
        except Exception as exc:
            box["err"] = exc

    t3 = threading.Thread(target=do_team)
    t3.start()
    assert entered.wait(timeout=5.0)
    assert c.logout()["cleanup_complete"] is True
    release.set()
    t3.join(timeout=5.0)
    assert isinstance(box.get("err"), SharedCatalogAuthError)
    assert c._cached_active_team_id is None
    assert vault.raw_keys_for(c._creds._prefix) == {}

    # 4. Failed rollback during set_session_bundle fences durably
    vault.fail_set_suffixes.add("firebase_id")
    vault.fail_delete_suffixes.add("session")
    with pytest.raises(Exception):
        c._creds.set_session_bundle("cat-half", firebase_id="id-half", firebase_refresh="ref-half", firebase_exp=time.time() + 3600)
    vault.fail_set_suffixes.clear()
    vault.fail_delete_suffixes.clear()
    assert c._creds.is_fenced() is True
    assert c._creds.get_token() is None
    # Explicit cleanup clears the rollback fence and enables clean voluntary re-login
    assert c.complete_pending_cleanup()["cleanup_complete"] is True
    mode["scenario"] = "relogin_ok"
    assert c.login_firebase(email="alice@example.test", password="pw", service_url=GW_URL)["authenticated"] is True
    assert c._creds.get_token() == "cat-alice"

    # 5. Direct OIDC complete_login handles vault write failure cleanly without stale state
    oidc_vault = FaultyVault()
    def oidc_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/auth/login/start":
            return httpx.Response(200, json={"authorization_url": "https://idp.test/auth", "state": "st-1", "expires_at": "2027-01-01T00:00:00Z"})
        if req.url.path == "/auth/login/callback":
            return httpx.Response(200, json={"session_token": "oidc-tok", "session": _session_payload("alice")})
        return httpx.Response(404)

    oidc_cfg = SharedCatalogConfig(enabled=True, service_url=DIRECT_URL, http_transport=httpx.MockTransport(oidc_handler))
    oidc_prof = tmp_path / "oidc_prof"
    oidc_prof.mkdir(parents=True, exist_ok=True)
    oc = SharedCatalogClient(oidc_cfg, profile_root=oidc_prof, store=SecretStore(backend=oidc_vault))
    oc.start_login(redirect_uri="http://127.0.0.1:41234/cb")
    oidc_vault.fail_set_suffixes.add("session")
    with pytest.raises(SharedCatalogTransportError) as exc_oidc:
        oc.complete_login(code="c1", state="st-1", redirect_uri="http://127.0.0.1:41234/cb")
    assert exc_oidc.value.code == "vault_unavailable"
    assert oidc_vault.raw_keys_for(oc._creds._prefix) == {}


@pytest.mark.parametrize("status,body,expected_revocation", [
    (200, {"status": "logged_out"}, "confirmed"),
    (200, {}, "uncertain"),
    (401, {}, "uncertain"),
    (403, {}, "uncertain"),
    (409, {}, "uncertain"),
    (429, {}, "uncertain"),
    (503, {}, "uncertain"),
])
def test_m12c_write_ahead_fence_blocks_reopen_during_remote_logout(
    tmp_path: Path, status: int, body: dict[str, Any], expected_revocation: str
):
    """Mission 12C defect 1: session MUST be durably blocked BEFORE waiting on remote /auth/logout."""
    vault = FaultyVault()
    seen_during: list[bool] = []

    def handler(req: httpx.Request) -> httpx.Response:
        reopened = _make_client(tmp_path, vault, handler, profile_name=f"wa_{status}_{len(body)}")
        seen_during.append(bool(reopened._creds.get_token()))
        assert reopened.status()["state_kind"] == "logout_incomplete"
        return httpx.Response(status, json=body)

    client = _make_client(tmp_path, vault, handler, profile_name=f"wa_{status}_{len(body)}")
    _seed_gateway_session(client)
    out = client.logout()
    assert seen_during == [False]
    assert out["remote_revocation"] == expected_revocation
    assert out["cleanup_complete"] is True
    after = _make_client(tmp_path, vault, handler, profile_name=f"wa_{status}_{len(body)}")
    assert after._creds.get_token() is None
    assert vault.raw_keys_for(client._creds._prefix) == {}


def test_m12c_interrupted_logout_before_response_and_between_deletions(tmp_path: Path):
    """Simulated crash mid-HTTP or between two vault deletions leaves client fenced until explicit cleanup."""
    # 1. Interrupted before remote response returns (e.g. BaseException / hard kill)
    vault1 = FaultyVault()
    class _SimulatedCrash(BaseException):
        pass

    def crash_mid_http(req: httpx.Request) -> httpx.Response:
        raise _SimulatedCrash("process killed waiting for server")

    c1 = _make_client(tmp_path, vault1, crash_mid_http, profile_name="crash_http")
    _seed_gateway_session(c1, cat="CRASH_CAT", fb_id="CRASH_FB", fb_ref="CRASH_REF")
    with pytest.raises(_SimulatedCrash):
        c1.logout()

    # Reopen -> STILL fenced despite intact raw vault entries!
    ok_handler = lambda req: httpx.Response(200, json={"status": "logged_out"})
    reopened1 = _make_client(tmp_path, vault1, ok_handler, profile_name="crash_http")
    assert reopened1._creds.get_token() is None
    assert reopened1._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}
    assert reopened1.status()["state_kind"] == "logout_incomplete"
    cleaned1 = reopened1.complete_pending_cleanup()
    assert cleaned1["cleanup_complete"] is True
    assert cleaned1["remote_revocation"] == "confirmed"
    assert vault1.raw_keys_for(c1._creds._prefix) == {}

    # 2. Interrupted BETWEEN deleting 'session' and deleting 'firebase_id'
    class _CrashAfterFirstDelete(FaultyVault):
        def __init__(self) -> None:
            super().__init__()
            self.crash_armed = False
        def delete_password(self, service: str, ref: str) -> None:
            if self.crash_armed and self._suffix(ref) == "firebase_id":
                raise _SimulatedCrash("killed between two deletes")
            super().delete_password(service, ref)

    vault2 = _CrashAfterFirstDelete()
    c2 = _make_client(tmp_path, vault2, ok_handler, profile_name="crash_del")
    _seed_gateway_session(c2)
    vault2.crash_armed = True
    with pytest.raises(_SimulatedCrash):
        c2.logout()
    vault2.crash_armed = False
    # session was deleted, firebase_id/refresh still remain -> reopened MUST stay fenced!
    reopened2 = _make_client(tmp_path, vault2, ok_handler, profile_name="crash_del")
    assert reopened2._creds.get_token() is None
    assert reopened2._creds.get_firebase_tokens() == {"id_token": None, "refresh_token": None, "expires_at": 0.0}
    assert reopened2.status()["state_kind"] == "logout_incomplete"
    assert reopened2.complete_pending_cleanup()["cleanup_complete"] is True
    assert vault2.raw_keys_for(c2._creds._prefix) == {}


def test_m12c_two_instances_same_profile_and_noop_cleanup_on_healthy_session(tmp_path: Path):
    """Two instances of same (profile, service) coordinate; slow logout NEVER wipes a newer login; cleanup is noop on healthy session."""
    vault = FaultyVault()
    entered_logout = threading.Event()
    release_logout = threading.Event()
    logout_calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal logout_calls
        if req.url.path == "/auth/logout":
            logout_calls += 1
            if logout_calls == 1:
                entered_logout.set()
                release_logout.wait(timeout=5.0)
            return httpx.Response(200, json={"status": "logged_out"})
        if req.url.host == "identitytoolkit.googleapis.com":
            return httpx.Response(200, json={"idToken": "fb-B", "refreshToken": "ref-B", "expiresIn": "3600"})
        if req.url.path == "/auth/firebase/session":
            return httpx.Response(200, json={
                "session_token": "cat-B",
                "session": _session_payload("bruno", team_id="22222222-2222-4222-8222-222222222222"),
            })
        return httpx.Response(404)

    inst1 = _make_client(tmp_path, vault, handler, profile_name="two_inst")
    inst2 = _make_client(tmp_path, vault, handler, profile_name="two_inst")
    _seed_gateway_session(inst1, cat="cat-A", fb_id="fb-A", fb_ref="ref-A")

    res_box: dict[str, Any] = {}
    t1 = threading.Thread(target=lambda: res_box.__setitem__("inst1_logout", inst1.logout()))
    t1.start()
    assert entered_logout.wait(timeout=5.0)

    # While inst1 waits on remote /auth/logout, inst2 immediately sees logout_incomplete
    assert inst2._creds.get_token() is None
    assert inst2.status()["state_kind"] == "logout_incomplete"

    # inst2 completes cleanup and voluntarily signs in Account B
    assert inst2.complete_pending_cleanup()["cleanup_complete"] is True
    assert inst2.login_firebase(email="bruno@example.test", password="pw", service_url=GW_URL)["authenticated"] is True

    # Now inst1's slow /auth/logout returns -> MUST NOT wipe Account B!
    release_logout.set()
    t1.join(timeout=5.0)
    assert res_box["inst1_logout"].get("superseded") is True
    assert inst2._creds.get_token() == "cat-B"
    assert inst2._creds.get_firebase_tokens()["id_token"] == "fb-B"

    # Repeated/late complete_pending_cleanup() on healthy Account B MUST be a safe no-op!
    calls_before = logout_calls
    noop = inst2.complete_pending_cleanup()
    assert noop["noop"] is True
    assert noop["authenticated"] is True
    assert noop["local_closed"] is False
    assert noop["state_kind"] == "connected"
    assert logout_calls == calls_before
    assert inst2._creds.get_token() == "cat-B"


def test_m12c_legacy_shared_file_valid_and_corrupt_isolate_neighbor_service(tmp_path: Path):
    """Mission 12C defect 2: cleaning A with valid or corrupt legacy 12B shared file MUST NEVER unblock B."""
    vault = FaultyVault()
    ok = lambda req: httpx.Response(200, json={"status": "logged_out"})

    def svc(name: str) -> SharedCatalogClient:
        return _make_client(tmp_path, vault, ok, service_url=f"https://{name}.example.test", profile_name="legacy_iso")

    a, b = svc("a"), svc("b")
    _seed_gateway_session(a, cat="cat-A", fb_id="id-A", fb_ref="ref-A")
    _seed_gateway_session(b, cat="cat-B", fb_id="id-B", fb_ref="ref-B")

    # 1. Valid legacy 12B shared file containing BOTH A and B fences
    legacy_path = tmp_path / "legacy_iso" / "data" / "shared_catalog_auth_state.json"
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_path.write_text(json.dumps({
        "version": 1,
        "scopes": {
            a._creds._prefix: {"cleanup_pending": True, "reason": "logout_incomplete", "remote_revocation": "uncertain", "remaining_ref_kinds": ["session"]},
            b._creds._prefix: {"cleanup_pending": True, "reason": "logout_incomplete", "remote_revocation": "uncertain", "remaining_ref_kinds": ["session"]},
        },
    }), encoding="utf-8")
    assert a._creds.get_token() is None and b._creds.get_token() is None
    assert a.complete_pending_cleanup()["cleanup_complete"] is True
    # B's legacy fence MUST still be preserved!
    assert svc("b")._creds.get_token() is None
    assert legacy_path.is_file()
    assert b.complete_pending_cleanup()["cleanup_complete"] is True
    assert not legacy_path.exists()

    # 2. Exact Codex defect 2: B fenced with locked vault, then legacy shared file corrupted -> cleaning A MUST NOT unblock B!
    _seed_gateway_session(a, cat="cat-A2", fb_id="id-A2", fb_ref="ref-A2")
    _seed_gateway_session(b, cat="cat-B2", fb_id="id-B2", fb_ref="ref-B2")
    vault.block_all_set = vault.block_all_delete = True
    assert b.logout()["cleanup_pending"] is True
    vault.block_all_set = vault.block_all_delete = False
    assert svc("b")._creds.get_token() is None  # b_before_corruption == False
    legacy_path.write_text("{bad", encoding="utf-8")
    assert svc("b")._creds.get_token() is None  # b_when_corrupt == False
    assert a.complete_pending_cleanup()["cleanup_complete"] is True
    # Corrupt legacy file is NOT deleted by A, and B stays fenced!
    assert legacy_path.is_file()
    assert svc("b")._creds.get_token() is None  # b_after_cleanup_a == False
    # Cleaning B explicitly completes B's cleanup without touching A
    assert b.complete_pending_cleanup()["cleanup_complete"] is True
    assert vault.raw_keys_for(b._creds._prefix) == {}


def test_m12c_concurrent_two_services_and_corrupt_per_service_file(tmp_path: Path):
    """Two concurrent services on same profile never lose each other's fence; corrupting A's file leaves B healthy."""
    vault = FaultyVault()
    ok = lambda req: httpx.Response(200, json={"status": "logged_out"})
    a = _make_client(tmp_path, vault, ok, service_url="https://svc-a.example.test", profile_name="conc_svc")
    b = _make_client(tmp_path, vault, ok, service_url="https://svc-b.example.test", profile_name="conc_svc")
    _seed_gateway_session(a, cat="cat-A", fb_id="id-A", fb_ref="ref-A")
    _seed_gateway_session(b, cat="cat-B", fb_id="id-B", fb_ref="ref-B")

    # Separate state files per service
    assert a._creds._state_path != b._creds._state_path

    # Corrupting A's per-service file blocks ONLY A; B remains usable!
    a._creds._state_path.parent.mkdir(parents=True, exist_ok=True)
    a._creds._state_path.write_text("{corrupt-a", encoding="utf-8")
    assert a._creds.get_token() is None
    assert a.status()["state_kind"] == "logout_incomplete"
    assert b._creds.get_token() == "cat-B"

    # Concurrent logouts with locked vault preserve both fences independently
    a._creds._state_path.unlink()
    _seed_gateway_session(a, cat="cat-A2", fb_id="id-A2", fb_ref="ref-A2")
    vault.block_all_set = vault.block_all_delete = True
    barrier = threading.Barrier(2)
    def run_out(client: SharedCatalogClient) -> None:
        barrier.wait(timeout=5.0)
        client.logout()
    ta = threading.Thread(target=run_out, args=(a,))
    tb = threading.Thread(target=run_out, args=(b,))
    ta.start()
    tb.start()
    ta.join(timeout=5.0)
    tb.join(timeout=5.0)
    vault.block_all_set = vault.block_all_delete = False
    assert a._creds._state_path.is_file() and b._creds._state_path.is_file()
    assert a._creds.get_token() is None and b._creds.get_token() is None
    assert a.complete_pending_cleanup()["cleanup_complete"] is True
    assert b._creds.get_token() is None
    assert b.complete_pending_cleanup()["cleanup_complete"] is True
    assert vault.raw_keys_for(a._creds._prefix) == {}
    assert vault.raw_keys_for(b._creds._prefix) == {}
