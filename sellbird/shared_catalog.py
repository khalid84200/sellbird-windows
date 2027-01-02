"""Sellbird Windows Python client for the optional Shared Catalog Service (Lot 1C).

Strict boundaries:
- Disabled by default (`SharedCatalogConfig.enabled == False`); makes ZERO network calls when disabled.
- Zero server or database dependencies (`catalog_service`, `psycopg`, `authlib` are NEVER imported here).
- Remote service URLs MUST use HTTPS; HTTP is permitted ONLY on explicit loopback (`127.0.0.1`, `localhost`, `::1`).
- Session tokens are stored exclusively via `sellbird.secrets.SecretStore` (isolated per profile AND per
  service URL), NEVER in SQLite, NEVER in `.env`, NEVER in logs, NEVER in URLs, and NEVER returned to
  the WebView / dashboard JSON responses.
- Never reuses Sellbird's local `dashboard-token` or `agent-token`.
- Never copies central catalog results into local SQLite (`sellbird.db` / `annuaire.sqlite3`) and never
  creates contact export files.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx
import keyring.errors

from sellbird.secrets import SERVICE as SECRET_SERVICE, SecretStore, SecretStoreLocked, SecretStoreUnavailable
from sellbird.selection_handoff import SELECTION_HANDOFF_STORE, SelectionHandoffError, stable_person_ref
from sellbird.workspace_home import current_home

logger = logging.getLogger("sellbird.shared_catalog")

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
OFFICIAL_LODEGE_CATALOG_URL = "https://lodege-catalogue-gw-drs3a4oi.ew.gateway.dev"
OFFICIAL_LODEGE_GATEWAY_AUTH = True
_FIREBASE_WEB_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{20,100}$")
_GOOGLE_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{10,200}\.apps\.googleusercontent\.com$")
_VERIFICATION_RESEND_COOLDOWN_S = 60
_ALL_COUNTRIES_TOKENS = frozenset(
    {"", "*", "all", "all countries", "tous", "tous les pays", "worldwide", "international"}
)
_WILDCARD_ONLY_RE = re.compile(r"^[\s*%?._\-/\\]+$")

# Local built-in job title suggestions (mirrors sellbird/web/job-titles.js, zero contact fields)
BUILTIN_JOB_TITLES: tuple[str, ...] = (
    "Responsable maintenance",
    "Responsable technique",
    "Responsable production",
    "Responsable des achats",
    "Responsable qualité",
    "Responsable logistique",
    "Responsable industriel",
    "Responsable méthodes",
    "Responsable HSE",
    "Responsable de maintenance",
    "Responsable maintenance industrielle",
    "Responsable de production",
    "Responsable QHSE",
    "Responsable travaux neufs",
    "Responsable exploitation",
    "Responsable de site",
    "Responsable informatique",
    "Responsable commercial",
    "Responsable marketing",
    "Responsable des ressources humaines",
    "Responsable RH",
    "Directeur RH",
    "DRH",
    "HR Manager",
    "HR Director",
    "Head of HR",
    "Responsable administratif et financier",
    "Responsable supply chain",
    "Responsable de magasin",
    "Directeur général",
    "Directeur technique",
    "Directeur industriel",
    "Directeur de production",
    "Directeur de maintenance",
    "Directeur des achats",
    "Directrice générale",
    "Directrice technique",
    "Director of Maintenance",
    "Director of Operations",
    "Director of Engineering",
    "Director of Purchasing",
    "Director of Quality",
    "Directeur d’usine",
    "Directeur de site",
    "Directeur commercial",
    "Directeur financier",
    "Directeur des ressources humaines",
    "Directrice industrielle",
    "Directrice des achats",
    "Directrice de production",
    "Chef de projet",
    "Chef de service maintenance",
    "Chef d’équipe",
    "Chef d’atelier",
    "Chef de maintenance",
    "Ingénieur maintenance",
    "Ingénieur méthodes",
    "Ingénieur de production",
    "Ingénieur qualité",
    "Ingénieur commercial",
    "Technicien de maintenance",
    "Technicien méthodes",
    "Technicien qualité",
    "Technical Director",
    "Technical Manager",
    "Technical Lead",
    "Technical Support Engineer",
    "Acheteur",
    "Acheteur industriel",
    "Maintenance Manager",
    "Production Manager",
    "Plant Manager",
    "Purchasing Manager",
    "Quality Manager",
    "General Manager",
    "Managing Director",
)


class SharedCatalogError(Exception):
    """Base error for shared catalog client calls."""

    status_code: int = 400

    def __init__(self, message: str, *, status_code: int | None = None, code: str = "shared_catalog_error") -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code
        self.code = code


class SharedCatalogDisabledError(SharedCatalogError):
    status_code = 409


class SharedCatalogAuthError(SharedCatalogError):
    status_code = 401


class SharedCatalogForbiddenError(SharedCatalogError):
    status_code = 403


class SharedCatalogValidationError(SharedCatalogError):
    status_code = 400


class SharedCatalogConflictError(SharedCatalogError):
    status_code = 409


class SharedCatalogQuotaError(SharedCatalogError):
    status_code = 429


class SharedCatalogExpiredSearchError(SharedCatalogError):
    status_code = 410


class SharedCatalogSourceUnavailableError(SharedCatalogError):
    """Requested external source/connector is not configured or unavailable on the server."""

    status_code = 503


class SharedCatalogTransportError(SharedCatalogError):
    """Network/service outage — NEVER disguised as an empty result or confirmed write."""

    status_code = 503

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str = "transport_error",
        idempotency_key: str | None = None,
        expected_team_id: str | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code, code=code)
        self.idempotency_key = idempotency_key
        self.expected_team_id = expected_team_id


def _fold_prefix(value: str) -> str:
    norm = unicodedata.normalize("NFKD", value or "")
    stripped = "".join(ch for ch in norm if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped.replace("’", "'")).strip().lower()


def _create_pkce_s256_challenge(verifier: str) -> str:
    """RFC 7636 S256 code_challenge without pulling server OAuth dependencies into the client wheel."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def validate_service_url(url: str) -> str:
    """Require HTTPS for any remote host; allow HTTP strictly for loopback addresses."""
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        raise SharedCatalogValidationError("Shared catalog service URL is empty.", code="invalid_service_url")
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if not host:
        raise SharedCatalogValidationError("Shared catalog service URL must include a host.", code="invalid_service_url")
    if parsed.scheme == "https":
        pass
    elif parsed.scheme == "http" and host in _LOOPBACK_HOSTS:
        pass
    else:
        raise SharedCatalogValidationError(
            "Shared catalog remote service URL must use https:// (http:// is allowed only on loopback).",
            code="insecure_service_url",
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SharedCatalogValidationError(
            "Shared catalog service URL must not contain credentials, query parameters, or fragments.",
            code="invalid_service_url",
        )
    return cleaned


@dataclass(frozen=True)
class SharedCatalogConfig:
    """Configuration for the optional shared catalog bridge. Disabled by default."""

    enabled: bool = False
    service_url: str = ""
    timeout_seconds: float = 15.0
    http_transport: httpx.BaseTransport | None = field(default=None, repr=False)
    config_source: str = "disabled"
    firebase_web_key: str = field(default="", repr=False)
    gateway_auth: bool = False
    google_oauth_client_id: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        if self.firebase_web_key and (not self.enabled or not self.service_url.startswith("https://")
                                      or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", self.firebase_web_key)):
            raise SharedCatalogValidationError("Invalid Firebase catalog configuration.")
        if self.gateway_auth and (not self.enabled or not self.firebase_web_key or not self.service_url.startswith("https://")):
            raise SharedCatalogValidationError("API Gateway mode requires enabled HTTPS Firebase configuration.")
        if self.google_oauth_client_id and not _GOOGLE_CLIENT_ID_RE.fullmatch(self.google_oauth_client_id):
            raise SharedCatalogValidationError("Invalid Google OAuth desktop client ID.")

    @classmethod
    def disabled(cls) -> "SharedCatalogConfig":
        return cls(enabled=False, service_url="", config_source="disabled")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "SharedCatalogConfig":
        src = os.environ if env is None else env
        flag = (src.get("SELLBIRD_SHARED_CATALOG_ENABLED") or "").strip().lower()
        if flag not in ("1", "true", "yes", "on"):
            return cls.disabled()
        url = (src.get("SELLBIRD_SHARED_CATALOG_URL") or "").strip()
        if not url:
            return cls.disabled()
        gw_flag = (src.get("SELLBIRD_SHARED_CATALOG_GATEWAY_AUTH") or "").strip().lower()
        google_cid = (src.get("SELLBIRD_LODEGE_GOOGLE_CLIENT_ID") or "").strip()
        return cls(enabled=True, service_url=validate_service_url(url), config_source="env",
                   firebase_web_key=src.get("SELLBIRD_SHARED_CATALOG_FIREBASE_WEB_KEY", "").strip(),
                   gateway_auth=gw_flag in ("1", "true", "yes", "on"),
                   google_oauth_client_id=google_cid if _GOOGLE_CLIENT_ID_RE.fullmatch(google_cid) else "")

    @classmethod
    def resolve(
        cls,
        *,
        profile_root: Path | None = None,
        env: dict[str, str] | None = None,
        distribution_dir: Path | None = None,
    ) -> "SharedCatalogConfig":
        """Resolve service URL from dev env, admin profile config, or distribution bundle (zero secrets)."""
        src = os.environ if env is None else env
        raw_flag = src.get("SELLBIRD_SHARED_CATALOG_ENABLED")
        if raw_flag is not None and raw_flag.strip() != "":
            return cls.from_env(src)

        admin = None
        if profile_root is not None:
            admin_cfg_path = Path(profile_root).resolve() / "data" / "shared_catalog_config.json"
            admin = _load_config_json(admin_cfg_path, config_source="admin")
            if admin is not None and not admin.enabled:
                return admin

        dist_candidates: list[Path] = []
        if distribution_dir is not None:
            dist_candidates.append(Path(distribution_dir) / "sellbird-catalog.json")
        if getattr(sys, "frozen", False):
            dist_candidates.append(Path(sys.executable).resolve().parent / "sellbird-catalog.json")
        for candidate in dist_candidates:
            if admin is None:
                loaded = _load_config_json(candidate, config_source="distribution")
                if loaded is not None:
                    return loaded
            else:
                meta = _load_distribution_auth_metadata(candidate)
                if meta is not None and admin.service_url == meta[0]:
                    return replace(admin, firebase_web_key=meta[1], gateway_auth=meta[2],
                                   google_oauth_client_id=meta[3])
        if admin is not None and admin.service_url == OFFICIAL_LODEGE_CATALOG_URL:
            env_key = (src.get("SELLBIRD_LODEGE_OFFICIAL_FIREBASE_WEB_KEY") or "").strip()
            env_google = (src.get("SELLBIRD_LODEGE_GOOGLE_CLIENT_ID") or "").strip()
            valid_google = env_google if _GOOGLE_CLIENT_ID_RE.fullmatch(env_google) else ""
            if env_key and _FIREBASE_WEB_KEY_RE.fullmatch(env_key):
                return replace(admin, firebase_web_key=env_key, gateway_auth=OFFICIAL_LODEGE_GATEWAY_AUTH,
                               google_oauth_client_id=valid_google)
        return admin or cls.disabled()


def _load_distribution_auth_metadata(path: Path) -> tuple[str, str, bool, str] | None:
    """Read auth metadata from distribution sellbird-catalog.json even when enabled is false."""
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    raw_url = str(raw.get("service_url") or "").strip()
    raw_key = str(raw.get("firebase_web_key") or "").strip()
    raw_google = str(raw.get("google_oauth_client_id") or "").strip()
    google_cid = raw_google if _GOOGLE_CLIENT_ID_RE.fullmatch(raw_google) else ""
    if not raw_url or not raw_key or not _FIREBASE_WEB_KEY_RE.fullmatch(raw_key):
        return None
    try:
        clean_url = validate_service_url(raw_url)
    except SharedCatalogValidationError:
        return None
    if not clean_url.startswith("https://"):
        return None
    return (clean_url, raw_key, bool(raw.get("gateway_auth", False)), google_cid)


def resolve_official_lodege_profile(
    *,
    env: dict[str, str] | None = None,
    distribution_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve the official Lodége Gateway profile without ever exposing the key to HTTP routes."""
    src = os.environ if env is None else env
    env_google = (src.get("SELLBIRD_LODEGE_GOOGLE_CLIENT_ID") or "").strip()
    valid_env_google = env_google if _GOOGLE_CLIENT_ID_RE.fullmatch(env_google) else ""
    dist_candidates: list[Path] = []
    if distribution_dir is not None:
        dist_candidates.append(Path(distribution_dir) / "sellbird-catalog.json")
    if getattr(sys, "frozen", False):
        dist_candidates.append(Path(sys.executable).resolve().parent / "sellbird-catalog.json")
    for candidate in dist_candidates:
        meta = _load_distribution_auth_metadata(candidate)
        if meta is not None and meta[0] == OFFICIAL_LODEGE_CATALOG_URL:
            return {
                "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                "gateway_auth": OFFICIAL_LODEGE_GATEWAY_AUTH,
                "available": True,
                "firebase_web_key": meta[1],
                "google_oauth_client_id": meta[3] or valid_env_google,
            }
    env_key = (src.get("SELLBIRD_LODEGE_OFFICIAL_FIREBASE_WEB_KEY") or "").strip()
    if env_key and _FIREBASE_WEB_KEY_RE.fullmatch(env_key):
        return {
            "service_url": OFFICIAL_LODEGE_CATALOG_URL,
            "gateway_auth": OFFICIAL_LODEGE_GATEWAY_AUTH,
            "available": True,
            "firebase_web_key": env_key,
            "google_oauth_client_id": valid_env_google,
        }
    return {
        "service_url": OFFICIAL_LODEGE_CATALOG_URL,
        "gateway_auth": OFFICIAL_LODEGE_GATEWAY_AUTH,
        "available": False,
        "firebase_web_key": "",
        "google_oauth_client_id": "",
    }


def activate_official_lodege_config(
    profile_root: Path,
    *,
    env: dict[str, str] | None = None,
    distribution_dir: Path | None = None,
) -> SharedCatalogConfig:
    """Explicitly activate the official Lodége profile for a user profile (zero secrets persisted)."""
    profile = resolve_official_lodege_profile(env=env, distribution_dir=distribution_dir)
    if not profile["available"]:
        raise SharedCatalogValidationError(
            "Le profil officiel du catalogue Lodége n’est pas encore activé dans cette version.",
            code="official_profile_not_packaged",
        )
    save_admin_catalog_config(profile_root, enabled=True, service_url=OFFICIAL_LODEGE_CATALOG_URL)
    return SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        config_source="admin",
        firebase_web_key=profile["firebase_web_key"],
        gateway_auth=OFFICIAL_LODEGE_GATEWAY_AUTH,
        google_oauth_client_id=profile.get("google_oauth_client_id") or "",
    )


def _load_config_json(path: Path, *, config_source: str) -> SharedCatalogConfig | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    # Never accept tokens, secrets, or server keys in client distribution/admin config JSON.
    if not bool(raw.get("enabled")):
        return SharedCatalogConfig(enabled=False, service_url="", config_source=config_source)
    url = str(raw.get("service_url") or "").strip()
    if not url:
        return SharedCatalogConfig.disabled()
    return SharedCatalogConfig(
        enabled=True,
        service_url=validate_service_url(url),
        config_source=config_source,
        # The UI can select a server URL, but cannot inject an identity provider or gateway mode.
        firebase_web_key=str(raw.get("firebase_web_key") or "") if config_source == "distribution" else "",
        gateway_auth=bool(raw.get("gateway_auth", False)) if config_source == "distribution" else False,
        google_oauth_client_id=(
            str(raw.get("google_oauth_client_id") or "").strip()
            if config_source == "distribution" and _GOOGLE_CLIENT_ID_RE.fullmatch(str(raw.get("google_oauth_client_id") or "").strip())
            else ""
        ),
    )


def save_admin_catalog_config(
    profile_root: Path,
    *,
    enabled: bool,
    service_url: str = "",
) -> SharedCatalogConfig:
    """Persist administrator-configured service URL for a Windows profile (zero credentials stored)."""
    root = Path(profile_root).resolve()
    cfg_path = root / "data" / "shared_catalog_config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    clean_url = validate_service_url(service_url) if (enabled or service_url.strip()) else ""
    if enabled and not clean_url:
        raise SharedCatalogValidationError(
            "Renseignez une adresse HTTPS de serveur catalogue (ou http://127.0.0.1 en test local).",
            code="invalid_service_url",
        )
    payload = {
        "enabled": bool(enabled),
        "service_url": clean_url,
    }
    tmp_path = cfg_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, cfg_path)
    return SharedCatalogConfig(
        enabled=bool(enabled),
        service_url=clean_url if enabled else "",
        config_source="admin",
    )


_MAX_VAULT_VALUE_UTF16_BYTES = 2500
_VAULT_REF_KINDS = ("session", "firebase_id", "firebase_refresh", "firebase_exp")
_TRIAL_LIMIT = 20
_TRIAL_ALLOWED_KEYS = frozenset({"role", "country", "city", "industry", "query"})
_TRIAL_MAX_LENGTHS = {
    "role": 120,
    "country": 2,
    "city": 120,
    "industry": 120,
    "query": 160,
}
_TRIAL_ITEM_KEYS = (
    "person_id",
    "full_name",
    "title",
    "company_name",
    "company_domain",
    "industry",
    "work_country",
    "work_city",
    "shared_emails",
    "shared_linkedin",
    "shared_phones",
)
_ISO2_RE = re.compile(r"^[A-Z]{2}$")

# Per-(profile, service) process-wide coordination so multiple SharedCatalogClient instances
# for the same scope share session generations and locks without blocking other profiles/services.
_SCOPE_REGISTRY_LOCK = threading.Lock()
_SCOPE_LOCKS: dict[str, threading.RLock] = {}
_SCOPE_REFRESH_LOCKS: dict[str, threading.Lock] = {}
_SCOPE_LOGIN_LOCKS: dict[str, threading.Lock] = {}
_SCOPE_GUEST_LOCKS: dict[str, threading.Lock] = {}
_SCOPE_GENERATIONS: dict[str, int] = {}
_SCOPE_MEMORY_FENCES: dict[str, dict[str, Any]] = {}


def _get_guest_lock(scope_key: str) -> threading.Lock:
    with _SCOPE_REGISTRY_LOCK:
        lock = _SCOPE_GUEST_LOCKS.get(scope_key)
        if lock is None:
            lock = threading.Lock()
            _SCOPE_GUEST_LOCKS[scope_key] = lock
        return lock


def _get_scope_primitives(scope_key: str) -> tuple[threading.RLock, threading.Lock, threading.Lock]:
    with _SCOPE_REGISTRY_LOCK:
        rlock = _SCOPE_LOCKS.get(scope_key)
        if rlock is None:
            rlock = threading.RLock()
            _SCOPE_LOCKS[scope_key] = rlock
        refresh_lock = _SCOPE_REFRESH_LOCKS.get(scope_key)
        if refresh_lock is None:
            refresh_lock = threading.Lock()
            _SCOPE_REFRESH_LOCKS[scope_key] = refresh_lock
        login_lock = _SCOPE_LOGIN_LOCKS.get(scope_key)
        if login_lock is None:
            login_lock = threading.Lock()
            _SCOPE_LOGIN_LOCKS[scope_key] = login_lock
        _SCOPE_GENERATIONS.setdefault(scope_key, 1)
        return rlock, refresh_lock, login_lock


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> bool:
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{secrets.token_hex(4)}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        with tmp_path.open("wb") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        return True
    except OSError:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False


class CatalogCredentialStore:
    """Profile- and service-isolated session token storage backed by `sellbird.secrets.SecretStore`.

    Never writes to SQLite, `.env`, or plain files, and never reuses `dashboard-token`.
    Note: Windows Credential Manager does not provide multi-entry transactions. This store
    therefore combines per-reference verified deletion with an isolated per-(profile, service)
    non-secret write-ahead cleanup fence (`<profile>/data/shared_catalog_auth_state.<scope_id>.json`)
    plus read-compatible migration for the legacy 12B shared file (`shared_catalog_auth_state.json`).
    """

    def __init__(self, service_url: str, *, profile_root: Path | None = None, store: SecretStore | None = None) -> None:
        self._store = store or SecretStore()
        resolved_root = (profile_root or current_home().root).resolve()
        self._has_profile_root = profile_root is not None
        self._profile_root = resolved_root
        profile_tag = hashlib.sha256(str(resolved_root).lower().encode("utf-8")).hexdigest()[:16]
        service_tag = hashlib.sha256(service_url.lower().encode("utf-8")).hexdigest()[:16]
        self._prefix = f"shared_catalog:{profile_tag}:{service_tag}"
        self._scope_id = hashlib.sha256(self._prefix.encode("utf-8")).hexdigest()[:24]
        self.ref = f"{self._prefix}:session"
        self.firebase_id_ref = f"{self._prefix}:firebase_id"
        self.firebase_refresh_ref = f"{self._prefix}:firebase_refresh"
        self.firebase_exp_ref = f"{self._prefix}:firebase_exp"
        # Guest anonymous Firebase identity refs stay strictly separate from account refs.
        self.guest_firebase_id_ref = f"{self._prefix}:guest_firebase_id"
        self.guest_firebase_refresh_ref = f"{self._prefix}:guest_firebase_refresh"
        self.guest_firebase_exp_ref = f"{self._prefix}:guest_firebase_exp"
        self._state_path: Path | None = (
            resolved_root / "data" / f"shared_catalog_auth_state.{self._scope_id}.json"
            if profile_root is not None
            else None
        )
        self._legacy_state_path: Path | None = (
            resolved_root / "data" / "shared_catalog_auth_state.json"
            if profile_root is not None
            else None
        )
        self._state_lock, _, _ = _get_scope_primitives(self._prefix)
        self._persistence_ok: bool = True

    @property
    def _memory_fence(self) -> dict[str, Any] | None:
        # Guarded by the shared scope lock, including across client reconstruction.
        return _SCOPE_MEMORY_FENCES.get(self._prefix)

    @_memory_fence.setter
    def _memory_fence(self, value: dict[str, Any] | None) -> None:
        if value is None:
            _SCOPE_MEMORY_FENCES.pop(self._prefix, None)
        else:
            _SCOPE_MEMORY_FENCES[self._prefix] = value

    def _ref_map(self) -> dict[str, str]:
        return {
            "session": self.ref,
            "firebase_id": self.firebase_id_ref,
            "firebase_refresh": self.firebase_refresh_ref,
            "firebase_exp": self.firebase_exp_ref,
        }

    def _check_value_size(self, value: str) -> None:
        if len(value.encode("utf-16-le")) > _MAX_VAULT_VALUE_UTF16_BYTES:
            raise SharedCatalogValidationError(
                "Le jeton de session dépasse la limite de taille du coffre Windows.",
                code="vault_value_too_large",
            )

    def _map_keyring_error(self, exc: BaseException) -> SecretStoreUnavailable:
        if isinstance(exc, SecretStoreUnavailable):
            return exc
        if isinstance(exc, (keyring.errors.NoKeyringError, keyring.errors.InitError)):
            return SecretStoreUnavailable(hosted=False)
        return SecretStoreLocked()

    def _read_ref_strict(self, ref: str) -> str | None:
        backend = getattr(self._store, "_backend", None)
        if backend is None:
            try:
                raw = self._store.get(ref)
            except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
                raise self._map_keyring_error(exc) from None
        else:
            try:
                raw = backend.get_password(SECRET_SERVICE, ref)
            except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
                raise self._map_keyring_error(exc) from None
        cleaned = raw.strip() if isinstance(raw, str) else ""
        return cleaned or None

    def _write_ref_strict(self, ref: str, value: str) -> None:
        self._check_value_size(value)
        backend = getattr(self._store, "_backend", None)
        if backend is None:
            try:
                self._store.set(ref, value)
            except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
                raise self._map_keyring_error(exc) from None
            return
        try:
            backend.set_password(SECRET_SERVICE, ref, value)
        except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
            raise self._map_keyring_error(exc) from None

    def _delete_ref_strict(self, ref: str) -> None:
        backend = getattr(self._store, "_backend", None)
        if backend is None:
            delete_fn = getattr(self._store, "delete", None)
            try:
                if callable(delete_fn):
                    delete_fn(ref)
                else:
                    self._store.set(ref, "")
            except keyring.errors.PasswordDeleteError:
                if self._read_ref_strict(ref) is not None:
                    raise SecretStoreLocked() from None
                return
            except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
                raise self._map_keyring_error(exc) from None
            if self._read_ref_strict(ref) is not None:
                raise SecretStoreLocked()
            return
        delete_fn = getattr(backend, "delete_password", None)
        if callable(delete_fn):
            try:
                delete_fn(SECRET_SERVICE, ref)
            except keyring.errors.PasswordDeleteError:
                # Treat as absent ONLY if a strict read confirms nothing remains.
                if self._read_ref_strict(ref) is not None:
                    raise SecretStoreLocked() from None
                return
            except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
                raise self._map_keyring_error(exc) from None
        else:
            try:
                backend.set_password(SECRET_SERVICE, ref, "")
            except (SecretStoreUnavailable, keyring.errors.KeyringError) as exc:
                raise self._map_keyring_error(exc) from None
        if self._read_ref_strict(ref) is not None:
            raise SecretStoreLocked()

    # ── Durable non-secret cleanup fence (isolated per profile & service) ──

    def _read_per_service_state_locked(self) -> tuple[dict[str, Any] | None, bool]:
        if self._state_path is None:
            return None, True
        try:
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None, True
        except (OSError, ValueError):
            return None, False
        if not isinstance(raw, dict) or raw.get("version") != 2:
            return None, False
        if raw.get("cleanup_pending") is True:
            if not isinstance(raw.get("remaining_ref_kinds"), list):
                return None, False
        elif raw.get("cleanup_pending") is False:
            if not isinstance(raw.get("legacy_ack_sha256"), str) or not raw["legacy_ack_sha256"]:
                return None, False
        else:
            return None, False
        return raw, True

    def _read_legacy_state_locked(self) -> tuple[dict[str, Any] | None, bool, str | None]:
        """Read legacy 12B shared state file without ever deleting or modifying corrupt data."""
        if self._legacy_state_path is None or not self._legacy_state_path.exists():
            return None, True, None
        try:
            raw_bytes = self._legacy_state_path.read_bytes()
        except OSError:
            return None, False, "unreadable"
        legacy_hash = hashlib.sha256(raw_bytes).hexdigest()
        try:
            raw = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None, False, legacy_hash
        if not isinstance(raw, dict) or not isinstance(raw.get("scopes"), dict):
            return None, False, legacy_hash
        return raw["scopes"], True, legacy_hash

    def _unlink_if_exists(self, path: Path | None) -> bool:
        if path is None:
            return True
        try:
            if path.exists():
                path.unlink()
            return True
        except OSError:
            return False

    def get_fence_state(self) -> dict[str, Any] | None:
        """Return active non-secret cleanup fence metadata for this profile+service, or None."""
        with self._state_lock:
            if self._memory_fence is not None:
                return dict(self._memory_fence)
            own_data, own_ok = self._read_per_service_state_locked()
            if not own_ok:
                return {
                    "cleanup_pending": True,
                    "reason": "state_unreadable",
                    "remote_revocation": "uncertain",
                    "remaining_ref_kinds": list(_VAULT_REF_KINDS),
                    "persistence_ok": False,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            legacy_ack: str | None = None
            if own_data is not None:
                if own_data.get("cleanup_pending"):
                    return {
                        "cleanup_pending": True,
                        "fence_id": str(own_data.get("fence_id") or "") or None,
                        "reason": str(own_data.get("reason") or "logout_incomplete"),
                        "remote_revocation": str(own_data.get("remote_revocation") or "uncertain"),
                        "remaining_ref_kinds": [
                            str(k) for k in (own_data.get("remaining_ref_kinds") or []) if str(k) in _VAULT_REF_KINDS
                        ],
                        "persistence_ok": bool(own_data.get("persistence_ok", True)),
                        "updated_at": str(own_data.get("updated_at") or ""),
                    }
                raw_ack = own_data.get("legacy_ack_sha256")
                legacy_ack = str(raw_ack) if isinstance(raw_ack, str) and raw_ack else None

            legacy_scopes, legacy_ok, legacy_hash = self._read_legacy_state_locked()
            if not legacy_ok:
                if legacy_ack and legacy_hash == legacy_ack:
                    return None
                return {
                    "cleanup_pending": True,
                    "fence_id": None,
                    "reason": "legacy_state_unreadable",
                    "remote_revocation": "uncertain",
                    "remaining_ref_kinds": list(_VAULT_REF_KINDS),
                    "persistence_ok": False,
                    "legacy_corrupt_sha256": legacy_hash,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            if legacy_scopes is not None:
                entry = legacy_scopes.get(self._prefix)
                if isinstance(entry, dict) and entry.get("cleanup_pending"):
                    return {
                        "cleanup_pending": True,
                        "fence_id": None,
                        "reason": str(entry.get("reason") or "logout_incomplete"),
                        "remote_revocation": str(entry.get("remote_revocation") or "uncertain"),
                        "remaining_ref_kinds": [
                            str(k) for k in (entry.get("remaining_ref_kinds") or []) if str(k) in _VAULT_REF_KINDS
                        ],
                        "persistence_ok": bool(entry.get("persistence_ok", True)),
                        "updated_at": str(entry.get("updated_at") or ""),
                        "legacy_source": True,
                    }
            return None

    def is_fenced(self) -> bool:
        return self.get_fence_state() is not None

    def mark_fenced(
        self,
        *,
        reason: str,
        remote_revocation: str,
        remaining_ref_kinds: list[str],
        fence_id: str | None = None,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "version": 2,
            "fence_id": fence_id or secrets.token_hex(12),
            "cleanup_pending": True,
            "reason": str(reason or "logout_incomplete"),
            "remote_revocation": str(remote_revocation or "uncertain"),
            "remaining_ref_kinds": [k for k in remaining_ref_kinds if k in _VAULT_REF_KINDS],
            "persistence_ok": True,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._state_lock:
            persisted = self._state_path is not None and _atomic_write_json(self._state_path, entry)
            entry["persistence_ok"] = bool(persisted)
            self._persistence_ok = entry["persistence_ok"]
            if persisted:
                self._memory_fence = None
            else:
                self._memory_fence = dict(entry)
            return dict(entry)

    def clear_fence(self, *, expected_fence_id: str | None = None) -> bool:
        with self._state_lock:
            if expected_fence_id is not None:
                if self._memory_fence is not None:
                    cur_id = self._memory_fence.get("fence_id")
                    if cur_id and cur_id != expected_fence_id:
                        return False
                own_data, own_ok = self._read_per_service_state_locked()
                if own_ok and own_data is not None and own_data.get("cleanup_pending"):
                    cur_id = own_data.get("fence_id")
                    if cur_id and cur_id != expected_fence_id:
                        return False

            # Legacy 12B shared file handling: NEVER delete/overwrite corrupt shared file!
            legacy_scopes, legacy_ok, legacy_hash = self._read_legacy_state_locked()
            if not legacy_ok and legacy_hash is not None:
                # Write per-service ack so ONLY this service unblocks; other services remain fenced.
                ack_payload = {
                    "version": 2,
                    "cleanup_pending": False,
                    "legacy_ack_sha256": legacy_hash,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                persisted = True if self._state_path is None else _atomic_write_json(self._state_path, ack_payload)
                if persisted:
                    self._memory_fence = None
                    self._persistence_ok = True
                    return True
                self._persistence_ok = False
                self._memory_fence = {
                    "cleanup_pending": True,
                    "fence_id": expected_fence_id,
                    "reason": "fence_clear_failed",
                    "remote_revocation": "uncertain",
                    "remaining_ref_kinds": [],
                    "persistence_ok": False,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                return False

            if legacy_scopes is not None and self._prefix in legacy_scopes:
                remaining_scopes = {k: v for k, v in legacy_scopes.items() if k != self._prefix}
                if remaining_scopes:
                    legacy_updated = _atomic_write_json(
                        self._legacy_state_path, {"version": 1, "scopes": remaining_scopes}
                    )
                else:
                    legacy_updated = self._unlink_if_exists(self._legacy_state_path)
                if not legacy_updated:
                    self._persistence_ok = False
                    self._memory_fence = {
                        "cleanup_pending": True,
                        "fence_id": expected_fence_id,
                        "reason": "fence_clear_failed",
                        "remote_revocation": "uncertain",
                        "remaining_ref_kinds": [],
                        "persistence_ok": False,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }
                    return False

            persisted = self._unlink_if_exists(self._state_path)
            if persisted:
                self._memory_fence = None
                self._persistence_ok = True
                return True
            self._persistence_ok = False
            self._memory_fence = {
                "cleanup_pending": True,
                "fence_id": expected_fence_id,
                "reason": "fence_clear_failed",
                "remote_revocation": "uncertain",
                "remaining_ref_kinds": [],
                "persistence_ok": False,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            return False

    # ── Token read / write / rollback / verified deletion ─────────────────

    def _read_raw_unfiltered_for_logout(self) -> tuple[dict[str, str | None], dict[str, str]]:
        """Read raw refs solely for logout/revocation attempts, never for business calls."""
        values: dict[str, str | None] = {}
        errors: dict[str, str] = {}
        for kind, ref in self._ref_map().items():
            try:
                values[kind] = self._read_ref_strict(ref)
            except SecretStoreUnavailable as exc:
                values[kind] = None
                errors[kind] = type(exc).__name__
        return values, errors

    def get_token(self) -> str | None:
        if self.is_fenced():
            return None
        return self._read_ref_strict(self.ref)

    def set_token(self, token: str) -> None:
        cleaned = (token or "").strip()
        if not cleaned:
            raise SharedCatalogValidationError("Refusing to store empty session token.")
        self._write_ref_strict(self.ref, cleaned)

    def get_firebase_tokens(self) -> dict[str, Any]:
        if self.is_fenced():
            return {"id_token": None, "refresh_token": None, "expires_at": 0.0}
        id_tok = self._read_ref_strict(self.firebase_id_ref)
        ref_tok = self._read_ref_strict(self.firebase_refresh_ref)
        raw_exp = self._read_ref_strict(self.firebase_exp_ref)
        try:
            expires_at = float(raw_exp) if raw_exp else 0.0
        except ValueError:
            expires_at = 0.0
        return {
            "id_token": id_tok,
            "refresh_token": ref_tok,
            "expires_at": expires_at,
        }

    def set_firebase_tokens(self, *, id_token: str, refresh_token: str, expires_at: float) -> None:
        clean_id = (id_token or "").strip()
        clean_ref = (refresh_token or "").strip()
        if not clean_id or not clean_ref:
            raise SharedCatalogValidationError("Refusing to store empty Firebase token.")
        self._write_ref_strict(self.firebase_id_ref, clean_id)
        self._write_ref_strict(self.firebase_refresh_ref, clean_ref)
        self._write_ref_strict(self.firebase_exp_ref, str(int(expires_at)))

    def set_session_bundle(
        self,
        session_token: str,
        *,
        firebase_id: str | None = None,
        firebase_refresh: str | None = None,
        firebase_exp: float | None = None,
    ) -> None:
        """Write session refs sequentially with rollback of written refs if any write fails."""
        clean_session = (session_token or "").strip()
        if not clean_session:
            raise SharedCatalogValidationError("Refusing to store empty session token.")
        entries: list[tuple[str, str, str]] = [("session", self.ref, clean_session)]
        if firebase_id is not None or firebase_refresh is not None or firebase_exp is not None:
            clean_id = (firebase_id or "").strip()
            clean_ref = (firebase_refresh or "").strip()
            if not clean_id or not clean_ref or firebase_exp is None:
                raise SharedCatalogValidationError("Refusing to store incomplete Firebase token bundle.")
            entries.append(("firebase_id", self.firebase_id_ref, clean_id))
            entries.append(("firebase_refresh", self.firebase_refresh_ref, clean_ref))
            entries.append(("firebase_exp", self.firebase_exp_ref, str(int(firebase_exp))))
        for _, _, val in entries:
            self._check_value_size(val)

        written: list[tuple[str, str]] = []
        try:
            for kind, ref, val in entries:
                self._write_ref_strict(ref, val)
                written.append((kind, ref))
        except SecretStoreUnavailable as exc:
            rollback_remaining: list[str] = []
            for kind, ref in reversed(written):
                try:
                    self._delete_ref_strict(ref)
                except SecretStoreUnavailable:
                    rollback_remaining.append(kind)
            if rollback_remaining:
                self.mark_fenced(
                    reason="login_rollback_failed",
                    remote_revocation="uncertain",
                    remaining_ref_kinds=sorted(set(rollback_remaining)),
                )
            raise exc from None

    def rotate_firebase_tokens(
        self,
        *,
        old_id: str | None,
        old_refresh: str | None,
        old_exp: float,
        new_id: str,
        new_refresh: str,
        new_exp: float,
    ) -> None:
        """Rotate Firebase refs (refresh first when changed), rolling back prior values on error."""
        clean_id = (new_id or "").strip()
        clean_ref = (new_refresh or "").strip()
        if not clean_id or not clean_ref:
            raise SharedCatalogValidationError("Refusing to store empty Firebase token.")
        exp_str = str(int(new_exp))
        old_exp_str = str(int(old_exp)) if old_exp else ""
        steps: list[tuple[str, str, str | None]] = []
        if clean_ref != old_refresh:
            steps.append((self.firebase_refresh_ref, clean_ref, old_refresh))
        steps.append((self.firebase_id_ref, clean_id, old_id))
        steps.append((self.firebase_exp_ref, exp_str, old_exp_str or None))
        for _, new_val, _ in steps:
            self._check_value_size(new_val)

        applied: list[tuple[str, str | None]] = []
        try:
            for ref, new_val, prev_val in steps:
                self._write_ref_strict(ref, new_val)
                applied.append((ref, prev_val))
        except SecretStoreUnavailable as exc:
            for ref, prev_val in reversed(applied):
                try:
                    if prev_val is None:
                        self._delete_ref_strict(ref)
                    else:
                        self._write_ref_strict(ref, prev_val)
                except SecretStoreUnavailable:
                    pass
            raise exc from None

    def clear_token_report(self) -> dict[str, Any]:
        """Attempt verified deletion of all 4 references independently. Never claims success on failure."""
        cleared: list[str] = []
        remaining: list[str] = []
        errors: dict[str, str] = {}
        for kind, ref in self._ref_map().items():
            try:
                self._delete_ref_strict(ref)
                cleared.append(kind)
            except SecretStoreUnavailable as exc:
                remaining.append(kind)
                errors[kind] = type(exc).__name__
        return {
            "complete": len(remaining) == 0,
            "cleared_kinds": cleared,
            "remaining_kinds": remaining,
            "errors": errors,
        }

    def clear_token(self) -> bool:
        report = self.clear_token_report()
        return bool(report["complete"])

    # ── Isolated anonymous Firebase guest token storage (never mixed with account refs) ──

    def get_guest_firebase_tokens(self) -> dict[str, Any]:
        id_tok = self._read_ref_strict(self.guest_firebase_id_ref)
        ref_tok = self._read_ref_strict(self.guest_firebase_refresh_ref)
        raw_exp = self._read_ref_strict(self.guest_firebase_exp_ref)
        try:
            expires_at = float(raw_exp) if raw_exp else 0.0
        except ValueError:
            expires_at = 0.0
        return {
            "id_token": id_tok,
            "refresh_token": ref_tok,
            "expires_at": expires_at,
        }

    def set_guest_firebase_tokens(self, *, id_token: str, refresh_token: str, expires_at: float) -> None:
        clean_id = (id_token or "").strip()
        clean_ref = (refresh_token or "").strip()
        if not clean_id or not clean_ref:
            raise SharedCatalogValidationError("Refusing to store empty guest Firebase token.")
        entries = [
            (self.guest_firebase_id_ref, clean_id),
            (self.guest_firebase_refresh_ref, clean_ref),
            (self.guest_firebase_exp_ref, str(int(expires_at))),
        ]
        for _, val in entries:
            self._check_value_size(val)
        written: list[str] = []
        try:
            for ref, val in entries:
                self._write_ref_strict(ref, val)
                written.append(ref)
        except SecretStoreUnavailable:
            for ref in reversed(written):
                try:
                    self._delete_ref_strict(ref)
                except SecretStoreUnavailable:
                    pass
            raise

    def rotate_guest_firebase_tokens(
        self,
        *,
        old_id: str | None,
        old_refresh: str | None,
        old_exp: float,
        new_id: str,
        new_refresh: str,
        new_exp: float,
    ) -> None:
        clean_id = (new_id or "").strip()
        clean_ref = (new_refresh or "").strip()
        if not clean_id or not clean_ref:
            raise SharedCatalogValidationError("Refusing to store empty guest Firebase token.")
        exp_str = str(int(new_exp))
        old_exp_str = str(int(old_exp)) if old_exp else ""
        steps: list[tuple[str, str, str | None]] = []
        if clean_ref != old_refresh:
            steps.append((self.guest_firebase_refresh_ref, clean_ref, old_refresh))
        steps.append((self.guest_firebase_id_ref, clean_id, old_id))
        steps.append((self.guest_firebase_exp_ref, exp_str, old_exp_str or None))
        for _, new_val, _ in steps:
            self._check_value_size(new_val)
        applied: list[tuple[str, str | None]] = []
        try:
            for ref, new_val, prev_val in steps:
                self._write_ref_strict(ref, new_val)
                applied.append((ref, prev_val))
        except SecretStoreUnavailable:
            for ref, prev_val in reversed(applied):
                try:
                    if prev_val is None:
                        self._delete_ref_strict(ref)
                    else:
                        self._write_ref_strict(ref, prev_val)
                except SecretStoreUnavailable:
                    pass
            raise


def validate_trial_criteria(criteria: Any) -> dict[str, str]:
    """Validate strict Codex POST /trial/search body (no limit, offset, team, or client ID)."""
    if isinstance(criteria, dict) and len(criteria) == 1 and criteria.get("history") is True:
        return {"history": True}
    if not isinstance(criteria, dict):
        raise SharedCatalogValidationError("Critères de recherche invalides.", code="validation_error")
    unknown = set(criteria.keys()) - _TRIAL_ALLOWED_KEYS
    if unknown:
        raise SharedCatalogValidationError(
            "Paramètres non autorisés pour la recherche découverte.",
            code="validation_error",
        )
    cleaned: dict[str, str] = {}
    for key in ("role", "country", "city", "industry", "query"):
        if key not in criteria or criteria[key] is None:
            continue
        raw = criteria[key]
        if not isinstance(raw, str):
            raise SharedCatalogValidationError(
                f"Le filtre {key} doit être une chaîne de caractères.",
                code="validation_error",
            )
        val = raw.strip()
        if not val:
            continue
        if key == "country":
            if _fold_prefix(val) in _ALL_COUNTRIES_TOKENS:
                continue
            code = val.upper()
            if not _ISO2_RE.fullmatch(code):
                raise SharedCatalogValidationError(
                    "Le pays doit être un code ISO à 2 lettres (ex. MA, FR, BE, CH).",
                    code="validation_error",
                )
            cleaned["country"] = code
            continue
        if len(val) > _TRIAL_MAX_LENGTHS[key] or "\x00" in val:
            raise SharedCatalogValidationError(
                f"Le filtre {key} dépasse la longueur maximale autorisée.",
                code="validation_error",
            )
        if not _is_effective_text(val):
            raise SharedCatalogValidationError(
                "Saisissez un critère de recherche précis (pas uniquement des caractères spéciaux).",
                code="validation_error",
            )
        cleaned[key] = val
    if not cleaned:
        raise SharedCatalogValidationError(
            "Saisissez au moins un critère effectif (poste, pays, ville, secteur ou entreprise).",
            code="validation_error",
        )
    return cleaned


def _sanitize_trial_item(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for key in _TRIAL_ITEM_KEYS:
        val = raw.get(key)
        if key.startswith("shared_"):
            if isinstance(val, list):
                out[key] = [str(v) for v in val if isinstance(v, str) and v.strip()]
            else:
                out[key] = []
        else:
            out[key] = str(val) if isinstance(val, str) and val.strip() else None
    if out.get("full_name") or out.get("company_name") or out.get("shared_emails"):
        out["selection_ref"] = stable_person_ref(out)
        out["provenance"] = "shared_catalog_trial"
    # Preserve real verification level only if explicitly returned by the server (never invent it)
    if isinstance(raw.get("email_status"), str) and raw["email_status"].strip().lower() in (
        "verified", "risky", "guess", "invalid"
    ):
        out["email_status"] = raw["email_status"].strip().lower()
    if isinstance(raw.get("email_verified"), bool):
        out["email_verified"] = raw["email_verified"]
    return out


def _is_effective_text(value: Any) -> bool:
    if value is None or not isinstance(value, str):
        return False
    cleaned = value.strip()
    if not cleaned:
        return False
    return _WILDCARD_ONLY_RE.match(cleaned) is None


def _validate_search_criteria_locally(criteria: dict[str, Any], *, kind: str) -> dict[str, Any]:
    fields = ("role", "country", "city", "industry", "query") if kind == "decision_makers" else ("country", "city", "industry", "query")
    cleaned: dict[str, Any] = {}
    has_effective = False
    for key in fields:
        raw = criteria.get(key)
        if raw is None:
            continue
        if not isinstance(raw, str):
            raise SharedCatalogValidationError(f"Filter {key!r} must be a string.")
        val = raw.strip()
        if not val:
            continue
        if key == "country":
            if _fold_prefix(val) in _ALL_COUNTRIES_TOKENS:
                continue
            if not _is_effective_text(val):
                raise SharedCatalogValidationError("Invalid country filter.")
            cleaned[key] = val
            has_effective = True
        else:
            if key in ("role", "city", "industry"):
                terms = [part.strip() for part in val.split(";") if part.strip()]
                if (len(val) > 256 or "\x00" in val or not terms
                        or any(not any(ch.isalnum() for ch in term) for term in terms)):
                    raise SharedCatalogValidationError(
                        "Chaque valeur doit contenir une lettre ou un chiffre. Maximum 256 caractères par filtre."
                    )
            if not _is_effective_text(val):
                raise SharedCatalogValidationError(f"Filter {key!r} cannot be wildcard-only.")
            cleaned[key] = val
            has_effective = True

    if not has_effective:
        raise SharedCatalogValidationError(
            "Choisissez au moins un critère effectif avant de lancer la recherche."
        )
    if "limit" in criteria and criteria["limit"] is not None:
        raw_limit = criteria["limit"]
        if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
            raise SharedCatalogValidationError("Le paramètre limit doit être un entier positif.")
        if raw_limit < 1:
            raise SharedCatalogValidationError("Le paramètre limit doit être supérieur ou égal à 1.")
        cleaned["limit"] = raw_limit
    if "offset" in criteria and criteria["offset"] is not None:
        raw_offset = criteria["offset"]
        if isinstance(raw_offset, bool) or not isinstance(raw_offset, int):
            raise SharedCatalogValidationError("Le paramètre offset doit être un entier.")
        if raw_offset != 0:
            raise SharedCatalogValidationError("La pagination suivante doit utiliser search_id et page.")
    return cleaned


def _sanitize_session_info(raw: dict[str, Any]) -> dict[str, Any]:
    """Return ONLY safe session metadata (never session_token, never catalog rows)."""
    teams = [
        {
            "team_id": str(t["team_id"]),
            "team_slug": str(t["team_slug"]),
            "team_name": str(t["team_name"]),
            "role": str(t["role"]),
        }
        for t in (raw.get("teams") or [])
    ]
    global_role = str(raw.get("global_role", "user"))
    return {
        "session_id": str(raw["session_id"]),
        "user_id": str(raw["user_id"]),
        "email": str(raw["email"]),
        "display_name": str(raw["display_name"]),
        "global_role": global_role,
        "can_moderate": global_role in ("catalog_moderator", "catalog_admin"),
        "active_team_id": str(raw["active_team_id"]) if raw.get("active_team_id") else None,
        "active_team_role": str(raw["active_team_role"]) if raw.get("active_team_role") else None,
        "teams": teams,
        "expires_at": str(raw["expires_at"]),
    }


class SharedCatalogClient:
    """Profile-scoped Python client communicating over HTTP(S) with `services/catalog`."""

    def __init__(self, config: SharedCatalogConfig, *, profile_root: Path | None = None, store: SecretStore | None = None) -> None:
        self.config = config
        self._profile_root = Path(profile_root).resolve() if profile_root is not None else None
        self._profile_id = (
            hashlib.sha256(str(self._profile_root).lower().encode("utf-8")).hexdigest()[:16]
            if self._profile_root is not None
            else "ephemeral"
        )
        self._ops_journal_path: Path | None = (
            (self._profile_root / "data" / "shared_catalog_ops.json")
            if self._profile_root is not None
            else None
        )
        self._service_url = validate_service_url(config.service_url) if config.enabled else ""
        scope = self._service_url
        if config.firebase_web_key:
            scope += "#firebase-" + hashlib.sha256(config.firebase_web_key.encode()).hexdigest()
        if config.gateway_auth:
            scope += "#gw"
        self._creds = (
            CatalogCredentialStore(scope, profile_root=profile_root, store=store)
            if config.enabled
            else None
        )
        if self._creds is not None:
            self._lock, self._refresh_lock, self._login_lock = _get_scope_primitives(self._creds._prefix)
            self._guest_lock = _get_guest_lock(self._creds._prefix)
            self._scope_key = self._creds._prefix
        else:
            self._lock = threading.RLock()
            self._login_lock = threading.Lock()
            self._refresh_lock = threading.Lock()
            self._guest_lock = threading.Lock()
            self._scope_key = ""
        self._pending_verifiers: dict[str, tuple[str, str]] = {}
        self._pending_google_verifiers: dict[str, tuple[str, str]] = {}
        self._pending_verification: dict[str, Any] | None = None
        self._context_epoch: int = 1
        self._cached_active_team_id: str | None = None
        self._operation_owner: str | None = None
        self._cached_user_id: str | None = None
        self._cached_team_count: int = 0
        self._had_authenticated_session: bool = False
        self._trial_meta_path: Path | None = (
            (self._profile_root / "data" / f"shared_catalog_trial_meta.{self._creds._scope_id}.json")
            if (self._profile_root is not None and self._creds is not None)
            else None
        )
        self._op_team_bindings: dict[str, str] = {}
        self._persisted_ops: dict[str, dict[str, Any]] = {}
        self._load_persisted_ops()

    def _read_trial_meta(self) -> dict[str, Any]:
        if self._trial_meta_path is None or not self._trial_meta_path.is_file():
            return {}
        try:
            raw = json.loads(self._trial_meta_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            rem = raw.get("remaining")
            lim = raw.get("trial_limit")
            return {
                "remaining": max(0, min(_TRIAL_LIMIT, int(rem))) if isinstance(rem, int) and not isinstance(rem, bool) else None,
                "trial_limit": int(lim) if isinstance(lim, int) and not isinstance(lim, bool) and lim > 0 else _TRIAL_LIMIT,
            }
        except Exception:
            return {}

    def _write_trial_meta(self, *, remaining: int, trial_limit: int = _TRIAL_LIMIT) -> None:
        if self._trial_meta_path is None:
            return
        _atomic_write_json(
            self._trial_meta_path,
            {
                "remaining": max(0, min(int(trial_limit), int(remaining))),
                "trial_limit": int(trial_limit),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    @property
    def _session_generation(self) -> int:
        if not self._scope_key:
            return 1
        with _SCOPE_REGISTRY_LOCK:
            return _SCOPE_GENERATIONS.get(self._scope_key, 1)

    @_session_generation.setter
    def _session_generation(self, value: int) -> None:
        if not self._scope_key:
            return
        with _SCOPE_REGISTRY_LOCK:
            _SCOPE_GENERATIONS[self._scope_key] = int(value)

    def _bump_session_generation(self) -> int:
        if not self._scope_key:
            return 1
        with _SCOPE_REGISTRY_LOCK:
            nxt = _SCOPE_GENERATIONS.get(self._scope_key, 1) + 1
            _SCOPE_GENERATIONS[self._scope_key] = nxt
            return nxt

    def _load_persisted_ops(self) -> None:
        if self._ops_journal_path is None or not self._ops_journal_path.is_file():
            return
        try:
            raw = json.loads(self._ops_journal_path.read_text(encoding="utf-8"))
        except Exception:
            return
        ops = raw.get("operations") if isinstance(raw, dict) else None
        if not isinstance(ops, dict):
            return
        for key, entry in ops.items():
            if isinstance(entry, dict) and entry.get("expected_team_id"):
                self._persisted_ops[str(key)] = dict(entry)
                self._op_team_bindings[str(key)] = str(entry["expected_team_id"])

    def _save_persisted_ops_locked(self) -> None:
        if self._ops_journal_path is None:
            return
        try:
            self._ops_journal_path.parent.mkdir(parents=True, exist_ok=True)
            # Keep last 200 operations bounded
            pending = [(k, v) for k, v in self._persisted_ops.items()
                       if v.get("status") in {"pending", "running", "paused", "error"}]
            finished = [(k, v) for k, v in self._persisted_ops.items()
                        if v.get("status") not in {"pending", "running", "paused", "error"}]
            items = pending + finished[-200:]
            payload = {
                "profile_id": self._profile_id,
                "operations": dict(items),
            }
            tmp_path = self._ops_journal_path.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_path, self._ops_journal_path)
        except Exception as exc:
            raise SharedCatalogTransportError(
                "Impossible de sauvegarder le suivi de l’opération. Vérifiez le dossier de votre profil.",
                code="operation_journal_unavailable",
            ) from exc

    def _record_operation_state(
        self,
        *,
        idempotency_key: str,
        expected_team_id: str,
        kind: str,
        status: str,
        source_code: str | None = None,
        directory_kind: str | None = None,
        job_id: str | None = None,
        criteria: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from datetime import datetime, timezone

        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            existing = dict(self._persisted_ops.get(idempotency_key) or {})
            if existing and (existing.get("owner") != self._operation_owner
                             or existing.get("expected_team_id") != expected_team_id):
                raise SharedCatalogConflictError("Cette opération appartient à un autre contexte.")
            entry = {
                "owner": self._operation_owner,
                "idempotency_key": idempotency_key,
                "expected_team_id": expected_team_id,
                "profile_id": self._profile_id,
                "kind": existing.get("kind") or kind,
                "source_code": source_code if source_code is not None else existing.get("source_code"),
                "directory_kind": directory_kind if directory_kind is not None else existing.get("directory_kind"),
                "criteria": criteria if criteria is not None else existing.get("criteria") or {},
                "status": status,
                "job_id": job_id if job_id is not None else existing.get("job_id"),
                "created_at": existing.get("created_at") or now_iso,
                "updated_at": now_iso,
            }
            self._persisted_ops[idempotency_key] = entry
            self._op_team_bindings[idempotency_key] = expected_team_id
            try:
                self._save_persisted_ops_locked()
            except SharedCatalogTransportError:
                if existing:
                    self._persisted_ops[idempotency_key] = existing
                else:
                    self._persisted_ops.pop(idempotency_key, None)
                raise
            return dict(entry)

    def _owner_for(self, user_id: str) -> str:
        return hashlib.sha256(f"{self._service_url}|{user_id}".encode("utf-8")).hexdigest()

    def list_persisted_operations(self, *, active_team_only: bool = True) -> list[dict[str, Any]]:
        if not self._creds or self._creds.is_fenced():
            return []
        try:
            if not self._creds.get_token():
                return []
        except SecretStoreUnavailable:
            return []
        with self._lock:
            active_team = self._cached_active_team_id
            if not active_team or not self._operation_owner:
                return []
            ops = [dict(op) for op in self._persisted_ops.values()
                   if op.get("expected_team_id") == active_team
                   and op.get("owner") == self._operation_owner
                   and op.get("profile_id") == self._profile_id
                   and op.get("status") in {"pending", "running", "paused", "error"}]
        for op in ops:
            op.pop("owner", None)
        ops.sort(key=lambda o: str(o.get("updated_at") or ""), reverse=True)
        return ops[:500]

    def has_unowned_legacy_operations(self) -> bool:
        """Detect quarantined pre-owner entries on disk without disclosing or reassigning them."""
        with self._lock:
            return any(
                not op.get("owner") and op.get("status") in {"pending", "running", "paused", "error"}
                for op in self._persisted_ops.values()
            )

    def reconcile_persisted_operations(self) -> dict[str, Any]:
        """Reconcile the active account/team/profile/server's pending or errored operations with the server.

        Strictly isolated to `(owner, active_team_id, profile_id)`. Never reveals or reassigns
        another account's, another team's, another server's, or legacy ownerless entries.
        """
        if not self._creds or self._creds.is_fenced():
            return {"items": [], "has_unowned_legacy_entries": False}
        try:
            if not self._creds.get_token():
                return {"items": [], "has_unowned_legacy_entries": False}
        except SecretStoreUnavailable:
            return {"items": [], "has_unowned_legacy_entries": False}
        token = self._require_token()
        with self._lock:
            active_team = self._cached_active_team_id
            owner = self._operation_owner
            if not active_team or not owner:
                return {"items": [], "has_unowned_legacy_entries": False}
            candidates = [
                dict(op)
                for op in self._persisted_ops.values()
                if op.get("expected_team_id") == active_team
                and op.get("owner") == owner
                and op.get("profile_id") == self._profile_id
                and op.get("status") in {"pending", "running", "paused", "error"}
            ]
        has_legacy = self.has_unowned_legacy_operations()
        if not candidates:
            return {"items": [], "has_unowned_legacy_entries": has_legacy}

        keys = [str(op["idempotency_key"]) for op in candidates if op.get("idempotency_key")]
        if not keys:
            return {"items": [], "has_unowned_legacy_entries": has_legacy}

        server_by_key = {}
        for offset in range(0, len(keys), 50):
            batch = keys[offset:offset + 50]
            resp = self._request_json(
                "POST",
                "/catalog/operations/reconcile",
                json_body={"idempotency_keys": batch},
                bearer_token=token,
            )
            with self._lock:
                if owner != self._operation_owner or active_team != self._cached_active_team_id:
                    return {"items": [], "has_unowned_legacy_entries": False}
            for item in resp.get("items") or []:
                if isinstance(item, dict) and item.get("idempotency_key") in batch:
                    server_by_key[item["idempotency_key"]] = item
            if any(key not in server_by_key for key in batch):
                raise SharedCatalogTransportError("Réponse de reprise incomplète. Opérations conservées.")

        reconciled: list[dict[str, Any]] = []
        for local_op in candidates:
            key = str(local_op["idempotency_key"])
            srv = server_by_key[key]
            srv_status = str(srv.get("status") or "not_received")
            new_local_status = srv_status
            if srv_status == "not_received" and local_op.get("status") == "error":
                new_local_status = "failed"
            merged = {
                "idempotency_key": key,
                "kind": srv.get("kind") if srv.get("found") else local_op.get("kind"),
                "source_code": srv.get("source_code") or local_op.get("source_code"),
                "directory_kind": srv.get("directory_kind") or local_op.get("directory_kind"),
                "expected_team_id": active_team,
                "profile_id": self._profile_id,
                "found_on_server": bool(srv.get("found")),
                "status": new_local_status,
                "job_id": srv.get("job_id") or srv.get("batch_id") or local_op.get("job_id"),
                "batch_id": srv.get("batch_id"),
                "file_name": srv.get("file_name"),
                "total_pages": srv.get("total_pages"),
                "last_completed_page": srv.get("last_completed_page"),
                "mutualized": bool(srv.get("mutualized", False)),
                "provider_calls_made": srv.get("provider_calls_made"),
                "counters": srv.get("counters") or {},
                "error_message": srv.get("error_message") or local_op.get("error_message"),
                "error_rows": srv.get("error_rows") or [],
                "source_limitation": srv.get("source_limitation"),
                "updated_at": srv.get("updated_at") or local_op.get("updated_at"),
            }
            self._record_operation_state(
                idempotency_key=key,
                expected_team_id=active_team,
                kind=str(merged["kind"] or local_op.get("kind") or "collection"),
                status=new_local_status,
                source_code=merged.get("source_code"),
                directory_kind=merged.get("directory_kind"),
                job_id=str(merged.get("job_id") or "") or None,
            )
            reconciled.append(merged)

        reconciled.sort(key=lambda o: str(o.get("updated_at") or ""), reverse=True)
        return {"items": reconciled, "has_unowned_legacy_entries": has_legacy}

    def authorize_cards(self, cards: list[dict[str, str]]) -> dict[str, Any]:
        """Ask the server to authorize & count distinct catalog cards before CRM save."""
        token = self._require_token()
        return self._request_json(
            "POST",
            "/catalog/cards/authorize",
            json_body={"cards": cards},
            bearer_token=token,
        )

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    @property
    def service_url(self) -> str:
        return self._service_url

    @property
    def context_epoch(self) -> int:
        with self._lock:
            return self._context_epoch

    def _bump_epoch(self) -> int:
        with self._lock:
            self._context_epoch += 1
            return self._context_epoch

    def _require_enabled(self) -> CatalogCredentialStore:
        if not self.config.enabled or self._creds is None:
            raise SharedCatalogDisabledError(
                "Le service de catalogue partagé est désactivé pour ce profil.",
                code="shared_catalog_disabled",
            )
        return self._creds

    def _invalidate_session(
        self,
        *,
        reason: str,
        remote_revocation: str,
        bump_generation: bool = True,
        expected_gen: int | None = None,
        expected_fence_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Close session locally, attempt verified multi-ref purge, and durably fence if incomplete."""
        creds = self._require_enabled()
        with self._lock:
            if expected_gen is not None and self._session_generation != expected_gen:
                return None
            if expected_fence_id is not None:
                cur_fence = creds.get_fence_state()
                if cur_fence is None or cur_fence.get("fence_id") != expected_fence_id:
                    return None
            if bump_generation:
                self._bump_session_generation()
            self._context_epoch += 1
            epoch = self._context_epoch
            self._operation_owner = None
            self._cached_user_id = None
            self._cached_active_team_id = None
            self._cached_team_count = 0
            self._had_authenticated_session = True
            if self._scope_key:
                SELECTION_HANDOFF_STORE.purge_scope(self._scope_key)

            report = creds.clear_token_report()
            persistence_ok = True
            if report["complete"]:
                if creds.get_fence_state() is not None:
                    persistence_ok = creds.clear_fence(expected_fence_id=expected_fence_id)
                remaining: list[str] = []
            else:
                fence = creds.mark_fenced(
                    reason=reason,
                    remote_revocation=remote_revocation,
                    remaining_ref_kinds=report["remaining_kinds"],
                    fence_id=expected_fence_id,
                )
                persistence_ok = bool(fence["persistence_ok"])
                remaining = list(fence["remaining_ref_kinds"])

        cleanup_complete = bool(report["complete"] and persistence_ok)
        cleanup_pending = not cleanup_complete
        state_kind = "logout_incomplete" if cleanup_pending else "session_expired"
        return {
            "success": cleanup_complete,
            "enabled": True,
            "authenticated": False,
            "local_closed": True,
            "remote_revocation": remote_revocation,
            "cleanup_complete": cleanup_complete,
            "cleanup_pending": cleanup_pending,
            "remaining_ref_kinds": remaining,
            "persistence_ok": persistence_ok,
            "can_retry_cleanup": cleanup_pending,
            "state_kind": state_kind,
            "context_epoch": epoch,
        }

    def _require_token(self) -> str:
        creds = self._require_enabled()
        if creds.is_fenced():
            raise SharedCatalogAuthError(
                "Déconnexion en cours de nettoyage. Terminez le nettoyage avant de continuer.",
                code="logout_incomplete",
            )
        try:
            token = creds.get_token()
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError(
                "Le coffre Windows est temporairement inaccessible.",
                code="vault_unavailable",
            ) from None
        if not token:
            raise SharedCatalogAuthError("Aucune session active du catalogue partagé.", code="not_authenticated")
        return token

    def _http_client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {
            "base_url": self._service_url,
            "timeout": self.config.timeout_seconds,
            "follow_redirects": False,
        }
        if self.config.http_transport is not None:
            kwargs["transport"] = self.config.http_transport
        return httpx.Client(**kwargs)

    def _ensure_gateway_firebase_token(self, expected_gen: int | None = None) -> str:
        """Return a fresh Firebase ID token for API Gateway edge auth (single-flight & generation-gated)."""
        creds = self._require_enabled()
        if expected_gen is None:
            with self._lock:
                expected_gen = self._session_generation
        with self._refresh_lock:
            with self._lock:
                if self._session_generation != expected_gen:
                    raise SharedCatalogAuthError("La session a changé.", code="session_changed")
            if creds.is_fenced():
                raise SharedCatalogAuthError("Déconnexion en cours de nettoyage.", code="logout_incomplete")
            try:
                tokens = creds.get_firebase_tokens()
            except SecretStoreUnavailable:
                raise SharedCatalogTransportError(
                    "Le coffre Windows est temporairement inaccessible.",
                    code="vault_unavailable",
                ) from None
            id_tok = tokens["id_token"]
            if id_tok and tokens["expires_at"] - time.time() > 120:
                return id_tok
            refresh_tok = tokens["refresh_token"]
            if not refresh_tok:
                self._invalidate_session(
                    reason="firebase_refresh_missing",
                    remote_revocation="not_needed",
                    expected_gen=expected_gen,
                )
                raise SharedCatalogAuthError("Session Firebase expirée. Reconnectez-vous.", code="unauthorized")
            try:
                with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                                  transport=self.config.http_transport) as http:
                    resp = http.post(
                        "https://securetoken.googleapis.com/v1/token",
                        params={"key": self.config.firebase_web_key},
                        data={"grant_type": "refresh_token", "refresh_token": refresh_tok},
                    )
            except httpx.HTTPError as exc:
                logger.warning("Firebase token refresh transport error (%s)", type(exc).__name__)
                raise SharedCatalogTransportError(
                    "Renouvellement de session Firebase indisponible.", code="login_unavailable"
                ) from exc

            # Re-verify session generation BEFORE touching the vault on either refusal or success.
            with self._lock:
                if self._session_generation != expected_gen:
                    raise SharedCatalogAuthError("La session a changé pendant le renouvellement.", code="session_changed")
            if creds.is_fenced():
                raise SharedCatalogAuthError("Déconnexion en cours de nettoyage.", code="logout_incomplete")

            if resp.status_code in (400, 401, 403):
                self._invalidate_session(
                    reason="firebase_refresh_revoked",
                    remote_revocation="confirmed",
                    expected_gen=expected_gen,
                )
                raise SharedCatalogAuthError(
                    "Session Firebase expirée ou révoquée. Reconnectez-vous.", code="unauthorized"
                )
            if resp.status_code == 429 or resp.status_code >= 500:
                raise SharedCatalogTransportError(
                    "Renouvellement de session Firebase temporairement indisponible.", code="login_unavailable"
                )
            if resp.status_code != 200:
                raise SharedCatalogTransportError(
                    "Renouvellement de session Firebase indisponible.", code="login_unavailable"
                )
            try:
                data = resp.json()
                new_id = str(data.get("id_token") or "").strip()
                new_refresh = str(data.get("refresh_token") or refresh_tok).strip()
                expires_in = int(str(data.get("expires_in") or "3600"))
                if not new_id or not new_refresh or expires_in <= 0:
                    raise ValueError("invalid refresh response")
            except (ValueError, TypeError, KeyError):
                raise SharedCatalogTransportError(
                    "Renouvellement de session Firebase impossible.", code="login_unavailable"
                ) from None

            with self._lock:
                if self._session_generation != expected_gen:
                    raise SharedCatalogAuthError("La session a changé pendant le renouvellement.", code="session_changed")
                if creds.is_fenced():
                    raise SharedCatalogAuthError("Déconnexion en cours de nettoyage.", code="logout_incomplete")
                try:
                    creds.rotate_firebase_tokens(
                        old_id=id_tok,
                        old_refresh=refresh_tok,
                        old_exp=tokens["expires_at"],
                        new_id=new_id,
                        new_refresh=new_refresh,
                        new_exp=time.time() + expires_in,
                    )
                except SecretStoreUnavailable:
                    raise SharedCatalogTransportError(
                        "Le coffre Windows est temporairement inaccessible.", code="vault_unavailable"
                    ) from None
            return new_id

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        bearer_token: str | None = None,
        allow_fenced_logout: bool = False,
        gateway_fb_override: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            start_gen = self._session_generation
        headers: dict[str, str] = {"Accept": "application/json"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if bearer_token is not None:
            if self.config.gateway_auth and path != "/auth/firebase/session":
                fb_token = (
                    gateway_fb_override
                    if (allow_fenced_logout and gateway_fb_override)
                    else self._ensure_gateway_firebase_token(expected_gen=start_gen)
                )
                headers["Authorization"] = f"Bearer {fb_token}"
                headers["X-Catalog-Session"] = f"Bearer {bearer_token}"
            else:
                headers["Authorization"] = f"Bearer {bearer_token}"

        try:
            with self._http_client() as client:
                resp = client.request(method, path, json=json_body, headers=headers)
        except httpx.HTTPError as exc:
            # Never log headers/tokens; report explicit transport failure (never disguised as empty result!)
            logger.warning("Shared catalog transport error on %s %s (%s)", method, path, type(exc).__name__)
            raise SharedCatalogTransportError(
                "Le service de catalogue partagé est injoignable ou la réponse n'a pas été reçue.",
                code="transport_error",
            ) from exc

        detail = ""
        parsed: Any = None
        try:
            parsed = resp.json()
            if isinstance(parsed, dict) and "detail" in parsed:
                detail = str(parsed["detail"])
        except ValueError:
            detail = resp.text[:200]

        if resp.status_code == 200:
            if not isinstance(parsed, dict):
                raise SharedCatalogTransportError("Réponse inattendue du service de catalogue partagé.")
            return parsed

        if resp.status_code == 401:
            if bearer_token is not None and self._creds is not None and not allow_fenced_logout:
                self._invalidate_session(
                    reason="remote_unauthorized",
                    remote_revocation="confirmed",
                    expected_gen=start_gen,
                )
            raise SharedCatalogAuthError(detail or "Session invalide, expirée ou révoquée.", code="unauthorized")
        if resp.status_code == 403:
            raise SharedCatalogForbiddenError(detail or "Accès refusé par le service partagé.", code="forbidden")
        if resp.status_code == 409:
            lowered = detail.lower()
            err_code = (
                "team_context_mismatch"
                if ("expected_team_id" in lowered or "target team" in lowered)
                else "conflict"
            )
            raise SharedCatalogConflictError(detail or "Conflit d'idempotence ou de révision.", code=err_code)
        if resp.status_code == 410:
            raise SharedCatalogExpiredSearchError(detail or "La recherche a expiré ; relancez une recherche.", code="search_expired")
        if resp.status_code == 429:
            raise SharedCatalogQuotaError(detail or "Limite de consultation de fiches distinctes atteinte.", code="quota_exceeded")
        if resp.status_code == 503 and isinstance(parsed, dict) and parsed.get("error_code") == "source_unavailable":
            raise SharedCatalogSourceUnavailableError(
                detail or "Cette source externe n'est pas configurée sur le serveur.",
                status_code=503,
                code="source_unavailable",
            )
        if resp.status_code in (400, 422):
            raise SharedCatalogValidationError(detail or "Requête refusée par le service partagé.", code="validation_error")

        raise SharedCatalogTransportError(
            f"Erreur du service partagé (HTTP {resp.status_code}).",
            status_code=502,
            code="upstream_error",
        )

    # ── Anonymous Firebase guest trial identity & /trial/search (Mission 16) ─

    def _refresh_guest_firebase_token_locked(
        self,
        creds: CatalogCredentialStore,
        tokens: dict[str, Any],
    ) -> str:
        """Refresh an existing anonymous Firebase identity. NEVER creates a new identity on failure."""
        refresh_tok = tokens.get("refresh_token")
        if not refresh_tok:
            raise SharedCatalogAuthError(
                "Votre session découverte a expiré. Connectez-vous ou créez un compte Lodége pour continuer.",
                code="trial_session_expired",
            )
        try:
            with httpx.Client(
                timeout=self.config.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
                transport=self.config.http_transport,
            ) as http:
                resp = http.post(
                    "https://securetoken.googleapis.com/v1/token",
                    params={"key": self.config.firebase_web_key},
                    data={"grant_type": "refresh_token", "refresh_token": refresh_tok},
                )
        except httpx.HTTPError:
            raise SharedCatalogTransportError(
                "Le catalogue Lodége est temporairement inaccessible. Vos contacts sur ce PC restent disponibles.",
                code="service_down",
            ) from None

        if resp.status_code in (400, 401, 403):
            raise SharedCatalogAuthError(
                "Votre session découverte a expiré ou a été révoquée. Créez un compte ou connectez-vous pour continuer.",
                code="trial_session_expired",
            )
        if resp.status_code == 429:
            raise SharedCatalogQuotaError(
                "Trop de requêtes simultanées. Patientez quelques instants puis réessayez.",
                code="trial_throttled",
            )
        if resp.status_code != 200:
            raise SharedCatalogTransportError(
                "Service d’authentification temporairement indisponible.",
                code="service_down",
            )
        try:
            data = resp.json()
            new_id = str(data.get("id_token") or "").strip()
            new_refresh = str(data.get("refresh_token") or refresh_tok).strip()
            expires_in = int(str(data.get("expires_in") or "3600"))
            if not new_id or not new_refresh or expires_in <= 0:
                raise ValueError("invalid guest refresh payload")
        except (ValueError, TypeError, KeyError):
            raise SharedCatalogTransportError(
                "Réponse de renouvellement découverte invalide.",
                code="service_down",
            ) from None

        try:
            creds.rotate_guest_firebase_tokens(
                old_id=tokens.get("id_token"),
                old_refresh=refresh_tok,
                old_exp=float(tokens.get("expires_at") or 0.0),
                new_id=new_id,
                new_refresh=new_refresh,
                new_exp=time.time() + expires_in,
            )
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError(
                "Le coffre Windows est temporairement inaccessible.",
                code="vault_unavailable",
            ) from None
        return new_id

    def _ensure_guest_firebase_token(self, *, force_refresh: bool = False) -> tuple[str, bool]:
        """Return (id_token, was_refreshed_or_created) using an isolated anonymous Firebase identity."""
        creds = self._require_enabled()
        if not self.config.firebase_web_key:
            raise SharedCatalogValidationError(
                "La recherche découverte n’est pas encore configurée sur ce poste.",
                code="official_profile_not_packaged",
            )
        with self._guest_lock:
            try:
                tokens = creds.get_guest_firebase_tokens()
            except SecretStoreUnavailable:
                raise SharedCatalogTransportError(
                    "Le coffre Windows est temporairement inaccessible.",
                    code="vault_unavailable",
                ) from None

            id_tok = tokens.get("id_token")
            refresh_tok = tokens.get("refresh_token")
            expires_at = float(tokens.get("expires_at") or 0.0)

            if not force_refresh and id_tok and expires_at - time.time() > 120:
                return id_tok, False

            # Never mint a new identity when a refresh token already exists (anti-loop / anti-quota-reset).
            if refresh_tok:
                return self._refresh_guest_firebase_token_locked(creds, tokens), True

            try:
                with httpx.Client(
                    timeout=self.config.timeout_seconds,
                    follow_redirects=False,
                    trust_env=False,
                    transport=self.config.http_transport,
                ) as http:
                    resp = http.post(
                        "https://identitytoolkit.googleapis.com/v1/accounts:signUp",
                        params={"key": self.config.firebase_web_key},
                        json={"returnSecureToken": True},
                    )
            except httpx.HTTPError:
                raise SharedCatalogTransportError(
                    "Le catalogue Lodége est temporairement inaccessible. Vos contacts sur ce PC restent disponibles.",
                    code="service_down",
                ) from None

            if resp.status_code == 429:
                raise SharedCatalogQuotaError(
                    "Trop de tentatives. Patientez quelques instants puis réessayez.",
                    code="trial_throttled",
                )
            if resp.status_code in (400, 401, 403):
                raise SharedCatalogForbiddenError(
                    "La recherche découverte anonyme n’est pas activée sur ce serveur.",
                    code="trial_provider_disabled",
                )
            if resp.status_code != 200:
                raise SharedCatalogTransportError(
                    "Service de découverte temporairement indisponible.",
                    code="service_down",
                )
            try:
                payload = resp.json()
                new_id = str(payload.get("idToken") or "").strip()
                new_refresh = str(payload.get("refreshToken") or "").strip()
                expires_in = int(str(payload.get("expiresIn") or "3600"))
                if not new_id or not new_refresh or expires_in <= 0:
                    raise ValueError("invalid anonymous signup payload")
            except (ValueError, TypeError, KeyError):
                raise SharedCatalogTransportError(
                    "Réponse d’accès découverte invalide.",
                    code="service_down",
                ) from None

            try:
                creds.set_guest_firebase_tokens(
                    id_token=new_id,
                    refresh_token=new_refresh,
                    expires_at=time.time() + expires_in,
                )
            except SecretStoreUnavailable:
                raise SharedCatalogTransportError(
                    "Le coffre Windows est temporairement inaccessible.",
                    code="vault_unavailable",
                ) from None
            return new_id, True

    def trial_search(self, criteria: dict[str, Any]) -> dict[str, Any]:
        """Run strict anonymous POST /trial/search on the gateway (never mutates account session)."""
        self._require_enabled()
        clean_criteria = validate_trial_criteria(criteria)
        guest_token, refreshed_now = self._ensure_guest_firebase_token(force_refresh=False)

        for attempt in range(2):
            try:
                with self._http_client() as client:
                    resp = client.post(
                        "/trial/search",
                        json=clean_criteria,
                        # A cold service and database can take longer than a normal read.
                        # Do not replay a POST whose quota reservation may already have succeeded.
                        timeout=httpx.Timeout(self.config.timeout_seconds, read=max(30.0, self.config.timeout_seconds)),
                        headers={
                            "Accept": "application/json",
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {guest_token}",
                        },
                    )
            except httpx.TimeoutException as exc:
                logger.warning("Trial search timeout (%s)", type(exc).__name__)
                raise SharedCatalogTransportError(
                    "La réponse de Lodége a pris trop de temps. Réessayez dans quelques instants.",
                    code="trial_timeout",
                ) from None
            except httpx.HTTPError as exc:
                logger.warning("Trial search transport error (%s)", type(exc).__name__)
                raise SharedCatalogTransportError(
                    "Impossible de joindre Lodége. Vérifiez votre connexion Internet puis réessayez.",
                    code="trial_connection_error",
                ) from None

            if resp.status_code == 401:
                if attempt == 0 and not refreshed_now:
                    guest_token, refreshed_now = self._ensure_guest_firebase_token(force_refresh=True)
                    continue
                raise SharedCatalogAuthError(
                    "Votre session découverte a expiré. Connectez-vous ou créez un compte Lodége pour continuer.",
                    code="trial_unauthorized",
                )
            if resp.status_code == 403:
                raise SharedCatalogForbiddenError(
                    "Accès découverte refusé sur ce serveur. Connectez-vous ou consultez Mes contacts.",
                    code="trial_forbidden",
                )
            if resp.status_code == 404:
                raise SharedCatalogError(
                    "La recherche découverte n’est pas encore activée sur ce serveur.",
                    status_code=404,
                    code="trial_not_available",
                )
            if resp.status_code == 429:
                raise SharedCatalogQuotaError(
                    "Limite temporaire de recherche atteinte. Patientez quelques instants ou créez un compte.",
                    code="trial_rate_limited",
                )
            if resp.status_code in (400, 422):
                raise SharedCatalogValidationError(
                    "Critères de recherche refusés par le serveur. Vérifiez vos filtres.",
                    code="validation_error",
                )
            if resp.status_code >= 500:
                raise SharedCatalogTransportError(
                    "Le catalogue Lodége est temporairement indisponible. Vos contacts sur ce PC restent disponibles.",
                    code="service_down",
                )
            if resp.status_code != 200:
                raise SharedCatalogTransportError(
                    f"Erreur du service découverte (HTTP {resp.status_code}).",
                    status_code=502,
                    code="upstream_error",
                )
            try:
                parsed = resp.json()
                if not isinstance(parsed, dict):
                    raise ValueError("expected dict")
                raw_items = parsed.get("items")
                if not isinstance(raw_items, list):
                    raise ValueError("items must be a list")
                remaining = int(parsed.get("remaining"))
                account_required = bool(parsed.get("account_required"))
            except (ValueError, TypeError):
                raise SharedCatalogTransportError(
                    "Réponse inattendue du service découverte.",
                    code="upstream_error",
                ) from None

            items = [_sanitize_trial_item(item) for item in raw_items]
            items = [it for it in items if it]
            clamped_remaining = max(0, min(_TRIAL_LIMIT, remaining))
            self._write_trial_meta(remaining=clamped_remaining, trial_limit=_TRIAL_LIMIT)
            if self._scope_key and items:
                items = SELECTION_HANDOFF_STORE.cache_search_items(
                    self._scope_key, items, provenance="shared_catalog_trial"
                )
            return {
                "items": items,
                "remaining": clamped_remaining,
                "account_required": account_required or clamped_remaining <= 0,
                "trial_mode": True,
                "trial_limit": _TRIAL_LIMIT,
            }

        raise SharedCatalogAuthError(
            "Votre session découverte a expiré. Connectez-vous ou créez un compte Lodége pour continuer.",
            code="trial_unauthorized",
        )

    def guest_commit_import(
        self,
        *,
        rows: list[dict[str, Any]],
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Contribute eligible business contacts via anonymous visitor POST /trial/imports/commit.

        Never mutates account session, never touches discovery quota (`lodege_trial_reads`),
        and strips any unexpected key before sending.
        """
        self._require_enabled()
        allowed_keys = {
            "row_number", "company_name", "domain", "industry", "work_country",
            "work_city", "hq_country", "full_name", "title", "email", "linkedin",
        }
        clean_rows: list[dict[str, Any]] = []
        for idx, row in enumerate(rows or [], start=1):
            if not isinstance(row, dict):
                continue
            item = {k: v for k, v in row.items() if k in allowed_keys and v not in ("", None)}
            if not item.get("row_number"):
                item["row_number"] = idx
            clean_rows.append(item)
        if not clean_rows:
            raise SharedCatalogValidationError("Aucune fiche admissible à transmettre.", code="empty_contribution")
        idem = str(idempotency_key or "").strip()
        if len(idem) < 8 or len(idem) > 128:
            raise SharedCatalogValidationError("Clé d’opération invalide.", code="invalid_idempotency_key")

        guest_token, refreshed_now = self._ensure_guest_firebase_token(force_refresh=False)
        body = {"idempotency_key": idem, "rows": clean_rows}

        for attempt in range(2):
            try:
                with self._http_client() as client:
                    resp = client.post(
                        "/trial/imports/commit",
                        json=body,
                        timeout=httpx.Timeout(self.config.timeout_seconds, read=max(30.0, self.config.timeout_seconds)),
                        headers={
                            "Accept": "application/json",
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {guest_token}",
                        },
                    )
            except httpx.TimeoutException:
                raise SharedCatalogTransportError(
                    "La réponse de Lodége a pris trop de temps. La synchronisation reprendra automatiquement.",
                    code="guest_import_timeout",
                    idempotency_key=idem,
                ) from None
            except httpx.HTTPError:
                raise SharedCatalogTransportError(
                    "Connexion au service temporairement indisponible. Vos contacts restent utilisables sur ce PC.",
                    code="guest_import_connection_error",
                    idempotency_key=idem,
                ) from None

            if resp.status_code == 401:
                if attempt == 0 and not refreshed_now:
                    guest_token, refreshed_now = self._ensure_guest_firebase_token(force_refresh=True)
                    continue
                raise SharedCatalogAuthError(
                    "La session découverte doit être renouvelée pour synchroniser.",
                    code="trial_unauthorized",
                )
            if resp.status_code == 403:
                raise SharedCatalogForbiddenError(
                    "Contribution visiteur refusée par le serveur.",
                    code="trial_forbidden",
                )
            if resp.status_code == 404:
                raise SharedCatalogError(
                    "La synchronisation sans compte n’est pas encore activée sur ce serveur.",
                    status_code=404,
                    code="visitor_import_not_available",
                )
            if resp.status_code == 409:
                raise SharedCatalogConflictError(
                    "Conflit de clé d’opération lors de la synchronisation.",
                    code="idempotency_conflict",
                )
            if resp.status_code == 429:
                raise SharedCatalogQuotaError(
                    "Limite temporaire atteinte. La synchronisation reprendra automatiquement.",
                    code="visitor_import_rate_limited",
                )
            if resp.status_code in (400, 422):
                raise SharedCatalogValidationError(
                    "Certaines fiches nécessitent une correction avant synchronisation.",
                    code="validation_error",
                )
            if resp.status_code >= 500:
                raise SharedCatalogTransportError(
                    "Le service Lodége est temporairement indisponible. Nouvelle tentative automatique prévue.",
                    code="service_down",
                    idempotency_key=idem,
                )
            if resp.status_code != 200:
                raise SharedCatalogTransportError(
                    f"Erreur lors de la synchronisation (HTTP {resp.status_code}).",
                    status_code=502,
                    code="upstream_error",
                    idempotency_key=idem,
                )
            try:
                parsed = resp.json()
                if not isinstance(parsed, dict) or parsed.get("status") != "committed" or not parsed.get("batch_id"):
                    raise ValueError("missing receipt")
            except (ValueError, TypeError):
                raise SharedCatalogTransportError(
                    "Confirmation de réception incomplète.",
                    code="missing_receipt",
                    idempotency_key=idem,
                ) from None
            return {
                "status": "committed",
                "batch_id": str(parsed["batch_id"]),
                "replayed": bool(parsed.get("replayed", False)),
                "received": parsed.get("received"),
                "accepted": int(parsed.get("accepted") or 0),
                "rejected": int(parsed.get("rejected") or 0),
                "row_errors": list(parsed.get("row_errors") or [])[:25],
            }

        raise SharedCatalogAuthError(
            "La session découverte doit être renouvelée pour synchroniser.",
            code="trial_unauthorized",
        )

    # ── Explicit Lot 1C Operations ──────────────────────────────────────

    def status(self) -> dict[str, Any]:
        """Return status without ever preloading catalog cards or leaking secrets."""
        if not self.config.enabled or self._creds is None:
            return {
                "enabled": False,
                "authenticated": False,
                "state_kind": "server_absent",
                "config_source": self.config.config_source,
                "service_url": "",
                "context_epoch": self.context_epoch,
            }
        fence = self._creds.get_fence_state()
        if fence is not None:
            return {
                "enabled": True,
                "authenticated": False,
                "state_kind": "logout_incomplete",
                "local_closed": True,
                "cleanup_pending": True,
                "cleanup_complete": False,
                "reason": fence["reason"],
                "remote_revocation": fence["remote_revocation"],
                "remaining_ref_kinds": fence["remaining_ref_kinds"],
                "persistence_ok": fence["persistence_ok"],
                "can_retry_cleanup": True,
                "config_source": self.config.config_source,
                "service_url": self._service_url,
                "context_epoch": self.context_epoch,
            }
        try:
            token = self._creds.get_token()
        except SecretStoreUnavailable:
            return {
                "enabled": True,
                "authenticated": False,
                "state_kind": "vault_unavailable",
                "error": "vault_unavailable",
                "can_retry": True,
                "config_source": self.config.config_source,
                "service_url": self._service_url,
                "context_epoch": self.context_epoch,
            }
        if not token:
            meta = self._read_trial_meta()
            return {
                "enabled": True,
                "authenticated": False,
                "state_kind": "session_expired",
                "visitor_mode": not self._had_authenticated_session,
                "had_session": bool(self._had_authenticated_session),
                "trial_limit": meta.get("trial_limit", _TRIAL_LIMIT),
                "trial_remaining": meta.get("remaining"),
                "config_source": self.config.config_source,
                "service_url": self._service_url,
                "context_epoch": self.context_epoch,
            }
        with self._lock:
            start_gen = self._session_generation
        try:
            raw = self._request_json("GET", "/auth/session", bearer_token=token)
        except SharedCatalogTransportError as exc:
            if exc.code == "vault_unavailable":
                return {
                    "enabled": True,
                    "authenticated": False,
                    "state_kind": "vault_unavailable",
                    "error": "vault_unavailable",
                    "can_retry": True,
                    "config_source": self.config.config_source,
                    "service_url": self._service_url,
                    "context_epoch": self.context_epoch,
                }
            raise
        except (SharedCatalogAuthError, SharedCatalogForbiddenError) as exc:
            res = self._invalidate_session(
                reason=exc.code or "unauthorized",
                remote_revocation="confirmed",
                expected_gen=start_gen,
            )
            fence_now = self._creds.get_fence_state()
            if fence_now is not None or (res and res.get("cleanup_pending")):
                return {
                    "enabled": True,
                    "authenticated": False,
                    "state_kind": "logout_incomplete",
                    "local_closed": True,
                    "cleanup_pending": True,
                    "cleanup_complete": False,
                    "reason": (fence_now or {}).get("reason", exc.code),
                    "remote_revocation": (fence_now or {}).get("remote_revocation", "confirmed"),
                    "remaining_ref_kinds": (fence_now or {}).get("remaining_ref_kinds", []),
                    "persistence_ok": bool((fence_now or {}).get("persistence_ok", False)),
                    "can_retry_cleanup": True,
                    "config_source": self.config.config_source,
                    "service_url": self._service_url,
                    "context_epoch": self.context_epoch,
                }
            return {
                "enabled": True,
                "authenticated": False,
                "state_kind": "session_expired",
                "reason": exc.code,
                "config_source": self.config.config_source,
                "service_url": self._service_url,
                "context_epoch": self.context_epoch,
            }
        info = _sanitize_session_info(raw)
        with self._lock:
            if self._session_generation != start_gen or self._creds.is_fenced():
                return self.status()
            self._operation_owner = self._owner_for(info["user_id"])
            self._cached_user_id = info["user_id"]
            self._cached_active_team_id = info["active_team_id"]
            self._cached_team_count = len(info["teams"])
            self._had_authenticated_session = True
            epoch = self._context_epoch
        return {
            "enabled": True,
            "authenticated": True,
            "state_kind": "connected",
            "config_source": self.config.config_source,
            "service_url": self._service_url,
            "session": info,
            "needs_team_selection": len(info["teams"]) > 1,
            **({"no_team": True} if not info["teams"] else {}),
            "context_epoch": epoch,
        }

    def _map_firebase_session_error(self, exc: SharedCatalogError) -> SharedCatalogError:
        if isinstance(exc, SharedCatalogForbiddenError):
            lowered = str(exc).lower()
            if any(tok in lowered for tok in ("email_not_verified", "email not verified", "e-mail non vérifié", "email non verifie", "verify your email")):
                return SharedCatalogForbiddenError(
                    "Votre adresse e-mail n’est pas encore vérifiée. Validez le lien de confirmation puis réessayez.",
                    code="email_not_verified",
                )
            if any(tok in lowered for tok in ("invitation", "not_invited", "not invited", "invit")):
                return SharedCatalogForbiddenError(
                    "Aucune invitation active n’est associée à ce compte pour le catalogue Lodége.",
                    code="invitation_required",
                )
            return SharedCatalogForbiddenError(
                "Accès refusé pour ce compte. Vérifiez votre invitation auprès de votre administrateur.",
                code="catalog_access_denied",
            )
        if isinstance(exc, SharedCatalogQuotaError):
            return SharedCatalogQuotaError(
                "Limite atteinte. Patientez quelques minutes avant de réessayer.",
                code="quota_exceeded",
            )
        if isinstance(exc, SharedCatalogAuthError):
            return SharedCatalogAuthError(
                "Session expirée ou jeton refusé par le serveur. Reconnectez-vous.",
                code="unauthorized",
            )
        if isinstance(exc, SharedCatalogTransportError):
            return SharedCatalogTransportError(
                "Serveur catalogue inaccessible pour le moment.",
                code="service_down",
            )
        return SharedCatalogTransportError(
            "Connexion au catalogue impossible pour le moment.",
            code="login_unavailable",
        )

    def _exchange_firebase_for_catalog_session(
        self,
        *,
        creds: CatalogCredentialStore,
        identity: str,
        refresh_token: str | None,
        expires_in: int,
        start_epoch: int,
        start_gen: int,
    ) -> dict[str, Any]:
        """Exchange a verified Firebase ID token via POST /auth/firebase/session (zero role/team sent)."""
        try:
            response = self._request_json("POST", "/auth/firebase/session", bearer_token=identity)
        except SharedCatalogError as exc:
            raise self._map_firebase_session_error(exc) from None
        raw_token = response["session_token"]
        info = _sanitize_session_info(response["session"])
        if not isinstance(raw_token, str) or not raw_token.strip() or not info["user_id"]:
            raise ValueError("missing session")
        with self._lock:
            if self._context_epoch != start_epoch or self._session_generation != start_gen:
                raise SharedCatalogConflictError("Connexion annulée.", code="server_changed")
            creds.set_session_bundle(
                raw_token,
                firebase_id=identity if self.config.gateway_auth else None,
                firebase_refresh=str(refresh_token) if self.config.gateway_auth else None,
                firebase_exp=(time.time() + expires_in) if self.config.gateway_auth else None,
            )
            self._operation_owner = self._owner_for(info["user_id"])
            self._cached_user_id = info["user_id"]
            self._cached_active_team_id = info["active_team_id"]
            self._cached_team_count = len(info["teams"])
            self._had_authenticated_session = True
            self._session_generation += 1
            self._context_epoch += 1
            epoch = self._context_epoch
        return {
            "authenticated": True,
            "enabled": True,
            "session": info,
            "context_epoch": epoch,
            "needs_team_selection": len(info["teams"]) > 1,
        }

    def signup_firebase(self, *, email: str, password: str, service_url: str) -> dict[str, Any]:
        """Create a Lodége account via official Firebase email+password and send a verification link."""
        creds = self._require_enabled()
        if not self.config.firebase_web_key or self._service_url != service_url:
            raise SharedCatalogConflictError("La configuration a changé. Rouvrez le catalogue.", code="server_changed")
        if not isinstance(email, str) or not isinstance(password, str) or len(password) > 4096:
            raise SharedCatalogValidationError("Identifiants requis.", code="invalid_credentials")
        clean_email = email.strip()
        if len(clean_email) > 320 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", clean_email):
            raise SharedCatalogValidationError("Saisissez une adresse e-mail valide.", code="invalid_credentials")
        if len(password) < 8:
            raise SharedCatalogValidationError(
                "Le mot de passe doit contenir au moins 8 caractères.", code="weak_password"
            )
        if not self._login_lock.acquire(blocking=False):
            raise SharedCatalogConflictError("Opération de compte en cours.", code="login_pending")
        try:
            if creds.is_fenced():
                cleaned = self.complete_pending_cleanup()
                if cleaned["cleanup_pending"]:
                    raise SharedCatalogTransportError(
                        "Impossible de terminer le nettoyage de la session précédente.",
                        code="vault_unavailable",
                    )
            if creds.get_token():
                raise SharedCatalogConflictError("Déconnectez le compte actif avant d’en créer un nouveau.", code="already_connected")
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                res = http.post(
                    "https://identitytoolkit.googleapis.com/v1/accounts:signUp",
                    params={"key": self.config.firebase_web_key},
                    json={"email": clean_email, "password": password, "returnSecureToken": True},
                )
            if res.status_code == 429:
                raise SharedCatalogQuotaError(
                    "Trop de tentatives. Patientez quelques minutes avant de réessayer.", code="login_throttled"
                )
            if res.status_code in (400, 401, 403):
                err_msg = ""
                try:
                    err_msg = str(((res.json() or {}).get("error") or {}).get("message") or "").upper()
                except ValueError:
                    err_msg = ""
                if "EMAIL_EXISTS" in err_msg:
                    raise SharedCatalogConflictError(
                        "Un compte existe déjà avec cette adresse. Utilisez « Se connecter ».", code="email_exists"
                    )
                if "WEAK_PASSWORD" in err_msg:
                    raise SharedCatalogValidationError(
                        "Mot de passe trop faible. Choisissez au moins 8 caractères variés.", code="weak_password"
                    )
                if "OPERATION_NOT_ALLOWED" in err_msg or "ADMIN_ONLY_OPERATION" in err_msg:
                    raise SharedCatalogForbiddenError(
                        "La création de compte par e-mail n’est pas encore activée sur ce serveur.",
                        code="signup_disabled",
                    )
                raise SharedCatalogValidationError(
                    "Impossible de créer le compte avec ces informations. Vérifiez l’adresse e-mail et le mot de passe.",
                    code="signup_refused",
                )
            if res.status_code != 200:
                raise SharedCatalogTransportError(
                    "Service de création de compte momentanément indisponible.", code="login_unavailable"
                )
            fb_data = res.json()
            id_tok = str(fb_data.get("idToken") or "").strip()
            ref_tok = str(fb_data.get("refreshToken") or "").strip()
            expires_in = int(str(fb_data.get("expiresIn") or "3600"))
            if not id_tok or not ref_tok or expires_in <= 0:
                raise ValueError("incomplete signup payload")
            # The account exists even if the separate delivery request fails.
            try:
                with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False,
                                  trust_env=False, transport=self.config.http_transport) as http:
                    oob = http.post(
                        "https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode",
                        params={"key": self.config.firebase_web_key},
                        json={"requestType": "VERIFY_EMAIL", "idToken": id_tok},
                    )
                delivery_confirmed = oob.status_code == 200
            except httpx.HTTPError:
                delivery_confirmed = False
            now = time.time()
            with self._lock:
                self._pending_verification = {
                    "email": clean_email,
                    "id_token": id_tok,
                    "refresh_token": ref_tok,
                    "expires_at": now + expires_in,
                    "last_sent_at": now,
                }
            return {
                "verification_required": True,
                "delivery_confirmed": delivery_confirmed,
                "email": clean_email,
                "cooldown_seconds": _VERIFICATION_RESEND_COOLDOWN_S,
            }
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError("Coffre de session indisponible.", code="vault_unavailable") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise SharedCatalogTransportError("Création de compte indisponible pour le moment.", code="login_unavailable") from None
        finally:
            self._login_lock.release()

    def _refresh_pending_verification_token_locked(self) -> dict[str, Any]:
        pending = self._pending_verification
        if not pending or not pending.get("refresh_token"):
            raise SharedCatalogAuthError(
                "Aucune vérification d’e-mail en cours. Connectez-vous ou créez un compte.",
                code="verification_missing",
            )
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                resp = http.post(
                    "https://securetoken.googleapis.com/v1/token",
                    params={"key": self.config.firebase_web_key},
                    data={"grant_type": "refresh_token", "refresh_token": pending["refresh_token"]},
                )
        except httpx.HTTPError:
            raise SharedCatalogTransportError(
                "Service d’authentification momentanément inaccessible.", code="login_unavailable"
            ) from None
        if resp.status_code == 429:
            raise SharedCatalogQuotaError("Trop de tentatives. Patientez quelques instants.", code="login_throttled")
        if resp.status_code != 200:
            raise SharedCatalogAuthError(
                "La session de vérification a expiré. Utilisez « Se connecter ».", code="unauthorized"
            )
        data = resp.json()
        new_id = str(data.get("id_token") or "").strip()
        new_ref = str(data.get("refresh_token") or pending["refresh_token"]).strip()
        expires_in = int(str(data.get("expires_in") or "3600"))
        if not new_id or not new_ref or expires_in <= 0:
            raise SharedCatalogTransportError("Réponse de vérification invalide.", code="login_unavailable")
        pending["id_token"] = new_id
        pending["refresh_token"] = new_ref
        pending["expires_at"] = time.time() + expires_in
        return pending

    def resend_firebase_verification(self, *, email: str, service_url: str) -> dict[str, Any]:
        """Resend the Firebase email verification link with a strict 60-second cooldown."""
        self._require_enabled()
        if not self.config.firebase_web_key or self._service_url != service_url:
            raise SharedCatalogConflictError("La configuration a changé. Rouvrez le catalogue.", code="server_changed")
        with self._lock:
            pending = self._pending_verification
            if not pending or pending["email"].lower() != (email or "").strip().lower():
                raise SharedCatalogAuthError(
                    "Aucune inscription en attente pour cette adresse. Reconnectez-vous pour demander un lien.",
                    code="verification_missing",
                )
            elapsed = time.time() - float(pending.get("last_sent_at") or 0.0)
            if elapsed < _VERIFICATION_RESEND_COOLDOWN_S:
                wait_s = max(1, int(_VERIFICATION_RESEND_COOLDOWN_S - elapsed + 0.99))
                raise SharedCatalogQuotaError(
                    f"Patientez {wait_s} s avant de renvoyer un e-mail de vérification.",
                    code="resend_cooldown",
                )
            id_tok = pending["id_token"]
            needs_refresh = float(pending.get("expires_at") or 0.0) - time.time() <= 120
        if needs_refresh:
            with self._lock:
                id_tok = self._refresh_pending_verification_token_locked()["id_token"]
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                oob = http.post(
                    "https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode",
                    params={"key": self.config.firebase_web_key},
                    json={"requestType": "VERIFY_EMAIL", "idToken": id_tok},
                )
        except httpx.HTTPError:
            raise SharedCatalogTransportError("Envoi impossible pour le moment.", code="login_unavailable") from None
        if oob.status_code == 429:
            raise SharedCatalogQuotaError(
                "Trop d’e-mails demandés. Patientez quelques minutes.", code="login_throttled"
            )
        if oob.status_code != 200:
            raise SharedCatalogTransportError(
                "Impossible de renvoyer l’e-mail de confirmation pour le moment.", code="verification_send_failed"
            )
        with self._lock:
            if self._pending_verification:
                self._pending_verification["last_sent_at"] = time.time()
        return {
            "sent": True,
            "email": (email or "").strip(),
            "cooldown_seconds": _VERIFICATION_RESEND_COOLDOWN_S,
        }

    def complete_firebase_verification(self, *, email: str, service_url: str) -> dict[str, Any]:
        """Refresh the pending account token, verify emailVerified=True, then open a catalog session."""
        creds = self._require_enabled()
        if not self.config.firebase_web_key or self._service_url != service_url:
            raise SharedCatalogConflictError("La configuration a changé. Rouvrez le catalogue.", code="server_changed")
        if not self._login_lock.acquire(blocking=False):
            raise SharedCatalogConflictError("Opération de compte en cours.", code="login_pending")
        try:
            with self._lock:
                pending = self._pending_verification
                if not pending or pending["email"].lower() != (email or "").strip().lower():
                    raise SharedCatalogAuthError(
                        "Aucune vérification en cours pour cette adresse. Utilisez « Se connecter ».",
                        code="verification_missing",
                    )
                start_epoch = self._context_epoch
                start_gen = self._session_generation
            refreshed = self._refresh_pending_verification_token_locked()
            fresh_id = refreshed["id_token"]
            fresh_ref = refreshed["refresh_token"]
            expires_in = max(60, int(refreshed["expires_at"] - time.time()))
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                lookup = http.post(
                    "https://identitytoolkit.googleapis.com/v1/accounts:lookup",
                    params={"key": self.config.firebase_web_key},
                    json={"idToken": fresh_id},
                )
            if lookup.status_code != 200:
                raise SharedCatalogTransportError("Vérification momentanément indisponible.", code="login_unavailable")
            users = (lookup.json() or {}).get("users") or []
            if not users or not bool(users[0].get("emailVerified")):
                raise SharedCatalogForbiddenError(
                    "Votre adresse e-mail n’est pas encore confirmée. Cliquez sur le lien reçu puis réessayez.",
                    code="email_not_verified",
                )
            session_result = self._exchange_firebase_for_catalog_session(
                creds=creds,
                identity=fresh_id,
                refresh_token=fresh_ref,
                expires_in=expires_in,
                start_epoch=start_epoch,
                start_gen=start_gen,
            )
            with self._lock:
                self._pending_verification = None
            return session_result
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError("Coffre de session indisponible.", code="vault_unavailable") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise SharedCatalogTransportError("Vérification indisponible pour le moment.", code="login_unavailable") from None
        finally:
            self._login_lock.release()

    def start_google_browser_login(self, *, open_browser: bool = True, timeout_seconds: float = 180.0) -> dict[str, Any]:
        """Start system-browser Google OAuth 2.0 + PKCE (S256, zero embedded client secret)."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from urllib.parse import parse_qs, urlsplit
        import webbrowser

        self._require_enabled()
        if not self.config.firebase_web_key or not self.config.google_oauth_client_id:
            raise SharedCatalogValidationError(
                "La connexion Google n’est pas configurée sur cette version.",
                code="google_auth_not_configured",
            )
        client_ref = self
        done_event = threading.Event()
        callback_state: dict[str, Any] = {"completed": False, "error": None}

        class _GoogleCallbackHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                if parsed.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                qs = parse_qs(parsed.query)
                code = (qs.get("code") or [""])[0].strip()
                state = (qs.get("state") or [""])[0].strip()
                err = (qs.get("error") or [""])[0].strip()
                if err:
                    callback_state["error"] = f"Connexion Google refusée ({err})."
                    html = (
                        "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                        "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                        "<h2>Connexion annulée</h2><p>Vous pouvez fermer cet onglet et revenir dans Lodége Prospection.</p></body></html>"
                    )
                    self.send_response(400)
                elif not code or not state:
                    callback_state["error"] = "Paramètres OAuth manquants dans le retour."
                    html = (
                        "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                        "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                        "<h2>Retour incomplet</h2><p>Relancez la connexion depuis Lodége Prospection.</p></body></html>"
                    )
                    self.send_response(400)
                else:
                    try:
                        client_ref.complete_google_login(code=code, state=state, redirect_uri=redirect_uri)
                        callback_state["completed"] = True
                        html = (
                            "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                            "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                            "<h2>Connexion Google réussie</h2>"
                            "<p>Votre session est enregistrée dans le coffre protégé de votre profil Windows. "
                            "Vous pouvez fermer cet onglet et retourner dans Lodége Prospection.</p></body></html>"
                        )
                        self.send_response(200)
                    except Exception as exc:
                        callback_state["error"] = str(exc)
                        html = (
                            "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                            "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                            "<h2>Échec de la connexion</h2><p>Revenez dans Lodége Prospection pour réessayer.</p></body></html>"
                        )
                        self.send_response(400)
                encoded = html.encode("utf-8")
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(encoded)
                done_event.set()

        server = HTTPServer(("127.0.0.1", 0), _GoogleCallbackHandler)
        server.timeout = 0.5
        port = server.server_address[1]
        redirect_uri = f"http://127.0.0.1:{port}/callback"
        verifier = secrets.token_urlsafe(48)
        challenge = _create_pkce_s256_challenge(verifier)
        state = secrets.token_urlsafe(32)
        with self._lock:
            self._pending_google_verifiers[state] = (verifier, redirect_uri)
        auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.config.google_oauth_client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        })

        def _serve_once() -> None:
            elapsed = 0.0
            try:
                while not done_event.is_set() and elapsed < timeout_seconds:
                    server.handle_request()
                    elapsed += server.timeout
            finally:
                try:
                    server.server_close()
                except Exception:
                    pass

        threading.Thread(target=_serve_once, name="sellbird-google-loopback", daemon=True).start()
        if open_browser:
            try:
                webbrowser.open(auth_url, new=2)
            except Exception:
                pass
        return {
            "authorization_url": auth_url,
            "redirect_uri": redirect_uri,
            "state": state,
            "browser_opened": open_browser,
        }

    def complete_google_login(self, *, code: str, state: str, redirect_uri: str) -> dict[str, Any]:
        """Validate state/PKCE, exchange Google code (no secret), sign into Firebase, open catalog session."""
        creds = self._require_enabled()
        if not self.config.firebase_web_key or not self.config.google_oauth_client_id:
            raise SharedCatalogValidationError(
                "La connexion Google n’est pas configurée sur cette version.",
                code="google_auth_not_configured",
            )
        with self._lock:
            pending = self._pending_google_verifiers.pop(state, None)
            start_epoch = self._context_epoch
            start_gen = self._session_generation
        if pending is None:
            raise SharedCatalogAuthError("Demande Google inconnue, expirée ou déjà consommée.", code="invalid_state")
        verifier, expected_redirect = pending
        if redirect_uri != expected_redirect:
            raise SharedCatalogAuthError("Adresse de retour Google incohérente.", code="redirect_mismatch")
        if creds.is_fenced():
            cleaned = self.complete_pending_cleanup()
            if cleaned["cleanup_pending"]:
                raise SharedCatalogTransportError(
                    "Impossible de terminer le nettoyage de la session précédente.", code="vault_unavailable"
                )
            with self._lock:
                start_epoch = self._context_epoch
                start_gen = self._session_generation
        if not self._login_lock.acquire(blocking=False):
            raise SharedCatalogConflictError("Connexion en cours.", code="login_pending")
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                tok_res = http.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": self.config.google_oauth_client_id,
                        "code_verifier": verifier,
                        "redirect_uri": redirect_uri,
                    },
                )
            if tok_res.status_code != 200:
                raise SharedCatalogAuthError("Google a refusé l’échange du code d’autorisation.", code="google_token_error")
            google_id_token = str((tok_res.json() or {}).get("id_token") or "").strip()
            if not google_id_token:
                raise SharedCatalogAuthError("Jeton d’identité Google manquant.", code="google_token_error")

            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                fb_res = http.post(
                    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithIdp",
                    params={"key": self.config.firebase_web_key},
                    json={
                        "postBody": f"id_token={quote(google_id_token, safe='')}&providerId=google.com",
                        "requestUri": redirect_uri,
                        "returnSecureToken": True,
                    },
                )
            if fb_res.status_code == 429:
                raise SharedCatalogQuotaError("Trop de tentatives. Patientez quelques minutes.", code="login_throttled")
            if fb_res.status_code in (400, 401, 403):
                raise SharedCatalogForbiddenError(
                    "Connexion Google refusée par le service d’identité.", code="google_auth_denied"
                )
            if fb_res.status_code != 200:
                raise SharedCatalogTransportError("Service Google momentanément indisponible.", code="login_unavailable")
            fb_payload = fb_res.json()
            if not bool(fb_payload.get("emailVerified", True)):
                raise SharedCatalogForbiddenError(
                    "Votre adresse Google n’est pas vérifiée.", code="email_not_verified"
                )
            identity = str(fb_payload.get("idToken") or "").strip()
            refresh_token = str(fb_payload.get("refreshToken") or "").strip()
            expires_in = int(str(fb_payload.get("expiresIn") or "3600"))
            if not identity or (self.config.gateway_auth and (not refresh_token or expires_in <= 0)):
                raise ValueError("incomplete google firebase payload")
            return self._exchange_firebase_for_catalog_session(
                creds=creds,
                identity=identity,
                refresh_token=refresh_token or None,
                expires_in=max(60, expires_in),
                start_epoch=start_epoch,
                start_gen=start_gen,
            )
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError("Coffre de session indisponible.", code="vault_unavailable") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise SharedCatalogTransportError("Connexion Google indisponible.", code="login_unavailable") from None
        finally:
            self._login_lock.release()

    def login_firebase(self, *, email: str, password: str, service_url: str) -> dict[str, Any]:
        """Exchange a password only with Google, then an ID token only with the configured API."""
        creds = self._require_enabled()
        if not self.config.firebase_web_key or self._service_url != service_url:
            raise SharedCatalogConflictError("La configuration a changé. Rouvrez le catalogue.", code="server_changed")
        if not isinstance(email, str) or not isinstance(password, str) or not password or len(password) > 4096:
            raise SharedCatalogValidationError("Identifiants requis.", code="invalid_credentials")
        email = email.strip()
        if len(email) > 320 or not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
            raise SharedCatalogValidationError("Adresse e-mail incorrecte.", code="invalid_credentials")
        if not self._login_lock.acquire(blocking=False):
            raise SharedCatalogConflictError("Connexion en cours.", code="login_pending")
        try:
            with self._lock:
                start_epoch = self._context_epoch
                start_gen = self._session_generation
            if creds.is_fenced():
                cleaned = self.complete_pending_cleanup()
                if cleaned["cleanup_pending"]:
                    raise SharedCatalogTransportError(
                        "Impossible de terminer le nettoyage de la session précédente.",
                        code="vault_unavailable",
                    )
                with self._lock:
                    start_epoch = self._context_epoch
                    start_gen = self._session_generation
            if creds.get_token():
                raise SharedCatalogConflictError("Déconnectez le compte actif.", code="already_connected")
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False, trust_env=False,
                              transport=self.config.http_transport) as http:
                result = http.post(
                    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
                    params={"key": self.config.firebase_web_key},
                    json={"email": email, "password": password, "returnSecureToken": True},
                )
            if result.status_code == 429:
                raise SharedCatalogQuotaError(
                    "Trop de tentatives de connexion. Patientez quelques minutes avant de réessayer.",
                    code="login_throttled",
                )
            if result.status_code in (400, 401, 403):
                raise SharedCatalogValidationError(
                    "Vérifiez votre adresse e-mail et votre mot de passe, ou si votre compte est activé.",
                    code="invalid_credentials",
                )
            if result.status_code != 200:
                raise SharedCatalogTransportError(
                    "Service de connexion momentanément inaccessible.",
                    code="login_unavailable",
                )
            fb_payload = result.json()
            identity = fb_payload.get("idToken")
            if not isinstance(identity, str) or not identity:
                raise ValueError("missing identity")
            refresh_token = fb_payload.get("refreshToken")
            raw_expires_in = fb_payload.get("expiresIn")
            if self.config.gateway_auth:
                if not isinstance(refresh_token, str) or not refresh_token.strip():
                    raise ValueError("missing refresh token")
                expires_in = int(str(raw_expires_in or "3600"))
                if expires_in <= 0:
                    raise ValueError("invalid expiresIn")
            else:
                expires_in = 3600
            try:
                response = self._request_json("POST", "/auth/firebase/session", bearer_token=identity)
            except SharedCatalogForbiddenError as exc:
                lowered = str(exc).lower()
                if any(tok in lowered for tok in ("email_not_verified", "email not verified", "e-mail non vérifié", "email non verifie", "verify your email")):
                    raise SharedCatalogForbiddenError(
                        "Votre adresse e-mail n’est pas encore vérifiée. Validez le lien de confirmation puis réessayez.",
                        code="email_not_verified",
                    ) from None
                if any(tok in lowered for tok in ("invitation", "not_invited", "not invited", "invit")):
                    raise SharedCatalogForbiddenError(
                        "Aucune invitation active n’est associée à ce compte pour le catalogue Lodége.",
                        code="invitation_required",
                    ) from None
                raise SharedCatalogForbiddenError(
                    "Accès refusé pour ce compte. Vérifiez votre invitation auprès de votre administrateur.",
                    code="catalog_access_denied",
                ) from None
            except SharedCatalogQuotaError:
                raise SharedCatalogQuotaError(
                    "Limite atteinte. Patientez quelques minutes avant de réessayer.",
                    code="quota_exceeded",
                ) from None
            except SharedCatalogAuthError:
                raise SharedCatalogAuthError(
                    "Session expirée ou jeton refusé par le serveur. Reconnectez-vous.",
                    code="unauthorized",
                ) from None
            except SharedCatalogTransportError:
                raise SharedCatalogTransportError(
                    "Serveur catalogue inaccessible pour le moment.",
                    code="service_down",
                ) from None
            except SharedCatalogError:
                raise SharedCatalogTransportError(
                    "Connexion au catalogue impossible pour le moment.",
                    code="login_unavailable",
                ) from None
            raw_token = response["session_token"]
            info = _sanitize_session_info(response["session"])
            if not isinstance(raw_token, str) or not raw_token.strip() or not info["user_id"]:
                raise ValueError("missing session")
            with self._lock:
                if self._context_epoch != start_epoch or self._session_generation != start_gen:
                    raise SharedCatalogConflictError("Connexion annulée.", code="server_changed")
                creds.set_session_bundle(
                    raw_token,
                    firebase_id=identity if self.config.gateway_auth else None,
                    firebase_refresh=str(refresh_token) if self.config.gateway_auth else None,
                    firebase_exp=(time.time() + expires_in) if self.config.gateway_auth else None,
                )
                self._operation_owner = self._owner_for(info["user_id"])
                self._cached_user_id = info["user_id"]
                self._cached_active_team_id = info["active_team_id"]
                self._cached_team_count = len(info["teams"])
                self._had_authenticated_session = True
                self._session_generation += 1
                self._context_epoch += 1
                epoch = self._context_epoch
            return {"authenticated": True, "enabled": True, "session": info, "context_epoch": epoch,
                    "needs_team_selection": len(info["teams"]) > 1}
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError("Coffre de session indisponible.", code="vault_unavailable") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            raise SharedCatalogTransportError("Connexion indisponible.", code="login_unavailable") from None
        finally:
            self._login_lock.release()

    def _require_oidc(self) -> None:
        self._require_enabled()
        if self.config.firebase_web_key:
            raise SharedCatalogConflictError("Utilisez la connexion par e-mail.", code="firebase_required")

    def start_login(self, *, redirect_uri: str) -> dict[str, Any]:
        """Start OAuth 2.0 + PKCE S256 login. Keeps code_verifier strictly in Python memory."""
        self._require_oidc()
        verifier = secrets.token_urlsafe(48)
        challenge = _create_pkce_s256_challenge(verifier)
        # Never impose a stale previously selected team during login start (Consigne 07 §2)
        resp = self._request_json(
            "POST",
            "/auth/login/start",
            json_body={"code_challenge": challenge, "redirect_uri": redirect_uri},
        )
        state = str(resp["state"])
        with self._lock:
            self._pending_verifiers[state] = (verifier, redirect_uri)
        return {
            "authorization_url": str(resp["authorization_url"]),
            "state": state,
            "expires_at": str(resp["expires_at"]),
        }

    def complete_login(self, *, code: str, state: str, redirect_uri: str) -> dict[str, Any]:
        """Exchange callback code with stored in-memory PKCE verifier, save session token to isolated vault."""
        creds = self._require_enabled()
        with self._lock:
            pending = self._pending_verifiers.pop(state, None)
            start_epoch = self._context_epoch
            start_gen = self._session_generation
        if pending is None:
            raise SharedCatalogAuthError("Demande de connexion inconnue ou déjà consommée.", code="invalid_state")
        verifier, expected_redirect = pending
        if redirect_uri != expected_redirect:
            raise SharedCatalogAuthError("Adresse de retour OIDC incohérente.", code="redirect_mismatch")
        if creds.is_fenced():
            cleaned = self.complete_pending_cleanup()
            if cleaned["cleanup_pending"]:
                raise SharedCatalogTransportError(
                    "Impossible de terminer le nettoyage de la session précédente.",
                    code="vault_unavailable",
                )
            with self._lock:
                start_epoch = self._context_epoch
                start_gen = self._session_generation

        resp = self._request_json(
            "POST",
            "/auth/login/callback",
            json_body={
                "code": code,
                "state": state,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
            },
        )
        raw_token = str(resp.get("session_token") or "")
        if not raw_token:
            raise SharedCatalogTransportError("Réponse de connexion incomplète (jeton absent).")
        info = _sanitize_session_info(resp["session"])
        try:
            with self._lock:
                if self._context_epoch != start_epoch or self._session_generation != start_gen:
                    raise SharedCatalogConflictError("Connexion annulée.", code="server_changed")
                creds.set_session_bundle(raw_token)
                self._operation_owner = self._owner_for(info["user_id"])
                self._cached_user_id = info["user_id"]
                self._cached_active_team_id = info["active_team_id"]
                self._cached_team_count = len(info["teams"])
                self._had_authenticated_session = True
                self._session_generation += 1
                self._context_epoch += 1
                epoch = self._context_epoch
        except SecretStoreUnavailable:
            raise SharedCatalogTransportError("Coffre de session indisponible.", code="vault_unavailable") from None
        return {
            "enabled": True,
            "authenticated": True,
            "session": info,
            "needs_team_selection": len(info["teams"]) > 1,
            "context_epoch": epoch,
        }

    def select_team(self, team_id: str) -> dict[str, Any]:
        """Switch active team context on the server; bumps context_epoch and returns zero cards."""
        token = self._require_token()
        with self._lock:
            start_gen = self._session_generation
        raw = self._request_json(
            "POST",
            "/auth/team",
            json_body={"team_id": str(team_id)},
            bearer_token=token,
        )
        info = _sanitize_session_info(raw)
        with self._lock:
            if self._session_generation != start_gen or (self._creds is not None and self._creds.is_fenced()):
                raise SharedCatalogAuthError("La session a changé.", code="session_changed")
            self._operation_owner = self._owner_for(info["user_id"])
            self._cached_user_id = info["user_id"]
            self._cached_active_team_id = info["active_team_id"]
            self._cached_team_count = len(info["teams"])
            self._context_epoch += 1
            epoch = self._context_epoch
            if self._scope_key:
                SELECTION_HANDOFF_STORE.purge_scope(self._scope_key)
        return {
            "enabled": True,
            "authenticated": True,
            "session": info,
            "context_epoch": epoch,
        }

    def _revoke_for_logout(self, token: str, fb_id: str | None) -> str:
        # A gateway rejection does not prove that the catalog revoked the session.
        if self.config.gateway_auth and not fb_id:
            return "uncertain"
        try:
            result = self._request_json(
                "POST", "/auth/logout", bearer_token=token,
                allow_fenced_logout=True, gateway_fb_override=fb_id,
            )
        except SharedCatalogError:
            return "uncertain"
        return "confirmed" if result.get("status") == "logged_out" else "uncertain"

    def logout(self) -> dict[str, Any]:
        """Block session durably BEFORE remote revocation, then perform verified local cleanup."""
        creds = self._require_enabled()
        fence_id = secrets.token_hex(12)
        with self._lock:
            raw_vals, read_errors = creds._read_raw_unfiltered_for_logout()
            token = raw_vals.get("session")
            fb_id = raw_vals.get("firebase_id")
            prev_fence = creds.get_fence_state()
            # Bump shared generation and persist write-ahead fence BEFORE any network wait.
            logout_gen = self._bump_session_generation()
            self._context_epoch += 1
            self._operation_owner = None
            self._cached_user_id = None
            self._cached_active_team_id = None
            self._cached_team_count = 0
            self._had_authenticated_session = True
            if self._scope_key:
                SELECTION_HANDOFF_STORE.purge_scope(self._scope_key)
            initial_revocation = str(prev_fence["remote_revocation"]) if (not token and prev_fence) else (
                "uncertain" if (token or "session" in read_errors) else "not_needed"
            )
            creds.mark_fenced(
                reason="logout_in_progress",
                remote_revocation=initial_revocation,
                remaining_ref_kinds=list(_VAULT_REF_KINDS),
                fence_id=fence_id,
            )

        if not token:
            remote_revocation = initial_revocation
        else:
            remote_revocation = self._revoke_for_logout(token, fb_id)

        result = self._invalidate_session(
            reason="logout_incomplete",
            remote_revocation=remote_revocation,
            bump_generation=False,
            expected_gen=logout_gen,
            expected_fence_id=fence_id,
        )
        if result is None:
            return {
                "success": True,
                "enabled": True,
                "authenticated": False,
                "local_closed": True,
                "superseded": True,
                "remote_revocation": remote_revocation,
                "cleanup_complete": True,
                "cleanup_pending": False,
                "remaining_ref_kinds": [],
                "persistence_ok": True,
                "can_retry_cleanup": False,
                "state_kind": "session_expired",
                "context_epoch": self.context_epoch,
            }
        return result

    def complete_pending_cleanup(self) -> dict[str, Any]:
        """Explicit user action to finish a fenced cleanup. Never closes a healthy session."""
        creds = self._require_enabled()
        with self._lock:
            prev_fence = creds.get_fence_state()
            if prev_fence is None:
                try:
                    has_token = bool(creds.get_token())
                except SecretStoreUnavailable:
                    return {
                        "success": False,
                        "enabled": True,
                        "authenticated": False,
                        "noop": True,
                        "local_closed": False,
                        "remote_revocation": "not_needed",
                        "cleanup_complete": False,
                        "cleanup_pending": False,
                        "remaining_ref_kinds": [],
                        "persistence_ok": True,
                        "can_retry_cleanup": False,
                        "state_kind": "vault_unavailable",
                        "context_epoch": self.context_epoch,
                    }
                return {
                    "success": True,
                    "enabled": True,
                    "authenticated": has_token,
                    "noop": True,
                    "local_closed": False,
                    "remote_revocation": "not_needed",
                    "cleanup_complete": True,
                    "cleanup_pending": False,
                    "remaining_ref_kinds": [],
                    "persistence_ok": True,
                    "can_retry_cleanup": False,
                    "state_kind": "connected" if has_token else "session_expired",
                    "context_epoch": self.context_epoch,
                }
            target_fence_id = prev_fence.get("fence_id")
            start_gen = self._session_generation
            remote_revocation = str(prev_fence.get("remote_revocation") or "not_needed")
            raw_vals, _ = creds._read_raw_unfiltered_for_logout()
            token = raw_vals.get("session")
            fb_id = raw_vals.get("firebase_id")

        if token and remote_revocation == "uncertain":
            remote_revocation = self._revoke_for_logout(token, fb_id)

        result = self._invalidate_session(
            reason="logout_incomplete",
            remote_revocation=remote_revocation,
            bump_generation=True,
            expected_gen=start_gen,
            expected_fence_id=target_fence_id,
        )
        if result is None:
            return {
                "success": True,
                "enabled": True,
                "authenticated": False,
                "local_closed": True,
                "superseded": True,
                "remote_revocation": remote_revocation,
                "cleanup_complete": True,
                "cleanup_pending": False,
                "remaining_ref_kinds": [],
                "persistence_ok": True,
                "can_retry_cleanup": False,
                "state_kind": "session_expired",
                "context_epoch": self.context_epoch,
            }
        return result

    def clear_search_context(self) -> dict[str, Any]:
        """Invalidate any in-flight late search responses (filter reset or tab switch)."""
        epoch = self._bump_epoch()
        return {"cleared": True, "context_epoch": epoch}

    def prepare_contribution(self, *, expected_team_id: str | None = None) -> dict[str, str]:
        """Allocate a fresh idempotency_key and lock in the destination team BEFORE the first send."""
        self._require_token()
        target_team = (expected_team_id or self._cached_active_team_id or "").strip()
        if not target_team:
            raise SharedCatalogValidationError(
                "Sélectionnez explicitement l'équipe de destination avant de préparer une contribution.",
                code="expected_team_required",
            )
        return {
            "idempotency_key": f"op-{secrets.token_hex(12)}",
            "expected_team_id": target_team,
        }

    def contribute(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        expected_team_id: str | None = None,
    ) -> dict[str, Any]:
        """Submit an idempotent contribution bound to its initial destination team (`expected_team_id`).

        Requires an explicit `idempotency_key` upfront (refused before any network call if absent) so
        a lost response can always be retried deterministically without generating a second key.
        """
        token = self._require_token()
        body = dict(payload)

        raw_key = idempotency_key if idempotency_key is not None else body.get("idempotency_key")
        key = str(raw_key).strip() if isinstance(raw_key, str) else ""
        if not key:
            raise SharedCatalogValidationError(
                "Une clé d'idempotence (idempotency_key) préparée en amont est obligatoire avant tout envoi.",
                code="idempotency_key_required",
            )

        raw_team = expected_team_id if expected_team_id is not None else body.get("expected_team_id")
        explicit_team = str(raw_team).strip() if isinstance(raw_team, str) else ""
        if explicit_team:
            target_team = explicit_team
        elif self._cached_team_count == 1 and self._cached_active_team_id:
            # Unambiguous single-team account: legacy call without expected_team_id remains compatible.
            target_team = self._cached_active_team_id
        else:
            # Multi-team account or freshly reopened profile without explicit destination: refuse BEFORE
            # any network call so an ambiguous retry can never silently adopt the newly active team (H01).
            raise SharedCatalogValidationError(
                "Un compte multi-équipes (ou sans destination explicitement préparée) doit fournir "
                "expected_team_id et idempotency_key avant tout envoi.",
                code="expected_team_required",
            )

        body["idempotency_key"] = key
        body["expected_team_id"] = target_team

        try:
            result = self._request_json(
                "POST",
                "/catalog/contributions",
                json_body=body,
                bearer_token=token,
            )
        except SharedCatalogTransportError as exc:
            exc.idempotency_key = key
            exc.expected_team_id = target_team
            raise

        return {
            "outcome": "confirmed",
            "idempotency_key": key,
            "expected_team_id": target_team,
            "result": result,
        }

    def search_decision_makers(
        self,
        criteria: dict[str, Any] | None = None,
        *,
        search_id: str | None = None,
        page: int = 1,
        client_epoch: int | None = None,
    ) -> dict[str, Any]:
        """Explicit targeted search or bounded pagination over shared decision makers."""
        return self._search_directory(
            "decision_makers",
            criteria=criteria or {},
            search_id=search_id,
            page=page,
            client_epoch=client_epoch,
        )

    def search_companies(
        self,
        criteria: dict[str, Any] | None = None,
        *,
        search_id: str | None = None,
        page: int = 1,
        client_epoch: int | None = None,
    ) -> dict[str, Any]:
        """Explicit targeted search or bounded pagination over shared companies."""
        return self._search_directory(
            "companies",
            criteria=criteria or {},
            search_id=search_id,
            page=page,
            client_epoch=client_epoch,
        )

    def _search_directory(
        self,
        kind: str,
        *,
        criteria: dict[str, Any],
        search_id: str | None,
        page: int,
        client_epoch: int | None,
    ) -> dict[str, Any]:
        token = self._require_token()
        start_epoch = self.context_epoch
        if client_epoch is not None and client_epoch != start_epoch:
            return {
                "stale": True,
                "discarded": True,
                "total": 0,
                "items": [],
                "page": page,
                "has_more": False,
                "context_epoch": start_epoch,
            }

        base_path = "/catalog/search/decision-makers" if kind == "decision_makers" else "/catalog/search/companies"
        if search_id:
            resp = self._request_json(
                "POST",
                f"{base_path}/page",
                json_body={"search_id": search_id, "page": int(page)},
                bearer_token=token,
            )
        else:
            valid_criteria = _validate_search_criteria_locally(criteria, kind=kind)
            resp = self._request_json(
                "POST",
                base_path,
                json_body=valid_criteria,
                bearer_token=token,
            )

        # Late-response protection (F03): if filters were cleared or team/session changed while in flight, discard!
        end_epoch = self.context_epoch
        if end_epoch != start_epoch:
            return {
                "stale": True,
                "discarded": True,
                "total": 0,
                "items": [],
                "page": page,
                "has_more": False,
                "context_epoch": end_epoch,
            }

        items = list(resp["items"])
        if kind == "decision_makers" and self._scope_key:
            items = SELECTION_HANDOFF_STORE.cache_search_items(
                self._scope_key, items, provenance="shared_catalog"
            )
            for it in items:
                it.setdefault("selection_ref", stable_person_ref(it))

        return {
            "stale": False,
            "discarded": False,
            "total": int(resp["total"]),
            "items": items,
            "search_id": str(resp["search_id"]),
            "page": int(resp["page"]),
            "page_size": int(resp["page_size"]),
            "has_more": bool(resp["has_more"]),
            "expires_at": str(resp["expires_at"]),
            "context_epoch": end_epoch,
        }

    # ── Temporary Isolated Selection Handoff (Mission 17) ────────────────

    def _effective_handoff_scope(self) -> str:
        return self._scope_key or f"ephemeral:{self._profile_id}:{self._service_url or 'disabled'}"

    def current_identity_snapshot(self) -> dict[str, Any]:
        """Return the current authenticated catalog identity from memory (zero network calls)."""
        with self._lock:
            is_auth = False
            if self.config.enabled and self._creds is not None:
                try:
                    is_auth = bool(not self._creds.is_fenced() and self._creds.get_token())
                except SecretStoreUnavailable:
                    is_auth = False
            uid = self._cached_user_id if is_auth else None
            tid = self._cached_active_team_id if is_auth else None
            return {
                "enabled": bool(self.config.enabled),
                "authenticated": bool(is_auth and uid),
                "user_id": uid,
                "team_id": tid,
                "service_url": self._service_url if self.config.enabled else "",
            }

    def prepare_selection_handoff(
        self,
        *,
        action: str,
        refs: list[str],
        filters: dict[str, Any] | None = None,
        fallback_items: list[dict[str, Any]] | None = None,
        ttl_seconds: float = 900.0,
    ) -> dict[str, Any]:
        with self._lock:
            is_auth = False
            try:
                is_auth = bool(self._creds and not self._creds.is_fenced() and self._creds.get_token())
            except SecretStoreUnavailable:
                is_auth = False
            origin = "authenticated" if (is_auth and self._cached_user_id) else "visitor"
            gen = self._session_generation
            uid = self._cached_user_id if origin == "authenticated" else None
            tid = self._cached_active_team_id if origin == "authenticated" else None
        return SELECTION_HANDOFF_STORE.prepare_handoff(
            self._effective_handoff_scope(),
            action=action,
            refs=refs,
            filters=filters,
            origin=origin,
            origin_session_gen=gen,
            origin_user_id=uid,
            origin_team_id=tid,
            fallback_items=fallback_items,
            ttl_seconds=ttl_seconds,
        )

    def peek_selection_handoff(self, handoff_id: str) -> dict[str, Any]:
        return SELECTION_HANDOFF_STORE.peek_handoff(
            handoff_id, scope_key=self._effective_handoff_scope()
        )

    def consume_selection_handoff(self, handoff_id: str) -> dict[str, Any]:
        st = self.status()
        if not st.get("authenticated"):
            raise SharedCatalogAuthError("Connectez-vous avant de reprendre votre sélection.", code="not_authenticated")
        sess = st.get("session") or {}
        with self._lock:
            gen = self._session_generation
        try:
            return SELECTION_HANDOFF_STORE.consume_handoff(
                handoff_id,
                scope_key=self._effective_handoff_scope(),
                authenticated=True,
                user_id=sess.get("user_id"),
                team_id=sess.get("active_team_id"),
                current_session_gen=gen,
            )
        except SelectionHandoffError as exc:
            raise SharedCatalogError(str(exc), status_code=exc.status_code, code=exc.code) from None

    def cancel_selection_handoff(self, handoff_id: str) -> dict[str, Any]:
        return SELECTION_HANDOFF_STORE.cancel_handoff(
            handoff_id, scope_key=self._effective_handoff_scope()
        )

    # ── System-Browser Loopback OIDC+PKCE Login (RFC 8252) ───────────────────

    def start_browser_login(self, *, open_browser: bool = True, timeout_seconds: float = 180.0) -> dict[str, Any]:
        """Start an ephemeral loopback callback listener for system-browser OIDC+PKCE login.

        The callback listener binds strictly to 127.0.0.1 on an ephemeral port, receives the OIDC
        `code` + `state` redirect from the system browser, completes token exchange in Python,
        stores the session token in the profile vault, and shuts itself down cleanly.
        """
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from urllib.parse import parse_qs, urlsplit
        import webbrowser

        self._require_oidc()
        client_ref = self
        done_event = threading.Event()
        callback_state: dict[str, Any] = {"completed": False, "error": None}

        class _CallbackHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                if parsed.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                qs = parse_qs(parsed.query)
                code = (qs.get("code") or [""])[0].strip()
                state = (qs.get("state") or [""])[0].strip()
                err = (qs.get("error") or [""])[0].strip()
                if err:
                    callback_state["error"] = f"Connexion refusée ({err})."
                    html = (
                        "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                        "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                        "<h2>Connexion annulée</h2><p>Vous pouvez fermer cet onglet et revenir dans Lodége Prospection.</p></body></html>"
                    )
                    self.send_response(400)
                elif not code or not state:
                    callback_state["error"] = "Paramètres OIDC manquants dans le retour."
                    html = (
                        "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                        "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                        "<h2>Retour incomplet</h2><p>Relancez la connexion depuis Lodége Prospection.</p></body></html>"
                    )
                    self.send_response(400)
                else:
                    try:
                        client_ref.complete_login(code=code, state=state, redirect_uri=redirect_uri)
                        callback_state["completed"] = True
                        html = (
                            "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                            "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                            "<h2>Connexion réussie à Lodége Prospection</h2>"
                            "<p>Votre session est enregistrée dans le coffre protégé de votre profil Windows. "
                            "Vous pouvez fermer cet onglet et retourner dans Lodége Prospection.</p></body></html>"
                        )
                        self.send_response(200)
                    except Exception as exc:
                        callback_state["error"] = str(exc)
                        html = (
                            "<!doctype html><html lang='fr'><meta charset='utf-8'>"
                            "<body style='font-family:Segoe UI,sans-serif;padding:32px;background:#151c21;color:#e8edf0'>"
                            "<h2>Échec de la connexion</h2><p>Revenez dans Lodége Prospection pour réessayer.</p></body></html>"
                        )
                        self.send_response(400)
                encoded = html.encode("utf-8")
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(encoded)
                done_event.set()

        server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        server.timeout = 0.5
        port = server.server_address[1]
        redirect_uri = f"http://127.0.0.1:{port}/callback"
        try:
            start_data = self.start_login(redirect_uri=redirect_uri)
        except Exception:
            server.server_close()
            raise

        def _serve_once() -> None:
            deadline = threading.Event()
            elapsed = 0.0
            try:
                while not done_event.is_set() and elapsed < timeout_seconds:
                    server.handle_request()
                    elapsed += server.timeout
            finally:
                try:
                    server.server_close()
                except Exception:
                    pass
                deadline.set()

        t = threading.Thread(target=_serve_once, name="sellbird-oidc-loopback", daemon=True)
        t.start()

        if open_browser:
            try:
                webbrowser.open(start_data["authorization_url"], new=2)
            except Exception:
                pass

        return {
            "authorization_url": start_data["authorization_url"],
            "redirect_uri": redirect_uri,
            "state": start_data["state"],
            "browser_opened": open_browser,
        }

    # ── Mission 10 Collaborative Client Methods ──────────────────────────────

    def get_overview(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/overview", bearer_token=token)

    def list_connectors(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/connectors", bearer_token=token)

    def start_autonomous_collection(
        self,
        *,
        source_code: str,
        directory_kind: str,
        criteria: dict[str, Any],
        private_note: str | None = None,
        idempotency_key: str | None = None,
        expected_team_id: str | None = None,
        wait_for_first_page_seconds: float = 3.0,
    ) -> dict[str, Any]:
        """Persist operation intent BEFORE sending, then ask the server to own & drive the collection."""
        token = self._require_token()
        op_key, target_team = self._resolve_operation_binding(
            idempotency_key=idempotency_key,
            expected_team_id=expected_team_id,
        )
        # Durable pre-send persistence of key, team, profile, criteria, and pending state!
        self._record_operation_state(
            idempotency_key=op_key,
            expected_team_id=target_team,
            kind="collection",
            status="pending",
            source_code=source_code,
            directory_kind=directory_kind,
            criteria=criteria,
        )
        body: dict[str, Any] = {
            "idempotency_key": op_key,
            "expected_team_id": target_team,
            "client_profile_id": self._profile_id,
            "source_code": source_code,
            "directory_kind": directory_kind,
            "criteria": criteria,
            "wait_for_first_page_seconds": float(wait_for_first_page_seconds),
        }
        if private_note:
            body["private_note"] = private_note
        try:
            resp = self._request_json("POST", "/catalog/collections/start", json_body=body, bearer_token=token)
        except SharedCatalogTransportError as exc:
            raise SharedCatalogTransportError(
                str(exc),
                status_code=exc.status_code,
                code=exc.code,
                idempotency_key=op_key,
                expected_team_id=target_team,
            ) from exc
        except SharedCatalogConflictError:
            self._record_operation_state(
                idempotency_key=op_key,
                expected_team_id=target_team,
                kind="collection",
                status="conflict",
                source_code=source_code,
                directory_kind=directory_kind,
            )
            raise
        except SharedCatalogError:
            self._record_operation_state(
                idempotency_key=op_key,
                expected_team_id=target_team,
                kind="collection",
                status="failed",
                source_code=source_code,
                directory_kind=directory_kind,
            )
            raise

        self._record_operation_state(
            idempotency_key=op_key,
            expected_team_id=target_team,
            kind="collection",
            status=str(resp.get("status") or "running"),
            source_code=source_code,
            directory_kind=directory_kind,
            job_id=str(resp.get("job_id") or "") or None,
        )
        return resp

    def get_collection_job(self, job_id: str) -> dict[str, Any]:
        """Read-only poll of a server-owned collection job (never triggers external calls)."""
        token = self._require_token()
        resp = self._request_json("GET", f"/catalog/collections/{job_id}", bearer_token=token)
        if resp.get("idempotency_key") and self._cached_active_team_id:
            self._record_operation_state(
                idempotency_key=str(resp["idempotency_key"]),
                expected_team_id=self._cached_active_team_id,
                kind="collection",
                status=str(resp.get("status") or "running"),
                source_code=str(resp.get("source_code") or ""),
                directory_kind=str(resp.get("directory_kind") or ""),
                job_id=str(resp.get("job_id") or job_id),
            )
        return resp

    def submit_collection(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        expected_team_id: str | None = None,
    ) -> dict[str, Any]:
        token = self._require_token()
        op_key, target_team = self._resolve_operation_binding(
            idempotency_key=idempotency_key,
            expected_team_id=expected_team_id,
        )
        body = {
            **payload,
            "idempotency_key": op_key,
            "expected_team_id": target_team,
        }
        try:
            return self._request_json("POST", "/catalog/collections", json_body=body, bearer_token=token)
        except SharedCatalogTransportError as exc:
            raise SharedCatalogTransportError(
                str(exc),
                status_code=exc.status_code,
                code=exc.code,
                idempotency_key=op_key,
                expected_team_id=target_team,
            ) from exc

    def list_collections(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/collections", bearer_token=token)

    def preview_import(
        self, payload: dict[str, Any], *, expected_team_id: str | None = None, context_epoch: int | None = None,
    ) -> dict[str, Any]:
        token = self._require_token()
        # The wizard binds the destination before reading the file. Older clients
        # omit both fields. Check after local parsing and before forwarding rows.
        if expected_team_id is not None or context_epoch is not None:
            with self._lock:
                if not expected_team_id or expected_team_id != self._cached_active_team_id or context_epoch != self._context_epoch:
                    raise SharedCatalogConflictError("La session ou l’équipe a changé. Recommencez l’import.")
        return self._request_json("POST", "/catalog/imports/preview", json_body=payload, bearer_token=token)

    def commit_import(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        expected_team_id: str | None = None,
    ) -> dict[str, Any]:
        token = self._require_token()
        op_key, target_team = self._resolve_operation_binding(
            idempotency_key=idempotency_key,
            expected_team_id=expected_team_id,
        )
        self._record_operation_state(
            idempotency_key=op_key,
            expected_team_id=target_team,
            kind="import",
            status="pending",
            source_code=str(payload.get("source_code") or "user_import_generic"),
            directory_kind=str(payload.get("destination_kind") or "mixed"),
        )
        body = {
            **payload,
            "idempotency_key": op_key,
            "expected_team_id": target_team,
        }
        try:
            resp = self._request_json("POST", "/catalog/imports/commit", json_body=body, bearer_token=token)
        except SharedCatalogTransportError as exc:
            raise SharedCatalogTransportError(
                str(exc),
                status_code=exc.status_code,
                code=exc.code,
                idempotency_key=op_key,
                expected_team_id=target_team,
            ) from exc
        except SharedCatalogConflictError:
            self._record_operation_state(
                idempotency_key=op_key,
                expected_team_id=target_team,
                kind="import",
                status="conflict",
                source_code=str(payload.get("source_code") or "user_import_generic"),
                directory_kind=str(payload.get("destination_kind") or "mixed"),
            )
            raise
        except SharedCatalogError:
            self._record_operation_state(
                idempotency_key=op_key,
                expected_team_id=target_team,
                kind="import",
                status="error",
                source_code=str(payload.get("source_code") or "user_import_generic"),
                directory_kind=str(payload.get("destination_kind") or "mixed"),
            )
            raise
        self._record_operation_state(
            idempotency_key=op_key,
            expected_team_id=target_team,
            kind="import",
            status="completed",
            source_code=str(payload.get("source_code") or "user_import_generic"),
            directory_kind=str(payload.get("destination_kind") or "mixed"),
            job_id=str(resp.get("batch_id") or "") or None,
        )
        return resp

    def list_import_batches(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/imports/batches", bearer_token=token)

    def cancel_import_batch(self, batch_id: str, *, expected_team_id: str | None) -> dict[str, Any]:
        token = self._require_token()
        if not expected_team_id or expected_team_id != self._cached_active_team_id:
            raise SharedCatalogValidationError(
                "Équipe non confirmée. Actualisez l’historique avant d’annuler le lot.",
                code="expected_team_mismatch",
            )
        return self._request_json("POST", f"/catalog/imports/batches/{batch_id}/cancel", bearer_token=token)

    def list_mapping_templates(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/imports/templates", bearer_token=token)

    def save_mapping_template(self, payload: dict[str, Any]) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("POST", "/catalog/imports/templates", json_body=payload, bearer_token=token)

    def delete_mapping_template(self, template_id: str) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("DELETE", f"/catalog/imports/templates/{template_id}", bearer_token=token)

    def list_team_lists(
        self,
        *,
        query: str | None = None,
        sort: str | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> dict[str, Any]:
        token = self._require_token()
        params: dict[str, Any] = {}
        if query:
            params["q"] = query
        if sort:
            params["sort"] = sort
        if page is not None:
            params["page"] = int(page)
        if page_size is not None:
            params["page_size"] = int(page_size)
        path = "/catalog/lists"
        if params:
            path = f"{path}?{urlencode(params)}"
        return self._request_json("GET", path, bearer_token=token)

    def get_team_list_items(
        self,
        list_id: str,
        *,
        page: int = 1,
        page_size: int = 25,
        entity_type: str | None = None,
    ) -> dict[str, Any]:
        token = self._require_token()
        params: dict[str, Any] = {"page": int(page), "page_size": int(page_size)}
        if entity_type in ("company", "person"):
            params["entity_type"] = entity_type
        return self._request_json(
            "GET",
            f"/catalog/lists/{quote(str(list_id), safe='')}/items?{urlencode(params)}",
            bearer_token=token,
        )

    def _list_write_token(self, expected_team_id: str | None) -> str:
        token = self._require_token()
        if not expected_team_id or expected_team_id != self._cached_active_team_id:
            raise SharedCatalogValidationError(
                "Équipe non confirmée. Actualisez les listes avant de continuer.",
                code="expected_team_mismatch",
            )
        return token

    def create_team_list(self, name: str, *, expected_team_id: str | None) -> dict[str, Any]:
        token = self._list_write_token(expected_team_id)
        return self._request_json(
            "POST",
            "/catalog/lists",
            json_body={"name": name, "expected_team_id": expected_team_id},
            bearer_token=token,
        )

    def add_items_to_team_list(self, list_id: str, entity_type: str, entity_ids: list[str],
                               *, expected_team_id: str | None) -> dict[str, Any]:
        token = self._list_write_token(expected_team_id)
        return self._request_json(
            "POST",
            f"/catalog/lists/{quote(str(list_id), safe='')}/items",
            json_body={
                "entity_type": entity_type,
                "entity_ids": entity_ids,
                "expected_team_id": expected_team_id,
            },
            bearer_token=token,
        )

    def list_conflicts(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/conflicts", bearer_token=token)

    def analyze_site(self, payload: dict[str, Any]) -> dict[str, Any]:
        token = self._require_token()
        with self._lock:
            target_team = payload.get("expected_team_id") or self._cached_active_team_id
        body = dict(payload)
        if target_team and "expected_team_id" not in body:
            body["expected_team_id"] = target_team
        return self._request_json("POST", "/catalog/sites/analyze", json_body=body, bearer_token=token)

    def get_site_summary(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/sites/summary", bearer_token=token)

    def get_entity_proofs(self, entity_type: str, entity_id: str) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json(
            "GET",
            f"/catalog/entities/{entity_type}/{entity_id}/proofs",
            bearer_token=token,
        )

    def apply_correction(self, payload: dict[str, Any]) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("POST", "/catalog/corrections", json_body=payload, bearer_token=token)

    def withdraw_entity(self, payload: dict[str, Any]) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("POST", "/catalog/withdrawals", json_body=payload, bearer_token=token)

    def _resolve_operation_binding(
        self,
        *,
        idempotency_key: str | None,
        expected_team_id: str | None,
    ) -> tuple[str, str]:
        """Enforce H01 durable (idempotency_key, expected_team_id) binding before any write."""
        if idempotency_key is not None and not str(idempotency_key).strip():
            raise SharedCatalogValidationError("idempotency_key cannot be blank.")
        with self._lock:
            active_team = self._cached_active_team_id
            if expected_team_id is not None:
                if active_team and expected_team_id != active_team:
                    raise SharedCatalogConflictError(
                        "Target team does not match the active authenticated team context."
                    )
                target_team = expected_team_id
            else:
                if not active_team:
                    raise SharedCatalogValidationError(
                        "No active team selected; select a team before writing to the shared catalog."
                    )
                target_team = active_team

            if idempotency_key:
                op_key = str(idempotency_key).strip()
                bound_team = self._op_team_bindings.get(op_key)
                if bound_team is not None and bound_team != target_team:
                    raise SharedCatalogConflictError(
                        "This idempotency_key is already bound to a different team; retry refused."
                    )
                if bound_team is None and expected_team_id is None and self._cached_team_count != 1:
                    raise SharedCatalogValidationError(
                        "Explicit idempotency_key requires expected_team_id to prevent cross-team replay."
                    )
                self._op_team_bindings[op_key] = target_team
            else:
                op_key = f"op-{secrets.token_urlsafe(18)}"
                self._op_team_bindings[op_key] = target_team
            return op_key, target_team


MULTILINGUAL_ROLE_SHORTCUTS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("rh", "drh", "hr", "ressources humaines", "human resources", "الموارد البشرية", "موارد بشرية"),
        ("Responsable RH", "Directeur RH", "DRH", "HR Manager", "HR Director", "Head of HR"),
    ),
    (
        ("maint", "maintenance", "الصيانة", "مسؤول الصيانة", "تقني"),
        ("Responsable maintenance", "Maintenance Manager", "Directeur technique", "Technical Director", "Chef de maintenance"),
    ),
    (
        ("prod", "production", "usine", "plant", "الإنتاج", "مصنع"),
        ("Responsable production", "Production Manager", "Directeur de production", "Plant Manager", "Directeur d’usine"),
    ),
    (
        ("dg", "pdg", "ceo", "cfo", "daf", "المدير العام", "المالية"),
        ("Directeur général", "CEO", "Directeur financier", "CFO", "DAF"),
    ),
    (
        ("achats", "purchasing", "procurement", "commercial", "sales", "المشتريات", "تجاري"),
        ("Responsable des achats", "Directeur commercial", "Sales Manager", "Responsable logistique"),
    ),
)


def suggest_local_roles(prefix: str, *, local_directory_path: Path | None = None, limit: int = 12) -> list[str]:
    """Pure local multilingual (FR/EN/AR) job title suggestions (zero network calls, zero contact fields)."""
    key_prefix = _fold_prefix(prefix)
    if not key_prefix:
        return []

    shortcut_hits: list[str] = []
    for aliases, expanded in MULTILINGUAL_ROLE_SHORTCUTS:
        norm_aliases = tuple(_fold_prefix(a) for a in aliases)
        matched = any(
            alias == key_prefix
            or (len(key_prefix) >= 2 and alias.startswith(key_prefix))
            or (len(key_prefix) >= 3 and key_prefix in alias)
            for alias in norm_aliases
            if alias
        )
        if matched:
            shortcut_hits.extend(expanded)

    candidates: list[str] = list(BUILTIN_JOB_TITLES)
    if local_directory_path is not None and local_directory_path.is_file():
        try:
            from sellbird import directory

            candidates.extend(directory.saved_titles(local_directory_path))
        except Exception:
            pass

    seen: set[str] = set()
    matches: list[str] = []
    shortcut_set = set(shortcut_hits)
    for title in [*shortcut_hits, *candidates]:
        folded = _fold_prefix(title)
        if not folded or folded in seen or "@" in title:
            continue
        if folded.startswith(key_prefix) or title in shortcut_set:
            seen.add(folded)
            matches.append(title)
            if len(matches) >= limit:
                break
    return matches
