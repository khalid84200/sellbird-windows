"""Email discovery, verification, and post-import completion orchestration (Mission 21D).

Strictly reuses ``sellbird.integrations.email_finder`` without duplicating its pattern
or verifier logic. Guarantees:
- Five honest email statuses: ``verified`` / ``risky`` / ``guess`` / ``invalid`` / ``unverified``.
- Reuses local directory (``annuaire.sqlite3``) and optional authenticated community catalog
  records first to avoid redundant lookups (0 EUR).
- Never auto-activates any paid third-party provider (Reoon, ZeroBounce, Hunter). When a user
  explicitly requests paid verification and a key is configured, returns a confirmation preview
  (``requires_paid_confirmation=True``) carrying provider name, cost note, and uncertainty until
  ``confirm_paid=True`` is sent.
- Never fabricates ``verified`` without an actual verifier verdict.
- Never touches ``locked`` email fields during bulk completion, never touches ``private_work``,
  ``private_drafts``, ``personal_lists``, ``personal_tags``, ``saved_searches``, or
  ``community_sync_queue``.
- Zero visitor 20/20 quota debit.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sellbird import directory
from sellbird.integrations import email_finder

EMAIL_STATUSES = ("verified", "risky", "guess", "invalid", "unverified")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DISPOSABLE_DOMAINS = frozenset({
    "mailinator.com",
    "guerrillamail.com",
    "tempmail.com",
    "temp-mail.org",
    "yopmail.com",
    "10minutemail.com",
    "trashmail.com",
    "sharklasers.com",
    "getnada.com",
    "fakeinbox.com",
})


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_email(value: Any) -> str:
    return str(value or "").strip().lower()


def _split_full_name(full_name: str, first_name: str = "", last_name: str = "") -> tuple[str, str]:
    fn = str(first_name or "").strip()
    ln = str(last_name or "").strip()
    if fn and ln:
        return fn, ln
    parts = [p for p in str(full_name or "").strip().split() if p]
    if not parts:
        return fn, ln
    if len(parts) == 1:
        return fn or parts[0], ln
    return fn or parts[0], ln or " ".join(parts[1:])


def _configured_paid_providers(env=None) -> list[str]:
    """Return configured third-party verification providers (never reads/exposes key values)."""
    providers: list[str] = []
    if env is not None:
        if str(getattr(env, "zerobounce_api_key", "") or "").strip():
            providers.append("ZeroBounce")
        if str(getattr(env, "reoon_api_key", "") or "").strip():
            providers.append("Reoon")
    if email_finder._hunter_api_key():
        providers.append("Hunter")
    return providers


def normalize_email_status(raw: Any, *, has_email: bool = True, bounced: bool = False) -> str:
    """Normalize any stored or provider email status into one of the 5 honest states."""
    if bounced:
        return "invalid"
    if not has_email:
        return "invalid"
    s = str(raw or "").strip().lower()
    if s in ("verified", "valid", "deliverable", "safe"):
        return "verified"
    if s in ("risky", "catch_all", "catch-all", "accept_all"):
        return "risky"
    if s in ("guess", "extrapolated", "probable", "estimated"):
        return "guess"
    if s in ("invalid", "undeliverable", "disabled", "disposable", "spamtrap", "bounce", "bounced"):
        return "invalid"
    return "unverified"


def _status_uncertainty(status: str, *, offline: bool = False, role_account: bool = False, mx_type: str = "") -> str:
    if status == "verified":
        return "Boîte confirmée par vérification récente ; un changement d’emploi ou un filtre serveur reste possible."
    if status == "risky":
        if role_account:
            return "Adresse générique / de fonction : peut être redirigée vers une équipe ou moins lue."
        return "Domaine accepte-tout (catch-all) ou signal incertain : risque de rebond plus élevé."
    if status == "guess":
        return "Adresse déduite d’un modèle de nommage : non confirmée techniquement avant vérification."
    if status == "invalid":
        return "Adresse invalide, jetable, sans serveur mail (MX) ou déjà en rebond : à ne pas contacter."
    if offline:
        return "Contrôle syntaxique local uniquement (hors ligne) : aucune vérification MX ou serveur effectuée."
    if mx_type in ("google", "microsoft", "gateway"):
        return "Serveur majeur protégé contre la sonde SMTP : résultat non vérifié sans fournisseur dédié."
    return "Adresse présente mais non vérifiée."


def _local_domain_records(dir_db: Path, domain: str = "", company: str = "") -> tuple[list[dict[str, Any]], list[tuple[str, str, str]], str]:
    """Read local directory records matching a domain or company (read-only, 0 EUR)."""
    clean_dom = email_finder._clean_domain(domain)
    comp_fold = directory.fold(company) if company else ""
    if not dir_db.is_file() or (not clean_dom and not comp_fold):
        return [], [], clean_dom

    matched: list[dict[str, Any]] = []
    known: list[tuple[str, str, str]] = []
    inferred_domain = clean_dom

    with directory.connect(dir_db) as db:
        rows = db.execute("SELECT * FROM cards ORDER BY id").fetchall()
    for rec in rows:
        row = directory.unpack(rec)
        rec_dom = email_finder._clean_domain(row.get("domain") or "")
        rec_email = _clean_email(row.get("email") or "")
        em_dom = rec_email.rsplit("@", 1)[1] if "@" in rec_email else ""
        rec_comp_fold = directory.fold(row.get("company") or "")

        is_hit = False
        if clean_dom and (rec_dom == clean_dom or em_dom == clean_dom):
            is_hit = True
        elif not clean_dom and comp_fold and rec_comp_fold == comp_fold:
            is_hit = True
            if not inferred_domain and (rec_dom or em_dom):
                inferred_domain = rec_dom or em_dom
        if not is_hit:
            continue

        bounced = row.get("bounced") == "yes" or rec["contact_state"] == "bounce"
        status = normalize_email_status(row.get("email_quality"), has_email=bool(rec_email), bounced=bounced)
        matched.append({
            "card_id": int(rec["id"]),
            "name": row.get("name") or "",
            "title": row.get("title") or "",
            "company": row.get("company") or "",
            "domain": rec_dom or em_dom,
            "email": rec_email,
            "status": status if rec_email else "unverified",
            "source": row.get("email_source") or rec["source"] or "Annuaire local",
            "verified_at": row.get("email_checked") or "",
            "unsubscribed": row.get("unsubscribed") == "yes" or rec["contact_state"] == "blocked",
            "bounced": bounced,
            "locked": json.loads(rec["locked"]) if rec["locked"] else [],
            "uncertainty": _status_uncertainty(status, offline=not row.get("email_checked")),
        })
        if rec_email and row.get("name") and em_dom and (not inferred_domain or em_dom == inferred_domain):
            fn, ln = _split_full_name(row["name"])
            if fn and ln:
                known.append((rec_email, fn, ln))

    return matched, known, inferred_domain


def _community_reuse_lookup(shared_client, *, domain: str = "", company: str = "", full_name: str = "") -> list[dict[str, Any]]:
    """Optional read-only lookup on an already-authenticated shared catalog client.

    Never debits visitor 20/20 quota and never raises on offline/unauthenticated state.
    """
    if shared_client is None:
        return []
    try:
        status = shared_client.get_status()
        if not isinstance(status, dict) or not status.get("authenticated"):
            return []
        query = (email_finder._clean_domain(domain) or company or full_name or "").strip()
        if not query:
            return []
        resp = shared_client.search_decision_makers({"query": query}, page=1)
        items = resp.get("items") if isinstance(resp, dict) else []
        if not isinstance(items, list):
            return []
        out: list[dict[str, Any]] = []
        target_dom = email_finder._clean_domain(domain)
        for it in items:
            if not isinstance(it, dict):
                continue
            emails = it.get("shared_emails") if isinstance(it.get("shared_emails"), list) else []
            em = _clean_email(emails[0] if emails else it.get("email") or "")
            if not em:
                continue
            it_dom = email_finder._clean_domain(it.get("company_domain") or it.get("domain") or "")
            em_dom = em.rsplit("@", 1)[1] if "@" in em else ""
            if target_dom and target_dom not in (it_dom, em_dom):
                continue
            raw_status = it.get("email_status") or ("verified" if it.get("email_verified") is True else "")
            norm_st = normalize_email_status(raw_status, has_email=True)
            out.append({
                "card_id": None,
                "name": str(it.get("full_name") or ""),
                "title": str(it.get("title") or ""),
                "company": str(it.get("company_name") or ""),
                "domain": it_dom or em_dom,
                "email": em,
                "status": norm_st,
                "source": "Base communautaire Lodége",
                "verified_at": str(it.get("verified_at") or it.get("observed_at") or ""),
                "uncertainty": _status_uncertainty(norm_st, offline=not it.get("verified_at")),
            })
        return out
    except Exception:
        return []


def _check_local_email_flags(dir_db: Path, email: str) -> tuple[bool, bool, str, str]:
    """Check if an email already exists locally (bounced, unsubscribed, quality, checked_at)."""
    if not dir_db.is_file() or not email:
        return False, False, "", ""
    with directory.connect(dir_db) as db:
        rec = db.execute("SELECT payload, contact_state FROM cards WHERE lower(email)=?", (email,)).fetchone()
    if not rec:
        return False, False, "", ""
    row = directory.unpack(rec)
    bounced = row.get("bounced") == "yes" or rec["contact_state"] == "bounce"
    unsub = row.get("unsubscribed") == "yes" or rec["contact_state"] == "blocked"
    return bounced, unsub, str(row.get("email_quality") or ""), str(row.get("email_checked") or "")


async def find_emails_by_domain(
    dir_db: Path,
    domain: str,
    *,
    state=None,
    shared_client=None,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Find domain emails & naming pattern reusing local/community data first (0 EUR)."""
    clean_dom = email_finder._clean_domain(domain)
    if not clean_dom or "." not in clean_dom or not re.fullmatch(r"[\w.-]+", clean_dom):
        raise ValueError("Domaine invalide (exemple : entreprise.ma).")

    local_items, known, _ = _local_domain_records(dir_db, domain=clean_dom)
    comm_items = _community_reuse_lookup(shared_client, domain=clean_dom)

    # Deduplicate by email keeping strongest verified status
    rank = {"verified": 4, "risky": 3, "guess": 2, "unverified": 1, "invalid": 0}
    by_email: dict[str, dict[str, Any]] = {}
    for item in [*local_items, *comm_items]:
        em = item.get("email") or ""
        if not em:
            continue
        prev = by_email.get(em)
        if prev is None or rank.get(item["status"], 0) > rank.get(prev["status"], 0):
            by_email[em] = item
        if item.get("name") and em.endswith("@" + clean_dom):
            fn, ln = _split_full_name(item["name"])
            if fn and ln:
                known.append((em, fn, ln))

    pattern, pattern_source, confidence = await email_finder.derive_pattern(
        clean_dom, known_emails=known, state=None if not state else state, default_pattern=email_finder.DEFAULT_PATTERN
    )
    mx_type = ""
    if allow_network:
        mx_host = await email_finder.get_mx_host(clean_dom)
        mx_type = email_finder.classify_mx(mx_host or "")

    items_out = list(by_email.values())
    return {
        "domain": clean_dom,
        "pattern": pattern,
        "pattern_source": pattern_source,
        "pattern_confidence": round(float(confidence or 0.0), 2),
        "mx_type": mx_type,
        "reused_count": len(items_out),
        "items": items_out,
        "cost_note": "0 € (réutilisation locale et communautaire)",
        "requires_paid_confirmation": False,
        "checked_at": _utcnow_iso(),
    }


async def find_email_by_person(
    dir_db: Path,
    *,
    first_name: str,
    last_name: str,
    company: str = "",
    domain: str = "",
    state=None,
    env=None,
    shared_client=None,
    verify: bool = False,
    allow_network: bool = False,
    use_paid_provider: bool = False,
    confirm_paid: bool = False,
) -> dict[str, Any]:
    """Find a person's email reusing local/community records first, honest pattern fallback otherwise."""
    fn, ln = _split_full_name("", first_name, last_name)
    if not fn or not ln:
        raise ValueError("Indiquez le prénom et le nom du contact.")
    comp = str(company or "").strip()
    clean_dom = email_finder._clean_domain(domain)
    if not clean_dom and not comp:
        raise ValueError("Indiquez un domaine ou un nom d’entreprise.")

    local_items, known, inferred_dom = _local_domain_records(dir_db, domain=clean_dom, company=comp)
    target_dom = clean_dom or inferred_dom
    full_fold = directory.fold(f"{fn} {ln}")
    paid_providers = _configured_paid_providers(env)

    # 1. Reuse existing local contact if exact match with email
    for item in local_items:
        if item.get("email") and directory.fold(item.get("name") or "") == full_fold:
            return {
                "email": item["email"],
                "status": item["status"],
                "source": item["source"],
                "verified_at": item["verified_at"],
                "mx_type": "",
                "pattern": email_finder.infer_pattern_from_email(item["email"], fn, ln) or "",
                "uncertainty": item["uncertainty"],
                "reused": True,
                "cost_note": "0 € (réutilisé depuis vos contacts locaux)",
                "requires_paid_confirmation": False,
                "paid_providers_configured": paid_providers,
            }

    # 2. Reuse authenticated community catalog match if present (0 EUR)
    comm_items = _community_reuse_lookup(shared_client, domain=target_dom, company=comp, full_name=f"{fn} {ln}")
    for item in comm_items:
        if item.get("email") and directory.fold(item.get("name") or "") == full_fold:
            return {
                "email": item["email"],
                "status": item["status"],
                "source": item["source"],
                "verified_at": item["verified_at"],
                "mx_type": "",
                "pattern": email_finder.infer_pattern_from_email(item["email"], fn, ln) or "",
                "uncertainty": item["uncertainty"],
                "reused": True,
                "cost_note": "0 € (réutilisé depuis la base communautaire)",
                "requires_paid_confirmation": False,
                "paid_providers_configured": paid_providers,
            }

    if not target_dom:
        return {
            "email": "",
            "status": "unverified",
            "source": "Recherche locale",
            "verified_at": "",
            "mx_type": "",
            "pattern": "",
            "uncertainty": "Domaine introuvable localement pour cette entreprise. Saisissez le domaine (ex. entreprise.ma).",
            "reused": False,
            "cost_note": "0 €",
            "requires_paid_confirmation": False,
            "paid_providers_configured": paid_providers,
        }

    # 3. Paid-provider confirmation gate BEFORE any external paid call
    if verify and use_paid_provider and paid_providers and not confirm_paid:
        return {
            "email": "",
            "status": "unverified",
            "source": ", ".join(paid_providers),
            "verified_at": "",
            "mx_type": "",
            "pattern": "",
            "uncertainty": "La vérification externe consomme potentiellement un crédit auprès de votre fournisseur configuré.",
            "reused": False,
            "requires_paid_confirmation": True,
            "provider_names": paid_providers,
            "estimated_cost_note": f"1 vérification via {', '.join(paid_providers)} (clé externe configurée par vous).",
            "cost_note": "Confirmation requise avant appel externe",
            "paid_providers_configured": paid_providers,
        }

    # 4. Run pattern derivation + optional verification
    if verify and (allow_network or confirm_paid):
        eff_env = env if (use_paid_provider and confirm_paid) else None
        res = await email_finder.find_email(
            fn, ln, target_dom, verify=True, env=eff_env, state=state, known_emails=known
        )
        src = (
            f"Vérification ({', '.join(paid_providers)})" if (eff_env and paid_providers)
            else "Vérification MX / SMTP gratuite"
        )
        return {
            "email": res.email,
            "status": normalize_email_status(res.status, has_email=bool(res.email)),
            "source": src,
            "verified_at": _utcnow_iso() if res.status in ("verified", "risky", "invalid") else "",
            "mx_type": res.mx_type,
            "pattern": res.pattern,
            "uncertainty": _status_uncertainty(res.status, mx_type=res.mx_type),
            "reused": False,
            "cost_note": f"Fournisseur externe ({', '.join(paid_providers)})" if (eff_env and paid_providers) else "0 € (gratuit)",
            "requires_paid_confirmation": False,
            "paid_providers_configured": paid_providers,
        }

    # Offline / pattern-only derivation (ALWAYS graded honestly as 'guess', NEVER 'verified')
    pattern, pat_src, _conf = await email_finder.derive_pattern(
        target_dom, known_emails=known, state=state, default_pattern=email_finder.DEFAULT_PATTERN
    )
    candidate = email_finder.build_email(pattern, fn, ln, target_dom)
    local_part = candidate.split("@", 1)[0] if "@" in candidate else ""
    is_role = local_part in email_finder.ROLE_LOCALS
    st = "risky" if is_role else "guess"
    src_label = (
        f"Modèle déduit des collègues locaux ({pattern})" if pat_src == "known_email"
        else f"Modèle par défaut ({pattern})"
    )
    return {
        "email": candidate,
        "status": st,
        "source": src_label,
        "verified_at": "",
        "mx_type": "",
        "pattern": pattern,
        "uncertainty": _status_uncertainty(st, offline=True, role_account=is_role),
        "reused": False,
        "cost_note": "0 € (déduction locale, aucune requête externe)",
        "requires_paid_confirmation": False,
        "paid_providers_configured": paid_providers,
    }


async def verify_email_single(
    dir_db: Path,
    email: str,
    *,
    env=None,
    allow_network: bool = False,
    use_paid_provider: bool = False,
    confirm_paid: bool = False,
) -> dict[str, Any]:
    """Verify one email honestly with explicit paid-provider confirmation gate."""
    em = _clean_email(email)
    paid_providers = _configured_paid_providers(env)
    if not em or not EMAIL_RE.fullmatch(em):
        return {
            "email": em,
            "status": "invalid",
            "source": "Contrôle syntaxique local",
            "verified_at": _utcnow_iso(),
            "mx_type": "",
            "uncertainty": "Syntaxe d’adresse e-mail invalide.",
            "cost_note": "0 €",
            "requires_paid_confirmation": False,
            "paid_providers_configured": paid_providers,
        }

    local_part, dom = em.split("@", 1)
    if dom in DISPOSABLE_DOMAINS:
        return {
            "email": em,
            "status": "invalid",
            "source": "Liste locale domaines jetables",
            "verified_at": _utcnow_iso(),
            "mx_type": "",
            "uncertainty": "Domaine jetable détecté : adresse non fiable.",
            "cost_note": "0 €",
            "requires_paid_confirmation": False,
            "paid_providers_configured": paid_providers,
        }

    bounced, unsub, stored_qual, stored_checked = _check_local_email_flags(dir_db, em)
    if bounced:
        return {
            "email": em,
            "status": "invalid",
            "source": "Historique local (rebond)",
            "verified_at": stored_checked or _utcnow_iso(),
            "mx_type": "",
            "uncertainty": "Un rebond e-mail est déjà enregistré sur cette adresse dans votre base locale.",
            "cost_note": "0 €",
            "requires_paid_confirmation": False,
            "paid_providers_configured": paid_providers,
        }

    is_role = local_part in email_finder.ROLE_LOCALS

    # Explicit confirmation gate before ANY paid third-party call
    if use_paid_provider and paid_providers and not confirm_paid:
        return {
            "email": em,
            "status": normalize_email_status(stored_qual, has_email=True),
            "source": ", ".join(paid_providers),
            "verified_at": stored_checked,
            "mx_type": "",
            "uncertainty": "Cette vérification appelle votre fournisseur externe configuré et peut consommer un crédit.",
            "requires_paid_confirmation": True,
            "provider_names": paid_providers,
            "estimated_cost_note": f"1 vérification via {', '.join(paid_providers)} (clé externe configurée par vous).",
            "cost_note": "Confirmation requise avant appel externe",
            "paid_providers_configured": paid_providers,
        }

    if allow_network or (use_paid_provider and confirm_paid and paid_providers):
        mx_host = await email_finder.get_mx_host(dom)
        if not mx_host:
            return {
                "email": em,
                "status": "invalid",
                "source": "Contrôle DNS MX",
                "verified_at": _utcnow_iso(),
                "mx_type": "none",
                "uncertainty": "Aucun serveur mail (MX) trouvé pour ce domaine.",
                "cost_note": "0 € (DNS MX)",
                "requires_paid_confirmation": False,
                "paid_providers_configured": paid_providers,
            }
        mx_type = email_finder.classify_mx(mx_host)
        eff_env = env if (use_paid_provider and confirm_paid) else None
        raw_status, catch_all = await email_finder._verify_candidate(em, mx_type, eff_env)
        final_status = normalize_email_status(raw_status or ("risky" if (catch_all or is_role) else "unverified"), has_email=True)
        src = (
            f"Vérification ({', '.join(paid_providers)})" if (eff_env and paid_providers)
            else "Vérification MX / SMTP gratuite"
        )
        unc = _status_uncertainty(final_status, role_account=is_role, mx_type=mx_type)
        if unsub:
            unc += " Attention : contact désinscrit (opposition locale)."
        return {
            "email": em,
            "status": final_status,
            "source": src,
            "verified_at": _utcnow_iso() if raw_status else "",
            "mx_type": mx_type,
            "uncertainty": unc,
            "cost_note": f"Fournisseur externe ({', '.join(paid_providers)})" if (eff_env and paid_providers) else "0 € (gratuit)",
            "requires_paid_confirmation": False,
            "paid_providers_configured": paid_providers,
        }

    # Offline mode: honest syntax + local role/opt-out check only (NEVER 'verified'!)
    if is_role:
        st = "risky"
        src = "Contrôle syntaxique local (boîte de fonction)"
    elif stored_qual:
        st = normalize_email_status(stored_qual, has_email=True)
        src = "Historique local (aucun appel externe)"
    else:
        st = "unverified"
        src = "Contrôle syntaxique local (hors ligne)"
    unc = _status_uncertainty(st, offline=True, role_account=is_role)
    if unsub:
        unc += " Attention : contact désinscrit (opposition locale)."
    return {
        "email": em,
        "status": st,
        "source": src,
        "verified_at": stored_checked if stored_qual else "",
        "mx_type": "",
        "uncertainty": unc,
        "cost_note": "0 € (hors ligne)",
        "requires_paid_confirmation": False,
        "paid_providers_configured": paid_providers,
    }


async def verify_cards_bulk(
    dir_db: Path,
    *,
    scope: str = "ids",
    card_ids: list[int] | None = None,
    filter_params: dict[str, Any] | None = None,
    env=None,
    allow_network: bool = False,
    use_paid_provider: bool = False,
    confirm_paid: bool = False,
    force: bool = False,
    preview: bool = False,
) -> dict[str, Any]:
    """Bulk verify selected local cards, deduplicating addresses & preserving personal metadata."""
    cards = directory.load_cards_for_campaign(
        dir_db, scope=scope, card_ids=card_ids or [], filter_params=filter_params or {}
    )
    paid_providers = _configured_paid_providers(env)
    missing_count = 0
    reused_count = 0
    unique_to_verify: dict[str, list[dict[str, Any]]] = {}
    for card in cards:
        em = _clean_email(card.get("email") or "")
        if not em:
            missing_count += 1
            continue
        if not force and str(card.get("email_quality") or "").lower() == "verified" and card.get("email_checked"):
            reused_count += 1
            continue
        unique_to_verify.setdefault(em, []).append(card)

    to_verify_count = len(unique_to_verify)
    if preview or (use_paid_provider and paid_providers and not confirm_paid and to_verify_count > 0):
        needs_confirm = bool(use_paid_provider and paid_providers and not confirm_paid and to_verify_count > 0)
        return {
            "preview": True,
            "selected_count": len(cards),
            "to_verify_count": to_verify_count,
            "reused_count": reused_count,
            "missing_count": missing_count,
            "requires_paid_confirmation": needs_confirm,
            "provider_names": paid_providers if needs_confirm else [],
            "estimated_cost_note": (
                f"{to_verify_count} vérification(s) via {', '.join(paid_providers)}."
                if needs_confirm else "0 € (contrôle gratuit / local)"
            ),
            "paid_providers_configured": paid_providers,
            "results": [],
        }

    results: list[dict[str, Any]] = []
    verdict_by_email: dict[str, dict[str, Any]] = {}
    for em in unique_to_verify:
        v = await verify_email_single(
            dir_db,
            em,
            env=env,
            allow_network=allow_network,
            use_paid_provider=use_paid_provider,
            confirm_paid=confirm_paid,
        )
        verdict_by_email[em] = v
        results.append(v)

    updated_cards = 0
    if verdict_by_email and dir_db.is_file():
        now = _utcnow_iso()
        with directory.connect(dir_db, True) as db:
            for em, card_list in unique_to_verify.items():
                v = verdict_by_email[em]
                for card in card_list:
                    rec = db.execute("SELECT * FROM cards WHERE id=?", (card["id"],)).fetchone()
                    if not rec:
                        continue
                    row = directory.unpack(rec)
                    row["email_quality"] = v["status"]
                    row["email_checked"] = v["verified_at"] or now
                    row["email_source"] = v["source"]
                    db.execute(
                        "UPDATE cards SET payload=?, contact_state=? WHERE id=?",
                        (json.dumps(row, ensure_ascii=False), directory.state(row), rec["id"]),
                    )
                    updated_cards += 1

    counts: dict[str, int] = {st: 0 for st in EMAIL_STATUSES}
    for v in results:
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    return {
        "preview": False,
        "selected_count": len(cards),
        "verified_emails_count": len(results),
        "updated_cards": updated_cards,
        "reused_count": reused_count,
        "missing_count": missing_count,
        "status_counts": counts,
        "requires_paid_confirmation": False,
        "paid_providers_configured": paid_providers,
        "results": results,
    }


async def complete_missing_emails(
    dir_db: Path,
    *,
    scope: str = "missing",
    card_ids: list[int] | None = None,
    filter_params: dict[str, Any] | None = None,
    state=None,
    shared_client=None,
    preview: bool = True,
) -> dict[str, Any]:
    """Propose or apply missing emails on local cards using local/community patterns (0 EUR).

    Never overwrites a ``locked`` email field and never stamps ``verified`` unless reused
    from an explicitly verified community catalog record.
    """
    if not dir_db.is_file():
        return {"preview": preview, "proposed_count": 0, "applied_count": 0, "skipped_count": 0, "items": []}

    with directory.connect(dir_db) as db:
        if scope == "ids" and card_ids:
            ids = directory._resolve_card_ids_on_db(db, scope="ids", card_ids=card_ids)
            slots = ",".join("?" for _ in ids)
            rows = db.execute(f"SELECT * FROM cards WHERE id IN ({slots}) ORDER BY id", ids).fetchall() if ids else []
        elif scope == "filtered" and filter_params is not None:
            ids = directory._resolve_card_ids_on_db(db, scope="filtered", filter_params=filter_params)
            slots = ",".join("?" for _ in ids)
            rows = db.execute(f"SELECT * FROM cards WHERE id IN ({slots}) ORDER BY id", ids).fetchall() if ids else []
        else:
            rows = db.execute("SELECT * FROM cards WHERE email IS NULL ORDER BY company, id LIMIT 200").fetchall()
        existing_emails = {
            r[0].lower() for r in db.execute("SELECT email FROM cards WHERE email IS NOT NULL").fetchall() if r[0]
        }

    proposals: list[dict[str, Any]] = []
    seen_candidates: set[str] = set(existing_emails)
    skipped_count = 0
    for rec in rows:
        row = directory.unpack(rec)
        if _clean_email(row.get("email") or ""):
            continue
        locked = set(json.loads(rec["locked"]) if rec["locked"] else [])
        if "email" in locked:
            skipped_count += 1
            continue
        fn, ln = _split_full_name(row.get("name") or "")
        dom = email_finder._clean_domain(row.get("domain") or "")
        comp = row.get("company") or ""
        if not (fn and ln and (dom or comp)):
            skipped_count += 1
            continue

        found = await find_email_by_person(
            dir_db,
            first_name=fn,
            last_name=ln,
            company=comp,
            domain=dom,
            state=state,
            shared_client=shared_client,
            verify=False,
            allow_network=False,
        )
        cand = _clean_email(found.get("email") or "")
        if not cand or cand in seen_candidates:
            skipped_count += 1
            continue
        seen_candidates.add(cand)
        # Never mark pattern-derived guesses as verified
        status = found["status"] if found.get("reused") else ("risky" if found["status"] == "risky" else "guess")
        proposals.append({
            "card_id": int(rec["id"]),
            "name": row.get("name") or "",
            "company": comp,
            "domain": dom or cand.rsplit("@", 1)[1],
            "candidate_email": cand,
            "status": status,
            "source": found["source"],
            "pattern": found.get("pattern") or "",
            "verified_at": found.get("verified_at") or "",
            "uncertainty": found["uncertainty"],
            "cost_note": found["cost_note"],
        })

    applied_count = 0
    if not preview and proposals:
        with directory.connect(dir_db, True) as db:
            for prop in proposals:
                rec = db.execute("SELECT * FROM cards WHERE id=?", (prop["card_id"],)).fetchone()
                if not rec or rec["email"]:
                    skipped_count += 1
                    continue
                locked = set(json.loads(rec["locked"]) if rec["locked"] else [])
                if "email" in locked:
                    skipped_count += 1
                    continue
                dup = db.execute("SELECT id FROM cards WHERE lower(email)=?", (prop["candidate_email"],)).fetchone()
                if dup:
                    skipped_count += 1
                    continue
                row = directory.unpack(rec)
                row["email"] = prop["candidate_email"]
                row["email_quality"] = prop["status"]
                row["email_source"] = prop["source"]
                if prop["verified_at"]:
                    row["email_checked"] = prop["verified_at"]
                db.execute(
                    "UPDATE cards SET email=?, payload=?, keywords=? WHERE id=?",
                    (
                        prop["candidate_email"],
                        json.dumps(row, ensure_ascii=False),
                        directory.fold(" ".join(row.get(k, "") for k in directory.EDIT)),
                        rec["id"],
                    ),
                )
                applied_count += 1

    return {
        "preview": preview,
        "proposed_count": len(proposals),
        "applied_count": applied_count,
        "skipped_count": skipped_count,
        "cost_note": "0 € (réutilisation locale et communautaire)",
        "items": proposals,
    }
