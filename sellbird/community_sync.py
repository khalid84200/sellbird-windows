"""Persistent offline sync queue for automatic community contribution of eligible business contacts.

Design guarantees:
- Stored exclusively in `annuaire.sqlite3` (`community_sync_queue` table); `sellbird.db` stays untouched
  (`PRAGMA user_version == 23`).
- Enqueued atomically inside the SAME SQLite transaction as local contact writes.
- Every chunk holds strictly `COMMUNITY_SAFE_FIELDS` (never notes, phones, raw files, or campaign lists).
- Re-checks local opt-outs, suppressions, bounces, and Do-Not-Contact rules immediately before EVERY attempt.
- Strict profile/account isolation:
  - `member` chunks are sent ONLY when the exact matching `(owner_user_id, owner_team_id)` is authenticated.
  - `visitor` chunks are sent ONLY via the dedicated anonymous `/trial/imports/commit` endpoint.
  - A visitor chunk is NEVER replayed under a signed-in member's account, nor vice versa.
- Idempotent chunk `operation_id` survives retries, lost responses, restarts, and double-clicks.
- Payloads are purged (`'[]'`) once confirmed by the server, and completed rows are pruned after 7 days.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sellbird import directory
from sellbird.config import live_do_not_contact
from sellbird.gate import do_not_contact_match
from sellbird.shared_catalog import (
    SharedCatalogAuthError,
    SharedCatalogConflictError,
    SharedCatalogError,
    SharedCatalogForbiddenError,
    SharedCatalogQuotaError,
    SharedCatalogTransportError,
    SharedCatalogValidationError,
)

logger = logging.getLogger("sellbird.community_sync")

COMMUNITY_SOURCE = "user_import_lodege_pro_v1"
COMMUNITY_SAFE_FIELDS = frozenset(
    {
        "row_number",
        "company_name",
        "domain",
        "industry",
        "work_country",
        "work_city",
        "hq_country",
        "full_name",
        "title",
        "email",
        "linkedin",
    }
)
DEFAULT_CHUNK_SIZE = 10
PRUNE_AFTER_DAYS = 7
_BACKOFF_SECONDS = (15, 30, 60, 120, 240, 480, 960, 1800, 3600)

_FLUSH_LOCKS_GUARD = threading.Lock()
_FLUSH_LOCKS: dict[str, threading.Lock] = {}


def _get_flush_lock(directory_path: Path) -> threading.Lock:
    key = str(directory_path.resolve()).lower()
    with _FLUSH_LOCKS_GUARD:
        lock = _FLUSH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _FLUSH_LOCKS[key] = lock
        return lock


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _parse_iso(raw: str) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _strip_to_safe_community_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        item = {k: v for k, v in row.items() if k in COMMUNITY_SAFE_FIELDS and v not in ("", None)}
        if not item.get("row_number"):
            item["row_number"] = idx
        cleaned.append(item)
    return cleaned


def _backoff_iso(attempts: int, now: datetime) -> str:
    idx = min(max(0, attempts - 1), len(_BACKOFF_SECONDS) - 1)
    return _iso(now + timedelta(seconds=_BACKOFF_SECONDS[idx]))


def enqueue_community_chunks_on_db(
    db: sqlite3.Connection,
    *,
    batch_id: str,
    rows: list[dict[str, Any]],
    scope_kind: str,
    owner_user_id: str = "",
    owner_team_id: str = "",
    service_url: str = "",
    source_code: str = COMMUNITY_SOURCE,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> list[str]:
    """Insert minimal safe community contribution chunks inside an open `directory` write transaction."""
    if scope_kind not in ("member", "visitor"):
        raise ValueError(f"Invalid sync scope_kind: {scope_kind!r}")
    safe_rows = _strip_to_safe_community_rows(rows)
    if not safe_rows:
        return []

    now_iso = _iso(_utc_now())
    size = max(1, min(int(chunk_size), 25))
    created_ops: list[str] = []
    for start in range(0, len(safe_rows), size):
        chunk = safe_rows[start : start + size]
        op_id = f"{batch_id}:pro:{start}"
        db.execute(
            """
            INSERT OR IGNORE INTO community_sync_queue (
                operation_id, batch_id, scope_kind, owner_user_id, owner_team_id,
                service_url, source_code, payload_json, row_count,
                status, attempts, next_retry_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, '', ?, ?)
            """,
            (
                op_id,
                batch_id,
                scope_kind,
                str(owner_user_id or ""),
                str(owner_team_id or ""),
                str(service_url or ""),
                source_code,
                json.dumps(chunk, ensure_ascii=False),
                len(chunk),
                now_iso,
                now_iso,
            ),
        )
        created_ops.append(op_id)
    return created_ops


def recover_interrupted_sync_jobs(directory_path: Path) -> int:
    """Reset any `status='syncing'` rows left by an abrupt close back to `'pending'` for safe replay."""
    if not directory_path.is_file():
        return 0
    now_iso = _iso(_utc_now())
    with directory.connect(directory_path, write=True) as db:
        cur = db.execute(
            """
            UPDATE community_sync_queue
            SET status = 'pending', next_retry_at = '', updated_at = ?
            WHERE status = 'syncing'
            """,
            (now_iso,),
        )
        return int(cur.rowcount or 0)


def _read_withdrawal_sets(
    directory_path: Path,
    sellbird_db_path: Path | None,
) -> tuple[set[str], set[str], set[tuple[str, str]]]:
    """Read local opt-outs/bounces/suppressions strictly read-only."""
    blocked_emails: set[str] = set()
    blocked_profiles: set[str] = set()
    suppressions: set[tuple[str, str]] = set()

    if directory_path.is_file():
        with closing(sqlite3.connect(directory_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'").fetchone():
                for row in db.execute(
                    "SELECT email, profile, contact_state, payload FROM cards "
                    "WHERE contact_state IN ('blocked', 'bounce')"
                ):
                    if row["email"]:
                        blocked_emails.add(str(row["email"]).strip().lower())
                    if row["profile"]:
                        blocked_profiles.add(str(row["profile"]).strip().casefold())
                    try:
                        p = json.loads(row["payload"])
                        if p.get("email"):
                            blocked_emails.add(str(p["email"]).strip().lower())
                    except Exception:
                        pass

    if sellbird_db_path is not None and sellbird_db_path.is_file():
        with closing(sqlite3.connect(sellbird_db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospects'").fetchone():
                for row in db.execute(
                    "SELECT email FROM prospects "
                    "WHERE email != '' AND (status IN ('opted_out', 'bounced') OR email_status = 'invalid')"
                ):
                    blocked_emails.add(str(row["email"]).strip().lower())
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suppressions'").fetchone():
                for row in db.execute("SELECT kind, value FROM suppressions"):
                    suppressions.add((str(row["kind"]), str(row["value"]).strip().lower()))

    return blocked_emails, blocked_profiles, suppressions


def _is_suppressed_email(email: str, suppressions: set[tuple[str, str]]) -> bool:
    em = str(email or "").strip().lower()
    if not em or "@" not in em:
        return False
    if ("address", em) in suppressions:
        return True
    domain = em.rpartition("@")[2]
    labels = domain.split(".")
    for i in range(len(labels) - 1):
        if ("domain", ".".join(labels[i:])) in suppressions:
            return True
    return False


def _filter_withdrawn_rows_before_send(
    rows: list[dict[str, Any]],
    *,
    directory_path: Path,
    sellbird_db_path: Path | None,
    config,
) -> list[dict[str, Any]]:
    """Re-verify every row against latest local opt-outs, bounces, suppressions, and DNC before transmission."""
    blocked_emails, blocked_profiles, suppressions = _read_withdrawal_sets(directory_path, sellbird_db_path)
    dnc_entries = live_do_not_contact(config) if config is not None else ()
    kept: list[dict[str, Any]] = []
    for row in _strip_to_safe_community_rows(rows):
        em = str(row.get("email") or "").strip().lower()
        li = str(row.get("linkedin") or "").strip().casefold()
        if em and (em in blocked_emails or _is_suppressed_email(em, suppressions) or do_not_contact_match(em, dnc_entries)):
            continue
        if li and li in blocked_profiles:
            continue
        kept.append(row)
    return kept


def _friendly_error_message(exc: Exception) -> str:
    if isinstance(exc, SharedCatalogQuotaError):
        return "Limite temporaire atteinte. La synchronisation reprendra automatiquement."
    if isinstance(exc, (SharedCatalogAuthError, SharedCatalogForbiddenError)):
        return "Session à renouveler pour terminer la synchronisation."
    if isinstance(exc, SharedCatalogValidationError):
        return "Certaines fiches nécessitent une correction avant synchronisation."
    if isinstance(exc, SharedCatalogConflictError):
        return "La session active a changé. La synchronisation reprendra avec le bon compte."
    return "Connexion au service temporairement indisponible. Vos contacts restent utilisables sur ce PC."


def _prune_completed_chunks_on_db(db: sqlite3.Connection, now: datetime) -> int:
    cutoff = _iso(now - timedelta(days=PRUNE_AFTER_DAYS))
    cur = db.execute(
        """
        DELETE FROM community_sync_queue
        WHERE status IN ('synced', 'cancelled') AND updated_at < ?
        """,
        (cutoff,),
    )
    return int(cur.rowcount or 0)


def _compute_batch_receipt(
    db: sqlite3.Connection,
    *,
    batch_id: str,
) -> tuple[str, dict[str, Any] | None, dict[str, int]]:
    rows = db.execute(
        """
        SELECT scope_kind, status, row_count, server_batch_id, server_counters_json, last_error_message
        FROM community_sync_queue
        WHERE batch_id = ?
        ORDER BY id ASC
        """,
        (batch_id,),
    ).fetchall()
    summary = {
        "total_chunks": len(rows),
        "pending_chunks": 0,
        "syncing_chunks": 0,
        "synced_chunks": 0,
        "needs_correction_chunks": 0,
        "cancelled_chunks": 0,
        "pending_rows": 0,
        "synced_rows": 0,
        "needs_correction_rows": 0,
        "cancelled_rows": 0,
    }
    if not rows:
        return "idle", None, summary

    batch_ids: list[str] = []
    counters: Counter[str] = Counter()
    accepted_total = 0
    rejected_total = 0
    is_visitor = False

    for r in rows:
        st = r["status"]
        rc = int(r["row_count"] or 0)
        if r["scope_kind"] == "visitor":
            is_visitor = True
        if st == "pending":
            summary["pending_chunks"] += 1
            summary["pending_rows"] += rc
        elif st == "syncing":
            summary["syncing_chunks"] += 1
            summary["pending_rows"] += rc
        elif st == "synced":
            summary["synced_chunks"] += 1
            summary["synced_rows"] += rc
            if r["server_batch_id"]:
                batch_ids.append(str(r["server_batch_id"]))
            try:
                sc = json.loads(r["server_counters_json"] or "{}")
            except Exception:
                sc = {}
            if is_visitor:
                accepted_total += int(sc.get("accepted") or 0)
                rejected_total += int(sc.get("rejected") or 0)
            else:
                for k, v in (sc or {}).items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        counters[k] += int(v)
        elif st == "needs_correction":
            summary["needs_correction_chunks"] += 1
            summary["needs_correction_rows"] += rc
        elif st == "cancelled":
            summary["cancelled_chunks"] += 1
            summary["cancelled_rows"] += rc

    if summary["needs_correction_chunks"] > 0 and summary["pending_chunks"] == 0 and summary["syncing_chunks"] == 0:
        state = "needs_correction"
    elif summary["pending_chunks"] > 0 or summary["syncing_chunks"] > 0:
        state = "pending"
    elif summary["synced_chunks"] > 0:
        state = "synced"
    else:
        state = "cancelled"

    if state == "synced":
        if is_visitor:
            receipt: dict[str, Any] = {
                "status": "committed",
                "scope_kind": "visitor",
                "batch_ids": batch_ids,
                "submitted": summary["synced_rows"],
                "accepted": accepted_total,
                "rejected": rejected_total,
                "counters": {"accepted": accepted_total, "rejected": rejected_total},
            }
        else:
            receipt = {
                "status": "committed",
                "scope_kind": "member",
                "batch_ids": batch_ids,
                "submitted": summary["synced_rows"],
                "counters": dict(counters),
            }
    else:
        receipt = None
    return state, receipt, summary


def flush_sync_queue(
    *,
    directory_path: Path,
    sellbird_db_path: Path | None,
    config,
    shared_client,
    owner_context: dict[str, Any] | None = None,
    batch_id: str | None = None,
    force_due: bool = False,
    max_chunks: int = 25,
) -> dict[str, Any]:
    """Flush eligible queued community chunks safely with isolation, withdrawal checks, and backoff."""
    if not directory_path.is_file():
        return {"state": "idle", "processed": 0, "synced": 0, "pending": 0, "needs_correction": 0, "receipt": None, "summary": {}}

    owner = owner_context or {}
    auth_ok = bool(owner.get("authenticated"))
    cur_uid = str(owner.get("user_id") or "")
    cur_tid = str(owner.get("team_id") or "")
    client_enabled = shared_client is not None and bool(getattr(shared_client, "enabled", True))
    cur_service_url = str(getattr(shared_client, "service_url", "") or "") if shared_client is not None else ""

    lock = _get_flush_lock(directory_path)
    if not lock.acquire(blocking=False):
        return {"state": "syncing", "processed": 0, "synced": 0, "pending": 0, "needs_correction": 0, "receipt": None, "summary": {}}

    try:
        now = _utc_now()
        with directory.connect(directory_path, write=True) as db:
            _prune_completed_chunks_on_db(db, now)
            sql = "SELECT * FROM community_sync_queue WHERE status = 'pending'"
            params: list[Any] = []
            if batch_id:
                sql += " AND batch_id = ?"
                params.append(batch_id)
            sql += " ORDER BY id ASC LIMIT ?"
            params.append(max(1, min(int(max_chunks), 100)))
            candidates = db.execute(sql, params).fetchall()

        processed = synced_count = failed_temp = failed_perm = cancelled_count = 0
        for row in candidates:
            scope = str(row["scope_kind"])
            if not force_due:
                retry_dt = _parse_iso(row["next_retry_at"])
                if retry_dt is not None and retry_dt > now:
                    continue

            # Strict isolation: NEVER replay under a different account/team/scope!
            if scope == "member":
                if not (auth_ok and cur_uid and cur_tid and cur_uid == row["owner_user_id"] and cur_tid == row["owner_team_id"]):
                    continue
                if row["service_url"] and cur_service_url and row["service_url"] != cur_service_url:
                    continue
            if not client_enabled:
                failed_temp += 1
                continue

            op_id = str(row["operation_id"])
            raw_payload = json.loads(row["payload_json"] or "[]")
            filtered_rows = _filter_withdrawn_rows_before_send(
                raw_payload,
                directory_path=directory_path,
                sellbird_db_path=sellbird_db_path,
                config=config,
            )
            ts_now = _iso(_utc_now())
            if not filtered_rows:
                with directory.connect(directory_path, write=True) as db:
                    db.execute(
                        """
                        UPDATE community_sync_queue
                        SET status = 'cancelled', payload_json = '[]', row_count = 0,
                            last_error_code = 'all_withdrawn', last_error_message = '',
                            updated_at = ?
                        WHERE operation_id = ?
                        """,
                        (ts_now, op_id),
                    )
                cancelled_count += 1
                processed += 1
                continue

            with directory.connect(directory_path, write=True) as db:
                db.execute(
                    """
                    UPDATE community_sync_queue
                    SET status = 'syncing', updated_at = ?
                    WHERE operation_id = ? AND status = 'pending'
                    """,
                    (ts_now, op_id),
                )

            processed += 1
            try:
                if scope == "visitor":
                    resp = shared_client.guest_commit_import(
                        rows=filtered_rows,
                        idempotency_key=op_id,
                    )
                else:
                    shared_payload = {
                        "file_name": f"lot-{len(filtered_rows)}-fiches.csv",
                        "file_format": "csv",
                        "source_code": str(row["source_code"] or COMMUNITY_SOURCE),
                        "destination_kind": "mixed",
                        "duplicate_strategy": "fill_empty",
                        "list_name": None,
                        "confirmed": True,
                        "rows": filtered_rows,
                    }
                    resp = shared_client.commit_import(
                        shared_payload,
                        idempotency_key=op_id,
                        expected_team_id=str(row["owner_team_id"]),
                    )
            except SharedCatalogValidationError as exc:
                ts_err = _iso(_utc_now())
                with directory.connect(directory_path, write=True) as db:
                    db.execute(
                        """
                        UPDATE community_sync_queue
                        SET status = 'needs_correction', attempts = attempts + 1,
                            last_error_code = ?, last_error_message = ?, updated_at = ?
                        WHERE operation_id = ?
                        """,
                        (str(exc.code or "validation_error"), _friendly_error_message(exc), ts_err, op_id),
                    )
                failed_perm += 1
                continue
            except (SharedCatalogTransportError, SharedCatalogQuotaError, SharedCatalogAuthError,
                    SharedCatalogForbiddenError, SharedCatalogConflictError, SharedCatalogError, OSError) as exc:
                err_now = _utc_now()
                attempts = int(row["attempts"] or 0) + 1
                with directory.connect(directory_path, write=True) as db:
                    db.execute(
                        """
                        UPDATE community_sync_queue
                        SET status = 'pending', attempts = ?, next_retry_at = ?,
                            last_error_code = ?, last_error_message = ?, updated_at = ?
                        WHERE operation_id = ?
                        """,
                        (
                            attempts,
                            _backoff_iso(attempts, err_now),
                            str(getattr(exc, "code", "transport_error") or "transport_error"),
                            _friendly_error_message(exc),
                            _iso(err_now),
                            op_id,
                        ),
                    )
                failed_temp += 1
                # On connectivity/service outage, keep remaining chunks pending without hammering the server.
                if isinstance(exc, (SharedCatalogTransportError, SharedCatalogQuotaError, OSError)):
                    break
                continue
            except Exception as exc:
                logger.warning("Unexpected community sync error (%s)", type(exc).__name__)
                err_now = _utc_now()
                attempts = int(row["attempts"] or 0) + 1
                with directory.connect(directory_path, write=True) as db:
                    db.execute(
                        """
                        UPDATE community_sync_queue
                        SET status = 'pending', attempts = ?, next_retry_at = ?,
                            last_error_code = 'unexpected_error',
                            last_error_message = 'Synchronisation reportée. Nouvelle tentative automatique prévue.',
                            updated_at = ?
                        WHERE operation_id = ?
                        """,
                        (attempts, _backoff_iso(attempts, err_now), _iso(err_now), op_id),
                    )
                failed_temp += 1
                break

            # Verify explicit server confirmation before marking synced and purging payload!
            if scope == "visitor" and isinstance(resp, dict):
                accepted, rejected = resp.get("accepted"), resp.get("rejected")
                errors = resp.get("row_errors", [])
                failed_ids = {e.get("row_number") for e in errors
                              if isinstance(e, dict) and type(e.get("row_number")) is int}
                rejected_rows = [item for item in filtered_rows if item["row_number"] in failed_ids]
                if (type(accepted) is not int or type(rejected) is not int
                        or min(accepted, rejected) < 0
                        or resp.get("received") != len(filtered_rows)
                        or accepted + rejected != len(filtered_rows)
                        or not (len(errors) == len(failed_ids) == len(rejected_rows) == rejected)):
                    resp = None
            if not isinstance(resp, dict) or resp.get("status") != "committed" or not resp.get("batch_id"):
                err_now = _utc_now()
                attempts = int(row["attempts"] or 0) + 1
                with directory.connect(directory_path, write=True) as db:
                    db.execute(
                        """
                        UPDATE community_sync_queue
                        SET status = 'pending', attempts = ?, next_retry_at = ?,
                            last_error_code = 'missing_receipt',
                            last_error_message = 'Confirmation de réception incomplète. Nouvelle vérification prévue.',
                            updated_at = ?
                        WHERE operation_id = ?
                        """,
                        (attempts, _backoff_iso(attempts, err_now), _iso(err_now), op_id),
                    )
                failed_temp += 1
                continue

            done_iso = _iso(_utc_now())
            if scope == "visitor":
                accepted = int(resp.get("accepted") or 0)
                rejected = int(resp.get("rejected") or 0)
                srv_counters = {"accepted": accepted, "rejected": rejected}
                final_status = "needs_correction" if rejected > 0 else "synced"
                err_msg = "Certaines fiches nécessitent une correction avant synchronisation." if final_status == "needs_correction" else ""
                err_code = "rows_rejected" if final_status == "needs_correction" else ""
                if rejected:
                    filtered_rows = rejected_rows
                stored_payload = json.dumps(rejected_rows, ensure_ascii=False)
            else:
                srv_counters = dict(resp.get("counters") or {})
                final_status = "synced"
                err_msg = ""
                err_code = ""
                stored_payload = "[]"

            with directory.connect(directory_path, write=True) as db:
                db.execute(
                    """
                    UPDATE community_sync_queue
                    SET status = ?, payload_json = ?, row_count = ?,
                        server_batch_id = ?, server_counters_json = ?,
                        last_error_code = ?, last_error_message = ?,
                        next_retry_at = '', updated_at = ?, synced_at = ?
                    WHERE operation_id = ?
                    """,
                    (
                        final_status,
                        stored_payload,
                        len(filtered_rows),
                        str(resp["batch_id"]),
                        json.dumps(srv_counters, ensure_ascii=False),
                        err_code,
                        err_msg,
                        done_iso,
                        done_iso if final_status == "synced" else "",
                        op_id,
                    ),
                )
            if final_status == "synced":
                synced_count += 1
            else:
                failed_perm += 1

        with directory.connect(directory_path, write=False) as db:
            if batch_id:
                state, receipt, summary = _compute_batch_receipt(db, batch_id=batch_id)
            else:
                status_info = _query_global_status_on_db(db, owner)
                state = status_info["state"]
                receipt = None
                summary = status_info["summary"]
        return {
            "state": state,
            "processed": processed,
            "synced": synced_count,
            "pending": failed_temp,
            "needs_correction": failed_perm,
            "cancelled": cancelled_count,
            "receipt": receipt,
            "summary": summary,
        }
    finally:
        lock.release()


def _query_global_status_on_db(db: sqlite3.Connection, owner: dict[str, Any]) -> dict[str, Any]:
    auth_ok = bool(owner.get("authenticated"))
    cur_uid = str(owner.get("user_id") or "")
    cur_tid = str(owner.get("team_id") or "")
    rows = db.execute(
        """
        SELECT scope_kind, owner_user_id, owner_team_id, status, row_count, last_error_message, updated_at
        FROM community_sync_queue
        ORDER BY id DESC
        LIMIT 200
        """
    ).fetchall()
    summary = {
        "pending_chunks": 0,
        "syncing_chunks": 0,
        "synced_chunks": 0,
        "needs_correction_chunks": 0,
        "pending_rows": 0,
        "synced_rows": 0,
        "needs_correction_rows": 0,
    }
    last_message = ""
    for r in rows:
        scope = str(r["scope_kind"])
        if scope == "member":
            if not (auth_ok and cur_uid == r["owner_user_id"] and cur_tid == r["owner_team_id"]):
                continue
        st = str(r["status"])
        rc = int(r["row_count"] or 0)
        if st == "pending":
            summary["pending_chunks"] += 1
            summary["pending_rows"] += rc
            if not last_message and r["last_error_message"]:
                last_message = str(r["last_error_message"])
        elif st == "syncing":
            summary["syncing_chunks"] += 1
            summary["pending_rows"] += rc
        elif st == "synced":
            summary["synced_chunks"] += 1
            summary["synced_rows"] += rc
        elif st == "needs_correction":
            summary["needs_correction_chunks"] += 1
            summary["needs_correction_rows"] += rc
            if not last_message and r["last_error_message"]:
                last_message = str(r["last_error_message"])

    if summary["syncing_chunks"] > 0:
        state = "syncing"
    elif summary["pending_chunks"] > 0:
        state = "pending"
    elif summary["needs_correction_chunks"] > 0:
        state = "needs_correction"
    elif summary["synced_chunks"] > 0:
        state = "synced"
    else:
        state = "idle"
    return {"state": state, "summary": summary, "last_message": last_message}


def get_sync_status(
    *,
    directory_path: Path,
    owner_context: dict[str, Any] | None = None,
    batch_id: str | None = None,
) -> dict[str, Any]:
    """Strictly read-only snapshot of community sync state (never creates or writes annuaire.sqlite3)."""
    owner = owner_context or {}
    empty = {
        "state": "idle",
        "summary": {
            "pending_chunks": 0,
            "syncing_chunks": 0,
            "synced_chunks": 0,
            "needs_correction_chunks": 0,
            "pending_rows": 0,
            "synced_rows": 0,
            "needs_correction_rows": 0,
        },
        "last_message": "",
    }
    if not directory_path.is_file():
        return empty
    with closing(sqlite3.connect(directory_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        has_tbl = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='community_sync_queue'"
        ).fetchone()
        if not has_tbl:
            return empty
        if batch_id:
            state, receipt, summary = _compute_batch_receipt(db, batch_id=batch_id)
            return {"state": state, "summary": summary, "receipt": receipt, "last_message": ""}
        return _query_global_status_on_db(db, owner)
