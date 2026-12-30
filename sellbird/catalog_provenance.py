"""CRM provenance tracking and strict team-original restitution (Mission 10).

Guarantees:
- Zero schema changes to `sellbird.db` (preserves `PRAGMA user_version == 23` and Windows upgrade tests).
- Every company or contact added from the Shared Catalog (or merged with Shared Catalog fields) carries
  durable provenance in `sellbird.db` `settings` (`catalog_provenance:<kind>:<id>`).
- Team-original restitution (`export_team_original_restitution_csv`) returns STRICTLY ONLY team-original
  records and team-original fields:
  - Any record with `origin == "shared_catalog"` (or `source == "shared_catalog"`) is EXCLUDED.
  - Any field enriched/merged from the Shared Catalog (`catalog_fields`) on a `team_original` record
    is BLANKED before export.
  - Every cell is neutralized against spreadsheet formula injection.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from sellbird import storage
from sellbird.import_parser import neutralize_csv_export_cell
from sellbird.models.company import Company
from sellbird.models.prospect import Prospect
from sellbird.state import StateManager

PROVENANCE_PREFIX = "catalog_provenance:"

RESTITUTION_COLUMNS = [
    "email",
    "first_name",
    "last_name",
    "company_name",
    "title",
    "website",
    "linkedin_url",
    "industry",
    "personalization",
    "source",
    "status",
    "data_origin",
    "created_at",
]


def _prov_key(entity_kind: str, entity_id: str) -> str:
    return f"{PROVENANCE_PREFIX}{entity_kind}:{entity_id}"


async def set_provenance(
    state: StateManager,
    entity_kind: str,
    entity_id: str,
    *,
    origin: str,
    catalog_entity_id: str | None = None,
    catalog_fields: list[str] | None = None,
    verified_at: str | None = None,
) -> dict[str, Any]:
    payload = {
        "origin": origin,
        "catalog_entity_id": catalog_entity_id or "",
        "catalog_fields": sorted(set(catalog_fields or [])),
        "verified_at": verified_at or "",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    await state.set_setting(_prov_key(entity_kind, entity_id), json.dumps(payload, ensure_ascii=False))
    return payload


async def get_provenance(state: StateManager, entity_kind: str, entity_id: str) -> dict[str, Any]:
    raw = await state.get_setting(_prov_key(entity_kind, entity_id))
    if not raw:
        return {"origin": "team_original", "catalog_entity_id": "", "catalog_fields": [], "verified_at": ""}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {
                "origin": str(data.get("origin") or "team_original"),
                "catalog_entity_id": str(data.get("catalog_entity_id") or ""),
                "catalog_fields": list(data.get("catalog_fields") or []),
                "verified_at": str(data.get("verified_at") or ""),
            }
    except Exception:
        pass
    return {"origin": "team_original", "catalog_entity_id": "", "catalog_fields": [], "verified_at": ""}


async def get_all_provenance(state: StateManager, entity_kind: str) -> dict[str, dict[str, Any]]:
    prefix = f"{PROVENANCE_PREFIX}{entity_kind}:"
    out: dict[str, dict[str, Any]] = {}
    async with storage.connect(state.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT key, value FROM settings WHERE key LIKE ?", (prefix + "%",)) as cur:
            for row in await cur.fetchall():
                eid = str(row["key"])[len(prefix) :]
                try:
                    data = json.loads(row["value"] or "{}")
                    if isinstance(data, dict):
                        out[eid] = data
                except Exception:
                    continue
    return out


async def save_catalog_company_to_crm(state: StateManager, card: dict[str, Any]) -> dict[str, Any]:
    """Add a selected shared catalog company into local CRM with explicit `shared_catalog` provenance."""
    await state.init_db()
    name = str(card.get("company_name") or "").strip()
    domain = str(card.get("domain") or card.get("company_domain") or "").strip()
    if not name and not domain:
        raise ValueError("Nom ou domaine d'entreprise requis.")

    # Check if already exists in local CRM by domain or name
    existing_id: str | None = None
    async with storage.connect(state.db_path) as db:
        db.row_factory = aiosqlite.Row
        if domain:
            async with db.execute("SELECT id FROM companies WHERE lower(domain) = lower(?) LIMIT 1", (domain,)) as cur:
                r = await cur.fetchone()
                if r:
                    existing_id = str(r["id"])
        if not existing_id and name:
            async with db.execute("SELECT id FROM companies WHERE lower(name) = lower(?) LIMIT 1", (name,)) as cur:
                r = await cur.fetchone()
                if r:
                    existing_id = str(r["id"])

    location = ", ".join(
        p for p in (card.get("establishment_city") or card.get("work_city"), card.get("establishment_country") or card.get("hq_country")) if p
    )
    if existing_id:
        # Existing team-original company: keep origin=team_original, tag any newly filled catalog fields!
        prev = await get_provenance(state, "company", existing_id)
        filled_fields = list(prev.get("catalog_fields") or [])
        async with storage.connect(state.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT industry, location, website FROM companies WHERE id = ?", (existing_id,)) as cur:
                cur_row = dict(await cur.fetchone())
            updates: dict[str, str] = {}
            if not cur_row.get("industry") and card.get("industry"):
                updates["industry"] = str(card["industry"])
                filled_fields.append("industry")
            if not cur_row.get("location") and location:
                updates["location"] = location
                filled_fields.append("location")
            if updates:
                sets = ", ".join(f"{k} = ?" for k in updates)
                await db.execute(f"UPDATE companies SET {sets} WHERE id = ?", (*updates.values(), existing_id))
                await db.commit()
        prov = await set_provenance(
            state,
            "company",
            existing_id,
            origin=prev.get("origin") or "team_original",
            catalog_entity_id=str(card.get("company_id") or prev.get("catalog_entity_id") or ""),
            catalog_fields=filled_fields,
            verified_at=str(card.get("verified_at") or ""),
        )
        return {"company_id": existing_id, "created": False, "merged": bool(updates), "provenance": prov}

    cid = await state.add_company(
        Company(
            name=name or domain,
            domain=domain,
            website=f"https://{domain}" if domain else "",
            industry=str(card.get("industry") or ""),
            location=location,
            source="shared_catalog",
        )
    )
    prov = await set_provenance(
        state,
        "company",
        cid,
        origin="shared_catalog",
        catalog_entity_id=str(card.get("company_id") or ""),
        catalog_fields=["company_name", "domain", "industry", "location", "website"],
        verified_at=str(card.get("verified_at") or ""),
    )
    return {"company_id": cid, "created": True, "merged": False, "provenance": prov}


_VALID_EMAIL_STATUSES = frozenset({"verified", "risky", "guess", "invalid"})


def _card_email_status(card: dict[str, Any], email: str) -> tuple[str, bool]:
    """Preserve real verification status from a card; never auto-stamp 'verified'."""
    if not email:
        return "", False
    raw_status = str(card.get("email_status") or "").strip().lower()
    if raw_status in _VALID_EMAIL_STATUSES:
        return raw_status, raw_status == "verified"
    if card.get("email_verified") is True:
        return "verified", True
    return "", False


async def save_catalog_person_to_crm(state: StateManager, card: dict[str, Any]) -> dict[str, Any]:
    """Add a selected shared catalog decision-maker into local CRM preserving strict provenance."""
    await state.init_db()
    comp_res = await save_catalog_company_to_crm(state, card)
    local_company_id = comp_res["company_id"]

    full_name = str(card.get("full_name") or "").strip()
    parts = full_name.split(None, 1)
    first_name = parts[0] if parts else ""
    last_name = parts[1] if len(parts) > 1 else ""
    emails = card.get("shared_emails") or []
    email = str(emails[0]).strip() if emails else str(card.get("email") or "").strip()
    linkedins = card.get("shared_linkedin") or []
    linkedin = str(linkedins[0]).strip() if linkedins else str(card.get("linkedin") or "").strip()
    title = str(card.get("title") or "").strip()
    company_name = str(card.get("company_name") or "").strip()
    industry = str(card.get("industry") or "").strip()
    domain = str(card.get("company_domain") or card.get("domain") or "").strip()

    # Check if prospect already exists locally (by email OR first+last+company)
    existing_row: dict[str, Any] | None = None
    async with storage.connect(state.db_path) as db:
        db.row_factory = aiosqlite.Row
        if email:
            async with db.execute("SELECT * FROM prospects WHERE lower(email) = lower(?) LIMIT 1", (email,)) as cur:
                r = await cur.fetchone()
                if r:
                    existing_row = dict(r)
        if existing_row is None and full_name and company_name:
            async with db.execute(
                "SELECT * FROM prospects WHERE lower(first_name) = lower(?) AND lower(last_name) = lower(?) AND lower(company) = lower(?) LIMIT 1",
                (first_name, last_name, company_name),
            ) as cur:
                r = await cur.fetchone()
                if r:
                    existing_row = dict(r)

    if existing_row is not None:
        pid = str(existing_row["id"])
        prev = await get_provenance(state, "prospect", pid)
        catalog_fields = list(prev.get("catalog_fields") or [])
        updates: dict[str, Any] = {}
        # Fill ONLY empty fields and record every catalog-derived field so restitution NEVER leaks them!
        if not existing_row.get("email") and email:
            em_st, em_ver = _card_email_status(card, email)
            updates["email"] = email
            updates["email_status"] = em_st
            updates["email_verified"] = 1 if em_ver else 0
            catalog_fields.append("email")
        if not existing_row.get("title") and title:
            updates["title"] = title
            catalog_fields.append("title")
        if not existing_row.get("linkedin_url") and linkedin:
            updates["linkedin_url"] = linkedin
            catalog_fields.append("linkedin_url")
        if not existing_row.get("industry") and industry:
            updates["industry"] = industry
            catalog_fields.append("industry")
        if not existing_row.get("source_url") and domain:
            updates["source_url"] = f"https://{domain}"
            catalog_fields.append("website")
        if updates:
            async with storage.connect(state.db_path) as db:
                sets = ", ".join(f"{k} = ?" for k in updates)
                await db.execute(f"UPDATE prospects SET {sets} WHERE id = ?", (*updates.values(), pid))
                await db.commit()
        prov = await set_provenance(
            state,
            "prospect",
            pid,
            origin=prev.get("origin") or ("shared_catalog" if existing_row.get("source") == "shared_catalog" else "team_original"),
            catalog_entity_id=str(card.get("person_id") or prev.get("catalog_entity_id") or ""),
            catalog_fields=catalog_fields,
            verified_at=str(card.get("verified_at") or ""),
        )
        return {"prospect_id": pid, "company_id": local_company_id, "created": False, "merged": bool(updates), "provenance": prov}

    em_st, em_ver = _card_email_status(card, email)
    pid = await state.add_prospect(
        Prospect(
            company_id=local_company_id,
            first_name=first_name,
            last_name=last_name,
            title=title,
            company=company_name,
            industry=industry,
            email=email,
            email_status=em_st,
            email_verified=em_ver,
            linkedin_url=linkedin,
            source="shared_catalog",
            source_url=f"https://{domain}" if domain else "",
            status="new",
        )
    )
    prov = await set_provenance(
        state,
        "prospect",
        pid,
        origin="shared_catalog",
        catalog_entity_id=str(card.get("person_id") or ""),
        catalog_fields=["email", "first_name", "last_name", "company_name", "title", "website", "linkedin_url", "industry"],
        verified_at=str(card.get("verified_at") or ""),
    )
    return {"prospect_id": pid, "company_id": local_company_id, "created": True, "merged": False, "provenance": prov}


async def export_team_original_restitution_csv(
    state: StateManager,
    *,
    local_directory_path: Path | None = None,
) -> tuple[int, str]:
    """Distinct restitution strictly limited to team-original private data.

    - Excludes ALL records originating from the shared catalog (`origin == 'shared_catalog'` or `source == 'shared_catalog'`).
    - Strips ALL fields enriched/merged from the shared catalog (`catalog_fields`) on `team_original` records.
    - Neutralizes CSV formula injection on every cell.
    """
    await state.init_db()
    prov_map = await get_all_provenance(state, "prospect")

    rows_out: list[dict[str, str]] = []
    async with storage.connect(state.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM prospects ORDER BY created_at DESC") as cur:
            for raw in await cur.fetchall():
                r = dict(raw)
                pid = str(r.get("id") or "")
                prov = prov_map.get(pid) or {}
                origin = str(prov.get("origin") or ("shared_catalog" if r.get("source") == "shared_catalog" else "team_original"))
                if origin != "team_original":
                    continue
                excluded_fields = set(prov.get("catalog_fields") or [])
                entry = {
                    "email": "" if "email" in excluded_fields else str(r.get("email") or ""),
                    "first_name": "" if "first_name" in excluded_fields else str(r.get("first_name") or ""),
                    "last_name": "" if "last_name" in excluded_fields else str(r.get("last_name") or ""),
                    "company_name": "" if "company_name" in excluded_fields else str(r.get("company") or ""),
                    "title": "" if "title" in excluded_fields else str(r.get("title") or ""),
                    "website": "" if "website" in excluded_fields else str(r.get("source_url") or ""),
                    "linkedin_url": "" if "linkedin_url" in excluded_fields else str(r.get("linkedin_url") or ""),
                    "industry": "" if "industry" in excluded_fields else str(r.get("industry") or ""),
                    "personalization": str(r.get("personalization_notes") or ""),
                    "source": str(r.get("source") or "team_original"),
                    "status": str(r.get("status") or ""),
                    "data_origin": "team_original",
                    "created_at": str(r.get("created_at") or ""),
                }
                rows_out.append({k: neutralize_csv_export_cell(v) for k, v in entry.items()})

    # Also include strictly team-original local directory rows (annuaire.sqlite3) if present
    if local_directory_path is not None and local_directory_path.is_file():
        try:
            from sellbird import directory

            local_res = directory.search(local_directory_path, {"page": 1, "page_size": 5000})
            for c in local_res.get("items") or []:
                if str(c.get("source") or "").strip().lower() == "shared_catalog":
                    continue
                name = str(c.get("name") or "").strip()
                parts = name.split(None, 1)
                entry = {
                    "email": str(c.get("email") or ""),
                    "first_name": parts[0] if parts else "",
                    "last_name": parts[1] if len(parts) > 1 else "",
                    "company_name": str(c.get("company") or ""),
                    "title": str(c.get("title") or ""),
                    "website": f"https://{c['domain']}" if c.get("domain") else "",
                    "linkedin_url": str(c.get("linkedin") or ""),
                    "industry": str(c.get("industry") or ""),
                    "personalization": str(c.get("notes") or ""),
                    "source": str(c.get("source") or "ma_base_locale"),
                    "status": str(c.get("state") or ""),
                    "data_origin": "team_original",
                    "created_at": str(c.get("updated") or ""),
                }
                rows_out.append({k: neutralize_csv_export_cell(v) for k, v in entry.items()})
        except Exception:
            pass

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=RESTITUTION_COLUMNS, delimiter=";", lineterminator="\r\n")
    writer.writeheader()
    for row in rows_out:
        writer.writerow(row)
    return len(rows_out), "\ufeff" + buf.getvalue()
