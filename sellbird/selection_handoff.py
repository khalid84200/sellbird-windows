"""Profile- and service-isolated temporary selection handoff store (Mission 17).

Strict boundaries:
- Kept exclusively in Python memory (never in URLs, logs, localStorage, or SQLite).
- Isolated per `(profile, service)` scope key.
- Uses stable person references (`person:<server_id>` or deterministic content fingerprint
  `trial:<sha256[:24]>`) — never display rank/index.
- Visitor -> authenticated transfer is allowed strictly ONCE, and strictly to the account
  that completes the initiated auth flow immediately following preparation.
- Purged immediately on logout, team switch, or session invalidation.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any


ALLOWED_ACTIONS = frozenset({"create_campaign", "save_to_crm", "add_to_list"})
MAX_HANDOFF_ITEMS = 100
DEFAULT_HANDOFF_TTL_SECONDS = 900.0
DEFAULT_CACHE_TTL_SECONDS = 1800.0

_CARD_STR_KEYS = (
    "person_id",
    "company_id",
    "full_name",
    "first_name",
    "last_name",
    "title",
    "company_name",
    "company_domain",
    "domain",
    "industry",
    "work_country",
    "work_city",
    "establishment_country",
    "establishment_city",
    "source_code",
    "source_name",
    "provenance",
    "verified_at",
    "email_status",
)
_CARD_LIST_KEYS = ("shared_emails", "shared_phones", "shared_linkedin")


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _first_email(card: dict[str, Any]) -> str:
    shared = card.get("shared_emails")
    if isinstance(shared, list):
        for entry in shared:
            s = _norm(entry)
            if s:
                return s
    return _norm(card.get("email"))


def stable_person_ref(card: dict[str, Any]) -> str:
    """Return a stable reference for a person card (never screen position)."""
    pid = str(card.get("person_id") or "").strip()
    if pid:
        return f"person:{pid}"
    existing = str(card.get("selection_ref") or "").strip()
    if existing.startswith(("person:", "trial:")) and len(existing) >= 10:
        return existing
    parts = [
        _first_email(card),
        _norm(card.get("full_name")),
        _norm(card.get("company_name")),
        _norm(card.get("title")),
        _norm(card.get("work_city") or card.get("establishment_city")),
        _norm(card.get("work_country") or card.get("establishment_country")),
    ]
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:24]
    return f"trial:{digest}"


def sanitize_person_card(raw: Any, *, default_provenance: str = "shared_catalog") -> dict[str, Any] | None:
    """Normalize a person card keeping only allowed non-secret display/contact fields."""
    if not isinstance(raw, dict):
        return None
    out: dict[str, Any] = {}
    for k in _CARD_STR_KEYS:
        val = raw.get(k)
        out[k] = str(val).strip() if isinstance(val, str) and val.strip() else None
    for k in _CARD_LIST_KEYS:
        val = raw.get(k)
        if isinstance(val, list):
            out[k] = [str(v).strip() for v in val if isinstance(v, str) and v.strip()]
        else:
            out[k] = []
    # Also accept singular email/linkedin for compatibility
    if not out["shared_emails"] and isinstance(raw.get("email"), str) and raw["email"].strip():
        out["shared_emails"] = [raw["email"].strip()]
    if not out["shared_linkedin"] and isinstance(raw.get("linkedin"), str) and raw["linkedin"].strip():
        out["shared_linkedin"] = [raw["linkedin"].strip()]
    if not out["full_name"] and (out["first_name"] or out["last_name"]):
        out["full_name"] = " ".join(p for p in (out["first_name"], out["last_name"]) if p)
    if not (out["full_name"] or out["company_name"] or out["shared_emails"]):
        return None
    if not out["provenance"]:
        out["provenance"] = default_provenance
    if isinstance(raw.get("email_verified"), bool):
        out["email_verified"] = raw["email_verified"]
    out["selection_ref"] = stable_person_ref(out)
    return out


class SelectionHandoffError(Exception):
    """Explicit error for selection handoff validation or authorization failures."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "handoff_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class SelectionHandoffStore:
    """Thread-safe in-memory store for temporary selection handoffs isolated by scope."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._caches: dict[str, dict[str, tuple[float, dict[str, Any]]]] = {}
        self._handoffs: dict[str, dict[str, Any]] = {}

    def _prune_locked(self, now: float) -> None:
        for scope, entries in list(self._caches.items()):
            for ref, (exp, _) in list(entries.items()):
                if exp <= now:
                    del entries[ref]
            if not entries:
                del self._caches[scope]
        for hid, rec in list(self._handoffs.items()):
            # Keep consumed records briefly to return explicit already_consumed (409)
            retention = rec["expires_at"] + 300.0 if rec["consumed"] else rec["expires_at"]
            if retention <= now:
                del self._handoffs[hid]

    def cache_search_items(
        self,
        scope_key: str,
        items: list[dict[str, Any]],
        *,
        provenance: str,
        ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
    ) -> list[dict[str, Any]]:
        """Cache sanitized server-returned person cards keyed by stable `selection_ref`."""
        if not scope_key:
            return items
        now = time.time()
        exp = now + max(60.0, float(ttl_seconds))
        out: list[dict[str, Any]] = []
        with self._lock:
            self._prune_locked(now)
            bucket = self._caches.setdefault(scope_key, {})
            for raw in items:
                clean = sanitize_person_card(raw, default_provenance=provenance)
                if clean is None:
                    continue
                bucket[clean["selection_ref"]] = (exp, dict(clean))
                enriched = dict(raw)
                enriched["selection_ref"] = clean["selection_ref"]
                enriched.setdefault("provenance", clean["provenance"])
                out.append(enriched)
        return out

    def prepare_handoff(
        self,
        scope_key: str,
        *,
        action: str,
        refs: list[str],
        filters: dict[str, Any] | None = None,
        origin: str,
        origin_session_gen: int,
        origin_user_id: str | None = None,
        origin_team_id: str | None = None,
        fallback_items: list[dict[str, Any]] | None = None,
        ttl_seconds: float = DEFAULT_HANDOFF_TTL_SECONDS,
    ) -> dict[str, Any]:
        """Store an opaque temporary snapshot of selected person cards; return zero PII."""
        if action not in ALLOWED_ACTIONS:
            raise SelectionHandoffError(
                "Action de sélection non autorisée.", status_code=400, code="invalid_action"
            )
        if origin not in ("visitor", "authenticated"):
            raise SelectionHandoffError("Origine invalide.", status_code=400, code="invalid_origin")
        if not isinstance(refs, list) or not refs:
            raise SelectionHandoffError(
                "Sélectionnez au moins une personne avant de continuer.",
                status_code=400,
                code="empty_selection",
            )
        if len(refs) > MAX_HANDOFF_ITEMS:
            raise SelectionHandoffError(
                f"Maximum {MAX_HANDOFF_ITEMS} personnes par sélection.",
                status_code=400,
                code="selection_too_large",
            )

        dedup_refs: list[str] = []
        seen_refs: set[str] = set()
        for r in refs:
            clean_ref = str(r or "").strip()
            if clean_ref and clean_ref not in seen_refs:
                seen_refs.add(clean_ref)
                dedup_refs.append(clean_ref)
        if not dedup_refs:
            raise SelectionHandoffError(
                "Références de sélection invalides.", status_code=400, code="empty_selection"
            )

        default_prov = "shared_catalog_trial" if origin == "visitor" else "shared_catalog"
        fallback_map: dict[str, dict[str, Any]] = {}
        if isinstance(fallback_items, list):
            for raw in fallback_items:
                clean = sanitize_person_card(raw, default_provenance=default_prov)
                if clean is not None:
                    fallback_map[clean["selection_ref"]] = clean

        now = time.time()
        resolved_items: list[dict[str, Any]] = []
        with self._lock:
            self._prune_locked(now)
            bucket = self._caches.get(scope_key, {})
            for ref in dedup_refs:
                cached = bucket.get(ref)
                if cached is not None and cached[0] > now:
                    resolved_items.append(dict(cached[1]))
                elif ref in fallback_map:
                    resolved_items.append(dict(fallback_map[ref]))
                else:
                    raise SelectionHandoffError(
                        "Une ou plusieurs fiches sélectionnées ne sont plus disponibles. Relancez la recherche.",
                        status_code=410,
                        code="selection_expired",
                    )

            hid = f"hnd-{secrets.token_hex(12)}"
            exp_ts = now + max(30.0, float(ttl_seconds))
            exp_iso = datetime.fromtimestamp(exp_ts, tz=timezone.utc).isoformat()
            clean_filters = {
                str(k): str(v).strip()[:160]
                for k, v in (filters or {}).items()
                if k in ("role", "country", "city", "industry", "query") and isinstance(v, str) and v.strip()
            }
            self._handoffs[hid] = {
                "handoff_id": hid,
                "scope_key": scope_key,
                "action": action,
                "origin": origin,
                "origin_session_gen": int(origin_session_gen),
                "origin_user_id": str(origin_user_id or ""),
                "origin_team_id": str(origin_team_id or ""),
                "filters": clean_filters,
                "items": resolved_items,
                "created_at": now,
                "expires_at": exp_ts,
                "expires_at_iso": exp_iso,
                "consumed": False,
                "cancelled": False,
            }
        return {
            "handoff_id": hid,
            "action": action,
            "count": len(resolved_items),
            "origin": origin,
            "expires_at": exp_iso,
        }

    def peek_handoff(self, handoff_id: str, *, scope_key: str) -> dict[str, Any]:
        """Return non-PII status metadata for a handoff belonging to `scope_key`."""
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            rec = self._handoffs.get(handoff_id)
            if rec is None:
                return {"found": False, "valid": False, "reason": "not_found"}
            if rec["scope_key"] != scope_key:
                return {"found": False, "valid": False, "reason": "scope_mismatch"}
            if rec["cancelled"]:
                return {"found": True, "valid": False, "reason": "cancelled"}
            if rec["consumed"]:
                return {"found": True, "valid": False, "reason": "already_consumed"}
            if rec["expires_at"] <= now:
                return {"found": True, "valid": False, "reason": "expired"}
            return {
                "found": True,
                "valid": True,
                "action": rec["action"],
                "origin": rec["origin"],
                "count": len(rec["items"]),
                "expires_at": rec["expires_at_iso"],
            }

    def consume_handoff(
        self,
        handoff_id: str,
        *,
        scope_key: str,
        authenticated: bool,
        user_id: str | None,
        team_id: str | None,
        current_session_gen: int,
    ) -> dict[str, Any]:
        """Consume a handoff strictly once with scope, auth, and session-generation checks."""
        if not authenticated or not user_id:
            raise SelectionHandoffError(
                "Connectez-vous avant de reprendre votre sélection.",
                status_code=401,
                code="not_authenticated",
            )
        if not team_id:
            raise SelectionHandoffError(
                "Sélectionnez une équipe active avant de reprendre votre sélection.",
                status_code=403,
                code="team_required",
            )
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            rec = self._handoffs.get(handoff_id)
            if rec is None:
                raise SelectionHandoffError(
                    "Sélection temporaire introuvable ou expirée.",
                    status_code=410,
                    code="handoff_expired",
                )
            if rec["scope_key"] != scope_key:
                raise SelectionHandoffError(
                    "Cette sélection appartient à un autre profil ou serveur.",
                    status_code=403,
                    code="handoff_scope_mismatch",
                )
            if rec["cancelled"]:
                raise SelectionHandoffError(
                    "Cette sélection a été annulée.",
                    status_code=410,
                    code="handoff_cancelled",
                )
            if rec["consumed"]:
                raise SelectionHandoffError(
                    "Cette sélection a déjà été transférée.",
                    status_code=409,
                    code="handoff_already_consumed",
                )
            if rec["expires_at"] <= now:
                raise SelectionHandoffError(
                    "Cette sélection temporaire a expiré. Sélectionnez à nouveau vos fiches.",
                    status_code=410,
                    code="handoff_expired",
                )
            if rec["origin"] == "visitor":
                # Allow transfer ONLY to the session completing the initiated login flow.
                if int(current_session_gen) != int(rec["origin_session_gen"]) + 1:
                    raise SelectionHandoffError(
                        "La session active ne correspond pas à la connexion initiée depuis cette sélection.",
                        status_code=403,
                        code="handoff_account_mismatch",
                    )
            else:
                if str(user_id) != rec["origin_user_id"] or str(team_id) != rec["origin_team_id"]:
                    raise SelectionHandoffError(
                        "Cette sélection appartient à un autre compte ou une autre équipe.",
                        status_code=403,
                        code="handoff_account_mismatch",
                    )

            rec["consumed"] = True
            items = [dict(it) for it in rec["items"]]
            missing_server_ids = [
                it["selection_ref"] for it in items if not it.get("person_id")
            ]
            return {
                "handoff_id": handoff_id,
                "action": rec["action"],
                "origin": rec["origin"],
                "filters": dict(rec["filters"]),
                "items": items,
                "count": len(items),
                "missing_server_ids": missing_server_ids,
            }

    def cancel_handoff(self, handoff_id: str, *, scope_key: str) -> dict[str, Any]:
        with self._lock:
            rec = self._handoffs.get(handoff_id)
            if rec is None or rec["scope_key"] != scope_key:
                return {"cancelled": False}
            rec["cancelled"] = True
            return {"cancelled": True}

    def purge_scope(self, scope_key: str) -> None:
        """Immediately erase all cached items and pending handoffs for a scope."""
        if not scope_key:
            return
        with self._lock:
            self._caches.pop(scope_key, None)
            for hid, rec in list(self._handoffs.items()):
                if rec["scope_key"] == scope_key:
                    del self._handoffs[hid]


SELECTION_HANDOFF_STORE = SelectionHandoffStore()
