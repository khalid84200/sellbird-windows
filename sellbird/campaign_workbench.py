"""Unified Campaign Workbench engine (Mission 17 + 17B atomic hardening).

Strict guarantees:
- ZERO SQLite schema changes (`PRAGMA user_version` stays at 23). All workbench metadata is
  persisted inside `settings` under `campaign_meta:<campaign_id>`.
- Durable prefix protection (`camp-wb-`) protects every workbench and CSV import draft from
  creation even if its metadata row is missing or unreadable.
- Atomic SQLite transactions (`BEGIN IMMEDIATE ... COMMIT` / `ROLLBACK` on ONE connection)
  for draft creation, import draft creation, edits, recipient removal, and campaign launch
  confirmation — zero intermediate helper commits.
- Plain `INSERT INTO outbox` (never `INSERT OR IGNORE`) verifies `rowcount == 1`; any conflict
  or mid-flight failure rolls back the entire confirmation with zero partial rows visible to
  the sending engine.
- Reuses the single existing sending engine (`outbox`, `StateManager`, `Sender`,
  `sending_mode`, `send_window`, `gate`, `mailboxes`). NEVER creates a second sender.
- Never auto-stamps `email_status='verified'` on addresses merely present on a card.
- Enforces catalog ownership isolation (`catalog_owner`) on reopen/edit/preview/confirm while
  preserving offline access to private local drafts.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import aiosqlite
import pytz

from sellbird import storage
from sellbird.config import (
    compliance_footer_lines,
    live_do_not_contact,
    operator_timezone,
    send_window_of,
)
from sellbird.gate import do_not_contact_match, pre_send_check
from sellbird.integrations.mail_provider import NATIVE_PROVIDERS, get_mail_provider
from sellbird.mailboxes import MAIN as MAIN_MAILBOX_ID
from sellbird.send_window import next_send_time
from sellbird.state import (
    COMPANY_STOP_KEY,
    MANUAL_SEND_KEY,
    StateManager,
    _colleagues,
    _new_id,
)


CAMPAIGN_META_PREFIX = "campaign_meta:"
CAMPAIGN_TEMPLATES_KEY = "campaign_templates_v1"
WORKBENCH_CAMPAIGN_ID_PREFIX = "camp-wb-"
PROVENANCE_PREFIX = "catalog_provenance:"
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
STOP_STATUSES = frozenset({"replied", "opted_out", "lost", "meeting", "closed"})
REPLY_STATS_STATUSES = frozenset({"replied", "interested", "accepted_offer", "meeting", "not_interested"})
SENDABLE_STATUSES = frozenset({"new", "queued"})
VALID_EMAIL_STATUSES = frozenset({"verified", "risky", "guess", "invalid"})
MAX_FOLLOW_UPS = 3
MAX_DRAFT_RECIPIENTS = 1000
AB_MIN_SAMPLE_RECOMMENDED = 20

_BUILTIN_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "tpl-commercial-intro",
        "objective": "commercial",
        "name_fr": "Prise de contact courte",
        "name_en": "Short commercial intro",
        "subject_fr": "Échange au sujet de {{company}}",
        "body_fr": (
            "Bonjour {{first_name}},\n\n"
            "Je vous contacte en tant que {{title}} chez {{company}} afin de vous proposer "
            "un échange bref autour de vos enjeux prioritaires.\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
        "subject_en": "Exchange about {{company}}",
        "body_en": (
            "Hello {{first_name}},\n\n"
            "Writing to you as {{title}} at {{company}} regarding a concise "
            "proposal focused on your priorities.\n\n"
            "Best regards,\n"
            "[Your name]"
        ),
    },
    {
        "id": "tpl-commercial-value",
        "objective": "commercial",
        "name_fr": "Proposition d’échange ciblé",
        "name_en": "Targeted value exchange",
        "subject_fr": "Une piste concrète pour {{company}}",
        "body_fr": (
            "Bonjour {{first_name}},\n\n"
            "En accompagnant des équipes proches de celle de {{company}}, nous constatons "
            "souvent des gains rapides sur les tâches répétitives.\n\n"
            "Seriez-vous disponible 15 minutes cette semaine pour en parler ?\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
        "subject_en": "A practical idea for {{company}}",
        "body_en": (
            "Hello {{first_name}},\n\n"
            "Working with teams similar to {{company}}, we often see practical gains "
            "on recurring operational workflows.\n\n"
            "Would you be open to a 15-minute chat this week?\n\n"
            "Best regards,\n"
            "[Your name]"
        ),
    },
    {
        "id": "tpl-commercial-followup",
        "objective": "commercial",
        "name_fr": "Relance commerciale courte",
        "name_en": "Short commercial follow-up",
        "subject_fr": "Suite à mon message pour {{company}}",
        "body_fr": (
            "Bonjour {{first_name}},\n\n"
            "Je me permets une courte relance suite à mon précédent message destiné à {{company}}. "
            "Si le sujet n’est pas prioritaire aujourd’hui, dites-le-moi simplement.\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
        "subject_en": "Following up for {{company}}",
        "body_en": (
            "Hello {{first_name}},\n\n"
            "A brief follow-up on my previous note for {{company}}. "
            "If this is not a priority right now, please feel free to let me know.\n\n"
            "Best regards,\n"
            "[Your name]"
        ),
    },
    {
        "id": "tpl-application-intro",
        "objective": "application",
        "name_fr": "Candidature spontanée directe",
        "name_en": "Direct spontaneous application",
        "subject_fr": "Candidature spontanée : {{company}}",
        "body_fr": (
            "Bonjour {{first_name}},\n\n"
            "En tant que {{title}} chez {{company}}, je vous adresse "
            "ma candidature spontanée pour échanger sur vos besoins actuels.\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
        "subject_en": "Spontaneous application: {{company}}",
        "body_en": (
            "Hello {{first_name}},\n\n"
            "As {{title}} at {{company}}, I wanted to share my spontaneous application "
            "and check whether my background could support your team.\n\n"
            "Best regards,\n"
            "[Your name]"
        ),
    },
    {
        "id": "tpl-application-hr",
        "objective": "application",
        "name_fr": "Prise de contact RH / recrutement",
        "name_en": "HR / recruiting outreach",
        "subject_fr": "Profil disponible pour les équipes de {{company}}",
        "body_fr": (
            "Bonjour {{first_name}},\n\n"
            "Je suis vivement intéressé par l’activité de {{company}} et je souhaiterais "
            "vous présenter brièvement mon parcours en vue d’un éventuel besoin à venir.\n\n"
            "Je reste à votre disposition pour un premier échange.\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
        "subject_en": "Candidate available for {{company}}",
        "body_en": (
            "Hello {{first_name}},\n\n"
            "I follow {{company}} closely and would appreciate the opportunity to share "
            "a short summary of my experience for any upcoming needs.\n\n"
            "Happy to connect for a brief introductory call.\n\n"
            "Best regards,\n"
            "[Your name]"
        ),
    },
    {
        "id": "tpl-application-followup",
        "objective": "application",
        "name_fr": "Relance candidature spontanée",
        "name_en": "Application follow-up",
        "subject_fr": "Relance — candidature spontanée chez {{company}}",
        "body_fr": (
            "Bonjour {{first_name}},\n\n"
            "Je reviens brièvement vers vous suite à ma candidature spontanée adressée à {{company}}. "
            "Je reste pleinement disponible si vous souhaitez échanger ou recevoir mon CV.\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
        "subject_en": "Follow-up — spontaneous application at {{company}}",
        "body_en": (
            "Hello {{first_name}},\n\n"
            "Following up briefly on my spontaneous application to {{company}}. "
            "Please let me know if you would like to speak or review my CV.\n\n"
            "Best regards,\n"
            "[Your name]"
        ),
    },
)
_BUILTIN_TEMPLATE_BY_ID = {t["id"]: t for t in _BUILTIN_TEMPLATES}

_VAR_PATTERNS = (
    ("first_name", re.compile(r"\{\{\s*(?:first_name|prenom|prénom)\s*\}\}", re.IGNORECASE)),
    ("company", re.compile(r"\{\{\s*(?:company|entreprise)\s*\}\}", re.IGNORECASE)),
    ("title", re.compile(r"\{\{\s*(?:title|fonction)\s*\}\}", re.IGNORECASE)),
)
_LEFTOVER_TAG_RE = re.compile(r"\{\{\s*[^}]+\s*\}\}")
_GREETING_EMPTY_FIRST_RE = re.compile(
    r"\b(bonjour|bonsoir|hello|hi|dear)\s+\{\{\s*(?:first_name|prenom|prénom)\s*\}\}\s*([,:.!?])?",
    re.IGNORECASE,
)


class CampaignWorkbenchError(Exception):
    """Structured error returned by campaign workbench endpoints."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "campaign_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details = details or {}


def is_workbench_campaign_id(campaign_id: str) -> bool:
    return str(campaign_id or "").startswith(WORKBENCH_CAMPAIGN_ID_PREFIX)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _meta_key(campaign_id: str) -> str:
    return f"{CAMPAIGN_META_PREFIX}{campaign_id}"


def _norm_email(value: Any) -> str:
    return str(value or "").strip().lower()


def _resolve_card_email_status(raw: dict[str, Any]) -> str:
    """Return the real verification level carried by a card; never fabricate 'verified'."""
    status = str(raw.get("email_status") or "").strip().lower()
    if status in VALID_EMAIL_STATUSES:
        return status
    if raw.get("email_verified") is True:
        return "verified"
    return ""


def _split_name(full_name: str, first_name: str = "", last_name: str = "") -> tuple[str, str]:
    fn = str(first_name or "").strip()
    ln = str(last_name or "").strip()
    if fn or ln:
        return fn[:120], ln[:120]
    full = str(full_name or "").strip()
    if not full:
        return "", ""
    parts = full.split(None, 1)
    return parts[0][:120], (parts[1][:120] if len(parts) > 1 else "")


def catalog_owner_matches(owner: dict[str, Any] | None, ctx: dict[str, Any] | None) -> bool:
    """Return True if a draft's catalog_owner permits access in `ctx`."""
    if not owner:
        return True
    if not ctx or not ctx.get("authenticated"):
        return False
    if str(ctx.get("user_id") or "") != str(owner.get("user_id") or ""):
        return False
    if str(ctx.get("team_id") or "") != str(owner.get("team_id") or ""):
        return False
    owner_svc = str(owner.get("service_url") or "")
    if owner_svc and str(ctx.get("service_url") or "") != owner_svc:
        return False
    return True


def _enforce_catalog_owner(meta: dict[str, Any], owner_context: dict[str, Any] | None) -> None:
    owner = meta.get("catalog_owner")
    if isinstance(owner, dict) and not catalog_owner_matches(owner, owner_context):
        raise CampaignWorkbenchError(
            "Ce brouillon provient d’un autre compte ou d’une autre équipe Lodége. "
            "Reconnectez-vous au compte et à l’équipe d’origine pour l’ouvrir ou le confirmer.",
            status_code=403,
            code="catalog_owner_mismatch",
        )


def _resolve_new_catalog_owner(
    source_origin: str,
    owner_context: dict[str, Any] | None,
    *,
    require_for_catalog: bool = True,
) -> dict[str, str] | None:
    if owner_context is None:
        return None
    is_catalog = str(source_origin or "").startswith("shared_catalog") or source_origin == "import_draft_team"
    if not is_catalog:
        return None
    if not owner_context.get("authenticated") or not owner_context.get("user_id") or not owner_context.get("team_id"):
        if require_for_catalog and owner_context.get("enabled"):
            raise CampaignWorkbenchError(
                "Connectez-vous à votre compte et équipe Lodége pour créer une campagne depuis le catalogue.",
                status_code=403,
                code="catalog_session_required",
            )
        return None
    return {
        "user_id": str(owner_context["user_id"]),
        "team_id": str(owner_context["team_id"]),
        "service_url": str(owner_context.get("service_url") or ""),
    }


def default_template(objective: str, *, lang: str = "fr", name: str = "") -> dict[str, str]:
    is_en = lang == "en"
    if objective == "application":
        if is_en:
            return {
                "subject": "Spontaneous application: {{company}}",
                "body": (
                    "Hello {{first_name}},\n\n"
                    "As {{title}} at {{company}}, I wanted to share my spontaneous application "
                    "and check whether my background could support your team.\n\n"
                    "Best regards,\n"
                    "[Your name]"
                ),
            }
        return {
            "subject": "Candidature spontanée : {{company}}",
            "body": (
                "Bonjour {{first_name}},\n\n"
                "En tant que {{title}} chez {{company}}, je vous adresse "
                "ma candidature spontanée pour échanger sur vos besoins actuels.\n\n"
                "Bien cordialement,\n"
                "[Votre nom]"
            ),
        }
    if is_en:
        return {
            "subject": "Exchange about {{company}}",
            "body": (
                "Hello {{first_name}},\n\n"
                "Writing to you as {{title}} at {{company}} regarding a concise "
                "proposal focused on your priorities.\n\n"
                "Best regards,\n"
                "[Your name]"
            ),
        }
    return {
        "subject": "Échange au sujet de {{company}}",
        "body": (
            "Bonjour {{first_name}},\n\n"
            "Je vous contacte en tant que {{title}} chez {{company}} afin de vous proposer "
            "un échange bref autour de vos enjeux prioritaires.\n\n"
            "Bien cordialement,\n"
            "[Votre nom]"
        ),
    }


def render_campaign_text(template: str, recipient: dict[str, Any], *, lang: str = "fr") -> str:
    """Render merge variables with clean, human-readable fallbacks when values are missing."""
    text = str(template or "")
    first_name = str(recipient.get("first_name") or "").strip()
    if not first_name and recipient.get("full_name"):
        first_name, _ = _split_name(str(recipient.get("full_name") or ""))
    company = str(recipient.get("company") or recipient.get("company_name") or "").strip()
    title = str(recipient.get("title") or "").strip()

    company_fallback = "your company" if lang == "en" else "votre entreprise"
    title_fallback = "your role" if lang == "en" else "votre poste"

    if not first_name:
        def _collapse_greeting(match: re.Match[str]) -> str:
            word = match.group(1)
            punct = match.group(2) or ""
            return f"{word}{punct}"
        text = _GREETING_EMPTY_FIRST_RE.sub(_collapse_greeting, text)

    values = {
        "first_name": first_name,
        "company": company or company_fallback,
        "title": title or title_fallback,
    }
    for key, pattern in _VAR_PATTERNS:
        text = pattern.sub(lambda _m, v=values[key]: v, text)

    # Clean accidental double spaces caused by blank first_name outside greeting
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" +([,.!?:;])", r"\1", text)
    return text.strip()


def _render_step_for_recipient(
    step: dict[str, Any], rec: dict[str, Any], *, lang: str = "fr"
) -> tuple[str, str]:
    """Single rendering path shared by preview and outbox staging."""
    subj = render_campaign_text(step.get("subject", ""), rec, lang=lang)
    body = render_campaign_text(step.get("body", ""), rec, lang=lang)
    return subj, body


def _normalize_recipient(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    emails = raw.get("shared_emails")
    raw_email = raw.get("email") or (emails[0] if isinstance(emails, list) and emails else "")
    email = _norm_email(raw_email)
    full_name = str(raw.get("full_name") or raw.get("name") or "").strip()
    first_name, last_name = _split_name(
        full_name,
        str(raw.get("first_name") or ""),
        str(raw.get("last_name") or ""),
    )
    if not full_name:
        full_name = " ".join(p for p in (first_name, last_name) if p).strip()
    company = str(raw.get("company") or raw.get("company_name") or "").strip()[:160]
    title = str(raw.get("title") or "").strip()[:160]
    work_country = str(raw.get("work_country") or raw.get("country") or "").strip()[:16]
    work_city = str(raw.get("work_city") or raw.get("city") or "").strip()[:120]
    person_id = str(raw.get("person_id") or "").strip() or None
    prospect_id = str(raw.get("prospect_id") or raw.get("id") or "").strip() or None
    provenance = str(raw.get("provenance") or raw.get("source") or "shared_catalog").strip()
    email_status = _resolve_card_email_status(raw)
    ref = str(raw.get("selection_ref") or raw.get("ref") or "").strip()
    if not ref:
        if person_id:
            ref = f"person:{person_id}"
        elif prospect_id:
            ref = f"prospect:{prospect_id}"
        else:
            fp = hashlib.sha256(f"{email}|{full_name}|{company}|{title}|{idx}".encode("utf-8")).hexdigest()[:24]
            ref = f"rec:{fp}"
    return {
        "ref": ref,
        "person_id": person_id,
        "prospect_id": prospect_id,
        "full_name": full_name,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "email_status": email_status,
        "email_verified": email_status == "verified",
        "company": company,
        "title": title,
        "work_country": work_country,
        "work_city": work_city,
        "provenance": provenance,
        "shared_linkedin": list(raw.get("shared_linkedin") or []) if isinstance(raw.get("shared_linkedin"), list) else [],
        "shared_phones": list(raw.get("shared_phones") or []) if isinstance(raw.get("shared_phones"), list) else [],
        "verified_at": str(raw.get("verified_at") or "").strip() or None,
    }


# ── Pure same-connection SQLite helpers (zero separate connections) ──


async def _upsert_setting_on_db(db, key: str, value: str) -> None:
    await db.execute(
        """INSERT INTO settings (key, value, updated_at)
           VALUES (?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP""",
        (key, value),
    )


async def _get_setting_on_db(db, key: str) -> str:
    async with db.execute("SELECT value FROM settings WHERE key = ? LIMIT 1", (key,)) as cur:
        row = await cur.fetchone()
    return str(row[0] or "") if row else ""


async def _upsert_provenance_on_db(
    db,
    entity_kind: str,
    entity_id: str,
    *,
    origin: str,
    catalog_entity_id: str = "",
    catalog_fields: list[str] | None = None,
    verified_at: str = "",
) -> None:
    payload = {
        "origin": origin,
        "catalog_entity_id": catalog_entity_id or "",
        "catalog_fields": sorted(set(catalog_fields or [])),
        "verified_at": verified_at or "",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    await _upsert_setting_on_db(
        db,
        f"{PROVENANCE_PREFIX}{entity_kind}:{entity_id}",
        json.dumps(payload, ensure_ascii=False),
    )


async def _load_meta_strict_on_db(db, campaign_id: str) -> tuple[dict[str, Any] | None, bool]:
    """Load campaign metadata strictly on `db`.

    Returns `(meta_dict, row_exists)`. Raises `CampaignWorkbenchError(409, 'corrupt_campaign_meta')`
    if metadata exists and is invalid/corrupt, or if a `camp-wb-` campaign lost its metadata row.
    """
    async with db.execute(
        "SELECT value FROM settings WHERE key = ? LIMIT 1",
        (_meta_key(campaign_id),),
    ) as cur:
        row = await cur.fetchone()
    if row is None:
        if is_workbench_campaign_id(campaign_id):
            raise CampaignWorkbenchError(
                "Les métadonnées de protection de ce brouillon sont absentes ou corrompues.",
                status_code=409,
                code="corrupt_campaign_meta",
            )
        return None, False
    raw = row[0]
    if not raw or not isinstance(raw, str):
        raise CampaignWorkbenchError(
            "Les métadonnées de cette campagne sont illisibles ou corrompues.",
            status_code=409,
            code="corrupt_campaign_meta",
        )
    try:
        data = json.loads(raw)
    except ValueError:
        raise CampaignWorkbenchError(
            "Les métadonnées de cette campagne sont illisibles ou corrompues.",
            status_code=409,
            code="corrupt_campaign_meta",
        ) from None
    if not isinstance(data, dict):
        raise CampaignWorkbenchError(
            "Les métadonnées de cette campagne sont illisibles ou corrompues.",
            status_code=409,
            code="corrupt_campaign_meta",
        )
    return data, True


async def _is_suppressed_on_db(db, email: str) -> str | None:
    em = _norm_email(email)
    if not em or "@" not in em:
        return None
    domain = em.rpartition("@")[2]
    labels = domain.split(".")
    parents = [".".join(labels[i:]) for i in range(len(labels) - 1)]
    keys = [("address", em)] + [("domain", d) for d in parents]
    where = " OR ".join("(kind = ? AND value = ?)" for _ in keys)
    params = [x for pair in keys for x in pair]
    found: dict[tuple[str, str], str] = {}
    async with db.execute(f"SELECT kind, value, reason FROM suppressions WHERE {where}", params) as cur:
        for kind, value, reason in await cur.fetchall():
            found[(str(kind), str(value))] = str(reason or "manual")
    if ("address", em) in found:
        return found[("address", em)]
    for d in parents:
        if ("domain", d) in found:
            return found[("domain", d)]
    return None


async def _colleague_who_replied_on_db(db, prospect_id: str) -> str | None:
    async with db.execute(
        "SELECT s.value FROM prospects p, prospects c, settings s "
        f"WHERE p.id = ? AND s.key = '{COMPANY_STOP_KEY}' || c.id "
        f"AND {_colleagues('p', 'c')} LIMIT 1",
        (prospect_id,),
    ) as cur:
        row = await cur.fetchone()
    return str(row[0]) if row else None


async def _list_mailboxes_on_db(db) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        async with db.execute(
            "SELECT id, address, display_name, provider, state, paused_reason FROM mailboxes ORDER BY created_at, id"
        ) as cur:
            for r in await cur.fetchall():
                if str(r[4] or "active") == "retired":
                    continue
                out.append(
                    {
                        "id": str(r[0]),
                        "label": str(r[2] or r[1] or r[0]),
                        "address": str(r[1] or ""),
                        "provider": str(r[3] or ""),
                        "paused": bool(str(r[5] or "").strip()),
                        "is_main": False,
                    }
                )
    except Exception:
        pass
    return out


async def _evaluate_recipients_on_db(
    db,
    config,
    recipients: list[dict[str, Any]],
) -> dict[str, Any]:
    """Read-only hygiene & eligibility check executed strictly on `db`."""
    dnc_entries = live_do_not_contact(config)
    seen_emails: set[str] = set()
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    def _exclude(rec: dict[str, Any], code: str, reason: str) -> None:
        excluded.append({**rec, "exclusion_code": code, "exclusion_reason": reason})

    for rec in recipients:
        raw_em = rec.get("email")
        if not raw_em and isinstance(rec.get("shared_emails"), list) and rec["shared_emails"]:
            raw_em = rec["shared_emails"][0]
        email = _norm_email(raw_em)
        if not email:
            _exclude(rec, "missing_email", "Adresse e-mail absente")
            continue
        if not EMAIL_RE.fullmatch(email):
            _exclude(rec, "invalid_email", "Adresse e-mail invalide")
            continue
        if email in seen_emails:
            _exclude(rec, "duplicate_email", "Doublon d’adresse e-mail dans la campagne")
            continue
        seen_emails.add(email)

        supp = await _is_suppressed_on_db(db, email)
        if supp:
            _exclude(rec, "suppressed", f"Opposition / liste de suppression ({supp})")
            continue
        dnc_hit = do_not_contact_match(email, dnc_entries)
        if dnc_hit:
            _exclude(rec, "do_not_contact", f"Bloqué par la règle Ne pas contacter ({dnc_hit})")
            continue

        async with db.execute(
            "SELECT id, status, email_status, email_verified FROM prospects WHERE LOWER(email) = ? LIMIT 1",
            (email,),
        ) as cur:
            existing = await cur.fetchone()
        if existing is not None:
            ex_id = str(existing[0])
            status = str(existing[1] or "").strip().lower()
            email_status = str(existing[2] or "").strip().lower()
            if status == "opted_out":
                _exclude(rec, "opted_out", "Opposition enregistrée sur ce contact")
                continue
            if status == "bounced" or email_status == "invalid":
                _exclude(rec, "bounced", "Adresse signalée en rebond ou invalide")
                continue
            if status in STOP_STATUSES:
                _exclude(rec, "stop_status", f"Contact exclu (statut : {status})")
                continue
            if status == "contacted":
                _exclude(rec, "already_contacted", "Contact déjà sollicité")
                continue
            if await _get_setting_on_db(db, MANUAL_SEND_KEY + ex_id):
                _exclude(rec, "sent_by_hand", "Déjà contacté manuellement")
                continue
            colleague = await _colleague_who_replied_on_db(db, ex_id)
            if colleague:
                _exclude(rec, "colleague_replied", f"Un collègue a déjà répondu ({colleague})")
                continue
            eligible.append(
                {
                    **rec,
                    "email": email,
                    "existing_prospect_id": ex_id,
                    "email_status": email_status,
                }
            )
        else:
            card_status = _resolve_card_email_status(rec)
            if card_status == "invalid":
                _exclude(rec, "bounced", "Adresse signalée en rebond ou invalide")
                continue
            eligible.append(
                {
                    **rec,
                    "email": email,
                    "existing_prospect_id": None,
                    "email_status": card_status,
                }
            )

    return {
        "selected_count": len(recipients),
        "eligible_count": len(eligible),
        "excluded_count": len(excluded),
        "eligible": eligible,
        "excluded": excluded,
    }


async def _compute_campaign_outbox_state_on_db(
    db, campaign_id: str, campaign_status: str
) -> dict[str, Any]:
    counts = {
        "pending_review": 0,
        "scheduled": 0,
        "queued": 0,
        "sending": 0,
        "sent": 0,
        "failed": 0,
        "cancelled": 0,
        "rejected": 0,
        "total": 0,
    }
    now = _utcnow()
    now_iso = now.isoformat()
    async with db.execute(
        "SELECT status, send_at FROM outbox WHERE campaign_id = ?",
        (campaign_id,),
    ) as cur:
        rows = await cur.fetchall()
    for r in rows:
        st = str(r[0] or "")
        counts["total"] += 1
        if st == "pending_review":
            counts["pending_review"] += 1
        elif st == "approved":
            send_at = str(r[1] or "")
            if send_at and send_at > now_iso:
                try:
                    if datetime.fromisoformat(send_at) > now + timedelta(minutes=2):
                        counts["scheduled"] += 1
                    else:
                        counts["queued"] += 1
                except ValueError:
                    counts["queued"] += 1
            else:
                counts["queued"] += 1
        elif st in counts:
            counts[st] += 1

    if campaign_status == "cancelled":
        display_state = "cancelled"
    elif campaign_status == "paused":
        display_state = "paused"
    elif campaign_status == "draft":
        display_state = "draft"
    elif counts["total"] == 0:
        display_state = "failed" if campaign_status == "failed" else campaign_status
    elif counts["pending_review"] > 0:
        display_state = "pending_review"
    elif counts["sending"] > 0 or counts["queued"] > 0:
        display_state = "queued"
    elif counts["scheduled"] > 0:
        display_state = "scheduled"
    elif counts["sent"] > 0 and counts["failed"] == 0:
        display_state = "sent"
    elif counts["failed"] > 0 and counts["sent"] == 0:
        display_state = "failed"
    else:
        display_state = campaign_status
    return {"display_state": display_state, "outbox_counts": counts}


async def _load_campaign_row_on_db(db, campaign_id: str) -> dict[str, Any]:
    db.row_factory = aiosqlite.Row
    async with db.execute("SELECT * FROM campaigns WHERE id = ? LIMIT 1", (campaign_id,)) as cur:
        row = await cur.fetchone()
    if row is None:
        raise CampaignWorkbenchError("Campagne introuvable.", status_code=404, code="campaign_not_found")
    return dict(row)


async def _hydrate_meta_on_db(db, config, env, row: dict[str, Any]) -> dict[str, Any]:
    cid = str(row["id"])
    meta, _exists = await _load_meta_strict_on_db(db, cid)
    if meta is not None:
        return meta
    # Legacy campaign (neither camp-wb- prefix nor campaign_meta row)
    try:
        pids = json.loads(row.get("prospect_ids_json") or "[]")
    except (ValueError, TypeError):
        pids = []
    recipients: list[dict[str, Any]] = []
    db.row_factory = aiosqlite.Row
    for idx, pid in enumerate(pids):
        async with db.execute("SELECT * FROM prospects WHERE id = ? LIMIT 1", (str(pid),)) as cur:
            p = await cur.fetchone()
        if p is not None:
            pd = dict(p)
            recipients.append(
                _normalize_recipient(
                    {
                        "id": pd.get("id"),
                        "first_name": pd.get("first_name"),
                        "last_name": pd.get("last_name"),
                        "email": pd.get("email"),
                        "email_status": pd.get("email_status"),
                        "email_verified": bool(pd.get("email_verified")),
                        "company": pd.get("company"),
                        "title": pd.get("title"),
                        "source": pd.get("source") or "local",
                    },
                    idx,
                )
            )
    return {
        "version": 1,
        "requires_explicit_confirmation": False,
        "objective": "commercial",
        "source_origin": "legacy",
        "catalog_owner": None,
        "sender_mailbox_id": MAIN_MAILBOX_ID,
        "schedule_mode": "immediate",
        "scheduled_local": "",
        "scheduled_timezone": operator_timezone(config) or "UTC",
        "follow_ups_enabled": False,
        "draft_revision": 1,
        "draft_recipients": recipients,
        "confirmed_at": None,
        "last_confirm_key": None,
        "launch_summary": None,
    }


def _main_mailbox_configured(config, env) -> tuple[bool, bool, str]:
    """Return `(is_native, main_configured, provider_name)` without touching SQLite."""
    email_cfg = config.channels.email
    provider_name = str(email_cfg.provider or "").strip().lower()
    is_native = provider_name in NATIVE_PROVIDERS
    main_configured = False
    if is_native:
        try:
            prov = get_mail_provider(config, env)
            main_configured = bool(prov and prov.is_configured())
        except Exception:
            main_configured = False
    elif provider_name == "instantly":
        main_configured = bool(getattr(env, "instantly_api_key", ""))
    return is_native, main_configured, provider_name


# ── Public compatibility wrappers ──


async def load_campaign_meta(state: StateManager, campaign_id: str) -> dict[str, Any] | None:
    """Return campaign meta dict or None if absent; raises CampaignWorkbenchError on corrupt JSON."""
    async with storage.connect(state.db_path) as db:
        meta, _exists = await _load_meta_strict_on_db(db, campaign_id)
        return meta


async def save_campaign_meta(state: StateManager, campaign_id: str, meta: dict[str, Any]) -> None:
    async with storage.connect(state.db_path) as db:
        await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
        await db.commit()


async def evaluate_recipients(
    state: StateManager,
    config,
    recipients: list[dict[str, Any]],
) -> dict[str, Any]:
    """Read-only hygiene & eligibility check. Never modifies prospects or suppressions."""
    await state.init_db()
    async with storage.connect(state.db_path) as db:
        return await _evaluate_recipients_on_db(db, config, recipients)


async def compute_campaign_outbox_state(
    state: StateManager, campaign_id: str, campaign_status: str
) -> dict[str, Any]:
    async with storage.connect(state.db_path) as db:
        return await _compute_campaign_outbox_state_on_db(db, campaign_id, campaign_status)


async def get_sending_capabilities(state: StateManager, config, env) -> dict[str, Any]:
    """Inspect real sending engine constraints, connected mailboxes, caps, pause, and mode."""
    await state.init_db()
    email_cfg = config.channels.email
    is_native, main_configured, provider_name = _main_mailbox_configured(config, env)
    main_address = str(config.persona.email or "").strip()

    async with storage.connect(state.db_path) as db:
        paused = str(await _get_setting_on_db(db, "sending_paused")).strip()
        extra_mailboxes = await _list_mailboxes_on_db(db)
        async with db.execute(
            "SELECT COUNT(*) FROM outbox WHERE status = 'sent' AND date(sent_at) = date('now')"
        ) as cur:
            sent_today = int((await cur.fetchone())[0])

    available_mailboxes: list[dict[str, Any]] = []
    if main_configured:
        available_mailboxes.append(
            {
                "id": MAIN_MAILBOX_ID,
                "label": main_address or f"Boîte principale ({provider_name})",
                "address": main_address,
                "provider": provider_name,
                "paused": False,
                "is_main": True,
            }
        )
    available_mailboxes.extend(extra_mailboxes)

    usable_mailboxes = [m for m in available_mailboxes if not m["paused"]]
    blockers: list[dict[str, str]] = []
    if not email_cfg.enabled:
        blockers.append({
            "code": "email_channel_disabled",
            "message": "Le canal e-mail est désactivé dans la configuration.",
        })
    if paused:
        blockers.append({
            "code": "sending_paused",
            "message": f"Les envois sont globalement en pause ({paused}). La réactivation reste manuelle.",
        })
    if not usable_mailboxes:
        blockers.append({
            "code": "no_mailbox_connected",
            "message": "Aucune boîte d’envoi active n’est connectée. Configurez une boîte avant de confirmer la mise en envoi.",
        })

    daily_cap = int(email_cfg.max_daily_sends)
    win = send_window_of(config)
    tz_default = operator_timezone(config)
    ai_available = False
    try:
        ai_available = bool(
            getattr(config, "brain", None)
            and getattr(config.brain, "provider", "none") not in ("", "none", "disabled", None)
        )
    except Exception:
        ai_available = False

    return {
        "email_enabled": bool(email_cfg.enabled),
        "provider": provider_name,
        "is_native": is_native,
        "sending_paused": bool(paused),
        "sending_paused_reason": paused,
        "sending_mode": "approval" if getattr(email_cfg, "require_approval", True) else "autopilot",
        "require_approval": bool(getattr(email_cfg, "require_approval", True)),
        "can_send_now": len(blockers) == 0,
        "blockers": blockers,
        "available_mailboxes": available_mailboxes,
        "usable_mailbox_count": len(usable_mailboxes),
        "daily_cap": daily_cap,
        "sent_today": sent_today,
        "remaining_today": max(0, daily_cap - sent_today),
        "follow_ups_supported": bool(getattr(email_cfg, "follow_ups", True)),
        "max_follow_ups": MAX_FOLLOW_UPS,
        "default_timezone": tz_default or "UTC",
        "send_window": (
            {
                "start": str(win.start),
                "end": str(win.end),
                "weekdays_only": bool(win.weekdays_only),
            }
            if win is not None
            else None
        ),
        "pc_must_stay_active": is_native,
        "footer": "\n".join(compliance_footer_lines(config)),
        "ai_available": ai_available,
    }


def assign_ab_variants(campaign_id: str, emails: list[str]) -> dict[str, str]:
    """Deterministic, balanced 50/50 A/B variant assignment keyed on (campaign_id, email)."""
    unique = sorted({_norm_email(e) for e in emails if _norm_email(e)})
    ranked = sorted(
        unique,
        key=lambda em: hashlib.sha256(f"{campaign_id}:{em}".encode("utf-8")).hexdigest(),
    )
    return {em: ("A" if idx % 2 == 0 else "B") for idx, em in enumerate(ranked)}


def _format_builtin_template(tpl: dict[str, Any], *, lang: str = "fr") -> dict[str, Any]:
    is_en = lang == "en"
    return {
        "id": tpl["id"],
        "name": tpl["name_en"] if is_en else tpl["name_fr"],
        "objective": tpl["objective"],
        "subject": tpl["subject_en"] if is_en else tpl["subject_fr"],
        "body": tpl["body_en"] if is_en else tpl["body_fr"],
        "builtin": True,
        "modified": False,
        "updated_at": "",
    }


async def _load_template_store(state: StateManager) -> dict[str, dict[str, Any]]:
    async with storage.connect(state.db_path) as db:
        raw = await _get_setting_on_db(db, CAMPAIGN_TEMPLATES_KEY)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): v for k, v in parsed.items() if isinstance(v, dict)}
    except (ValueError, TypeError):
        pass
    return {}


async def _save_template_store(state: StateManager, store: dict[str, dict[str, Any]]) -> None:
    async with storage.connect(state.db_path) as db:
        await _upsert_setting_on_db(db, CAMPAIGN_TEMPLATES_KEY, json.dumps(store, ensure_ascii=False))
        await db.commit()


async def list_campaign_templates(
    state: StateManager, *, objective: str = "", lang: str = "fr"
) -> list[dict[str, Any]]:
    """List built-in + custom/overridden editable templates without SQLite migrations."""
    await state.init_db()
    store = await _load_template_store(state)
    obj_filter = str(objective or "").strip().lower()
    if obj_filter not in ("commercial", "application"):
        obj_filter = ""
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for base in _BUILTIN_TEMPLATES:
        tid = base["id"]
        seen.add(tid)
        override = store.get(tid)
        if override:
            entry = {
                "id": tid,
                "name": str(override.get("name") or _format_builtin_template(base, lang=lang)["name"]),
                "objective": "application" if override.get("objective") == "application" else "commercial",
                "subject": str(override.get("subject") or ""),
                "body": str(override.get("body") or ""),
                "builtin": True,
                "modified": True,
                "updated_at": str(override.get("updated_at") or ""),
            }
        else:
            entry = _format_builtin_template(base, lang=lang)
        if not obj_filter or entry["objective"] == obj_filter:
            items.append(entry)
    for tid, custom in sorted(store.items()):
        if tid in seen:
            continue
        entry = {
            "id": tid,
            "name": str(custom.get("name") or tid),
            "objective": "application" if custom.get("objective") == "application" else "commercial",
            "subject": str(custom.get("subject") or ""),
            "body": str(custom.get("body") or ""),
            "builtin": False,
            "modified": False,
            "updated_at": str(custom.get("updated_at") or ""),
        }
        if not obj_filter or entry["objective"] == obj_filter:
            items.append(entry)
    return items


async def save_campaign_template(
    state: StateManager, payload: dict[str, Any], *, lang: str = "fr"
) -> dict[str, Any]:
    """Create a custom template or save an override for a built-in template."""
    await state.init_db()
    if not isinstance(payload, dict):
        raise CampaignWorkbenchError("Données de modèle invalides.", status_code=400, code="invalid_template")
    name = str(payload.get("name") or "").strip()[:120]
    subject = str(payload.get("subject") or "").strip()[:200]
    body = str(payload.get("body") or "")[:8000].strip()
    objective = "application" if str(payload.get("objective") or "").strip().lower() == "application" else "commercial"
    if not name:
        raise CampaignWorkbenchError("Le nom du modèle est requis.", status_code=400, code="template_name_required")
    if not subject:
        raise CampaignWorkbenchError("L’objet du modèle est requis.", status_code=400, code="template_subject_required")
    if not body:
        raise CampaignWorkbenchError("Le texte du modèle est requis.", status_code=400, code="template_body_required")
    tid = str(payload.get("id") or "").strip()[:80]
    if not tid:
        tid = f"tpl-custom-{secrets.token_hex(6)}"
    is_builtin = tid in _BUILTIN_TEMPLATE_BY_ID
    now_iso = datetime.now(timezone.utc).isoformat()
    store = await _load_template_store(state)
    store[tid] = {
        "name": name,
        "objective": objective,
        "subject": subject,
        "body": body,
        "updated_at": now_iso,
    }
    await _save_template_store(state, store)
    return {
        "id": tid,
        "name": name,
        "objective": objective,
        "subject": subject,
        "body": body,
        "builtin": is_builtin,
        "modified": is_builtin,
        "updated_at": now_iso,
    }


async def delete_campaign_template(
    state: StateManager, template_id: str, *, lang: str = "fr"
) -> dict[str, Any]:
    """Delete a custom template, or reset a modified built-in template back to default."""
    await state.init_db()
    tid = str(template_id or "").strip()
    store = await _load_template_store(state)
    if tid in _BUILTIN_TEMPLATE_BY_ID:
        if tid in store:
            store.pop(tid, None)
            await _save_template_store(state, store)
        return {
            "success": True,
            "reset": True,
            "template": _format_builtin_template(_BUILTIN_TEMPLATE_BY_ID[tid], lang=lang),
        }
    if tid not in store:
        raise CampaignWorkbenchError("Modèle introuvable.", status_code=404, code="template_not_found")
    store.pop(tid, None)
    await _save_template_store(state, store)
    return {"success": True, "deleted": True, "id": tid}


async def compute_campaign_step_stats_on_db(
    db,
    campaign_id: str,
    sequence: list[dict[str, Any]],
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute honest per-step stats (zero open-tracking pixels, zero double counting)."""
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT o.step, o.prospect_id, o.to_email, o.status AS ob_status, o.send_at, "
        "p.status AS p_status, p.email_status AS p_email_status "
        "FROM outbox o LEFT JOIN prospects p ON p.id = o.prospect_id "
        "WHERE o.campaign_id = ? AND o.kind = 'sequence' "
        "ORDER BY o.step ASC, o.created_at ASC",
        (campaign_id,),
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]

    now = _utcnow()
    now_iso = now.isoformat()
    ab_enabled = bool((meta or {}).get("ab_test_enabled"))
    ab_map: dict[str, str] = dict((meta or {}).get("ab_assignments") or {})
    subject_a = str(sequence[0].get("subject") or "") if sequence else ""
    subject_b = str((meta or {}).get("subject_b") or "")

    step_buckets: dict[int, dict[str, Any]] = {}
    for idx, s in enumerate(sequence):
        snum = int(s.get("step") or (idx + 1))
        step_buckets[snum] = {
            "step": snum,
            "delay_days": int(s.get("delay_days") or 0),
            "subject": str(s.get("subject") or ""),
            "total": 0,
            "pending_review": 0,
            "scheduled": 0,
            "queued": 0,
            "sending": 0,
            "sent": 0,
            "failed": 0,
            "cancelled": 0,
            "rejected": 0,
            "unique_recipients_sent": 0,
            "replied": 0,
            "opted_out": 0,
            "bounced": 0,
            "reply_rate_pct": None,
            "_sent_pids": set(),
        }

    # Track highest sent step per prospect for single-attribution outcomes
    last_sent_step: dict[str, tuple[int, str, str]] = {}
    variant_buckets: dict[str, dict[str, Any]] = {
        "A": {
            "variant": "A",
            "subject": subject_a,
            "total": 0,
            "pending_review": 0,
            "scheduled": 0,
            "queued": 0,
            "sent": 0,
            "failed": 0,
            "cancelled": 0,
            "replied": 0,
            "opted_out": 0,
            "bounced": 0,
            "reply_rate_pct": None,
            "_sent_pids": set(),
            "_replied_pids": set(),
            "_opted_out_pids": set(),
            "_bounced_pids": set(),
        },
        "B": {
            "variant": "B",
            "subject": subject_b,
            "total": 0,
            "pending_review": 0,
            "scheduled": 0,
            "queued": 0,
            "sent": 0,
            "failed": 0,
            "cancelled": 0,
            "replied": 0,
            "opted_out": 0,
            "bounced": 0,
            "reply_rate_pct": None,
            "_sent_pids": set(),
            "_replied_pids": set(),
            "_opted_out_pids": set(),
            "_bounced_pids": set(),
        },
    }

    for r in rows:
        snum = int(r["step"] or 1)
        if snum not in step_buckets:
            step_buckets[snum] = {
                "step": snum,
                "delay_days": 0,
                "subject": "",
                "total": 0,
                "pending_review": 0,
                "scheduled": 0,
                "queued": 0,
                "sending": 0,
                "sent": 0,
                "failed": 0,
                "cancelled": 0,
                "rejected": 0,
                "unique_recipients_sent": 0,
                "replied": 0,
                "opted_out": 0,
                "bounced": 0,
                "reply_rate_pct": None,
                "_sent_pids": set(),
            }
        b = step_buckets[snum]
        st = str(r["ob_status"] or "")
        pid = str(r["prospect_id"] or "")
        em = _norm_email(r["to_email"])
        p_status = str(r["p_status"] or "").strip().lower()
        p_em_status = str(r["p_email_status"] or "").strip().lower()

        b["total"] += 1
        bucket_key = st
        if st == "approved":
            send_at = str(r["send_at"] or "")
            bucket_key = "queued"
            if send_at and send_at > now_iso:
                try:
                    if datetime.fromisoformat(send_at) > now + timedelta(minutes=2):
                        bucket_key = "scheduled"
                except ValueError:
                    bucket_key = "queued"
        if bucket_key in b:
            b[bucket_key] += 1
        if st == "sent" and pid:
            b["_sent_pids"].add(pid)
            prev = last_sent_step.get(pid)
            if prev is None or snum >= prev[0]:
                last_sent_step[pid] = (snum, p_status, p_em_status)

        if ab_enabled and snum == 1:
            v = ab_map.get(pid) or ab_map.get(em) or ""
            if v in variant_buckets:
                vb = variant_buckets[v]
                vb["total"] += 1
                if bucket_key in vb:
                    vb[bucket_key] += 1
                if st == "sent" and pid:
                    vb["_sent_pids"].add(pid)
                    if p_status in REPLY_STATS_STATUSES:
                        vb["_replied_pids"].add(pid)
                    if p_status == "opted_out":
                        vb["_opted_out_pids"].add(pid)
                    if p_status == "bounced" or p_em_status == "invalid":
                        vb["_bounced_pids"].add(pid)

    for _pid, (snum, p_status, p_em_status) in last_sent_step.items():
        b = step_buckets[snum]
        if p_status in REPLY_STATS_STATUSES:
            b["replied"] += 1
        if p_status == "opted_out":
            b["opted_out"] += 1
        if p_status == "bounced" or p_em_status == "invalid":
            b["bounced"] += 1

    steps_out: list[dict[str, Any]] = []
    for snum in sorted(step_buckets):
        b = step_buckets[snum]
        sent_unique = len(b.pop("_sent_pids"))
        b["unique_recipients_sent"] = sent_unique
        b["reply_rate_pct"] = (
            round(100.0 * b["replied"] / sent_unique, 1) if sent_unique > 0 else None
        )
        steps_out.append(b)

    out: dict[str, Any] = {
        "steps": steps_out,
        "no_open_tracking": True,
        "denominator_note": "Réponses / destinataires envoyés sur cette étape (aucun pixel d’ouverture)",
    }
    if ab_enabled:
        total_step1 = 0
        variants_clean: dict[str, dict[str, Any]] = {}
        for key in ("A", "B"):
            vb = variant_buckets[key]
            sent_u = len(vb.pop("_sent_pids"))
            replied_u = len(vb.pop("_replied_pids"))
            opted_u = len(vb.pop("_opted_out_pids"))
            bounced_u = len(vb.pop("_bounced_pids"))
            vb["unique_recipients_sent"] = sent_u
            vb["replied"] = replied_u
            vb["opted_out"] = opted_u
            vb["bounced"] = bounced_u
            vb["reply_rate_pct"] = round(100.0 * replied_u / sent_u, 1) if sent_u > 0 else None
            total_step1 += vb["total"]
            variants_clean[key] = vb
        out["ab_test"] = {
            "enabled": True,
            "variants": variants_clean,
            "sample_size": total_step1,
            "sample_warning": (
                f"Échantillon réduit ({total_step1} destinataires < {AB_MIN_SAMPLE_RECOMMENDED}) : "
                "écart purement indicatif."
                if total_step1 < AB_MIN_SAMPLE_RECOMMENDED
                else ""
            ),
        }
    return out


def compute_confirmation_hash(
    *,
    name: str,
    objective: str,
    sender_mailbox_id: str,
    sequence: list[dict[str, Any]],
    schedule_mode: str,
    scheduled_local: str,
    scheduled_timezone: str,
    follow_ups_enabled: bool,
    eligible_emails: list[str],
    ab_test_enabled: bool = False,
    subject_b: str = "",
) -> str:
    canonical = {
        "name": str(name or "").strip(),
        "objective": str(objective or "commercial"),
        "sender_mailbox_id": str(sender_mailbox_id or ""),
        "sequence": [
            {
                "step": int(s.get("step") or (i + 1)),
                "delay_days": int(s.get("delay_days") or 0),
                "subject": str(s.get("subject") or ""),
                "body": str(s.get("body") or ""),
            }
            for i, s in enumerate(sequence)
        ],
        "schedule_mode": str(schedule_mode or "immediate"),
        "scheduled_local": str(scheduled_local or ""),
        "scheduled_timezone": str(scheduled_timezone or ""),
        "follow_ups_enabled": bool(follow_ups_enabled),
        "eligible_emails": sorted(_norm_email(e) for e in eligible_emails),
    }
    if ab_test_enabled:
        canonical["ab_test_enabled"] = True
        canonical["subject_b"] = str(subject_b or "")
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _parse_schedule_utc(schedule_mode: str, scheduled_local: str, scheduled_tz: str) -> datetime:
    if schedule_mode != "scheduled":
        return _utcnow()
    raw_local = str(scheduled_local or "").strip()
    if not raw_local:
        raise CampaignWorkbenchError(
            "Indiquez la date et l’heure de planification.",
            status_code=400,
            code="schedule_missing",
        )
    try:
        tz = pytz.timezone(str(scheduled_tz or "UTC").strip() or "UTC")
    except Exception:
        raise CampaignWorkbenchError(
            "Fuseau horaire invalide.",
            status_code=400,
            code="invalid_timezone",
        ) from None
    try:
        naive = datetime.fromisoformat(raw_local)
    except ValueError:
        raise CampaignWorkbenchError(
            "Format de date/heure invalide (attendu : AAAA-MM-JJTHH:MM).",
            status_code=400,
            code="invalid_schedule_datetime",
        ) from None
    aware = tz.localize(naive, is_dst=None) if naive.tzinfo is None else naive.astimezone(tz)
    utc_naive = aware.astimezone(timezone.utc).replace(tzinfo=None)
    if utc_naive < _utcnow() - timedelta(minutes=1):
        raise CampaignWorkbenchError(
            "La date de planification doit être dans le futur.",
            status_code=400,
            code="schedule_in_past",
        )
    return utc_naive


# ── Atomic Draft Lifecycle Operations ──


async def create_workbench_draft(
    state: StateManager,
    config,
    env,
    *,
    name: str,
    objective: str = "commercial",
    recipients: list[dict[str, Any]],
    source_origin: str = "shared_catalog",
    lang: str = "fr",
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically create a draft-only campaign (`camp-wb-*`) and its metadata in ONE transaction."""
    await state.init_db()
    if not isinstance(recipients, list) or not recipients:
        raise CampaignWorkbenchError(
            "Sélectionnez au moins une personne pour préparer une campagne.",
            status_code=400,
            code="empty_selection",
        )
    if len(recipients) > MAX_DRAFT_RECIPIENTS:
        raise CampaignWorkbenchError(
            f"Maximum {MAX_DRAFT_RECIPIENTS} destinataires par campagne.",
            status_code=400,
            code="too_many_recipients",
        )
    clean_origin = str(source_origin or "shared_catalog")
    catalog_owner = _resolve_new_catalog_owner(clean_origin, owner_context, require_for_catalog=True)
    clean_obj = "application" if str(objective or "").strip().lower() == "application" else "commercial"
    clean_name = str(name or "").strip()[:120] or (
        "Candidature spontanée" if clean_obj == "application" else "Nouvelle campagne Lodége"
    )
    normalized = [_normalize_recipient(r, i) for i, r in enumerate(recipients) if isinstance(r, dict)]
    if not normalized:
        raise CampaignWorkbenchError(
            "Aucune fiche exploitable dans la sélection.",
            status_code=400,
            code="empty_selection",
        )
    tpl = default_template(clean_obj, lang=lang, name=clean_name)
    sequence = [{"step": 1, "delay_days": 0, "subject": tpl["subject"], "body": tpl["body"]}]
    caps = await get_sending_capabilities(state, config, env)
    default_mb = next((m["id"] for m in caps["available_mailboxes"] if not m["paused"]), MAIN_MAILBOX_ID)
    cid = f"{WORKBENCH_CAMPAIGN_ID_PREFIX}{secrets.token_hex(8)}"
    meta = {
        "version": 1,
        "requires_explicit_confirmation": True,
        "objective": clean_obj,
        "source_origin": clean_origin,
        "catalog_owner": catalog_owner,
        "sender_mailbox_id": default_mb,
        "schedule_mode": "immediate",
        "scheduled_local": "",
        "scheduled_timezone": caps["default_timezone"],
        "follow_ups_enabled": False,
        "ab_test_enabled": False,
        "subject_b": "",
        "ab_assignments": {},
        "draft_revision": 1,
        "draft_recipients": normalized,
        "confirmed_at": None,
        "last_confirm_key": None,
        "launch_summary": None,
        "paused_at": None,
        "paused_reason": "",
        "cancelled_at": None,
        "cancelled_reason": "",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            await db.execute(
                """INSERT INTO campaigns (id, name, channel, sequence_json, prospect_ids_json, status)
                   VALUES (?, ?, 'email', ?, '[]', 'draft')""",
                (cid, clean_name, json.dumps(sequence, ensure_ascii=False)),
            )
            await _upsert_setting_on_db(db, _meta_key(cid), json.dumps(meta, ensure_ascii=False))
            await db.execute("COMMIT")
        except BaseException:
            await db.execute("ROLLBACK")
            raise
    return await get_workbench_draft(state, config, env, cid, owner_context=owner_context)


async def create_import_workbench_draft(
    state: StateManager,
    config,
    env,
    *,
    name: str,
    raw_contacts: list[Any],
    source_scope: str = "private",
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically create a CSV import draft campaign (`camp-wb-*`), prospects, and metadata in ONE transaction."""
    await state.init_db()
    if not isinstance(raw_contacts, list) or not raw_contacts:
        raise CampaignWorkbenchError(
            "Aucun contact avec adresse e-mail valide pour préparer la campagne.",
            status_code=400,
            code="empty_selection",
        )
    if len(raw_contacts) > MAX_DRAFT_RECIPIENTS:
        raise CampaignWorkbenchError(
            f"Maximum {MAX_DRAFT_RECIPIENTS} contacts par brouillon de campagne.",
            status_code=400,
            code="too_many_recipients",
        )
    clean_scope = "team" if source_scope == "team" else "private"
    source_tag = "import_draft_team" if clean_scope == "team" else "import_draft_private"
    campaign_name = str(name or "").strip()[:120] or "Campagne importée"
    catalog_owner = (
        _resolve_new_catalog_owner(source_tag, owner_context, require_for_catalog=False)
        if clean_scope == "team"
        else None
    )
    email_re = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

    default_sequence = [
        {
            "step": 1,
            "delay_days": 0,
            "subject": f"Prise de contact : {campaign_name}",
            "body": "Bonjour {{first_name}},\n\n[Complétez votre message avant tout envoi.]\n\nBien cordialement,\n[Votre nom]",
        }
    ]
    cid = f"{WORKBENCH_CAMPAIGN_ID_PREFIX}{secrets.token_hex(8)}"

    async with storage.connect(state.db_path) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT LOWER(email) AS em FROM prospects WHERE status = 'opted_out' AND email != ''"
            ) as cur:
                opted_out_rows = await cur.fetchall()
            opted_out_emails = {str(r[0]).strip().lower() for r in opted_out_rows if r[0]}

            seen_emails: set[str] = set()
            prospect_ids: list[str] = []
            draft_recs: list[dict[str, Any]] = []
            excluded_opted_out = 0
            skipped_invalid = 0

            for idx, item in enumerate(raw_contacts):
                if not isinstance(item, dict):
                    skipped_invalid += 1
                    continue
                email = _norm_email(item.get("email"))
                if not email or not email_re.fullmatch(email):
                    skipped_invalid += 1
                    continue
                if email in seen_emails:
                    continue
                seen_emails.add(email)
                if email in opted_out_emails:
                    excluded_opted_out += 1
                    continue
                async with db.execute(
                    "SELECT id, first_name, last_name, email, company, title, status, email_status, email_verified "
                    "FROM prospects WHERE LOWER(email) = ? LIMIT 1",
                    (email,),
                ) as cur:
                    existing = await cur.fetchone()
                if existing is not None:
                    ex_d = dict(existing)
                    if str(ex_d.get("status") or "") == "opted_out":
                        excluded_opted_out += 1
                        continue
                    pid = str(ex_d["id"])
                    prospect_ids.append(pid)
                    draft_recs.append(
                        _normalize_recipient(
                            {
                                "id": pid,
                                "first_name": ex_d.get("first_name"),
                                "last_name": ex_d.get("last_name"),
                                "email": ex_d.get("email"),
                                "email_status": ex_d.get("email_status"),
                                "email_verified": bool(ex_d.get("email_verified")),
                                "company": ex_d.get("company"),
                                "title": ex_d.get("title"),
                                "source": source_tag,
                            },
                            idx,
                        )
                    )
                else:
                    pid = f"imp-{secrets.token_hex(8)}"
                    fn, ln = _split_name(
                        str(item.get("full_name") or item.get("name") or ""),
                        str(item.get("first_name") or ""),
                        str(item.get("last_name") or ""),
                    )
                    company = str(item.get("company") or "").strip()[:160]
                    title = str(item.get("title") or "").strip()[:160]
                    em_status = _resolve_card_email_status(item)
                    em_verified = 1 if em_status == "verified" else 0
                    await db.execute(
                        """INSERT INTO prospects
                           (id, first_name, last_name, email, email_verified, email_status, title, company, source, status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')""",
                        (pid, fn, ln, email, em_verified, em_status, title, company, source_tag),
                    )
                    prospect_ids.append(pid)
                    draft_recs.append(
                        _normalize_recipient(
                            {
                                "id": pid,
                                "first_name": fn,
                                "last_name": ln,
                                "email": email,
                                "email_status": em_status,
                                "email_verified": em_status == "verified",
                                "company": company,
                                "title": title,
                                "source": source_tag,
                            },
                            idx,
                        )
                    )

            if not prospect_ids:
                await db.execute("ROLLBACK")
                raise CampaignWorkbenchError(
                    "Aucun contact éligible (oppositions préservées ou adresses invalides).",
                    status_code=400,
                    code="no_eligible_contacts",
                    details={
                        "excluded_opted_out": excluded_opted_out,
                        "skipped_invalid": skipped_invalid,
                    },
                )

            await db.execute(
                """INSERT INTO campaigns (id, name, channel, sequence_json, prospect_ids_json, status)
                   VALUES (?, ?, 'email', ?, ?, 'draft')""",
                (cid, campaign_name, json.dumps(default_sequence, ensure_ascii=False), json.dumps(prospect_ids)),
            )
            meta = {
                "version": 1,
                "requires_explicit_confirmation": True,
                "objective": "commercial",
                "source_origin": source_tag,
                "catalog_owner": catalog_owner,
                "sender_mailbox_id": MAIN_MAILBOX_ID,
                "schedule_mode": "immediate",
                "scheduled_local": "",
                "scheduled_timezone": operator_timezone(config) or "UTC",
                "follow_ups_enabled": False,
                "draft_revision": 1,
                "draft_recipients": draft_recs,
                "confirmed_at": None,
                "last_confirm_key": None,
                "launch_summary": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            await _upsert_setting_on_db(db, _meta_key(cid), json.dumps(meta, ensure_ascii=False))
            await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise

    return {
        "success": True,
        "campaign_id": cid,
        "name": campaign_name,
        "status": "draft",
        "recipient_count": len(prospect_ids),
        "excluded_opted_out": excluded_opted_out,
        "skipped_invalid": skipped_invalid,
        "source_scope": clean_scope,
        "auto_send": False,
    }


async def get_workbench_draft(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    *,
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    await state.init_db()
    caps = await get_sending_capabilities(state, config, env)
    async with storage.connect(state.db_path) as db:
        row = await _load_campaign_row_on_db(db, campaign_id)
        meta = await _hydrate_meta_on_db(db, config, env, row)
        _enforce_catalog_owner(meta, owner_context)
        try:
            sequence = json.loads(row.get("sequence_json") or "[]")
            if not isinstance(sequence, list):
                sequence = []
        except (ValueError, TypeError):
            sequence = []
        recipients = list(meta.get("draft_recipients") or [])
        eligibility = await _evaluate_recipients_on_db(db, config, recipients)
        outbox_state = await _compute_campaign_outbox_state_on_db(
            db, campaign_id, str(row.get("status") or "draft")
        )
        step_stats = await compute_campaign_step_stats_on_db(db, campaign_id, sequence, meta)

    ab_enabled = bool(meta.get("ab_test_enabled", False))
    subject_b = str(meta.get("subject_b") or "")
    confirm_hash = compute_confirmation_hash(
        name=str(row.get("name") or ""),
        objective=str(meta.get("objective") or "commercial"),
        sender_mailbox_id=str(meta.get("sender_mailbox_id") or ""),
        sequence=sequence,
        schedule_mode=str(meta.get("schedule_mode") or "immediate"),
        scheduled_local=str(meta.get("scheduled_local") or ""),
        scheduled_timezone=str(meta.get("scheduled_timezone") or caps["default_timezone"]),
        follow_ups_enabled=bool(meta.get("follow_ups_enabled", False)),
        eligible_emails=[r["email"] for r in eligibility["eligible"]],
        ab_test_enabled=ab_enabled,
        subject_b=subject_b,
    )
    return {
        "campaign_id": campaign_id,
        "name": str(row.get("name") or ""),
        "status": str(row.get("status") or "draft"),
        "display_state": outbox_state["display_state"],
        "outbox_counts": outbox_state["outbox_counts"],
        "step_stats": step_stats,
        "objective": str(meta.get("objective") or "commercial"),
        "source_origin": str(meta.get("source_origin") or "shared_catalog"),
        "requires_explicit_confirmation": bool(meta.get("requires_explicit_confirmation")),
        "sender_mailbox_id": str(meta.get("sender_mailbox_id") or ""),
        "schedule_mode": str(meta.get("schedule_mode") or "immediate"),
        "scheduled_local": str(meta.get("scheduled_local") or ""),
        "scheduled_timezone": str(meta.get("scheduled_timezone") or caps["default_timezone"]),
        "follow_ups_enabled": bool(meta.get("follow_ups_enabled", False)),
        "ab_test_enabled": ab_enabled,
        "subject_b": subject_b,
        "sequence": sequence,
        "draft_revision": int(meta.get("draft_revision") or 1),
        "confirmation_hash": confirm_hash,
        "confirmed_at": meta.get("confirmed_at"),
        "paused_at": meta.get("paused_at"),
        "paused_reason": str(meta.get("paused_reason") or ""),
        "cancelled_at": meta.get("cancelled_at"),
        "cancelled_reason": str(meta.get("cancelled_reason") or ""),
        "launch_summary": meta.get("launch_summary"),
        "eligibility": eligibility,
        "capabilities": caps,
    }


async def update_workbench_draft(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    updates: dict[str, Any],
    *,
    expected_revision: int | None = None,
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    await state.init_db()
    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await _load_campaign_row_on_db(db, campaign_id)
            meta = await _hydrate_meta_on_db(db, config, env, row)
            _enforce_catalog_owner(meta, owner_context)
            if str(row.get("status") or "draft") == "cancelled":
                raise CampaignWorkbenchError(
                    "Cette campagne a été annulée définitivement et ne peut plus être modifiée.",
                    status_code=409,
                    code="campaign_cancelled",
                )
            if str(row.get("status") or "draft") != "draft" or meta.get("confirmed_at"):
                raise CampaignWorkbenchError(
                    "Cette campagne a déjà été confirmée et ne peut plus être modifiée ici.",
                    status_code=409,
                    code="campaign_locked",
                )
            cur_rev = int(meta.get("draft_revision") or 1)
            if expected_revision is not None and int(expected_revision) != cur_rev:
                raise CampaignWorkbenchError(
                    "Le brouillon a été modifié entre-temps. Rechargez-le avant d’enregistrer.",
                    status_code=409,
                    code="draft_revision_conflict",
                    details={"current_revision": cur_rev},
                )
            name = str(updates.get("name", row.get("name") or "")).strip()[:120]
            if not name:
                raise CampaignWorkbenchError("Le nom de la campagne est requis.", status_code=400, code="name_required")

            if "objective" in updates:
                meta["objective"] = (
                    "application" if str(updates["objective"]).strip().lower() == "application" else "commercial"
                )
            if "sender_mailbox_id" in updates:
                meta["sender_mailbox_id"] = str(updates["sender_mailbox_id"] or "").strip()
            if "schedule_mode" in updates:
                mode = str(updates["schedule_mode"] or "immediate").strip().lower()
                meta["schedule_mode"] = "scheduled" if mode == "scheduled" else "immediate"
            if "scheduled_local" in updates:
                meta["scheduled_local"] = str(updates["scheduled_local"] or "").strip()
            if "scheduled_timezone" in updates:
                tz_val = str(updates["scheduled_timezone"] or "UTC").strip()
                try:
                    pytz.timezone(tz_val)
                except Exception:
                    raise CampaignWorkbenchError("Fuseau horaire invalide.", status_code=400, code="invalid_timezone") from None
                meta["scheduled_timezone"] = tz_val
            if "follow_ups_enabled" in updates:
                meta["follow_ups_enabled"] = bool(updates["follow_ups_enabled"])
            if "ab_test_enabled" in updates:
                meta["ab_test_enabled"] = bool(updates["ab_test_enabled"])
            if "subject_b" in updates:
                meta["subject_b"] = str(updates["subject_b"] or "")[:200]

            try:
                current_seq = json.loads(row.get("sequence_json") or "[]")
            except (ValueError, TypeError):
                current_seq = []
            if "sequence" in updates and isinstance(updates["sequence"], list):
                raw_seq = updates["sequence"]
                if not raw_seq:
                    raise CampaignWorkbenchError("Au moins un message principal est requis.", status_code=400, code="sequence_empty")
                clean_seq: list[dict[str, Any]] = []
                for idx, step in enumerate(raw_seq[: 1 + MAX_FOLLOW_UPS]):
                    if not isinstance(step, dict):
                        continue
                    delay = 0 if idx == 0 else max(1, int(step.get("delay_days") or 3))
                    clean_seq.append(
                        {
                            "step": idx + 1,
                            "delay_days": delay,
                            "subject": str(step.get("subject") or "")[:200],
                            "body": str(step.get("body") or "")[:8000],
                        }
                    )
                current_seq = clean_seq
            elif "subject" in updates or "body" in updates:
                if not current_seq:
                    current_seq = [{"step": 1, "delay_days": 0, "subject": "", "body": ""}]
                if "subject" in updates:
                    current_seq[0]["subject"] = str(updates["subject"] or "")[:200]
                if "body" in updates:
                    current_seq[0]["body"] = str(updates["body"] or "")[:8000]

            meta["requires_explicit_confirmation"] = True
            meta["draft_revision"] = cur_rev + 1
            meta["confirmed_at"] = None

            await db.execute(
                "UPDATE campaigns SET name = ?, sequence_json = ? WHERE id = ? AND status = 'draft'",
                (name, json.dumps(current_seq, ensure_ascii=False), campaign_id),
            )
            await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
            await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise
    return await get_workbench_draft(state, config, env, campaign_id, owner_context=owner_context)


async def remove_workbench_recipient(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    ref: str,
    *,
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    await state.init_db()
    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await _load_campaign_row_on_db(db, campaign_id)
            meta = await _hydrate_meta_on_db(db, config, env, row)
            _enforce_catalog_owner(meta, owner_context)
            if str(row.get("status") or "draft") == "cancelled":
                raise CampaignWorkbenchError(
                    "Cette campagne a été annulée définitivement et ne peut plus être modifiée.",
                    status_code=409,
                    code="campaign_cancelled",
                )
            if str(row.get("status") or "draft") != "draft" or meta.get("confirmed_at"):
                raise CampaignWorkbenchError(
                    "Impossible de modifier les destinataires après confirmation.",
                    status_code=409,
                    code="campaign_locked",
                )
            recipients = list(meta.get("draft_recipients") or [])
            kept = [r for r in recipients if str(r.get("ref") or "") != str(ref)]
            if len(kept) == len(recipients):
                raise CampaignWorkbenchError(
                    "Destinataire introuvable dans ce brouillon.", status_code=404, code="recipient_not_found"
                )
            meta["draft_recipients"] = kept
            meta["requires_explicit_confirmation"] = True
            meta["draft_revision"] = int(meta.get("draft_revision") or 1) + 1
            await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
            await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise
    return await get_workbench_draft(state, config, env, campaign_id, owner_context=owner_context)


async def preview_workbench_recipient(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    *,
    ref: str | None = None,
    index: int = 0,
    lang: str = "fr",
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    wb = await get_workbench_draft(state, config, env, campaign_id, owner_context=owner_context)
    eligible = wb["eligibility"]["eligible"]
    if not eligible:
        raise CampaignWorkbenchError(
            "Aucun destinataire éligible pour l’aperçu.",
            status_code=400,
            code="no_eligible_recipients",
        )
    target = None
    if ref:
        target = next((r for r in eligible if r["ref"] == ref), None)
    if target is None:
        safe_idx = max(0, min(len(eligible) - 1, int(index)))
        target = eligible[safe_idx]
    footer = wb["capabilities"]["footer"]
    allow_risky = bool(getattr(config.channels.email, "send_to_risky", False))
    prospect_stub = SimpleNamespace(
        email=target["email"],
        email_status=str(target.get("email_status") or ""),
    )
    rendered_steps = []
    ab_enabled = bool(wb.get("ab_test_enabled")) and bool(str(wb.get("subject_b") or "").strip())
    ab_map = assign_ab_variants(campaign_id, [r["email"] for r in eligible]) if ab_enabled else {}
    target_variant = ab_map.get(_norm_email(target["email"]), "A") if ab_enabled else ""
    for step in wb["sequence"]:
        step_num = int(step.get("step") or 1)
        if step_num > 1 and not wb["follow_ups_enabled"]:
            continue
        effective_step = dict(step)
        if step_num == 1 and target_variant == "B":
            effective_step["subject"] = str(wb.get("subject_b") or "")
        subj, body = _render_step_for_recipient(effective_step, target, lang=lang)
        full_body = f"{body.rstrip()}\n\n{footer}" if footer and not body.rstrip().endswith(footer) else body
        gate = pre_send_check(
            target["email"],
            subj,
            full_body,
            prospect=prospect_stub,
            allow_risky=allow_risky,
            kind="sequence",
            postal_address=getattr(getattr(config, "compliance", None), "postal_address", "") or "",
            do_not_contact=live_do_not_contact(config),
        )
        step_entry = {
            "step": step_num,
            "delay_days": int(step.get("delay_days") or 0),
            "subject": subj,
            "body": body,
            "full_body": full_body,
            "footer": footer,
            "email_status": str(target.get("email_status") or ""),
            "gate_ok": bool(gate.ok),
            "gate_warnings": list(gate.reasons),
            "leftover_tags": _LEFTOVER_TAG_RE.findall(subj + " " + body),
        }
        if step_num == 1 and target_variant:
            step_entry["ab_variant"] = target_variant
        rendered_steps.append(step_entry)
    return {"recipient": target, "steps": rendered_steps}


async def confirm_workbench_campaign(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    *,
    confirm: bool,
    confirmation_hash: str,
    idempotency_key: str,
    lang: str = "fr",
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Explicitly confirm & stage a draft campaign into native `outbox` in ONE atomic SQLite transaction.

    Guarantees:
    - Zero intermediate commits from helper methods.
    - Plain `INSERT INTO outbox` (never `INSERT OR IGNORE`); any failure or conflict rolls back
      the entire confirmation so the sending engine NEVER sees partial rows.
    - Idempotent replay on the exact same `idempotency_key` after commit returns the initial summary.
    - Re-checks ownership, revision/hash, pause, mailbox availability, exclusions, and opt-outs
      inside the `BEGIN IMMEDIATE` write lock.
    """
    if confirm is not True:
        raise CampaignWorkbenchError(
            "La confirmation explicite est obligatoire avant la mise en envoi.",
            status_code=400,
            code="confirmation_required",
        )
    idem = str(idempotency_key or "").strip()
    if not idem:
        raise CampaignWorkbenchError(
            "Clé d’idempotence manquante.",
            status_code=400,
            code="idempotency_key_required",
        )

    await state.init_db()
    email_cfg = config.channels.email
    is_native, main_configured, provider_name = _main_mailbox_configured(config, env)
    main_address = str(config.persona.email or "").strip()
    default_tz = operator_timezone(config) or "UTC"
    require_approval = bool(getattr(email_cfg, "require_approval", True))
    follow_ups_supported = bool(getattr(email_cfg, "follow_ups", True))
    window = send_window_of(config)

    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await _load_campaign_row_on_db(db, campaign_id)
            meta = await _hydrate_meta_on_db(db, config, env, row)
            _enforce_catalog_owner(meta, owner_context)

            # Idempotent replay (double click / lost response after commit)
            if meta.get("confirmed_at") and meta.get("last_confirm_key") == idem and str(row.get("status") or "draft") != "draft":
                prev_summary = dict(meta.get("launch_summary") or {})
                outbox_state = await _compute_campaign_outbox_state_on_db(
                    db, campaign_id, str(row.get("status") or "active")
                )
                await db.execute("ROLLBACK")
                return {**prev_summary, **outbox_state, "success": True, "replayed": True}

            if str(row.get("status") or "draft") == "cancelled":
                raise CampaignWorkbenchError(
                    "Cette campagne a été annulée définitivement et ne peut pas être confirmée.",
                    status_code=409,
                    code="campaign_cancelled",
                )
            if str(row.get("status") or "draft") != "draft" or meta.get("confirmed_at"):
                raise CampaignWorkbenchError(
                    "Cette campagne a déjà été engagée.",
                    status_code=409,
                    code="already_confirmed",
                )

            if not email_cfg.enabled:
                raise CampaignWorkbenchError(
                    "Le canal e-mail est désactivé. Votre brouillon est conservé.",
                    status_code=409,
                    code="email_channel_disabled",
                )
            paused = str(await _get_setting_on_db(db, "sending_paused")).strip()
            if paused:
                raise CampaignWorkbenchError(
                    "Les envois sont globalement en pause. Votre brouillon est conservé ; aucune réactivation automatique n’est effectuée.",
                    status_code=409,
                    code="sending_paused",
                )

            available_mailboxes: list[dict[str, Any]] = []
            if main_configured:
                available_mailboxes.append(
                    {
                        "id": MAIN_MAILBOX_ID,
                        "label": main_address or f"Boîte principale ({provider_name})",
                        "address": main_address,
                        "provider": provider_name,
                        "paused": False,
                        "is_main": True,
                    }
                )
            available_mailboxes.extend(await _list_mailboxes_on_db(db))

            selected_mb = str(meta.get("sender_mailbox_id") or "")
            chosen_mb = next(
                (m for m in available_mailboxes if m["id"] == selected_mb and not m["paused"]),
                None,
            )
            if chosen_mb is None:
                raise CampaignWorkbenchError(
                    "Aucune boîte d’envoi active n’est disponible pour cet expéditeur. Configurez une boîte ; votre brouillon est conservé.",
                    status_code=409,
                    code="no_mailbox_connected",
                )

            try:
                sequence = json.loads(row.get("sequence_json") or "[]")
            except (ValueError, TypeError):
                sequence = []
            if not sequence:
                raise CampaignWorkbenchError("Ajoutez un message avant de confirmer.", status_code=400, code="sequence_empty")

            active_steps = [
                s for s in sequence
                if int(s.get("step") or 1) == 1 or (bool(meta.get("follow_ups_enabled")) and follow_ups_supported)
            ]
            for s in active_steps:
                if not str(s.get("subject") or "").strip() or not str(s.get("body") or "").strip():
                    raise CampaignWorkbenchError(
                        "Chaque message actif doit comporter un objet et un texte.",
                        status_code=400,
                        code="incomplete_message",
                    )

            ab_enabled = bool(meta.get("ab_test_enabled", False))
            subject_b = str(meta.get("subject_b") or "")
            eligibility = await _evaluate_recipients_on_db(db, config, list(meta.get("draft_recipients") or []))
            live_hash = compute_confirmation_hash(
                name=str(row.get("name") or ""),
                objective=str(meta.get("objective") or "commercial"),
                sender_mailbox_id=selected_mb,
                sequence=sequence,
                schedule_mode=str(meta.get("schedule_mode") or "immediate"),
                scheduled_local=str(meta.get("scheduled_local") or ""),
                scheduled_timezone=str(meta.get("scheduled_timezone") or default_tz),
                follow_ups_enabled=bool(meta.get("follow_ups_enabled", False)),
                eligible_emails=[r["email"] for r in eligibility["eligible"]],
                ab_test_enabled=ab_enabled,
                subject_b=subject_b,
            )
            if not confirmation_hash or confirmation_hash != live_hash:
                raise CampaignWorkbenchError(
                    "Le brouillon ou l’éligibilité des destinataires a changé depuis le dernier récapitulatif. Vérifiez à nouveau avant de confirmer.",
                    status_code=409,
                    code="confirmation_stale",
                    details={"confirmation_hash": live_hash, "eligibility": eligibility},
                )
            if eligibility["eligible_count"] == 0:
                raise CampaignWorkbenchError(
                    "Aucun destinataire éligible. Revenez à la sélection pour ajouter des contacts valides.",
                    status_code=409,
                    code="no_eligible_recipients",
                    details={"eligibility": eligibility},
                )
            ab_email_map: dict[str, str] = {}
            if ab_enabled:
                if not subject_b.strip():
                    raise CampaignWorkbenchError(
                        "Saisissez l’objet de la variante B pour activer le test A/B.",
                        status_code=400,
                        code="ab_subject_b_required",
                    )
                if eligibility["eligible_count"] < 2:
                    raise CampaignWorkbenchError(
                        "Un test A/B nécessite au moins 2 destinataires éligibles.",
                        status_code=400,
                        code="ab_min_recipients",
                    )
                ab_email_map = assign_ab_variants(
                    campaign_id, [r["email"] for r in eligibility["eligible"]]
                )

            schedule_mode = str(meta.get("schedule_mode") or "immediate")
            base_send_at = _parse_schedule_utc(
                schedule_mode,
                str(meta.get("scheduled_local") or ""),
                str(meta.get("scheduled_timezone") or default_tz),
            )
            if window is not None and schedule_mode == "immediate":
                base_send_at = next_send_time(base_send_at, default_tz, window)

            initial_status = "pending_review" if require_approval else "approved"
            approved_by = "" if require_approval else "you"
            mb_provider = chosen_mb["provider"]
            now_iso = _utcnow().isoformat()

            staged_messages = 0
            staged_prospect_ids: list[str] = []
            ab_assignments: dict[str, str] = {}
            for rec in eligibility["eligible"]:
                email = _norm_email(rec["email"])
                ex_id = rec.get("existing_prospect_id")
                if ex_id:
                    pid = str(ex_id)
                else:
                    pid = f"cmp-{secrets.token_hex(8)}"
                    fn, ln = _split_name(
                        rec.get("full_name") or "", rec.get("first_name") or "", rec.get("last_name") or ""
                    )
                    em_status = _resolve_card_email_status(rec)
                    em_verified = 1 if em_status == "verified" else 0
                    await db.execute(
                        """INSERT INTO prospects
                           (id, first_name, last_name, email, email_verified, email_status, title, company, source, status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')""",
                        (
                            pid, fn, ln, email, em_verified, em_status,
                            rec.get("title") or "", rec.get("company") or "",
                            rec.get("provenance") or "shared_catalog",
                        ),
                    )
                    await _upsert_provenance_on_db(
                        db,
                        "prospect",
                        pid,
                        origin="shared_catalog" if str(rec.get("provenance") or "").startswith("shared_catalog") else "team_original",
                        catalog_entity_id=str(rec.get("person_id") or ""),
                        catalog_fields=["email", "title", "company", "first_name", "last_name"],
                        verified_at=str(rec.get("verified_at") or ""),
                    )
                staged_prospect_ids.append(pid)
                variant = ab_email_map.get(email, "")
                if variant:
                    ab_assignments[pid] = variant
                    ab_assignments[email] = variant

                cum_days = 0
                for step in active_steps:
                    step_num = int(step.get("step") or 1)
                    cum_days += 0 if step_num == 1 else max(1, int(step.get("delay_days") or 3))
                    step_send_at = base_send_at + timedelta(days=cum_days)
                    effective_step = dict(step)
                    if step_num == 1 and variant == "B":
                        effective_step["subject"] = subject_b
                    subj, body = _render_step_for_recipient(effective_step, rec, lang=lang)
                    outbox_id = _new_id()
                    # Plain INSERT (NEVER INSERT OR IGNORE): any conflict or trigger raises & rolls back all!
                    cur = await db.execute(
                        """INSERT INTO outbox
                           (id, campaign_id, prospect_id, conversation_id, step, kind,
                            to_email, subject, body, status, send_at, provider,
                            thread_ref, in_reply_to, approved_by, mailbox_id)
                           VALUES (?, ?, ?, '', ?, 'sequence', ?, ?, ?, ?, ?, ?, '', '', ?, ?)""",
                        (
                            outbox_id,
                            campaign_id,
                            pid,
                            step_num,
                            email,
                            subj,
                            body,
                            initial_status,
                            step_send_at.isoformat(),
                            mb_provider,
                            approved_by,
                            selected_mb,
                        ),
                    )
                    if cur.rowcount != 1:
                        raise CampaignWorkbenchError(
                            "Conflit lors de l’insertion dans la file d’envoi. Aucun message n’a été engagé.",
                            status_code=409,
                            code="outbox_insert_failed",
                        )
                    staged_messages += 1

                await db.execute(
                    "UPDATE prospects SET status = 'queued', updated_at = ? "
                    "WHERE id = ? AND status IN ('new', 'queued')",
                    (now_iso, pid),
                )

            cur_camp = await db.execute(
                "UPDATE campaigns SET status = 'active', prospect_ids_json = ? WHERE id = ? AND status = 'draft'",
                (json.dumps(staged_prospect_ids), campaign_id),
            )
            if cur_camp.rowcount != 1:
                raise CampaignWorkbenchError(
                    "Cette campagne a déjà été engagée.",
                    status_code=409,
                    code="already_confirmed",
                )

            outbox_state = await _compute_campaign_outbox_state_on_db(db, campaign_id, "active")
            confirmed_at = datetime.now(timezone.utc).isoformat()
            summary = {
                "campaign_id": campaign_id,
                "status": "active",
                "display_state": outbox_state["display_state"],
                "outbox_counts": outbox_state["outbox_counts"],
                "staged_messages": staged_messages,
                "eligible_count": len(staged_prospect_ids),
                "excluded_count": eligibility["excluded_count"],
                "excluded": eligibility["excluded"],
                "sender_label": chosen_mb["label"],
                "send_at_utc": base_send_at.isoformat(),
                "schedule_mode": schedule_mode,
                "sending_mode": "approval" if require_approval else "autopilot",
                "pc_must_stay_active": is_native,
                "confirmed_at": confirmed_at,
                "sent": False,
            }
            meta["confirmed_at"] = confirmed_at
            meta["last_confirm_key"] = idem
            meta["ab_assignments"] = ab_assignments
            meta["launch_summary"] = summary
            await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
            await db.execute(
                "INSERT INTO actions (id, action_type, agent, details_json) VALUES (?, ?, ?, ?)",
                (
                    _new_id(),
                    "confirm_campaign",
                    "user",
                    json.dumps(
                        {
                            "campaign_id": campaign_id,
                            "eligible": len(staged_prospect_ids),
                            "staged_messages": staged_messages,
                            "display_state": outbox_state["display_state"],
                        }
                    ),
                ),
            )
            await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise

    return {**summary, "success": True, "replayed": False}


async def pause_workbench_campaign(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    *,
    reason: str = "",
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reversibly pause an active campaign without altering queued outbox items."""
    await state.init_db()
    clean_reason = str(reason or "").strip()[:240]
    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await _load_campaign_row_on_db(db, campaign_id)
            meta = await _hydrate_meta_on_db(db, config, env, row)
            _enforce_catalog_owner(meta, owner_context)
            st = str(row.get("status") or "draft").strip().lower()
            if st == "cancelled":
                raise CampaignWorkbenchError(
                    "Cette campagne est annulée définitivement et ne peut pas être mise en pause.",
                    status_code=409,
                    code="campaign_cancelled",
                )
            if st != "active":
                raise CampaignWorkbenchError(
                    "Seule une campagne active peut être mise en pause.",
                    status_code=409,
                    code="campaign_not_active",
                )
            cur = await db.execute(
                "UPDATE campaigns SET status = 'paused' WHERE id = ? AND status = 'active'",
                (campaign_id,),
            )
            if cur.rowcount != 1:
                raise CampaignWorkbenchError(
                    "Impossible de mettre cette campagne en pause.",
                    status_code=409,
                    code="campaign_not_active",
                )
            meta["paused_at"] = datetime.now(timezone.utc).isoformat()
            meta["paused_reason"] = clean_reason
            await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
            await db.execute(
                "INSERT INTO actions (id, action_type, agent, details_json) VALUES (?, ?, ?, ?)",
                (_new_id(), "pause_campaign", "user", json.dumps({"campaign_id": campaign_id, "reason": clean_reason})),
            )
            await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise
    return await get_workbench_draft(state, config, env, campaign_id, owner_context=owner_context)


async def resume_workbench_campaign(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    *,
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resume a paused campaign (never allowed for a cancelled campaign)."""
    await state.init_db()
    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await _load_campaign_row_on_db(db, campaign_id)
            meta = await _hydrate_meta_on_db(db, config, env, row)
            _enforce_catalog_owner(meta, owner_context)
            st = str(row.get("status") or "draft").strip().lower()
            if st == "cancelled":
                raise CampaignWorkbenchError(
                    "Cette campagne a été annulée définitivement et ne peut pas être reprise.",
                    status_code=409,
                    code="campaign_cancelled",
                )
            if st != "paused":
                raise CampaignWorkbenchError(
                    "Seule une campagne en pause peut être reprise.",
                    status_code=409,
                    code="campaign_not_paused",
                )
            cur = await db.execute(
                "UPDATE campaigns SET status = 'active' WHERE id = ? AND status = 'paused'",
                (campaign_id,),
            )
            if cur.rowcount != 1:
                raise CampaignWorkbenchError(
                    "Impossible de reprendre cette campagne.",
                    status_code=409,
                    code="campaign_not_paused",
                )
            meta["paused_at"] = None
            meta["paused_reason"] = ""
            meta["resumed_at"] = datetime.now(timezone.utc).isoformat()
            await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
            await db.execute(
                "INSERT INTO actions (id, action_type, agent, details_json) VALUES (?, ?, ?, ?)",
                (_new_id(), "resume_campaign", "user", json.dumps({"campaign_id": campaign_id})),
            )
            await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise
    return await get_workbench_draft(state, config, env, campaign_id, owner_context=owner_context)


async def cancel_workbench_campaign(
    state: StateManager,
    config,
    env,
    campaign_id: str,
    *,
    confirm: bool,
    reason: str = "",
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Permanently cancel a campaign and cancel all unsent outbox items atomically."""
    if confirm is not True:
        raise CampaignWorkbenchError(
            "Confirmez explicitement l’annulation définitive de cette campagne.",
            status_code=400,
            code="cancel_confirmation_required",
        )
    await state.init_db()
    clean_reason = str(reason or "").strip()[:240]
    now_iso = _utcnow().isoformat()
    cancelled_outbox_count = 0
    already_cancelled = False
    async with storage.connect(state.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            row = await _load_campaign_row_on_db(db, campaign_id)
            meta = await _hydrate_meta_on_db(db, config, env, row)
            _enforce_catalog_owner(meta, owner_context)
            st = str(row.get("status") or "draft").strip().lower()
            if st == "cancelled":
                already_cancelled = True
                cancelled_outbox_count = int(meta.get("cancelled_outbox_count") or 0)
                await db.execute("ROLLBACK")
            else:
                await db.execute(
                    "UPDATE campaigns SET status = 'cancelled' WHERE id = ?",
                    (campaign_id,),
                )
                cur_ob = await db.execute(
                    "UPDATE outbox SET status = 'cancelled', error = 'campaign_cancelled', updated_at = ? "
                    "WHERE campaign_id = ? AND status IN ('pending_review', 'approved', 'sending')",
                    (now_iso, campaign_id),
                )
                cancelled_outbox_count = int(cur_ob.rowcount or 0)
                meta["paused_at"] = None
                meta["paused_reason"] = ""
                meta["cancelled_at"] = datetime.now(timezone.utc).isoformat()
                meta["cancelled_reason"] = clean_reason
                meta["cancelled_outbox_count"] = cancelled_outbox_count
                await _upsert_setting_on_db(db, _meta_key(campaign_id), json.dumps(meta, ensure_ascii=False))
                await db.execute(
                    "INSERT INTO actions (id, action_type, agent, details_json) VALUES (?, ?, ?, ?)",
                    (
                        _new_id(),
                        "cancel_campaign",
                        "user",
                        json.dumps({
                            "campaign_id": campaign_id,
                            "cancelled_outbox_count": cancelled_outbox_count,
                            "reason": clean_reason,
                        }),
                    ),
                )
                await db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                await db.execute("ROLLBACK")
            raise
    wb = await get_workbench_draft(state, config, env, campaign_id, owner_context=owner_context)
    return {
        **wb,
        "success": True,
        "already_cancelled": already_cancelled,
        "cancelled_outbox_count": cancelled_outbox_count,
    }
