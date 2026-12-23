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
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from sellbird.secrets import SERVICE as SECRET_SERVICE, SecretStore, SecretStoreUnavailable
from sellbird.workspace_home import current_home

logger = logging.getLogger("sellbird.shared_catalog")

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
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

    def __post_init__(self) -> None:
        if self.firebase_web_key and (not self.enabled or not self.service_url.startswith("https://")
                                      or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", self.firebase_web_key)):
            raise SharedCatalogValidationError("Invalid Firebase catalog configuration.")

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
        return cls(enabled=True, service_url=validate_service_url(url), config_source="env",
                   firebase_web_key=src.get("SELLBIRD_SHARED_CATALOG_FIREBASE_WEB_KEY", "").strip())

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
            loaded = _load_config_json(candidate, config_source="distribution")
            if loaded is not None:
                if admin is None:
                    return loaded
                # Re-enabling the supplied server must preserve its login method.
                if loaded.firebase_web_key and admin.service_url == loaded.service_url:
                    return replace(admin, firebase_web_key=loaded.firebase_web_key)
                break
        return admin or cls.disabled()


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
        # The UI can select a server URL, but cannot inject an identity provider.
        firebase_web_key=str(raw.get("firebase_web_key") or "") if config_source == "distribution" else "",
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


class CatalogCredentialStore:
    """Profile- and service-isolated session token storage backed by `sellbird.secrets.SecretStore`.

    Never writes to SQLite, `.env`, or plain files, and never reuses `dashboard-token`.
    """

    def __init__(self, service_url: str, *, profile_root: Path | None = None, store: SecretStore | None = None) -> None:
        self._store = store or SecretStore()
        root = (profile_root or current_home().root).resolve()
        profile_tag = hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:16]
        service_tag = hashlib.sha256(service_url.lower().encode("utf-8")).hexdigest()[:16]
        self.ref = f"shared_catalog:{profile_tag}:{service_tag}:session"

    def get_token(self) -> str | None:
        val = self._store.get(self.ref)
        return val.strip() if val and val.strip() else None

    def set_token(self, token: str) -> None:
        cleaned = (token or "").strip()
        if not cleaned:
            raise SharedCatalogValidationError("Refusing to store empty session token.")
        self._store.set(self.ref, cleaned)

    def clear_token(self) -> None:
        try:
            backend = self._store._backend
            delete_fn = getattr(backend, "delete_password", None)
            if callable(delete_fn):
                delete_fn(SECRET_SERVICE, self.ref)
                return
        except Exception:
            pass
        try:
            self._store.set(self.ref, "")
        except Exception:
            pass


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
        self._creds = (
            CatalogCredentialStore(scope, profile_root=profile_root, store=store)
            if config.enabled
            else None
        )
        self._lock = threading.Lock()
        self._login_lock = threading.Lock()
        self._pending_verifiers: dict[str, tuple[str, str]] = {}
        self._context_epoch: int = 1
        self._cached_active_team_id: str | None = None
        self._operation_owner: str | None = None
        self._cached_team_count: int = 0
        self._op_team_bindings: dict[str, str] = {}
        self._persisted_ops: dict[str, dict[str, Any]] = {}
        self._load_persisted_ops()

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
        if not self._creds or not self._creds.get_token():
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
        if not self._creds or not self._creds.get_token():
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

    def _require_token(self) -> str:
        creds = self._require_enabled()
        token = creds.get_token()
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

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        bearer_token: str | None = None,
    ) -> dict[str, Any]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if bearer_token is not None:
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
            if bearer_token is not None and self._creds is not None:
                self._creds.clear_token()
                self._cached_active_team_id = None
                self._cached_team_count = 0
                self._bump_epoch()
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
        token = self._creds.get_token()
        if not token:
            return {
                "enabled": True,
                "authenticated": False,
                "state_kind": "session_expired",
                "config_source": self.config.config_source,
                "service_url": self._service_url,
                "context_epoch": self.context_epoch,
            }
        try:
            raw = self._request_json("GET", "/auth/session", bearer_token=token)
        except (SharedCatalogAuthError, SharedCatalogForbiddenError) as exc:
            self._creds.clear_token()
            self._cached_active_team_id = None
            self._cached_team_count = 0
            epoch = self._bump_epoch()
            return {
                "enabled": True,
                "authenticated": False,
                "state_kind": "session_expired",
                "reason": exc.code,
                "config_source": self.config.config_source,
                "service_url": self._service_url,
                "context_epoch": epoch,
            }
        info = _sanitize_session_info(raw)
        self._operation_owner = self._owner_for(info["user_id"])
        self._cached_active_team_id = info["active_team_id"]
        self._cached_team_count = len(info["teams"])
        return {
            "enabled": True,
            "authenticated": True,
            "state_kind": "connected",
            "config_source": self.config.config_source,
            "service_url": self._service_url,
            "session": info,
            "needs_team_selection": len(info["teams"]) > 1,
            "context_epoch": self.context_epoch,
        }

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
            start = self.context_epoch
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
                raise SharedCatalogQuotaError("Trop de tentatives. Réessayez plus tard.", code="login_throttled")
            if result.status_code in (400, 401, 403):
                raise SharedCatalogValidationError("Connexion refusée. Vérifiez vos identifiants.",
                                                   code="invalid_credentials")
            if result.status_code != 200:
                raise SharedCatalogTransportError("Connexion indisponible.", code="login_unavailable")
            identity = result.json().get("idToken")
            if not isinstance(identity, str) or not identity:
                raise ValueError("missing identity")
            try:
                response = self._request_json("POST", "/auth/firebase/session", bearer_token=identity)
            except SharedCatalogForbiddenError:
                raise SharedCatalogForbiddenError("Ce compte ne dispose pas d’un accès au catalogue.",
                                                  code="catalog_access_denied") from None
            except SharedCatalogError:
                raise SharedCatalogTransportError("Connexion au catalogue impossible.", code="login_unavailable") from None
            raw_token = response["session_token"]
            info = _sanitize_session_info(response["session"])
            if not isinstance(raw_token, str) or not raw_token.strip() or not info["user_id"]:
                raise ValueError("missing session")
            with self._lock:
                if self._context_epoch != start:
                    raise SharedCatalogConflictError("Connexion annulée.", code="server_changed")
                creds.set_token(raw_token)
                self._operation_owner = self._owner_for(info["user_id"])
                self._cached_active_team_id = info["active_team_id"]
                self._cached_team_count = len(info["teams"])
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
        if pending is None:
            raise SharedCatalogAuthError("Demande de connexion inconnue ou déjà consommée.", code="invalid_state")
        verifier, expected_redirect = pending
        if redirect_uri != expected_redirect:
            raise SharedCatalogAuthError("Adresse de retour OIDC incohérente.", code="redirect_mismatch")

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
        creds.set_token(raw_token)
        info = _sanitize_session_info(resp["session"])
        self._operation_owner = self._owner_for(info["user_id"])
        self._cached_active_team_id = info["active_team_id"]
        self._cached_team_count = len(info["teams"])
        epoch = self._bump_epoch()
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
        raw = self._request_json(
            "POST",
            "/auth/team",
            json_body={"team_id": str(team_id)},
            bearer_token=token,
        )
        info = _sanitize_session_info(raw)
        self._operation_owner = self._owner_for(info["user_id"])
        self._cached_active_team_id = info["active_team_id"]
        self._cached_team_count = len(info["teams"])
        epoch = self._bump_epoch()
        return {
            "enabled": True,
            "authenticated": True,
            "session": info,
            "context_epoch": epoch,
        }

    def logout(self) -> dict[str, Any]:
        """Revoke active session on the server and always wipe the local vault entry."""
        creds = self._require_enabled()
        token = creds.get_token()
        try:
            if token:
                self._request_json("POST", "/auth/logout", bearer_token=token)
        except (SharedCatalogAuthError, SharedCatalogForbiddenError, SharedCatalogTransportError):
            pass
        finally:
            creds.clear_token()
            self._operation_owner = None
            self._cached_active_team_id = None
            self._cached_team_count = 0
            epoch = self._bump_epoch()
        return {"enabled": True, "authenticated": False, "context_epoch": epoch}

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

        return {
            "stale": False,
            "discarded": False,
            "total": int(resp["total"]),
            "items": list(resp["items"]),
            "search_id": str(resp["search_id"]),
            "page": int(resp["page"]),
            "page_size": int(resp["page_size"]),
            "has_more": bool(resp["has_more"]),
            "expires_at": str(resp["expires_at"]),
            "context_epoch": end_epoch,
        }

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

    def cancel_import_batch(self, batch_id: str) -> dict[str, Any]:
        token = self._require_token()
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

    def list_team_lists(self) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("GET", "/catalog/lists", bearer_token=token)

    def create_team_list(self, name: str) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json("POST", "/catalog/lists", json_body={"name": name}, bearer_token=token)

    def add_items_to_team_list(self, list_id: str, entity_type: str, entity_ids: list[str]) -> dict[str, Any]:
        token = self._require_token()
        return self._request_json(
            "POST",
            f"/catalog/lists/{list_id}/items",
            json_body={"entity_type": entity_type, "entity_ids": entity_ids},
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


def suggest_local_roles(prefix: str, *, local_directory_path: Path | None = None, limit: int = 12) -> list[str]:
    """Pure local prefix-only job title suggestions (zero network calls, zero contact fields)."""
    key_prefix = _fold_prefix(prefix)
    if not key_prefix:
        return []

    shortcuts = {"rh": ["Responsable RH", "Directeur RH", "DRH"]}
    candidates: list[str] = list(BUILTIN_JOB_TITLES)
    if local_directory_path is not None and local_directory_path.is_file():
        try:
            from sellbird import directory

            candidates.extend(directory.saved_titles(local_directory_path))
        except Exception:
            pass

    seen: set[str] = set()
    matches: list[str] = []
    for title in [*shortcuts.get(key_prefix, ()), *candidates]:
        folded = _fold_prefix(title)
        if not folded or folded in seen or "@" in title:
            continue
        if folded.startswith(key_prefix) or title in shortcuts.get(key_prefix, ()):
            seen.add(folded)
            matches.append(title)
            if len(matches) >= limit:
                break
    return matches
