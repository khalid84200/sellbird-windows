"""Unified multi-file import, deduplication, enrichment, conflict arbitration, and atomic commit engine (Mission 18).

Strict guarantees:
- Reuses `sellbird.import_parser` (stdlib-only safe CSV/XLSX/TXT/TSV parser) and `sellbird.directory`
  (single local address book SQLite schema and lock/flag preservation rules) — ZERO divergent
  deduplication logic.
- ZERO SQLite schema changes to `sellbird.db` (`PRAGMA user_version` stays at 23).
- `analyze_import_batch()` is 100% read-only: never creates `annuaire.sqlite3`, never modifies any DB,
  never performs any network request.
- Deterministic results regardless of file upload order.
- Order-independent file content fingerprinting preserving row repetitions and column sets.
- Never merges people on name alone, company/domain alone, switchboard phone alone, or generic inbox.
- Never silently drops conflicting phones or conflicting reliable identifiers: surfaces explicit
  arbitration items carrying both values and their provenance.
- Never auto-promotes email presence to `email_status='verified'`.
- Preserves locked local edits, opt-outs (`unsubscribed` / `opted_out` / `suppressions`), bounces,
  `no_call`, private notes, and history.
- Atomic local SQLite commit (`BEGIN IMMEDIATE ... COMMIT` / `ROLLBACK`) with durable batch idempotency
  key (`batch:<idempotency_key>`) in `imports` table.
- Campaign drafts are created exclusively via Mission 17B's atomic `create_import_workbench_draft()`
  containing strictly admissible contacts from THIS batch (never the rest of the address book).
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sellbird import directory
from sellbird.config import live_do_not_contact
from sellbird.gate import do_not_contact_match
from sellbird.import_parser import (
    MAX_UPLOAD_BYTES,
    TARGET_FIELDS,
    VALID_TARGET_KEYS,
    ParsedImportFile,
    parse_import_file,
    sanitize_imported_cell,
)

MAX_BATCH_FILES = 25
MAX_BATCH_TOTAL_BYTES = 30 * 1024 * 1024  # 30 MB combined raw upload cap
MAX_BATCH_TOTAL_ROWS = 20_000

EMAIL_RE = re.compile(
    r"^(?!\.)(?!.*\.\.)[A-Za-z0-9._%+\-]+(?<!\.)@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$"
)
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_FREEMAIL_DOMAINS = frozenset(
    {
        "gmail.com", "googlemail.com", "hotmail.com", "hotmail.fr", "live.com", "live.fr",
        "icloud.com", "me.com", "outlook.com", "outlook.fr", "yahoo.com", "yahoo.fr",
        "proton.me", "protonmail.com", "orange.fr", "wanadoo.fr", "free.fr", "sfr.fr",
        "laposte.net", "gmx.com", "gmx.fr", "aol.com",
    }
)
_DISPOSABLE_EMAIL_DOMAINS = frozenset(
    {
        "mailinator.com", "yopmail.com", "guerrillamail.com", "tempmail.com",
        "trashmail.com", "10minutemail.com", "sharklasers.com",
    }
)
_PLACEHOLDER_NAMES = frozenset(
    {"john doe", "jane doe", "test test", "foo bar", "n/a", "na", "null", "none", "lorem ipsum", "inconnu", "unknown"}
)
_ARTIFICIAL_LOCAL_DOMAIN = frozenset(
    {("test", "test.com"), ("foo", "bar.com"), ("asdf", "asdf.com"), ("xxx", "xxx.com"), ("abc", "abc.com")}
)
_REPEATED_CHAR_RE = re.compile(r"^(.)\1{4,}$")
_PURE_DIGITS_RE = re.compile(r"^\d+$")
COMMUNITY_SAFE_FIELDS = frozenset(
    {
        "row_number", "company_name", "domain", "industry", "work_country",
        "work_city", "hq_country", "full_name", "title", "email", "linkedin",
    }
)
GENERIC_EMAIL_PREFIXES = frozenset(
    {
        "contact", "info", "infos", "bonjour", "hello", "sales", "commercial", "ventes",
        "admin", "support", "service", "services", "accueil", "direction", "rh", "hr",
        "recrutement", "jobs", "careers", "marketing", "communication", "compta",
        "comptabilite", "facturation", "billing", "finance", "achats", "achat",
        "procurement", "secretariat", "office", "mail", "team", "equipe", "noreply",
        "no-reply", "postmaster", "webmaster", "general", "enquiries", "inquiries",
        "help", "assistance", "client", "clients",
    }
)
STOP_STATUSES = frozenset({"replied", "opted_out", "lost", "meeting", "closed"})
SHARED_SAFE_FIELDS = frozenset(
    {
        "row_number", "company_name", "domain", "website", "hq_country",
        "registry_scheme", "registry_id", "industry", "work_country", "work_city",
        "address", "company_phone", "full_name", "first_name", "last_name",
        "title", "email", "linkedin",
    }
)


class ImportBatchError(Exception):
    """Structured error returned by batch import endpoints."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "batch_import_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details = details or {}


def _clean_text(value: Any) -> str:
    cleaned = _ZERO_WIDTH_RE.sub("", str(value or ""))
    return " ".join(cleaned.split())


def _is_artificial_row(*, full_name: str, company_name: str, email: str) -> str | None:
    """Detect manifestly fake/disposable/placeholder rows (never rejects real .example.test synthetic fixtures)."""
    if email and "@" in email:
        local, _, host = email.partition("@")
        if host in _DISPOSABLE_EMAIL_DOMAINS:
            return f"Domaine e-mail jetable refusé ({host})"
        if (local, host) in _ARTIFICIAL_LOCAL_DOMAIN:
            return f"Adresse manifestement fictive ({email[:60]})"
    if full_name:
        folded_name = _fold(full_name)
        if folded_name in _PLACEHOLDER_NAMES:
            return f"Nom factice ou générique refusé ({full_name[:40]})"
        compact = re.sub(r"\s+", "", folded_name)
        if len(compact) >= 5 and _REPEATED_CHAR_RE.fullmatch(compact):
            return f"Nom incohérent refusé ({full_name[:40]})"
        if _PURE_DIGITS_RE.fullmatch(compact):
            return f"Nom composé uniquement de chiffres ({full_name[:40]})"
    if company_name and not full_name:
        compact_c = re.sub(r"\s+", "", _fold(company_name))
        if len(compact_c) >= 5 and _REPEATED_CHAR_RE.fullmatch(compact_c):
            return f"Nom d’entreprise incohérent ({company_name[:40]})"
    return None


def _fold(text: str) -> str:
    return directory.fold(str(text or ""))


def _norm_email(value: Any) -> str:
    return str(value or "").strip().lower()


def is_generic_email(email: str) -> bool:
    em = _norm_email(email)
    if "@" not in em:
        return False
    local = em.rpartition("@")[0].split("+", 1)[0].strip().lower()
    return local in GENERIC_EMAIL_PREFIXES


def normalize_linkedin_person(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not re.fullmatch(r"([\w-]+\.)*linkedin\.com", host):
        return ""
    path = parsed.path.strip("/").rstrip("/")
    if not path:
        return ""
    lower_path = path.lower()
    # Reject company/school/showcase pages for person identity matching
    if not lower_path.startswith(("in/", "pub/")):
        return ""
    return f"https://www.linkedin.com/{path.lower()}"


def normalize_domain(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        host = urlsplit(raw if "://" in raw else "//" + raw).hostname or ""
    except ValueError:
        return ""
    host = host.lower().removeprefix("www.")
    if "." not in host or not re.fullmatch(r"[\w.-]+", host):
        return ""
    return host


def normalize_phone_key(phone: str, country_code: str = "") -> str:
    """Return a canonical digit-based comparison key for phone deduplication."""
    raw = str(phone or "").strip()
    if not raw:
        return ""
    # Strip formula escape if any and extensions
    raw = re.sub(r"\s*(?:ext\.?|poste|x)\s*\d+$", "", raw, flags=re.IGNORECASE)
    digits = re.sub(r"\D", "", raw)
    if not digits or len(digits) < 6:
        return ""
    cc = str(country_code or "").strip().upper()
    if digits.startswith("00"):
        digits = digits[2:]
    if cc == "MA":
        m = re.fullmatch(r"(?:2120?|0)([5-7]\d{8})", digits)
        if m:
            return "212" + m.group(1)
    if cc == "FR":
        m = re.fullmatch(r"(?:330?|0)([1-9]\d{8})", digits)
        if m:
            return "33" + m.group(1)
    return digits


def _truthy_flag(value: Any) -> bool:
    return _fold(str(value or "")) in ("yes", "oui", "1", "true", "vrai")


def _normalize_email_quality(raw_quality: str) -> str:
    q = _fold(raw_quality)
    if q in ("verified", "verifie", "valid", "valide", "deliverable"):
        return "verified"
    if q in ("extrapolated", "estimated", "estime", "guess", "guessed", "unverified", "non verifie"):
        return "extrapolated"
    if q in ("risky", "risque", "catch all", "catch-all", "accept all"):
        return "risky"
    if q in ("invalid", "invalide", "bounced", "rebond", "undeliverable"):
        return "invalid"
    return str(raw_quality or "").strip()[:64]


def _email_quality_to_status(quality: str) -> str:
    q = _fold(quality)
    if q == "verified":
        return "verified"
    if q == "risky":
        return "risky"
    if q == "invalid":
        return "invalid"
    if q in ("extrapolated", "guess", "guessed", "unverified"):
        return "guess"
    return ""


def _decode_file_payload(spec: dict[str, Any]) -> tuple[str, bytes, str]:
    file_name = Path(str(spec.get("file_name") or "").strip()).name
    if not file_name or len(file_name) > 255:
        raise ValueError("Nom de fichier invalide.")
    b64 = spec.get("content_base64")
    if isinstance(b64, str) and b64.strip():
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception as exc:
            raise ValueError("Contenu de fichier invalide.") from exc
    elif isinstance(spec.get("text"), str):
        enc = str(spec.get("encoding") or "utf-8").strip().lower()
        if enc not in ("utf-8", "utf-8-sig", "windows-1252", "cp1252", "latin-1"):
            enc = "utf-8"
        raw = spec["text"].encode(enc, errors="strict")
    else:
        raise ValueError("Contenu de fichier manquant.")
    if not raw:
        raise ValueError("Le fichier est vide.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"Fichier trop volumineux ({len(raw) / (1024 * 1024):.1f} Mo, maximum {MAX_UPLOAD_BYTES // (1024 * 1024)} Mo)."
        )
    raw_sha = hashlib.sha256(raw).hexdigest()
    return file_name, raw, raw_sha


def compute_file_content_fingerprint(
    headers: list[str], all_rows: list[tuple[int, dict[str, str]]]
) -> str:
    """Order-independent fingerprint across row permutations; preserves row repetitions and column set."""
    sorted_headers = sorted(str(h) for h in headers)
    canonical_rows = [
        json.dumps([str(rec.get(h, "")).strip() for h in sorted_headers], ensure_ascii=False)
        for _, rec in all_rows
    ]
    canonical_rows.sort()
    payload = json.dumps(
        {"headers": sorted_headers, "rows": canonical_rows},
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _preset_label_fr(preset: str) -> str:
    return {
        "apollo": "Apollo",
        "snov": "Snov.io",
        "explee": "Explee",
        "generic": "CSV générique",
    }.get(preset, "CSV générique")


def _build_record_from_row(
    parsed: ParsedImportFile,
    mapping: dict[str, str],
    row_num: int,
    raw_rec: dict[str, str],
    *,
    file_name: str,
    file_fp: str,
    file_preset: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, Any]]]:
    """Convert one parsed row into a normalized batch record, optional rejection, and intra-row conflicts."""
    extracted: dict[str, str] = {}
    col_for_target: dict[str, str] = {}
    custom_fields: dict[str, str] = {}

    for col_name, target in mapping.items():
        if not target or target == "ignore" or target not in VALID_TARGET_KEYS:
            continue
        cleaned = sanitize_imported_cell(raw_rec.get(col_name, ""), field_hint=target)
        if not cleaned:
            continue
        if target == "custom_private":
            custom_fields[col_name] = cleaned
        else:
            extracted[target] = cleaned
            col_for_target[target] = col_name

    # Combine person name cleanly
    full_name = _clean_text(extracted.get("full_name", ""))
    first_name = _clean_text(extracted.get("first_name", ""))
    last_name = _clean_text(extracted.get("last_name", ""))
    if not full_name and (first_name or last_name):
        full_name = " ".join(p for p in (first_name, last_name) if p)
    elif full_name and not first_name and not last_name:
        parts = full_name.split(None, 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ""

    company_name = _clean_text(extracted.get("company_name", ""))
    raw_domain = extracted.get("domain", "") or extracted.get("website", "")
    domain = normalize_domain(raw_domain)
    work_country = directory.country(_clean_text(extracted.get("work_country", ""))) if extracted.get("work_country") else ""
    hq_country = directory.country(_clean_text(extracted.get("hq_country", ""))) if extracted.get("hq_country") else ""
    work_city = _clean_text(extracted.get("work_city", ""))
    company_city = _clean_text(extracted.get("company_city", ""))
    if work_country == "MA":
        work_city = directory.MA_CITIES.get(_fold(work_city), work_city)
    if hq_country == "MA":
        company_city = directory.MA_CITIES.get(_fold(company_city), company_city)

    email = _norm_email(extracted.get("email", ""))
    if email and not EMAIL_RE.fullmatch(email):
        return None, {
            "file_name": file_name,
            "row_number": row_num,
            "reason": f"Adresse e-mail invalide ({email[:60]})",
            "preview": full_name or company_name or email[:60],
        }, []

    artificial_reason = _is_artificial_row(full_name=full_name, company_name=company_name, email=email)
    if artificial_reason:
        return None, {
            "file_name": file_name,
            "row_number": row_num,
            "reason": artificial_reason,
            "preview": full_name or company_name or email[:60],
        }, []

    linkedin = normalize_linkedin_person(extracted.get("linkedin", ""))
    raw_linkedin = extracted.get("linkedin", "")

    # Separate switchboard resolution: Company Phone vs Corporate Phone
    comp_phone = extracted.get("company_phone", "").strip()
    corp_phone = extracted.get("corporate_phone", "").strip()
    alt_company_phone = ""
    intra_conflicts: list[dict[str, Any]] = []
    phone_cc = hq_country or work_country

    if comp_phone and corp_phone:
        k_comp = normalize_phone_key(comp_phone, phone_cc)
        k_corp = normalize_phone_key(corp_phone, phone_cc)
        if k_comp and k_corp and k_comp == k_corp:
            # Identical switchboard -> keep one cleanly without any manual arbitration!
            final_company_phone = comp_phone
        else:
            final_company_phone = comp_phone
            alt_company_phone = corp_phone
            intra_conflicts.append(
                {
                    "kind": "phone_conflict",
                    "field": "company_phone",
                    "label": "Deux standards différents sur la même fiche",
                    "value_a": comp_phone,
                    "source_a": f"{file_name} · L{row_num} ({col_for_target.get('company_phone', 'Company Phone')})",
                    "value_b": corp_phone,
                    "source_b": f"{file_name} · L{row_num} ({col_for_target.get('corporate_phone', 'Corporate Phone')})",
                }
            )
    else:
        final_company_phone = comp_phone or corp_phone

    direct_phone = extracted.get("phone", "").strip()
    mobile_phone = extracted.get("mobile_phone", "").strip()

    if not (full_name or company_name or email or linkedin):
        return None, {
            "file_name": file_name,
            "row_number": row_num,
            "reason": "Ligne sans nom, entreprise, e-mail ni profil LinkedIn exploitable.",
            "preview": "Ligne vide ou incomplète",
        }, []

    is_person = bool(full_name or email or linkedin)
    source_contact_id = extracted.get("source_contact_id", "").strip()
    email_quality = _normalize_email_quality(extracted.get("email_status", "")) if email else ""
    email_checked = extracted.get("email_verified_at", "").strip() if email else ""

    rec = {
        "is_person": is_person,
        "name": full_name,
        "first_name": first_name,
        "last_name": last_name,
        "title": _clean_text(extracted.get("title", "")),
        "company": company_name,
        "domain": domain,
        "website": extracted.get("website", "").strip(),
        "size": extracted.get("company_size", "").strip(),
        "industry": _clean_text(extracted.get("industry", "")),
        "country": work_country or hq_country,
        "city": work_city,
        "company_country": hq_country,
        "company_city": company_city,
        "address": extracted.get("address", "").strip(),
        "registry_scheme": extracted.get("registry_scheme", "").strip().upper(),
        "registry_id": extracted.get("registry_id", "").strip(),
        "email": email,
        "email_generic": is_generic_email(email) if email else False,
        "email_quality": email_quality,
        "email_checked": email_checked,
        "linkedin": linkedin,
        "raw_linkedin": raw_linkedin,
        "phone": direct_phone,
        "mobile_phone": mobile_phone,
        "company_phone": final_company_phone,
        "alt_company_phone": alt_company_phone,
        "notes": extracted.get("notes", "").strip(),
        "source_contact_id": source_contact_id,
        "source_account_id": extracted.get("source_account_id", "").strip(),
        "source_preset": file_preset,
        "source_file": file_name,
        "source_file_fp": file_fp,
        "source_row": row_num,
        "observed": extracted.get("observed_at", "").strip(),
        "unsubscribed": "yes" if _truthy_flag(extracted.get("unsubscribed")) else "no",
        "bounced": "yes" if _truthy_flag(extracted.get("bounced")) else "no",
        "replied": "yes" if _truthy_flag(extracted.get("replied")) else "no",
        "no_call": "yes" if _truthy_flag(extracted.get("do_not_call")) else "no",
        "custom_fields": custom_fields,
        "provenance_list": [f"{file_name}:L{row_num}"],
    }
    return rec, None, intra_conflicts


def _reliable_keys(rec: dict[str, Any]) -> dict[str, str]:
    """Return ONLY reliable identity keys (never name alone, domain alone, switchboard, or generic email)."""
    keys: dict[str, str] = {}
    if rec["is_person"]:
        if rec["source_contact_id"]:
            keys["source_id"] = f"{rec['source_preset']}:{rec['source_contact_id']}"
        if rec["linkedin"]:
            keys["linkedin"] = rec["linkedin"]
        if rec["email"] and not rec["email_generic"]:
            keys["email"] = rec["email"]
    else:
        if rec["registry_id"]:
            keys["registry"] = f"{rec['registry_scheme'] or 'REG'}:{_fold(rec['registry_id'])}"
        if rec["domain"]:
            keys["domain"] = rec["domain"]
        if rec["company"]:
            keys["business"] = json.dumps(
                [_fold(rec["company"]), rec["country"] or rec["company_country"], _fold(rec["city"] or rec["company_city"])],
                ensure_ascii=False,
            )
    return keys


def _has_identity_conflict(existing: dict[str, Any], incoming: dict[str, Any]) -> tuple[bool, str]:
    if existing["is_person"] != incoming["is_person"]:
        return True, "Type de fiche incompatible (personne vs entreprise)"
    if not existing["is_person"]:
        return False, ""
    if existing["email"] and incoming["email"] and existing["email"] != incoming["email"]:
        return True, "Deux adresses e-mail individuelles différentes"
    if existing["linkedin"] and incoming["linkedin"] and existing["linkedin"] != incoming["linkedin"]:
        return True, "Deux profils LinkedIn différents"
    if (
        existing["name"] and incoming["name"]
        and _fold(existing["name"]) != _fold(incoming["name"])
        and not (existing["linkedin"] and existing["linkedin"] == incoming["linkedin"])
    ):
        return True, "Noms différents pour la même adresse e-mail"
    return False, ""


def _conflict_id(kind: str, anchor: str, field: str, val_a: str, val_b: str) -> str:
    pair = sorted([str(val_a), str(val_b)])
    digest = hashlib.sha256(f"{kind}|{anchor}|{field}|{pair[0]}|{pair[1]}".encode("utf-8")).hexdigest()[:16]
    return f"cnf-{digest}"


def _merge_records_into(
    base: dict[str, Any],
    inc: dict[str, Any],
    *,
    conflicts: list[dict[str, Any]],
    resolutions: dict[str, str],
) -> None:
    anchor = base.get("email") or base.get("linkedin") or base.get("source_contact_id") or base.get("company")
    cc = base.get("company_country") or base.get("country") or inc.get("country")
    for prov in inc.get("provenance_list") or []:
        if prov not in base["provenance_list"]:
            base["provenance_list"].append(prov)

    # Monotonic safety flags: never lose an opt-out, bounce, reply, or do-not-call
    for flag in ("unsubscribed", "bounced", "replied", "no_call"):
        if inc.get(flag) == "yes":
            base[flag] = "yes"

    # Phone conflicts (switchboard, direct phone, mobile phone)
    for field, label in (
        ("company_phone", "Deux standards différents"),
        ("phone", "Deux téléphones directs différents"),
        ("mobile_phone", "Deux numéros mobiles différents"),
    ):
        va = str(base.get(field) or "").strip()
        vb = str(inc.get(field) or "").strip()
        if not vb:
            continue
        if not va:
            base[field] = vb
            continue
        if normalize_phone_key(va, cc) != normalize_phone_key(vb, cc):
            cid = _conflict_id("phone_conflict", anchor, field, va, vb)
            choice = resolutions.get(cid, "")
            if choice == "keep_b":
                base[field] = vb
                if field == "company_phone":
                    base["alt_company_phone"] = ""
            elif choice == "keep_both":
                if field == "company_phone":
                    base["alt_company_phone"] = vb
            elif choice == "keep_a" or choice == "ignore":
                pass
            else:
                conflicts.append(
                    {
                        "conflict_id": cid,
                        "kind": "phone_conflict",
                        "field": field,
                        "label": label,
                        "record_label": base.get("name") or base.get("company") or anchor,
                        "value_a": va,
                        "source_a": base["provenance_list"][0] if base["provenance_list"] else base["source_file"],
                        "value_b": vb,
                        "source_b": inc["provenance_list"][0] if inc["provenance_list"] else inc["source_file"],
                        "resolved": False,
                        "choice": "",
                    }
                )
    if inc.get("alt_company_phone") and not base.get("alt_company_phone"):
        base["alt_company_phone"] = inc["alt_company_phone"]

    # Fill empty text fields deterministically (never erase non-empty value with empty)
    for key in (
        "name", "first_name", "last_name", "title", "company", "domain", "website",
        "size", "industry", "country", "city", "company_country", "company_city",
        "address", "registry_scheme", "registry_id", "linkedin", "source_contact_id",
        "source_account_id", "observed",
    ):
        if not base.get(key) and inc.get(key):
            base[key] = inc[key]

    if not base.get("email") and inc.get("email"):
        base["email"] = inc["email"]
        base["email_generic"] = inc["email_generic"]
        base["email_quality"] = inc["email_quality"]
        base["email_checked"] = inc["email_checked"]
    elif base.get("email") == inc.get("email") and not base.get("email_quality") and inc.get("email_quality"):
        base["email_quality"] = inc["email_quality"]
        base["email_checked"] = inc["email_checked"]

    if inc.get("notes"):
        if not base.get("notes"):
            base["notes"] = inc["notes"]
        elif inc["notes"] not in base["notes"]:
            base["notes"] = f"{base['notes']}\n{inc['notes']}"

    for ck, cv in (inc.get("custom_fields") or {}).items():
        base["custom_fields"].setdefault(ck, cv)


def _read_local_state_readonly(
    directory_path: Path, sellbird_db_path: Path | None
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], set[tuple[str, str]]]:
    """Strictly read-only snapshot of local `annuaire.sqlite3` and `sellbird.db`."""
    cards_by_email: dict[str, dict[str, Any]] = {}
    cards_by_profile: dict[str, dict[str, Any]] = {}
    cards_by_business: dict[str, dict[str, Any]] = {}
    prospects_by_email: dict[str, dict[str, Any]] = {}
    suppressions: set[tuple[str, str]] = set()

    if directory_path.is_file():
        with closing(sqlite3.connect(directory_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            has_cards = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'"
            ).fetchone()
            if has_cards:
                for row in db.execute("SELECT * FROM cards"):
                    rd = dict(row)
                    unpacked = directory.unpack(rd)
                    entry = {
                        "id": rd["id"],
                        "updated": rd["updated"],
                        "source": rd["source"],
                        "locked": set(json.loads(rd["locked"])),
                        "row": unpacked,
                    }
                    if rd.get("email"):
                        cards_by_email[_norm_email(rd["email"])] = entry
                    if rd.get("profile"):
                        cards_by_profile[str(rd["profile"]).casefold()] = entry
                    if rd.get("business"):
                        cards_by_business[str(rd["business"])] = entry

    if sellbird_db_path is not None and sellbird_db_path.is_file():
        with closing(sqlite3.connect(sellbird_db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            has_p = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospects'"
            ).fetchone()
            if has_p:
                for row in db.execute("SELECT id, email, status, email_status FROM prospects WHERE email != ''"):
                    prospects_by_email[_norm_email(row["email"])] = dict(row)
            has_s = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='suppressions'"
            ).fetchone()
            if has_s:
                for row in db.execute("SELECT kind, value FROM suppressions"):
                    suppressions.add((str(row["kind"]), str(row["value"]).lower()))

    return cards_by_email, cards_by_profile, cards_by_business, prospects_by_email, suppressions


def _is_suppressed_in_set(email: str, suppressions: set[tuple[str, str]]) -> bool:
    em = _norm_email(email)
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


def _compare_with_local(
    rec: dict[str, Any],
    *,
    cards_by_email: dict[str, dict[str, Any]],
    cards_by_profile: dict[str, dict[str, Any]],
    cards_by_business: dict[str, dict[str, Any]],
    prospects_by_email: dict[str, dict[str, Any]],
    suppressions: set[tuple[str, str]],
    dnc_entries: tuple[str, ...],
) -> tuple[str, list[str], bool, str, dict[str, Any] | None]:
    """Classify one distinct record against local state and compute campaign admissibility."""
    email = rec.get("email", "")
    profile = rec.get("linkedin", "").casefold()
    biz_key = None
    if not email and not profile and rec.get("company"):
        biz_key = json.dumps([_fold(rec["company"]), rec.get("country", ""), _fold(rec.get("city", ""))])

    matches = {}
    if email and not rec.get("email_generic") and email in cards_by_email:
        m = cards_by_email[email]
        matches[m["id"]] = m
    if profile and profile in cards_by_profile:
        m = cards_by_profile[profile]
        matches[m["id"]] = m
    if biz_key and biz_key in cards_by_business:
        m = cards_by_business[biz_key]
        matches[m["id"]] = m

    existing = next(iter(matches.values())) if len(matches) == 1 else None
    local_status = "new"
    enrich_fields: list[str] = []

    if len(matches) > 1:
        local_status = "conflict"
    elif existing is not None:
        old = existing["row"]
        locked = existing["locked"]
        if (
            (old.get("email") and email and _norm_email(old["email"]) != email)
            or (old.get("linkedin") and profile and old["linkedin"].casefold() != profile)
        ):
            local_status = "conflict"
        else:
            check_keys = (
                "name", "title", "company", "domain", "size", "country", "city",
                "industry", "phone", "mobile_phone", "company_phone", "company_country",
                "company_city", "notes", "linkedin", "email",
            )
            for k in check_keys:
                inc_val = str(rec.get(k) or "").strip()
                old_val = str(old.get(k) or "").strip()
                if not inc_val:
                    continue
                if k in locked:
                    continue
                if not old_val:
                    enrich_fields.append(k)
            for fk in ("unsubscribed", "bounced", "replied", "no_call"):
                if rec.get(fk) == "yes" and old.get(fk) != "yes":
                    enrich_fields.append(fk)
            local_status = "to_enrich" if enrich_fields else "unchanged"

    # Campaign admissibility check (read-only)
    admissible = True
    exclusion_reason = ""
    if not email:
        admissible, exclusion_reason = False, "Adresse e-mail absente"
    elif rec.get("unsubscribed") == "yes" or (existing and existing["row"].get("unsubscribed") == "yes"):
        admissible, exclusion_reason = False, "Opposition / désinscription enregistrée"
    elif rec.get("bounced") == "yes" or (existing and existing["row"].get("bounced") == "yes"):
        admissible, exclusion_reason = False, "Rebond e-mail enregistré"
    elif rec.get("replied") == "yes" or (existing and existing["row"].get("replied") == "yes"):
        admissible, exclusion_reason = False, "Contact ayant déjà répondu"
    elif _is_suppressed_in_set(email, suppressions):
        admissible, exclusion_reason = False, "Adresse présente dans la liste de suppression"
    elif do_not_contact_match(email, dnc_entries):
        admissible, exclusion_reason = False, "Adresse bloquée par la règle Ne pas contacter"
    elif email in prospects_by_email:
        ps = str(prospects_by_email[email].get("status") or "").lower()
        es = str(prospects_by_email[email].get("email_status") or "").lower()
        if ps == "opted_out":
            admissible, exclusion_reason = False, "Opposition enregistrée sur ce contact"
        elif ps == "bounced" or es == "invalid":
            admissible, exclusion_reason = False, "Adresse signalée en rebond ou invalide"
        elif ps in STOP_STATUSES:
            admissible, exclusion_reason = False, f"Contact déjà traité ({ps})"
    elif rec.get("email_generic"):
        admissible, exclusion_reason = False, "Adresse générique d’entreprise (exclue des campagnes individuelles)"
    elif _fold(rec.get("email_quality", "")) == "invalid":
        admissible, exclusion_reason = False, "Adresse signalée invalide par la source"

    return local_status, enrich_fields, admissible, exclusion_reason, existing


def _build_batch_plan(
    *,
    files: list[dict[str, Any]],
    directory_path: Path,
    sellbird_db_path: Path | None,
    config,
    destination: str,
    resolutions: dict[str, str] | None,
) -> dict[str, Any]:
    """Internal deterministic read-only planner shared by analyze and commit."""
    if not isinstance(files, list) or not files:
        raise ImportBatchError("Sélectionnez au moins un fichier à importer.", status_code=400, code="no_files")
    if len(files) > MAX_BATCH_FILES:
        raise ImportBatchError(
            f"Maximum {MAX_BATCH_FILES} fichiers par lot. Divisez votre sélection.",
            status_code=400,
            code="too_many_files",
        )
    res_map = {str(k): str(v) for k, v in (resolutions or {}).items()} if isinstance(resolutions, dict) else {}
    dest = _batch_destination(destination)

    total_bytes = 0
    total_rows_read = 0
    parsed_entries: list[dict[str, Any]] = []
    file_reports: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []

    for idx, spec in enumerate(files):
        if not isinstance(spec, dict):
            file_reports.append(
                {
                    "index": idx,
                    "file_name": f"fichier_{idx + 1}",
                    "status": "error",
                    "error": "Entrée de fichier invalide.",
                    "rows": 0,
                }
            )
            continue
        raw_name = Path(str(spec.get("file_name") or f"fichier_{idx + 1}")).name
        try:
            file_name, raw_bytes, raw_sha = _decode_file_payload(spec)
            total_bytes += len(raw_bytes)
            if total_bytes > MAX_BATCH_TOTAL_BYTES:
                raise ImportBatchError(
                    f"Taille totale du lot dépassée (maximum {MAX_BATCH_TOTAL_BYTES // (1024 * 1024)} Mo). Aucun fichier n’a été tronqué.",
                    status_code=413,
                    code="batch_too_large",
                )
            parsed = parse_import_file(
                file_name=file_name,
                raw_bytes=raw_bytes,
                sheet_name=str(spec.get("sheet_name") or "").strip() or None,
                delimiter=str(spec.get("delimiter") or "") or None,
                header_row=int(spec["header_row"]) if spec.get("header_row") else None,
            )
            total_rows_read += parsed.total_data_rows
            if total_rows_read > MAX_BATCH_TOTAL_ROWS:
                raise ImportBatchError(
                    f"Le lot dépasse {MAX_BATCH_TOTAL_ROWS} lignes au total. Divisez vos fichiers sans perte de données.",
                    status_code=400,
                    code="batch_too_many_rows",
                )
            custom_map = spec.get("mapping") if isinstance(spec.get("mapping"), dict) else None
            effective_mapping = {
                h: (str(custom_map.get(h, parsed.suggested_mapping.get(h, "ignore"))) if custom_map else parsed.suggested_mapping.get(h, "ignore"))
                for h in parsed.headers
            }
            content_fp = compute_file_content_fingerprint(parsed.headers, parsed.all_rows)
            parsed_entries.append(
                {
                    "index": idx,
                    "file_name": file_name,
                    "raw_sha256": raw_sha,
                    "size_bytes": len(raw_bytes),
                    "content_fp": content_fp,
                    "parsed": parsed,
                    "mapping": effective_mapping,
                }
            )
        except ImportBatchError:
            raise
        except Exception as exc:
            file_reports.append(
                {
                    "index": idx,
                    "file_name": raw_name,
                    "status": "error",
                    "error": str(exc),
                    "rows": 0,
                    "preset": "generic",
                    "preset_label": _preset_label_fr("generic"),
                    "headers": [],
                    "mapping": {},
                    "sample_records": [],
                }
            )

    # Sort deterministically by (content_fp, file_name) so file upload order NEVER changes results!
    parsed_entries.sort(key=lambda e: (e["content_fp"], e["file_name"].lower()))
    seen_fps: dict[str, str] = {}
    redundant_files_count = 0

    for entry in parsed_entries:
        fp = entry["content_fp"]
        parsed: ParsedImportFile = entry["parsed"]
        is_redundant = fp in seen_fps
        dup_of = seen_fps.get(fp, "")
        if not is_redundant:
            seen_fps[fp] = entry["file_name"]
        else:
            redundant_files_count += 1
        file_reports.append(
            {
                "index": entry["index"],
                "file_name": entry["file_name"],
                "file_format": parsed.file_format,
                "size_bytes": entry["size_bytes"],
                "raw_sha256": entry["raw_sha256"],
                "content_fingerprint": fp,
                "status": "redundant" if is_redundant else "ok",
                "duplicate_of": dup_of,
                "rows": parsed.total_data_rows,
                "column_count": len(parsed.headers),
                "delimiter": parsed.delimiter,
                "sheets": parsed.sheets,
                "selected_sheet": parsed.selected_sheet,
                "header_row": parsed.header_row,
                "preset": parsed.detected_preset,
                "preset_label": _preset_label_fr(parsed.detected_preset),
                "recommended_source_code": parsed.recommended_source_code,
                "headers": parsed.headers,
                "mapping": entry["mapping"],
                "sample_records": parsed.sample_records[:3],
                "error": "",
            }
        )

    # Extract & canonically sort rows across ALL valid files (including redundant files
    # so duplicate_occurrences accurately equals total_valid_rows - distinct_contacts).
    extracted_rows: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    valid_rows_count = 0

    for entry in parsed_entries:
        parsed: ParsedImportFile = entry["parsed"]
        rows_sorted = sorted(
            parsed.all_rows,
            key=lambda pair: json.dumps([pair[1].get(h, "") for h in sorted(parsed.headers)], ensure_ascii=False),
        )
        for row_num, raw_rec in rows_sorted:
            rec, rejected, intra = _build_record_from_row(
                parsed,
                entry["mapping"],
                row_num,
                raw_rec,
                file_name=entry["file_name"],
                file_fp=entry["content_fp"],
                file_preset=parsed.detected_preset,
            )
            if rejected is not None:
                rejected_rows.append(rejected)
                continue
            valid_rows_count += 1
            for ic in intra:
                anchor = rec.get("email") or rec.get("linkedin") or rec.get("company") or f"row-{row_num}"
                cid = _conflict_id(ic["kind"], anchor, ic["field"], ic["value_a"], ic["value_b"])
                choice = res_map.get(cid, "")
                if choice == "keep_b":
                    rec["company_phone"] = ic["value_b"]
                    rec["alt_company_phone"] = ""
                elif choice == "keep_both":
                    rec["alt_company_phone"] = ic["value_b"]
                elif choice == "keep_a":
                    rec["alt_company_phone"] = ""
                else:
                    conflicts.append(
                        {
                            "conflict_id": cid,
                            "kind": ic["kind"],
                            "field": ic["field"],
                            "label": ic["label"],
                            "record_label": rec.get("name") or rec.get("company") or anchor,
                            "value_a": ic["value_a"],
                            "source_a": ic["source_a"],
                            "value_b": ic["value_b"],
                            "source_b": ic["source_b"],
                            "resolved": False,
                            "choice": "",
                        }
                    )
            extracted_rows.append(rec)

    # Deduplicate canonically across all valid rows
    key_index: dict[tuple[str, str], int] = {}
    distinct: list[dict[str, Any]] = []
    skipped_conflicts: set[int] = set()

    for rec in extracted_rows:
        rkeys = _reliable_keys(rec)
        matched_idxs = sorted({key_index[(kt, kv)] for kt, kv in rkeys.items() if (kt, kv) in key_index})
        if not matched_idxs:
            new_idx = len(distinct)
            distinct.append(rec)
            for kt, kv in rkeys.items():
                key_index[(kt, kv)] = new_idx
            continue
        if len(matched_idxs) > 1:
            # Contradicting reliable keys bridging two different records -> identity conflict!
            a = distinct[matched_idxs[0]]
            b = distinct[matched_idxs[1]]
            cid = _conflict_id(
                "identity_conflict",
                rec.get("email") or rec.get("linkedin") or rec.get("name"),
                "identity",
                f"{a.get('name')} <{a.get('email') or a.get('linkedin')}>",
                f"{b.get('name')} <{b.get('email') or b.get('linkedin')}>",
            )
            choice = res_map.get(cid, "")
            if choice == "keep_a":
                continue
            if choice == "keep_b":
                skipped_conflicts.add(matched_idxs[0])
                continue
            if choice == "ignore":
                skipped_conflicts.add(matched_idxs[0])
                skipped_conflicts.add(matched_idxs[1])
                continue
            conflicts.append(
                {
                    "conflict_id": cid,
                    "kind": "identity_conflict",
                    "field": "identity",
                    "label": "Conflit d’identité entre deux fiches",
                    "record_label": rec.get("name") or rec.get("email") or rec.get("company"),
                    "value_a": f"{a.get('name')} | {a.get('email') or '—'} | {a.get('linkedin') or '—'}",
                    "source_a": ", ".join(a["provenance_list"][:2]),
                    "value_b": f"{b.get('name')} | {b.get('email') or '—'} | {b.get('linkedin') or '—'}",
                    "source_b": ", ".join(b["provenance_list"][:2]),
                    "resolved": False,
                    "choice": "",
                }
            )
            skipped_conflicts.add(matched_idxs[0])
            skipped_conflicts.add(matched_idxs[1])
            continue

        target_idx = matched_idxs[0]
        target = distinct[target_idx]
        conflict_hit, reason = _has_identity_conflict(target, rec)
        if conflict_hit:
            cid = _conflict_id(
                "identity_conflict",
                target.get("email") or target.get("linkedin") or target.get("source_contact_id"),
                "identity",
                f"{target.get('name')} | {target.get('email') or target.get('linkedin')}",
                f"{rec.get('name')} | {rec.get('email') or rec.get('linkedin')}",
            )
            choice = res_map.get(cid, "")
            if choice == "keep_a":
                continue
            if choice == "keep_b":
                distinct[target_idx] = rec
                for kt, kv in rkeys.items():
                    key_index[(kt, kv)] = target_idx
                continue
            if choice == "ignore":
                skipped_conflicts.add(target_idx)
                continue
            conflicts.append(
                {
                    "conflict_id": cid,
                    "kind": "identity_conflict",
                    "field": "identity",
                    "label": reason,
                    "record_label": target.get("name") or target.get("email") or target.get("company"),
                    "value_a": f"{target.get('name')} | {target.get('email') or '—'} | {target.get('linkedin') or '—'}",
                    "source_a": ", ".join(target["provenance_list"][:2]),
                    "value_b": f"{rec.get('name')} | {rec.get('email') or '—'} | {rec.get('linkedin') or '—'}",
                    "source_b": ", ".join(rec["provenance_list"][:2]),
                    "resolved": False,
                    "choice": "",
                }
            )
            skipped_conflicts.add(target_idx)
            continue

        _merge_records_into(target, rec, conflicts=conflicts, resolutions=res_map)
        for kt, kv in rkeys.items():
            key_index[(kt, kv)] = target_idx

    # Deduplicate conflict items deterministically
    unique_conflicts: dict[str, dict[str, Any]] = {}
    for c in conflicts:
        unique_conflicts.setdefault(c["conflict_id"], c)
    conflict_list = [unique_conflicts[k] for k in sorted(unique_conflicts)]

    # Read-only comparison against local DBs
    cards_e, cards_p, cards_b, pros_e, supps = _read_local_state_readonly(directory_path, sellbird_db_path)
    dnc_entries = live_do_not_contact(config) if config is not None else ()

    local_counts = Counter()
    campaign_admissible_contacts: list[dict[str, Any]] = []
    campaign_excluded_items: list[dict[str, Any]] = []
    classified_records: list[dict[str, Any]] = []

    distinct_emails = {r["email"] for r in distinct if r.get("email")}
    switchboards_preserved = sum(1 for r in distinct if r.get("company_phone"))
    duplicate_occurrences = max(0, valid_rows_count - len(distinct))

    for idx, rec in enumerate(distinct):
        if idx in skipped_conflicts:
            local_status = "conflict"
            enrich_fields: list[str] = []
            admissible = False
            excl_reason = "Conflit d’identité en attente d’arbitrage"
            existing = None
        else:
            local_status, enrich_fields, admissible, excl_reason, existing = _compare_with_local(
                rec,
                cards_by_email=cards_e,
                cards_by_profile=cards_p,
                cards_by_business=cards_b,
                prospects_by_email=pros_e,
                suppressions=supps,
                dnc_entries=dnc_entries,
            )
        local_counts[local_status] += 1
        classified_records.append(
            {
                "record": rec,
                "local_status": local_status,
                "enrich_fields": enrich_fields,
                "existing": existing,
                "campaign_admissible": admissible,
                "campaign_exclusion_reason": excl_reason,
            }
        )
        if admissible:
            em_status = _email_quality_to_status(rec.get("email_quality", ""))
            campaign_admissible_contacts.append(
                {
                    "email": rec["email"],
                    "first_name": rec["first_name"],
                    "last_name": rec["last_name"],
                    "full_name": rec["name"],
                    "company": rec["company"],
                    "title": rec["title"],
                    "email_status": em_status,
                    "email_verified": em_status == "verified",
                }
            )
        else:
            campaign_excluded_items.append(
                {
                    "label": rec.get("name") or rec.get("company") or rec.get("email") or "Contact",
                    "email": rec.get("email") or "",
                    "reason": excl_reason,
                }
            )

    file_reports.sort(key=lambda f: f["index"])
    hash_payload = {
        "destination": dest,
        "files": [
            {"fp": e["content_fp"], "name": e["file_name"], "map": e["mapping"]}
            for e in parsed_entries
        ],
        "resolutions": sorted(res_map.items()),
        "local_counts": dict(sorted(local_counts.items())),
        "distinct_emails": sorted(distinct_emails),
        "conflicts": [c["conflict_id"] for c in conflict_list],
    }
    if dest == "community":
        hash_payload["community_rows"] = build_community_rows(classified_records)
    batch_hash = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    preview_rows = [
        {
            "name": c["record"]["name"],
            "company": c["record"]["company"],
            "title": c["record"]["title"],
            "email": c["record"]["email"],
            "email_generic": c["record"]["email_generic"],
            "email_quality": c["record"]["email_quality"],
            "phone": c["record"]["phone"],
            "mobile_phone": c["record"]["mobile_phone"],
            "company_phone": c["record"]["company_phone"],
            "alt_company_phone": c["record"]["alt_company_phone"],
            "country": c["record"]["country"],
            "city": c["record"]["city"],
            "local_status": c["local_status"],
            "enrich_fields": c["enrich_fields"],
            "campaign_admissible": c["campaign_admissible"],
            "campaign_exclusion_reason": c["campaign_exclusion_reason"],
            "provenance": c["record"]["provenance_list"][:3],
        }
        for c in classified_records[:60]
    ]

    return {
        "batch_hash": batch_hash,
        "destination": dest,
        "summary": {
            "files_count": len(file_reports),
            "valid_files_count": len(parsed_entries),
            "error_files_count": sum(1 for f in file_reports if f["status"] == "error"),
            "redundant_files_count": redundant_files_count,
            "total_rows": total_rows_read,
            "valid_rows": valid_rows_count,
            "rejected_rows_count": len(rejected_rows),
            "duplicate_occurrences": duplicate_occurrences,
            "distinct_contacts": len(distinct),
            "distinct_emails": len(distinct_emails),
            "switchboards_preserved": switchboards_preserved,
            "conflicts_count": len(conflict_list),
            "new_count": local_counts["new"],
            "to_enrich_count": local_counts["to_enrich"],
            "unchanged_count": local_counts["unchanged"],
            "local_conflict_count": local_counts["conflict"],
            "campaign_admissible_count": len(campaign_admissible_contacts),
            "campaign_excluded_count": len(campaign_excluded_items),
        },
        "files": file_reports,
        "conflicts": conflict_list,
        "rejected_rows": rejected_rows[:40],
        "campaign_excluded": campaign_excluded_items[:40],
        "preview_contacts": preview_rows,
        "target_fields": [{"key": k, "label": lbl, "scope": sc} for k, lbl, sc in TARGET_FIELDS],
        "local_comparison": {
            "scope": "local",
            "label": "Comparaison locale (ce PC)",
            "new": local_counts["new"],
            "to_enrich": local_counts["to_enrich"],
            "unchanged": local_counts["unchanged"],
            "conflict": local_counts["conflict"],
        },
        "server_comparison": {
            "available": False,
            "status": "not_requested",
            "scope": "none",
            "label": "Comparaison Lodége indisponible",
        },
        # Internal planner artifacts (stripped before JSON response!)
        "_classified": classified_records,
        "_parsed_entries": parsed_entries,
        "_campaign_contacts": campaign_admissible_contacts,
    }


def analyze_import_batch(
    *,
    files: list[dict[str, Any]],
    directory_path: Path,
    sellbird_db_path: Path | None,
    config,
    destination: str = "private",
    resolutions: dict[str, str] | None = None,
    owner_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only batch analysis — zero DB writes, zero DB creation, zero network calls."""
    plan = _build_batch_plan(
        files=files,
        directory_path=directory_path,
        sellbird_db_path=sellbird_db_path,
        config=config,
        destination=destination,
        resolutions=resolutions,
    )
    if owner_context and owner_context.get("authenticated") and owner_context.get("team_id"):
        plan["server_comparison"] = {
            "available": True,
            "status": "ready",
            "scope": "team",
            "label": "Comparaison disponible · aucune écriture sur le serveur",
        }
    if plan["destination"] == "community":
        plan["community_count"] = len(build_community_rows(plan["_classified"]))
    plan.pop("_classified", None)
    plan.pop("_parsed_entries", None)
    plan.pop("_campaign_contacts", None)
    return plan


COMMUNITY_SOURCE = "user_import_lodege_pro_v1"


def _batch_destination(value: str) -> str:
    dest = str(value or "private").strip().lower()
    if dest not in ("private", "shared", "community"):
        raise ImportBatchError("Destination inconnue.", status_code=400, code="invalid_destination")
    return dest


def build_community_rows(classified: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only fields supplied by this import, never a copy of the local address book."""
    def country(value):
        code = directory.country(str(value or "").strip())
        code = {"UNITED STATES": "US", "INDIA": "IN", "INDONESIA": "ID", "USA": "US"}.get(code, code)
        return code if re.fullmatch("[A-Z]{2}", code) else ""

    rows = []
    for i, item in enumerate(classified, 1):
        rec = item["record"]
        if item["local_status"] in ("conflict", "rejected") or not item["campaign_admissible"]:
            continue
        domain = normalize_domain(rec.get("domain") or rec.get("website"))
        email = _norm_email(rec.get("email"))
        if email and not EMAIL_RE.fullmatch(email):
            email = ""
        host = email.rpartition("@")[2] if email else ""
        bad_host = (
            not host
            or host in _FREEMAIL_DOMAINS
            or host in _DISPOSABLE_EMAIL_DOMAINS
            or is_generic_email(email)
        )
        if bad_host:
            email = ""
        elif domain:
            if not (host == domain or host.endswith("." + domain)):
                email = ""
        elif rec.get("company"):
            # Derive corporate domain strictly from valid business email when no explicit domain/website was supplied.
            domain = host
        else:
            email = ""
        if _is_artificial_row(full_name=str(rec.get("name") or ""), company_name=str(rec.get("company") or ""), email=email):
            continue
        linkedin = normalize_linkedin_person(rec.get("linkedin"))
        if not (email or linkedin) or not rec.get("name") or not (rec.get("company") or domain):
            continue
        row = {
            "row_number": i,
            "company_name": rec.get("company"),
            "domain": domain,
            "industry": rec.get("industry"),
            "work_country": country(rec.get("country")),
            "work_city": rec.get("city"),
            "hq_country": country(rec.get("company_country")),
            "full_name": rec["name"],
            "title": rec.get("title"),
            "email": email,
            "linkedin": linkedin,
        }
        rows.append({k: v for k, v in row.items() if k in COMMUNITY_SAFE_FIELDS and v})
    return rows


def build_shared_preview_rows(classified: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip ALL private data (notes, direct/mobile phones, flags, raw files) for shared catalog endpoints."""
    rows: list[dict[str, Any]] = []
    for idx, item in enumerate(classified, start=1):
        rec = item["record"]
        if item["local_status"] == "conflict":
            continue
        candidate = {
            "row_number": idx,
            "company_name": rec.get("company", ""),
            "domain": rec.get("domain", ""),
            "website": rec.get("website", ""),
            "hq_country": rec.get("company_country", ""),
            "registry_scheme": rec.get("registry_scheme", ""),
            "registry_id": rec.get("registry_id", ""),
            "industry": rec.get("industry", ""),
            "work_country": rec.get("country", ""),
            "work_city": rec.get("city", ""),
            "address": rec.get("address", ""),
            "company_phone": rec.get("company_phone", ""),
            "full_name": rec.get("name", ""),
            "first_name": rec.get("first_name", ""),
            "last_name": rec.get("last_name", ""),
            "title": rec.get("title", ""),
            "email": "" if rec.get("email_generic") else rec.get("email", ""),
            "linkedin": rec.get("linkedin", ""),
        }
        cleaned = {k: v for k, v in candidate.items() if k in SHARED_SAFE_FIELDS and v not in ("", None)}
        cleaned["row_number"] = idx
        rows.append(cleaned)
    return rows


def _save_batch_record_on_db(db, item: dict[str, Any]) -> str:
    """Apply one deduplicated batch record strictly inside an open `directory` write transaction."""
    rec = item["record"]
    status = item["local_status"]
    if status == "conflict":
        return "conflict"

    # Build directory-compatible values without erasing existing fields or fabricating verification
    dir_vals = {
        "name": rec.get("name", ""),
        "title": rec.get("title", ""),
        "company": rec.get("company", ""),
        "domain": rec.get("domain", ""),
        "size": rec.get("size", ""),
        "country": rec.get("country", ""),
        "city": rec.get("city", ""),
        "industry": rec.get("industry", ""),
        "email": rec.get("email", ""),
        "phone": rec.get("phone", ""),
        "linkedin": rec.get("linkedin", ""),
        "notes": rec.get("notes", ""),
        "company_city": rec.get("company_city", ""),
        "company_country": rec.get("company_country", ""),
        "company_phone": rec.get("company_phone", ""),
        "unsubscribed": rec.get("unsubscribed", "no"),
        "bounced": rec.get("bounced", "no"),
        "replied": rec.get("replied", "no"),
        "no_call": rec.get("no_call", "no"),
        "email_quality": rec.get("email_quality", ""),
        "email_checked": rec.get("email_checked", ""),
        "observed": rec.get("observed", ""),
    }
    try:
        normalized = directory.normalize(dir_vals)
    except ValueError:
        return "rejected"

    # Preserve extra Mission 18 fields in JSON payload without breaking legacy readers
    for extra_key in ("mobile_phone", "alt_company_phone", "source_contact_id"):
        if rec.get(extra_key):
            normalized[extra_key] = rec[extra_key]

    # NEVER merge two distinct people on a shared generic inbox (info@, contact@, etc.) via cards_email UNIQUE index.
    is_generic_person = bool(rec.get("is_person") and rec.get("email_generic") and normalized.get("linkedin"))
    if is_generic_person:
        normalized["email_generic"] = True

    def _write_card_preserving_generic(target_existing, payload_row, locked_set, source_name):
        if is_generic_person:
            # Keep display email inside JSON payload & keywords, leave unique cards.email index NULL
            saved_email = payload_row["email"]
            tmp_row = {**payload_row, "email": ""}
            directory.write_card(db, target_existing, tmp_row, locked_set, source_name)
            row_id = target_existing["id"] if target_existing is not None else db.execute("SELECT last_insert_rowid()").fetchone()[0]
            payload_row_full = {**tmp_row, "email": saved_email, "email_generic": True}
            kw = _fold(" ".join(str(payload_row_full.get(k, "")) for k in directory.EDIT))
            db.execute(
                "UPDATE cards SET payload = ?, keywords = ? WHERE id = ?",
                (json.dumps(payload_row_full, ensure_ascii=False), kw, row_id),
            )
        else:
            directory.write_card(db, target_existing, payload_row, locked_set, source_name)

    existing = item.get("existing")
    if existing is None:
        # Re-check inside write lock for concurrent safety
        ids = (None, normalized["linkedin"].casefold() or None, None) if is_generic_person else directory.identity(normalized)
        hits = db.execute(
            "SELECT * FROM cards WHERE email=? OR profile=? OR business=?", ids
        ).fetchall()
        if len(hits) > 1:
            return "conflict"
        if len(hits) == 1:
            ex_row = hits[0]
            old = directory.unpack(ex_row)
            locked = set(json.loads(ex_row["locked"]))
            existing_id = ex_row
        else:
            _write_card_preserving_generic(None, normalized, set(), rec.get("source_file") or "Import lot")
            return "added"
    else:
        ex_row = db.execute("SELECT * FROM cards WHERE id=?", (existing["id"],)).fetchone()
        if ex_row is None:
            _write_card_preserving_generic(None, normalized, set(), rec.get("source_file") or "Import lot")
            return "added"
        old = directory.unpack(ex_row)
        locked = set(json.loads(ex_row["locked"]))
        existing_id = ex_row

    merged = dict(old)
    for k, val in normalized.items():
        if not val or k in locked:
            continue
        if k in directory.FLAGS:
            if val == "yes":
                merged[k] = "yes"
        elif k in ("email_quality", "email_checked"):
            if not old.get(k):
                merged[k] = val
        elif not old.get(k):
            merged[k] = val

    if merged == old:
        return "unchanged"
    _write_card_preserving_generic(existing_id, merged, locked, ex_row["source"])
    return "updated"


def commit_import_batch_sync(
    *,
    files: list[dict[str, Any]],
    directory_path: Path,
    sellbird_db_path: Path | None,
    config,
    destination: str = "private",
    confirmed: bool,
    expected_batch_hash: str,
    idempotency_key: str,
    resolutions: dict[str, str] | None = None,
    owner_context: dict[str, Any] | None = None,
    shared_client=None,
    expected_team_id: str | None = None,
    expected_user_id: str | None = None,
    context_epoch: int | None = None,
    list_name: str | None = None,
    duplicate_strategy: str = "fill_empty",
) -> dict[str, Any]:
    """Atomically commit a validated multi-file batch locally (and optionally to shared catalog)."""
    if confirmed is not True:
        raise ImportBatchError(
            "La confirmation explicite du lot est obligatoire avant toute écriture.",
            status_code=400,
            code="confirmation_required",
        )
    idem = str(idempotency_key or "").strip()
    if not idem:
        raise ImportBatchError("Clé d’opération manquante.", status_code=400, code="idempotency_key_required")

    dest = _batch_destination(destination)
    has_explicit_member_binding = bool(expected_user_id or expected_team_id)
    is_visitor_community = (
        dest == "community"
        and not has_explicit_member_binding
        and not (owner_context and owner_context.get("authenticated"))
    )
    if dest == "community" and not is_visitor_community:
        if not (expected_user_id and expected_team_id and context_epoch is not None):
            raise ImportBatchError("Reconnectez-vous avant l’import.", status_code=409, code="catalog_context_changed")
    if (dest == "shared") or (dest == "community" and not is_visitor_community) or has_explicit_member_binding:
        if (
            not owner_context
            or not owner_context.get("authenticated")
            or (expected_user_id and str(owner_context.get("user_id") or "") != str(expected_user_id))
            or (expected_team_id and str(owner_context.get("team_id") or "") != str(expected_team_id))
        ):
            raise ImportBatchError(
                "Le compte ou l’équipe active a changé depuis l’aperçu. Relancez l’analyse avant de confirmer.",
                status_code=409,
                code="catalog_context_changed",
            )
        if context_epoch is not None and shared_client is not None:
            if int(shared_client.context_epoch) != int(context_epoch):
                raise ImportBatchError(
                    "La session a changé depuis l’aperçu. Relancez l’analyse avant de confirmer.",
                    status_code=409,
                    code="catalog_context_changed",
                )

    batch_key = f"batch:{idem}"
    if dest == "community":
        batch_key = (
            f"batch:community:visitor:{idem}"
            if is_visitor_community
            else f"batch:community:{expected_team_id}:{expected_user_id}:{idem}"
        )

    # 1. Fast replay check (handles lost network response & restart cleanly without stale-hash errors!)
    if directory_path.is_file():
        with closing(sqlite3.connect(directory_path.resolve().as_uri() + "?mode=ro", uri=True)) as rdb:
            has_imp = rdb.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='imports'"
            ).fetchone()
            if has_imp:
                prev = rdb.execute("SELECT report FROM imports WHERE digest=?", (batch_key,)).fetchone()
                if prev:
                    saved = json.loads(prev[0])
                    return {**saved, "replayed": True}

    plan = _build_batch_plan(
        files=files,
        directory_path=directory_path,
        sellbird_db_path=sellbird_db_path,
        config=config,
        destination=dest,
        resolutions=resolutions,
    )
    if not expected_batch_hash or expected_batch_hash != plan["batch_hash"]:
        raise ImportBatchError(
            "Le lot ou les données locales ont changé depuis le dernier aperçu. Vérifiez le résumé mis à jour avant de confirmer.",
            status_code=409,
            code="batch_preview_stale",
            details={"batch_hash": plan["batch_hash"], "summary": plan["summary"]},
        )

    # 2. Legacy explicit 'shared' team-workspace commit (kept strictly synchronous as before)
    shared_result: dict[str, Any] | None = None
    if dest == "shared":
        if shared_client is None:
            raise ImportBatchError(
                "Le catalogue partagé n’est pas disponible actuellement.",
                status_code=503,
                code="shared_catalog_unavailable",
            )
        shared_rows = build_shared_preview_rows(plan["_classified"])
        if shared_rows:
            shared_payload = {
                "file_name": f"lot-{plan['summary']['valid_files_count']}-fichiers.csv",
                "file_format": "csv",
                "source_code": "user_import_generic",
                "destination_kind": "mixed",
                "duplicate_strategy": duplicate_strategy if duplicate_strategy in ("fill_empty", "skip_duplicates", "propose_newer") else "fill_empty",
                "list_name": (list_name or "").strip() or None,
                "confirmed": True,
                "rows": shared_rows,
            }
            shared_result = shared_client.commit_import(
                shared_payload,
                idempotency_key=f"{idem}:shared",
                expected_team_id=expected_team_id or owner_context.get("team_id"),
            )

    # 3. Single atomic SQLite transaction: local contacts + idempotency record + persistent sync queue (for community)
    community_rows = build_community_rows(plan["_classified"]) if dest == "community" else []
    sync_state = "idle"
    sync_summary: dict[str, int] = {}
    counts = Counter()
    with directory.connect(directory_path, write=True) as db:
        prev = db.execute("SELECT report FROM imports WHERE digest=?", (batch_key,)).fetchone()
        if prev:
            saved = json.loads(prev[0])
            return {**saved, "replayed": True}

        for item in plan["_classified"]:
            outcome = _save_batch_record_on_db(db, item)
            counts[outcome] += 1
        corrected = directory.repair(db)

        queued_ops: list[str] = []
        if dest == "community" and community_rows:
            from sellbird.community_sync import enqueue_community_chunks_on_db

            queued_ops = enqueue_community_chunks_on_db(
                db,
                batch_id=idem,
                rows=community_rows,
                scope_kind="visitor" if is_visitor_community else "member",
                owner_user_id="" if is_visitor_community else str(expected_user_id or ""),
                owner_team_id="" if is_visitor_community else str(expected_team_id or ""),
                service_url=str(getattr(shared_client, "service_url", "") or "") if shared_client is not None else "",
                source_code=COMMUNITY_SOURCE,
                chunk_size=10,
            )
            sync_state = "pending"

        now_iso = directory.timestamp()
        report = {
            "success": True,
            "destination": dest,
            "sync_scope": ("visitor" if is_visitor_community else "member") if dest == "community" else "local",
            "sync_state": sync_state,
            "sync_summary": {
                "pending_chunks": len(queued_ops),
                "pending_rows": len(community_rows) if queued_ops else 0,
                "synced_rows": 0,
                "needs_correction_rows": 0,
            },
            "batch_hash": plan["batch_hash"],
            "idempotency_key": idem,
            "replayed": False,
            "summary": plan["summary"],
            "community_count": len(community_rows) if dest == "community" else 0,
            "local_result": {
                "added": counts["added"],
                "updated": counts["updated"],
                "unchanged": counts["unchanged"],
                "conflicts": counts["conflict"],
                "rejected": counts["rejected"],
                "corrected": corrected,
            },
            "shared_result": shared_result,
            "campaign_contacts": plan["_campaign_contacts"],
            "campaign_excluded": plan["campaign_excluded"],
            "conflicts": plan["conflicts"],
            "committed_at": now_iso,
        }
        db.execute(
            "INSERT INTO imports (digest, source, imported, report) VALUES (?, ?, ?, ?)",
            (batch_key, f"Lot ({plan['summary']['valid_files_count']} fichiers)", now_iso, json.dumps(report, ensure_ascii=False)),
        )
        for entry in plan["_parsed_entries"]:
            db.execute(
                "INSERT OR IGNORE INTO imports (digest, source, imported, report) VALUES (?, ?, ?, ?)",
                (
                    entry["raw_sha256"],
                    entry["file_name"],
                    now_iso,
                    json.dumps(
                        {
                            "rows": entry["parsed"].total_data_rows,
                            "added": 0,
                            "updated": 0,
                            "unchanged": entry["parsed"].total_data_rows,
                            "conflicts": 0,
                            "batch_id": batch_key,
                        }
                    ),
                ),
            )

    # 4. Post-commit immediate flush attempt for community queue (never loses local commit if offline!)
    if dest == "community" and community_rows and shared_client is not None:
        from sellbird.community_sync import flush_sync_queue

        flush_res = flush_sync_queue(
            directory_path=directory_path,
            sellbird_db_path=sellbird_db_path,
            config=config,
            shared_client=shared_client,
            owner_context=None if is_visitor_community else owner_context,
            batch_id=idem,
            force_due=True,
        )
        sync_state = str(flush_res.get("state") or "pending")
        sync_summary = dict(flush_res.get("summary") or {})
        shared_result = flush_res.get("receipt")
        report["sync_state"] = sync_state
        report["sync_summary"] = sync_summary
        report["shared_result"] = shared_result
        with directory.connect(directory_path, write=True) as db:
            db.execute(
                "UPDATE imports SET report = ? WHERE digest = ?",
                (json.dumps(report, ensure_ascii=False), batch_key),
            )
    elif dest == "community" and not community_rows:
        report["sync_state"] = "idle"
    return report
