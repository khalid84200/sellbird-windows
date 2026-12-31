"""Local dashboard API routes bridging Sellbird Windows to the optional Shared Catalog Service (Lot 1C).

Security & isolation:
- Protected by `sellbird.dashboard_auth.DashboardGuard` (loopback Host, same-origin Origin/Sec-Fetch-Site,
  Bearer `dashboard-token`, `Cache-Control: no-store`).
- Restricted strictly to the dashboard owner (`_yours_alone(request)` -> principal == 'user'); never on
  the coding-agent allowlist and never reachable by an agent pane.
- Session tokens for the shared catalog live exclusively in Python (`CatalogCredentialStore` / `SecretStore`)
  and are NEVER returned to the browser/WebView or written to SQLite.
- Disabled by default (`SharedCatalogConfig.disabled()`), making ZERO remote network calls until explicitly
  configured for a profile or test recipe.
- Exposes ZERO file export or download routes for shared catalog results.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response

from sellbird.catalog_collectors import sanitize_public_criteria
from sellbird.catalog_provenance import (
    export_team_original_restitution_csv,
    save_catalog_company_to_crm,
    save_catalog_person_to_crm,
)
from sellbird.import_parser import (
    MAX_UPLOAD_BYTES,
    TARGET_FIELDS,
    apply_mapping_to_rows,
    generate_blank_csv_template,
    generate_blank_xlsx_template,
    parse_import_file,
)
from sellbird.secrets import SecretStore
from sellbird.selection_handoff import SELECTION_HANDOFF_STORE, SelectionHandoffError
from sellbird.shared_catalog import (
    OFFICIAL_LODEGE_CATALOG_URL,
    SharedCatalogClient,
    SharedCatalogConfig,
    SharedCatalogError,
    SharedCatalogTransportError,
    SharedCatalogValidationError,
    activate_official_lodege_config,
    resolve_official_lodege_profile,
    save_admin_catalog_config,
    suggest_local_roles,
    validate_trial_criteria,
)
from sellbird.sqlite_transition import (
    cancel_sqlite_transition,
    commit_sqlite_transition,
    create_or_preview_sqlite_transition,
    rollback_sqlite_transition,
)
from sellbird.state import StateManager
from sellbird.workspace_home import current_home

router = APIRouter()

_CLIENTS_LOCK = threading.Lock()
_CLIENTS: dict[tuple[str, bool, str, int, str, bool], SharedCatalogClient] = {}


def _ok(data: dict[str, Any]) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


def _parse_int(value: Any, name: str, *, default: int | None = None, minimum: int = 1) -> int | None:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise SharedCatalogValidationError(f"{name} must be an integer.", code="validation_error")
    if value < minimum:
        raise SharedCatalogValidationError(f"{name} must be >= {minimum}.", code="validation_error")
    return value


def _refuse(message: str, code: int = 400, *, error_code: str = "shared_catalog_error") -> JSONResponse:
    return JSONResponse(
        {"success": False, "error": error_code, "message": message},
        status_code=code,
        headers={"Cache-Control": "no-store"},
    )


def _yours_alone(request: Request) -> JSONResponse | None:
    if getattr(request.state, "principal", "") != "user":
        return _refuse(
            "Only you can access the shared catalog from your own dashboard session.",
            403,
            error_code="owner_required",
        )
    return None


def _resolve_distribution_dir(request: Request) -> Path | None:
    dist_dir = getattr(request.app.state, "shared_catalog_distribution_dir", None)
    return Path(dist_dir) if dist_dir is not None else None


def _profile_flags(request: Request, cfg: SharedCatalogConfig) -> dict[str, Any]:
    dist_dir = _resolve_distribution_dir(request)
    official = resolve_official_lodege_profile(distribution_dir=dist_dir)
    is_custom = bool(cfg.enabled and cfg.service_url and cfg.service_url != OFFICIAL_LODEGE_CATALOG_URL)
    google_cid = cfg.google_oauth_client_id or ("" if is_custom else str(official.get("google_oauth_client_id") or ""))
    has_firebase = bool(cfg.firebase_web_key or (not is_custom and cfg.config_source != "env" and official["available"]))
    return {
        "official_profile_url": OFFICIAL_LODEGE_CATALOG_URL,
        "official_profile_available": bool(official["available"]),
        "is_official_profile": bool(
            cfg.enabled and cfg.service_url == OFFICIAL_LODEGE_CATALOG_URL and cfg.gateway_auth
        ),
        "has_custom_config": is_custom,
        "signup_available": has_firebase,
        "google_auth_available": bool(google_cid and has_firebase),
    }


def _resolve_config(request: Request) -> SharedCatalogConfig:
    explicit = getattr(request.app.state, "shared_catalog_config", None)
    if isinstance(explicit, SharedCatalogConfig):
        return explicit
    home = _resolve_home(request)
    return SharedCatalogConfig.resolve(profile_root=home.root, distribution_dir=_resolve_distribution_dir(request))


def _clear_cached_clients_for(home_root: Path) -> None:
    resolved = str(home_root.resolve())
    with _CLIENTS_LOCK:
        for k in [key for key in _CLIENTS if key[0] == resolved]:
            cli = _CLIENTS.pop(k)
            cli.clear_search_context()
            if cli._scope_key:
                SELECTION_HANDOFF_STORE.purge_scope(cli._scope_key)


def _resolve_home(request: Request):
    explicit = getattr(request.app.state, "home", None)
    return explicit if explicit is not None else current_home()


def _get_client(request: Request) -> SharedCatalogClient:
    home = _resolve_home(request)
    cfg = _resolve_config(request)
    # Explicit per-app client override (useful for isolated tests or custom transport)
    app_client = getattr(request.app.state, "shared_catalog_client", None)
    if isinstance(app_client, SharedCatalogClient):
        return app_client

    backend_id = id(home.secret_backend) if home.secret_backend is not None else 0
    cache_key = (str(home.root.resolve()), cfg.enabled, cfg.service_url, backend_id, cfg.firebase_web_key, cfg.gateway_auth)
    with _CLIENTS_LOCK:
        client = _CLIENTS.get(cache_key)
        if client is None:
            store = SecretStore(backend=home.secret_backend) if home.secret_backend is not None else None
            client = SharedCatalogClient(cfg, profile_root=home.root, store=store)
            _CLIENTS[cache_key] = client
        return client


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error_response(exc: SharedCatalogError) -> JSONResponse:
    payload: dict[str, Any] = {"success": False, "error": exc.code, "message": str(exc)}
    idem_key = getattr(exc, "idempotency_key", None)
    exp_team = getattr(exc, "expected_team_id", None)
    if idem_key:
        payload["idempotency_key"] = idem_key
    if exp_team:
        payload["expected_team_id"] = exp_team
    return JSONResponse(payload, status_code=exc.status_code, headers={"Cache-Control": "no-store"})


@router.get("/api/shared-catalog/status")
async def shared_catalog_status(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        status = await asyncio.to_thread(client.status)
        if client.config.firebase_web_key:
            status["auth_mode"] = "firebase"
            status["gateway_auth"] = bool(client.config.gateway_auth)
        status.update(_profile_flags(request, client.config))
        return _ok(status)
    except SharedCatalogTransportError as exc:
        payload = {
            "success": False,
            "enabled": True,
            "authenticated": False,
            "state_kind": "service_down",
            "error": "service_down",
            "service_url": client.service_url,
            "message": str(exc),
        }
        payload.update(_profile_flags(request, client.config))
        return JSONResponse(
            payload,
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/config")
async def shared_catalog_get_config(request: Request):
    """Return distribution/admin service URL status (never secrets or tokens)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    cfg = _resolve_config(request)
    payload = {
        "enabled": bool(cfg.enabled),
        "service_url": cfg.service_url if cfg.enabled else "",
        "config_source": cfg.config_source,
    }
    payload.update(_profile_flags(request, cfg))
    return _ok(payload)


@router.post("/api/shared-catalog/config/official")
async def shared_catalog_activate_official_config(request: Request):
    """Explicitly activate the official Lodége Gateway profile (zero secrets returned or persisted)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    home = _resolve_home(request)
    dist_dir = _resolve_distribution_dir(request)
    try:
        current = _resolve_config(request)
        if current.config_source == "env" or (current.enabled and current.service_url != OFFICIAL_LODEGE_CATALOG_URL):
            raise SharedCatalogValidationError(
                "Un autre serveur est configuré. Vérifiez la destination dans Configuration.",
                code="catalog_config_conflict",
            )
        cfg = activate_official_lodege_config(home.root, distribution_dir=dist_dir)
    except SharedCatalogError as exc:
        return _error_response(exc)
    if hasattr(request.app.state, "shared_catalog_config"):
        request.app.state.shared_catalog_config = cfg
    if hasattr(request.app.state, "shared_catalog_client"):
        request.app.state.shared_catalog_client = None
    _clear_cached_clients_for(home.root)
    return _ok(
        {
            "enabled": True,
            "service_url": cfg.service_url,
            "config_source": cfg.config_source,
            "auth_mode": "firebase",
            "gateway_auth": True,
            "is_official_profile": True,
            "authenticated": False,
            **_profile_flags(request, cfg),
        }
    )


@router.post("/api/shared-catalog/config")
async def shared_catalog_save_config(request: Request):
    """Configure the Shared Catalog service URL cleanly from Settings without editing technical files."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    enabled = bool(body.get("enabled", False))
    service_url = str(body.get("service_url") or "").strip()
    home = _resolve_home(request)
    try:
        cfg = save_admin_catalog_config(home.root, enabled=enabled, service_url=service_url)
    except SharedCatalogError as exc:
        return _error_response(exc)
    if hasattr(request.app.state, "shared_catalog_config"):
        request.app.state.shared_catalog_config = cfg
    if hasattr(request.app.state, "shared_catalog_client"):
        request.app.state.shared_catalog_client = None
    _clear_cached_clients_for(home.root)
    return _ok(
        {
            "enabled": cfg.enabled,
            "service_url": cfg.service_url,
            "config_source": cfg.config_source,
        }
    )


def _maybe_auto_activate_official(request: Request) -> SharedCatalogClient:
    """Activate official Lodége profile if unconfigured and available, never overwriting custom servers."""
    home = _resolve_home(request)
    dist_dir = _resolve_distribution_dir(request)
    cfg = _resolve_config(request)
    app_client = getattr(request.app.state, "shared_catalog_client", None)
    if not cfg.enabled and not isinstance(app_client, SharedCatalogClient) and cfg.config_source != "env":
        official = resolve_official_lodege_profile(distribution_dir=dist_dir)
        if official["available"]:
            cfg = activate_official_lodege_config(home.root, distribution_dir=dist_dir)
            if hasattr(request.app.state, "shared_catalog_config"):
                request.app.state.shared_catalog_config = cfg
            if hasattr(request.app.state, "shared_catalog_client"):
                request.app.state.shared_catalog_client = None
            _clear_cached_clients_for(home.root)
    return _get_client(request)


@router.post("/api/shared-catalog/login/firebase")
async def shared_catalog_login_firebase(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    if set(body) != {"email", "password", "service_url"}:
        return _refuse("Identifiants requis.", error_code="invalid_credentials")
    try:
        client = _maybe_auto_activate_official(request)
        if not body.get("service_url"):
            body["service_url"] = client.service_url
        return _ok(await asyncio.to_thread(client.login_firebase, **body))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/account/signup")
async def shared_catalog_account_signup(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    if not {"email", "password"} <= set(body):
        return _refuse("Adresse e-mail et mot de passe requis.", error_code="invalid_credentials")
    try:
        client = _maybe_auto_activate_official(request)
        svc_url = str(body.get("service_url") or client.service_url).strip()
        return _ok(await asyncio.to_thread(
            client.signup_firebase,
            email=str(body.get("email") or ""),
            password=str(body.get("password") or ""),
            service_url=svc_url,
        ))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/account/resend-verification")
async def shared_catalog_account_resend_verification(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    svc_url = str(body.get("service_url") or client.service_url).strip()
    try:
        return _ok(await asyncio.to_thread(
            client.resend_firebase_verification,
            email=str(body.get("email") or ""),
            service_url=svc_url,
        ))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/account/verify-and-connect")
async def shared_catalog_account_verify_and_connect(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    svc_url = str(body.get("service_url") or client.service_url).strip()
    try:
        return _ok(await asyncio.to_thread(
            client.complete_firebase_verification,
            email=str(body.get("email") or ""),
            service_url=svc_url,
        ))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/login/google/start")
async def shared_catalog_google_login_start(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    open_browser = bool(body.get("open_browser", True))
    try:
        client = _maybe_auto_activate_official(request)
        return _ok(await asyncio.to_thread(client.start_google_browser_login, open_browser=open_browser))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/login/google/callback")
async def shared_catalog_google_login_callback(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    code = str(body.get("code") or "").strip()
    state = str(body.get("state") or "").strip()
    redirect_uri = str(body.get("redirect_uri") or "").strip()
    if not code or not state or not redirect_uri:
        return _refuse("code, state, and redirect_uri are required.", 400, error_code="validation_error")
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(
            client.complete_google_login,
            code=code,
            state=state,
            redirect_uri=redirect_uri,
        ))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/login/start")
async def shared_catalog_login_start(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    redirect_uri = str(body.get("redirect_uri") or "").strip()
    if not redirect_uri:
        return _refuse("redirect_uri is required.", 400, error_code="validation_error")
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.start_login, redirect_uri=redirect_uri))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/login/callback")
async def shared_catalog_login_callback(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    code = str(body.get("code") or "").strip()
    state = str(body.get("state") or "").strip()
    redirect_uri = str(body.get("redirect_uri") or "").strip()
    if not code or not state or not redirect_uri:
        return _refuse("code, state, and redirect_uri are required.", 400, error_code="validation_error")
    client = _get_client(request)
    try:
        return _ok(
            await asyncio.to_thread(
                client.complete_login,
                code=code,
                state=state,
                redirect_uri=redirect_uri,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/team")
async def shared_catalog_select_team(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    team_id = str(body.get("team_id") or "").strip()
    if not team_id:
        return _refuse("team_id is required.", 400, error_code="validation_error")
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.select_team, team_id))
    except SharedCatalogError as exc:
        return _error_response(exc)


def _logout_or_cleanup_response(res: dict[str, Any]) -> JSONResponse:
    incomplete = bool(res.get("cleanup_pending") or not res.get("persistence_ok", True))
    payload = dict(res)
    if incomplete:
        payload["success"] = False
        payload["error"] = "logout_incomplete"
        if not payload.get("persistence_ok", True):
            payload["message"] = (
                "La session est bloquée en mémoire, mais l’état de déconnexion n’a pas pu être enregistré "
                "sur le disque ni entièrement supprimé du coffre Windows."
            )
        else:
            payload["message"] = (
                "Déconnexion locale partielle : certaines références du coffre Windows n’ont pas encore pu être "
                "supprimées. La reprise silencieuse est bloquée. Terminez le nettoyage après déverrouillage."
            )
        return JSONResponse(payload, status_code=503, headers={"Cache-Control": "no-store"})
    payload["success"] = True
    return _ok(payload)


@router.post("/api/shared-catalog/logout")
async def shared_catalog_logout(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        res = await asyncio.to_thread(client.logout)
        return _logout_or_cleanup_response(res)
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/cleanup")
async def shared_catalog_cleanup(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        res = await asyncio.to_thread(client.complete_pending_cleanup)
        return _logout_or_cleanup_response(res)
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/clear-search")
async def shared_catalog_clear_search(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    return _ok(client.clear_search_context())


@router.post("/api/shared-catalog/selection/prepare")
async def shared_catalog_selection_prepare(request: Request):
    """Store an opaque temporary snapshot of selected person cards (zero PII returned)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    action = str(body.get("action") or "create_campaign").strip()
    refs = body.get("refs")
    if not isinstance(refs, list):
        return _refuse("refs must be a list.", 400, error_code="empty_selection")
    filters = body.get("filters") if isinstance(body.get("filters"), dict) else {}
    fallback_items = body.get("items") if isinstance(body.get("items"), list) else None
    client = _get_client(request)
    try:
        res = await asyncio.to_thread(
            client.prepare_selection_handoff,
            action=action,
            refs=[str(r) for r in refs],
            filters=filters,
            fallback_items=fallback_items,
        )
        return _ok(res)
    except SelectionHandoffError as exc:
        return _refuse(str(exc), exc.status_code, error_code=exc.code)
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/selection/{handoff_id}")
async def shared_catalog_selection_peek(handoff_id: str, request: Request):
    """Return non-PII status of a temporary selection handoff."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    return _ok(client.peek_selection_handoff(handoff_id))


@router.post("/api/shared-catalog/selection/{handoff_id}/consume")
async def shared_catalog_selection_consume(handoff_id: str, request: Request):
    """Consume a temporary selection handoff strictly once after auth confirmation."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        res = await asyncio.to_thread(client.consume_selection_handoff, handoff_id)
        if res.get("action") == "add_to_list" and res.get("missing_server_ids"):
            res["server_contract_missing"] = True
            res["missing_fields"] = ["person_id"]
            res["notice"] = (
                "Ces fiches issues de l’aperçu découverte ne peuvent pas encore être ajoutées directement "
                "à une liste d’équipe. Vous pouvez toutefois créer une campagne dès maintenant ou enregistrer "
                "ces contacts dans votre carnet privé."
            )
        return _ok(res)
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.delete("/api/shared-catalog/selection/{handoff_id}")
async def shared_catalog_selection_cancel(handoff_id: str, request: Request):
    """Cancel a pending selection handoff."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    return _ok(client.cancel_selection_handoff(handoff_id))


@router.post("/api/shared-catalog/contributions/prepare")
async def shared_catalog_prepare_contribution(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    expected_team_id = body.get("expected_team_id")
    client = _get_client(request)
    try:
        return _ok(
            await asyncio.to_thread(
                client.prepare_contribution,
                expected_team_id=str(expected_team_id) if expected_team_id else None,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/contributions")
async def shared_catalog_contribute(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    expected_team_id = body.get("expected_team_id")
    idempotency_key = body.get("idempotency_key")
    client = _get_client(request)
    try:
        return _ok(
            await asyncio.to_thread(
                client.contribute,
                body,
                idempotency_key=str(idempotency_key) if idempotency_key else None,
                expected_team_id=str(expected_team_id) if expected_team_id else None,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/trial/search")
async def shared_catalog_trial_search(request: Request):
    """Strict anonymous visitor search on POST /trial/search (auto-activates official profile on first real search)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    try:
        clean_criteria = validate_trial_criteria(body)
    except SharedCatalogError as exc:
        return _error_response(exc)

    home = _resolve_home(request)
    dist_dir = _resolve_distribution_dir(request)
    cfg = _resolve_config(request)
    app_client = getattr(request.app.state, "shared_catalog_client", None)
    if not cfg.enabled and not isinstance(app_client, SharedCatalogClient):
        official = resolve_official_lodege_profile(distribution_dir=dist_dir)
        if cfg.config_source == "env":
            return _refuse(
                "Le catalogue Lodége est désactivé par votre configuration locale.",
                404,
                error_code="official_profile_not_packaged",
            )
        if not official["available"]:
            return _refuse(
                "La recherche Lodége n’est pas encore activée dans cette version. Consultez Mes contacts ou importez un fichier.",
                404,
                error_code="official_profile_not_packaged",
            )
        try:
            cfg = activate_official_lodege_config(home.root, distribution_dir=dist_dir)
        except SharedCatalogError as exc:
            return _error_response(exc)
        if hasattr(request.app.state, "shared_catalog_config"):
            request.app.state.shared_catalog_config = cfg
        if hasattr(request.app.state, "shared_catalog_client"):
            request.app.state.shared_catalog_client = None
        _clear_cached_clients_for(home.root)

    client = _get_client(request)
    try:
        result = await asyncio.to_thread(client.trial_search, clean_criteria)
        return _ok(result)
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/search/decision-makers")
async def shared_catalog_search_decision_makers(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    search_id = body.pop("search_id", None)
    raw_page = body.pop("page", 1)
    raw_epoch = body.pop("context_epoch", None)
    client = _get_client(request)
    try:
        page = _parse_int(raw_page, "page", default=1, minimum=1)
        client_epoch = _parse_int(raw_epoch, "context_epoch", default=None, minimum=1)
        return _ok(
            await asyncio.to_thread(
                client.search_decision_makers,
                body,
                search_id=str(search_id) if search_id else None,
                page=page or 1,
                client_epoch=client_epoch,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/search/companies")
async def shared_catalog_search_companies(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    search_id = body.pop("search_id", None)
    raw_page = body.pop("page", 1)
    raw_epoch = body.pop("context_epoch", None)
    client = _get_client(request)
    try:
        page = _parse_int(raw_page, "page", default=1, minimum=1)
        client_epoch = _parse_int(raw_epoch, "context_epoch", default=None, minimum=1)
        return _ok(
            await asyncio.to_thread(
                client.search_companies,
                body,
                search_id=str(search_id) if search_id else None,
                page=page or 1,
                client_epoch=client_epoch,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/suggestions/roles")
async def shared_catalog_role_suggestions(request: Request, prefix: str = Query(default="", max_length=120)):
    """Pure local prefix suggestions — zero remote requests, zero contact data."""
    refused = _yours_alone(request)
    if refused:
        return refused
    home = _resolve_home(request)
    local_dir_path = Path(home.data_dir) / "annuaire.sqlite3"
    titles = await asyncio.to_thread(suggest_local_roles, prefix, local_directory_path=local_dir_path)
    return _ok({"prefix": prefix, "titles": titles})


@router.get("/api/shared-catalog/overview")
async def shared_catalog_overview(request: Request):
    """Aggregated counters only — zero contact cards loaded before an explicit search."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.get_overview))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/login/browser")
async def shared_catalog_login_browser(request: Request):
    """Start loopback OIDC+PKCE S256 login flow via the system browser."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    open_browser = bool(body.get("open_browser", True))
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.start_browser_login, open_browser=open_browser))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/connectors")
async def shared_catalog_list_connectors(request: Request):
    """List server-side external connectors with live availability and capability limits."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.list_connectors))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/operations/pending")
async def shared_catalog_pending_operations(request: Request):
    """Verify the live session before showing the current account's pending work."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        status = await asyncio.to_thread(client.status)
        if not status.get("authenticated"):
            return _ok({"items": [], "has_unowned_legacy_entries": False})
        return _ok(
            {
                "items": client.list_persisted_operations(active_team_only=True),
                "has_unowned_legacy_entries": client.has_unowned_legacy_operations(),
            }
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/operations/reconcile")
async def shared_catalog_reconcile_operations(request: Request):
    """Reconcile pending/errored operations for the active account/team/server/profile without key injection."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        status = await asyncio.to_thread(client.status)
        if not status.get("authenticated"):
            return _ok({"items": [], "has_unowned_legacy_entries": False})
        return _ok(await asyncio.to_thread(client.reconcile_persisted_operations))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/collections/run")
async def shared_catalog_run_collection(request: Request):
    """Targeted internal search FIRST; if an external source is chosen, send ONLY the intention to the server."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    directory_kind = str(body.get("directory_kind") or "decision_makers").strip()
    if directory_kind not in ("decision_makers", "companies"):
        return _refuse("directory_kind must be 'decision_makers' or 'companies'.", 400, error_code="validation_error")
    source_mode = str(body.get("source_mode") or "internal").strip()
    if not source_mode or len(source_mode) > 100:
        return _refuse("source_mode est invalide.", 400, error_code="validation_error")
    criteria = body.get("criteria") if isinstance(body.get("criteria"), dict) else {}
    public_criteria = sanitize_public_criteria(criteria)
    idempotency_key = body.get("idempotency_key")
    expected_team_id = body.get("expected_team_id")
    private_note = str(body.get("private_note") or "").strip() or None
    client_epoch = _parse_int(body.get("context_epoch"), "context_epoch", default=None, minimum=1)
    wait_sec_raw = body.get("wait_for_first_page_seconds", 3.0)
    try:
        wait_sec = max(0.0, min(float(wait_sec_raw), 15.0))
    except (TypeError, ValueError):
        wait_sec = 3.0
    client = _get_client(request)

    try:
        # 1. Targeted internal catalog search ALWAYS runs FIRST!
        if directory_kind == "decision_makers":
            internal_search = await asyncio.to_thread(
                client.search_decision_makers, criteria, page=1, client_epoch=client_epoch
            )
        else:
            internal_search = await asyncio.to_thread(
                client.search_companies, criteria, page=1, client_epoch=client_epoch
            )

        matching_companies_count = 0
        if (
            directory_kind == "decision_makers"
            and int(internal_search.get("total") or 0) == 0
            and not internal_search.get("stale")
            and any(public_criteria.get(k) for k in ("country", "city", "industry", "query"))
        ):
            try:
                comp_crit = {k: v for k, v in public_criteria.items() if k != "role"}
                comp_res = await asyncio.to_thread(
                    client.search_companies, comp_crit, page=1, client_epoch=client_epoch
                )
                matching_companies_count = int(comp_res.get("total") or 0)
            except SharedCatalogError:
                matching_companies_count = 0

        if source_mode == "internal" or internal_search.get("stale"):
            return _ok(
                {
                    "source_mode": source_mode,
                    "directory_kind": directory_kind,
                    "internal_initial_total": int(internal_search.get("total") or 0),
                    "matching_companies_count": matching_companies_count,
                    "collection": None,
                    "search": internal_search,
                }
            )

        # 2. Enforce paid-provider protection: free/auto mode NEVER picks a paid source,
        #    and any explicit paid connector requires explicit user cost confirmation.
        if source_mode not in ("internal", "auto") and not bool(body.get("confirm_paid", False)):
            conns = await asyncio.to_thread(client.list_connectors)
            for c in conns.get("items") or []:
                if str(c.get("code") or "") == source_mode and (
                    c.get("kind") == "paid_search" or c.get("requires_credits") or c.get("is_paid")
                ):
                    return JSONResponse(
                        {
                            "success": False,
                            "error": "paid_confirmation_required",
                            "source_code": source_mode,
                            "estimated_cost": str(c.get("cost_note") or c.get("limitation_note") or "Source payante"),
                            "message": (
                                f"La source payante « {c.get('name') or source_mode} » nécessite une confirmation "
                                "explicite de coût avant lancement."
                            ),
                        },
                        status_code=409,
                        headers={"Cache-Control": "no-store"},
                    )

        # 3. Submit ONLY the search intention to the server (server owns connectors, mutualization & pages!)
        collection_job = await asyncio.to_thread(
            client.start_autonomous_collection,
            source_code=source_mode,
            directory_kind=directory_kind,
            criteria=public_criteria,
            private_note=private_note,
            idempotency_key=str(idempotency_key) if idempotency_key else None,
            expected_team_id=str(expected_team_id) if expected_team_id else None,
            wait_for_first_page_seconds=wait_sec,
        )

        # 3. If the server avoided calling an external source (coverage sufficient or unavailable),
        #    reuse the internal search already executed above (zero extra read).
        if collection_job.get("decision") in ("skipped_sufficient", "unavailable"):
            search_res = internal_search
        elif directory_kind == "decision_makers":
            search_res = await asyncio.to_thread(
                client.search_decision_makers, criteria, page=1, client_epoch=client_epoch
            )
        else:
            search_res = await asyncio.to_thread(
                client.search_companies, criteria, page=1, client_epoch=client_epoch
            )

        if isinstance(collection_job, dict) and not collection_job.get("discovered_companies_count") and matching_companies_count:
            collection_job = {**collection_job, "discovered_companies_count": matching_companies_count}

        return _ok(
            {
                "source_mode": source_mode,
                "directory_kind": directory_kind,
                "internal_initial_total": int(internal_search.get("total") or 0),
                "matching_companies_count": matching_companies_count,
                "collection": collection_job,
                "search": search_res,
            }
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/collections")
async def shared_catalog_list_collections(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.list_collections))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/collections/{job_id}")
async def shared_catalog_get_collection(job_id: str, request: Request):
    """Read-only progress & counters poll for a server-owned collection job."""
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.get_collection_job, job_id))
    except SharedCatalogError as exc:
        return _error_response(exc)


def _decode_uploaded_bytes(body: dict[str, Any]) -> tuple[str, bytes]:
    import base64

    file_name = str(body.get("file_name") or "").strip()
    if not file_name or len(file_name) > 255:
        raise ValueError("Nom de fichier invalide.")
    content_b64 = body.get("content_base64")
    if isinstance(content_b64, str) and content_b64.strip():
        try:
            raw = base64.b64decode(content_b64, validate=True)
        except Exception as exc:
            raise ValueError("Contenu base64 invalide.") from exc
    elif isinstance(body.get("text"), str):
        raw = body["text"].encode("utf-8")
    else:
        raise ValueError("Aucun contenu de fichier fourni.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Fichier trop volumineux (10 Mo maximum).")
    return Path(file_name).name, raw


@router.post("/api/shared-catalog/imports/parse")
async def shared_catalog_import_parse(request: Request):
    """Step 1 & 2: parse CSV/XLSX/TXT in memory (zero DB writes, zero temp files left behind)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    try:
        file_name, raw = _decode_uploaded_bytes(body)
        sheet_name = str(body.get("sheet_name") or "").strip() or None
        delimiter = str(body.get("delimiter") or "") or None
        header_row = _parse_int(body.get("header_row"), "header_row", default=None, minimum=1)
        parsed = await asyncio.to_thread(
            parse_import_file,
            file_name=file_name,
            raw_bytes=raw,
            sheet_name=sheet_name,
            delimiter=delimiter,
            header_row=header_row,
        )
        return _ok(
            {
                "file_name": parsed.file_name,
                "file_format": parsed.file_format,
                "sheets": parsed.sheets,
                "selected_sheet": parsed.selected_sheet,
                "delimiter": parsed.delimiter,
                "header_row": parsed.header_row,
                "headers": parsed.headers,
                "raw_preview_rows": parsed.raw_preview_rows,
                "sample_records": parsed.sample_records,
                # Local UI only. Keep row numbers from the same parser used for commit.
                **({"review_rows": [[n, [record[h] for h in parsed.headers]]
                                    for n, record in parsed.all_rows]}
                   if body.get("include_review_rows") is True else {}),
                "total_data_rows": parsed.total_data_rows,
                "detected_preset": parsed.detected_preset,
                "recommended_source_code": parsed.recommended_source_code,
                "suggested_mapping": parsed.suggested_mapping,
                "target_fields": [{"key": k, "label": lbl, "scope": sc} for k, lbl, sc in TARGET_FIELDS],
            }
        )
    except (ValueError, SharedCatalogError) as exc:
        if isinstance(exc, SharedCatalogError):
            return _error_response(exc)
        return _refuse(str(exc), 400, error_code="parse_error")


def _extract_import_rows_from_body(body: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    """Accept either pre-structured `rows` (e.g. error-row re-import) or raw file + mapping."""
    if isinstance(body.get("rows"), list):
        file_name = Path(str(body.get("file_name") or "correction.csv")).name
        file_format = str(body.get("file_format") or "csv")
        return file_name, file_format, list(body["rows"])
    file_name, raw = _decode_uploaded_bytes(body)
    sheet_name = str(body.get("sheet_name") or "").strip() or None
    delimiter = str(body.get("delimiter") or "") or None
    header_row = _parse_int(body.get("header_row"), "header_row", default=None, minimum=1)
    parsed = parse_import_file(
        file_name=file_name,
        raw_bytes=raw,
        sheet_name=sheet_name,
        delimiter=delimiter,
        header_row=header_row,
    )
    mapping = body.get("mapping") if isinstance(body.get("mapping"), dict) else parsed.suggested_mapping
    excluded = body.get("excluded_row_numbers", [])
    if (not isinstance(excluded, list) or len(excluded) > len(parsed.all_rows)
            or any(type(n) is not int for n in excluded)
            or not set(excluded).issubset({n for n, _ in parsed.all_rows})):
        raise ValueError("Sélection de lignes invalide. Relancez l’analyse du fichier.")
    rows = apply_mapping_to_rows(parsed, {str(k): str(v) for k, v in mapping.items()},
                                 excluded_row_numbers=set(excluded))
    if not rows:
        raise ValueError("Sélectionnez au moins une ligne à importer.")
    return parsed.file_name, parsed.file_format, rows


def _mapped_community_rows(rows):
    """Apply the normal file import safeguards to the advanced column mapper."""
    from sellbird import dashboard, directory, import_batch as batch
    db = Path(dashboard.DB_PATH)
    by_email, by_profile, by_company, prospects, suppressed = batch._read_local_state_readonly(
        db.with_name(directory.FILE), db
    )
    config, _ = dashboard._workbench_config_and_env()
    dnc = batch.live_do_not_contact(config) if config is not None else ()
    result = []
    for idx, row in enumerate(rows, 1):
        rec = dict(row)
        rec.update(
            name=row.get("full_name") or " ".join(filter(None, [row.get("first_name"), row.get("last_name")])).strip(),
            company=row.get("company_name"), city=row.get("work_city"), country=row.get("work_country"),
            company_country=row.get("hq_country"), email=batch._norm_email(row.get("email")),
            linkedin=batch.normalize_linkedin_person(row.get("linkedin")) or "",
        )
        rec["email_generic"] = batch.is_generic_email(rec["email"])
        for flag in ("unsubscribed", "bounced", "replied"):
            if str(row.get(flag) or "").strip().casefold() not in ("", "no", "non", "false", "0"):
                rec[flag] = "yes"
        status, _, allowed, _, _ = batch._compare_with_local(
            rec, cards_by_email=by_email, cards_by_profile=by_profile, cards_by_business=by_company,
            prospects_by_email=prospects, suppressions=suppressed, dnc_entries=dnc,
        )
        clean = batch.build_community_rows([{"record": rec, "local_status": status, "campaign_admissible": allowed}])
        if clean:
            result.append({**clean[0], "row_number": row.get("row_number", idx)})
    if not result:
        raise ValueError("Aucune fiche professionnelle admissible au partage. Vérifiez les colonnes du fichier.")
    return result


def _prepare_mapped_import(body):
    from sellbird.import_batch import COMMUNITY_SOURCE
    name, fmt, rows = _extract_import_rows_from_body(body)
    if body.get("destination_kind") == "companies":
        company_fields = {"row_number", "company_name", "domain", "website", "industry", "hq_country",
                          "registry_scheme", "registry_id", "work_country", "work_city"}
        return "companies." + fmt, fmt, [{k: v for k, v in row.items() if k in company_fields}
                                         for row in rows], COMMUNITY_SOURCE
    return "contacts." + fmt, fmt, _mapped_community_rows(rows), COMMUNITY_SOURCE


@router.post("/api/shared-catalog/imports/preview")
async def shared_catalog_import_preview(request: Request):
    """Step 3/4/5 preview — strictly read-only on server, ZERO DB writes."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    try:
        file_name, file_format, rows, source = await asyncio.to_thread(_prepare_mapped_import, body)
        payload = {
            "file_name": file_name,
            "file_format": file_format,
            "source_code": source,
            "destination_kind": str(body.get("destination_kind") or "mixed"),
            "duplicate_strategy": str(body.get("duplicate_strategy") or "fill_empty"),
            "list_name": str(body.get("list_name") or "").strip() or None,
            "rows": rows,
        }
        return _ok(await asyncio.to_thread(
            client.preview_import, payload,
            expected_team_id=body.get("expected_team_id"),
            context_epoch=_parse_int(body.get("context_epoch"), "context_epoch", default=None, minimum=1),
        ))
    except SharedCatalogError as exc:
        return _error_response(exc)
    except ValueError as exc:
        return _refuse(str(exc), 400, error_code="validation_error")


@router.post("/api/shared-catalog/imports/commit")
async def shared_catalog_import_commit(request: Request):
    """Step 5/6 commit — single confirmation per file with durable (idempotency_key, expected_team_id)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    try:
        file_name, file_format, rows, source = await asyncio.to_thread(_prepare_mapped_import, body)
        payload = {
            "file_name": file_name,
            "file_format": file_format,
            "source_code": source,
            "destination_kind": str(body.get("destination_kind") or "mixed"),
            "duplicate_strategy": str(body.get("duplicate_strategy") or "fill_empty"),
            "list_name": str(body.get("list_name") or "").strip() or None,
            "confirmed": bool(body.get("confirmed", False)),
            "rows": rows,
        }
        expected_preview_hash = str(body.get("expected_preview_hash") or "").strip() or None
        if expected_preview_hash:
            payload["expected_preview_hash"] = expected_preview_hash
        idempotency_key = body.get("idempotency_key")
        expected_team_id = body.get("expected_team_id")
        return _ok(
            await asyncio.to_thread(
                client.commit_import,
                payload,
                idempotency_key=str(idempotency_key) if idempotency_key else None,
                expected_team_id=str(expected_team_id) if expected_team_id else None,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)
    except ValueError as exc:
        return _refuse(str(exc), 400, error_code="validation_error")


@router.get("/api/shared-catalog/imports/batches")
async def shared_catalog_import_batches(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.list_import_batches))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/imports/batches/{batch_id}/cancel")
async def shared_catalog_cancel_import_batch(batch_id: str, request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        body = await _json_body(request)
        return _ok(await asyncio.to_thread(
            client.cancel_import_batch, batch_id, expected_team_id=body.get("expected_team_id")
        ))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/imports/templates")
async def shared_catalog_list_templates(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.list_mapping_templates))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/imports/templates")
async def shared_catalog_save_template(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.save_mapping_template, body))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.delete("/api/shared-catalog/imports/templates/{template_id}")
async def shared_catalog_delete_template(template_id: str, request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.delete_mapping_template, template_id))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/templates/blank.{ext}")
async def shared_catalog_blank_template(ext: str, request: Request, kind: str = Query(default="mixed")):
    """Blank import templates ONLY (header row only, zero contact data)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    safe_kind = kind if kind in ("mixed", "companies", "contacts") else "mixed"
    if ext == "csv":
        data = generate_blank_csv_template(safe_kind)
        return Response(
            data,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="modele-sellbird-{safe_kind}.csv"',
                "Cache-Control": "no-store",
            },
        )
    if ext == "xlsx":
        data = generate_blank_xlsx_template(safe_kind)
        return Response(
            data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="modele-sellbird-{safe_kind}.xlsx"',
                "Cache-Control": "no-store",
            },
        )
    return _refuse("Extension de modèle non prise en charge (csv ou xlsx).", 400, error_code="validation_error")


@router.get("/api/shared-catalog/lists")
async def shared_catalog_list_lists(
    request: Request,
    q: str = Query(default="", max_length=120),
    sort: str = Query(default="date_desc", max_length=24),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=100),
):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(
            await asyncio.to_thread(
                client.list_team_lists,
                query=q.strip() or None,
                sort=sort if sort in ("date_desc", "name_asc", "count_desc") else None,
                page=page,
                page_size=page_size,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/lists/{list_id}/items")
async def shared_catalog_get_list_items(
    list_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    entity_type: str = Query(default="", max_length=16),
):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(
            await asyncio.to_thread(
                client.get_team_list_items,
                list_id,
                page=page,
                page_size=page_size,
                entity_type=entity_type if entity_type in ("company", "person") else None,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/lists")
async def shared_catalog_create_list(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    name = str(body.get("name") or "").strip()
    if not name:
        return _refuse("Le nom de la liste est requis.", 400, error_code="validation_error")
    expected_team_id = str(body.get("expected_team_id") or "").strip()
    if not expected_team_id:
        return _refuse(
            "Équipe attendue obligatoire (expected_team_id). Actualisez les listes avant de réessayer.",
            400,
            error_code="expected_team_mismatch",
        )
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.create_team_list, name,
                                           expected_team_id=expected_team_id))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/lists/{list_id}/items")
async def shared_catalog_add_list_items(list_id: str, request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    entity_type = str(body.get("entity_type") or "").strip()
    entity_ids = body.get("entity_ids")
    if entity_type not in ("company", "person") or not isinstance(entity_ids, list) or not entity_ids:
        return _refuse("entity_type et entity_ids sont requis.", 400, error_code="validation_error")
    expected_team_id = str(body.get("expected_team_id") or "").strip()
    if not expected_team_id:
        return _refuse(
            "Équipe attendue obligatoire (expected_team_id). Actualisez les listes avant de réessayer.",
            400,
            error_code="expected_team_mismatch",
        )
    client = _get_client(request)
    try:
        return _ok(
            await asyncio.to_thread(
                client.add_items_to_team_list, list_id, entity_type, [str(x) for x in entity_ids],
                expected_team_id=expected_team_id,
            )
        )
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/conflicts")
async def shared_catalog_conflicts(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.list_conflicts))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/corrections")
async def shared_catalog_corrections(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.apply_correction, body))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/withdrawals")
async def shared_catalog_withdrawals(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.withdraw_entity, body))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/sites/analyze")
async def shared_catalog_sites_analyze(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.analyze_site, body))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/sites/summary")
async def shared_catalog_sites_summary(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.get_site_summary))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.get("/api/shared-catalog/entities/{entity_type}/{entity_id}/proofs")
async def shared_catalog_entity_proofs(entity_type: str, entity_id: str, request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    client = _get_client(request)
    try:
        return _ok(await asyncio.to_thread(client.get_entity_proofs, entity_type, entity_id))
    except SharedCatalogError as exc:
        return _error_response(exc)


@router.post("/api/shared-catalog/save-to-crm")
async def shared_catalog_save_to_crm(request: Request):
    """Save selected shared catalog company/decision-maker to local CRM preserving strict provenance."""
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    kind = str(body.get("kind") or "person").strip()
    items = body.get("items") if isinstance(body.get("items"), list) else ([body.get("card")] if isinstance(body.get("card"), dict) else [])
    if not items or len(items) > 100:
        return _refuse("Sélectionnez entre 1 et 100 fiches à ajouter aux contacts.", 400, error_code="validation_error")

    # Enforce server-side distinct-card volume quota BEFORE saving catalog cards into local CRM!
    client = _get_client(request)
    if client.enabled:
        card_refs: list[dict[str, str]] = []
        for card in items:
            if not isinstance(card, dict):
                continue
            if kind == "company":
                cid = str(card.get("company_id") or "").strip()
                if cid:
                    card_refs.append({"entity_type": "company", "entity_id": cid})
            else:
                pid = str(card.get("person_id") or "").strip()
                if pid:
                    card_refs.append({"entity_type": "person", "entity_id": pid})
        if card_refs:
            try:
                await asyncio.to_thread(client.authorize_cards, card_refs)
            except SharedCatalogError as exc:
                return _error_response(exc)

    from sellbird import dashboard as dash

    state = StateManager(db_path=str(dash.DB_PATH))
    saved = []
    for card in items:
        if not isinstance(card, dict):
            continue
        if kind == "company":
            saved.append(await save_catalog_company_to_crm(state, card))
        else:
            saved.append(await save_catalog_person_to_crm(state, card))
    return _ok({"saved_count": len(saved), "results": saved})


@router.get("/api/team-data/restitution.csv")
async def team_original_data_restitution(request: Request):
    """Distinct restitution strictly limited to team-original private data (zero catalog enrichments)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    from sellbird import dashboard as dash

    state = StateManager(db_path=str(dash.DB_PATH))
    local_dir_path = Path(dash.DB_PATH).with_name("annuaire.sqlite3")
    count, csv_text = await export_team_original_restitution_csv(state, local_directory_path=local_dir_path)
    return Response(
        csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="restitution-donnees-equipe.csv"',
            "X-Sellbird-Restitution-Count": str(count),
            "Cache-Control": "no-store",
        },
    )


@router.post("/api/shared-catalog/sqlite-transition/preview")
async def shared_catalog_sqlite_transition_preview(request: Request):
    """Reversible simulation of 644 fictional SQLite records (strictly zero reads of real user files)."""
    refused = _yours_alone(request)
    if refused:
        return refused
    home = _resolve_home(request)
    forbidden = [home.data_dir / "annuaire.sqlite3", home.data_dir / "sellbird.db"]
    res = await asyncio.to_thread(create_or_preview_sqlite_transition, forbidden_real_paths=forbidden)
    return _ok(res)


@router.post("/api/shared-catalog/sqlite-transition/commit")
async def shared_catalog_sqlite_transition_commit(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    sandbox_id = str(body.get("sandbox_id") or "").strip()
    if not sandbox_id:
        return _refuse("sandbox_id est requis.", 400, error_code="validation_error")
    try:
        res = await asyncio.to_thread(
            commit_sqlite_transition,
            sandbox_id,
            test_idempotent_rerun=bool(body.get("test_idempotent_rerun", True)),
        )
        return _ok(res)
    except KeyError as exc:
        return _refuse(str(exc), 404, error_code="not_found")


@router.post("/api/shared-catalog/sqlite-transition/rollback")
async def shared_catalog_sqlite_transition_rollback(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    sandbox_id = str(body.get("sandbox_id") or "").strip()
    if not sandbox_id:
        return _refuse("sandbox_id est requis.", 400, error_code="validation_error")
    try:
        return _ok(await asyncio.to_thread(rollback_sqlite_transition, sandbox_id))
    except KeyError as exc:
        return _refuse(str(exc), 404, error_code="not_found")


@router.post("/api/shared-catalog/sqlite-transition/cancel")
async def shared_catalog_sqlite_transition_cancel(request: Request):
    refused = _yours_alone(request)
    if refused:
        return refused
    body = await _json_body(request)
    sandbox_id = str(body.get("sandbox_id") or "").strip()
    return _ok(await asyncio.to_thread(cancel_sqlite_transition, sandbox_id))
