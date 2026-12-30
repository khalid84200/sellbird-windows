"""Filter the dashboard's saved contacts and their linked companies."""

import unicodedata

import aiosqlite

from sellbird import storage


_JOIN = "FROM prospects p LEFT JOIN companies c ON c.id = NULLIF(p.company_id, '')"
_COMPANY = "COALESCE(NULLIF(c.name, ''), NULLIF(p.company, ''), '')"
_INDUSTRY = "COALESCE(NULLIF(c.industry, ''), p.industry, '')"
_EMAIL_STATUS = """CASE
    WHEN TRIM(COALESCE(p.email, '')) = '' THEN 'missing'
    WHEN NULLIF(p.email_status, '') IS NOT NULL THEN p.email_status
    WHEN p.email_verified = 1 THEN 'verified' ELSE 'guess' END"""


def _fold(value: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(char))


def _like(value: str) -> str:
    return "%" + value.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


async def search_contacts(locator: str, filters: dict[str, str], page: int, size: int) -> dict:
    async with storage.connect(locator) as db:
        db.row_factory = aiosqlite.Row
        fold, normalizer = str.lower, "LOWER"
        if isinstance(db, aiosqlite.Connection):
            # On first launch the pipeline can create the SQLite file before
            # the CRM schema is committed. A read must not initialize the CRM.
            async with db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospects'") as cursor:
                if await cursor.fetchone() is None:
                    return {"items": [], "total": 0, "page": 1, "page_size": size}
            await db.create_function("search_fold", 1, _fold, deterministic=True)
            fold, normalizer = _fold, "search_fold"

        searchable = {
            "q": f"""COALESCE(p.first_name, '') || ' ' || COALESCE(p.last_name, '') || ' '
                     || {_COMPANY} || ' ' || COALESCE(p.email, '') || ' ' || COALESCE(p.title, '')""",
            "title": "p.title", "location": "c.location", "industry": _INDUSTRY,
        }
        clauses, params = [], []
        for key, expression in searchable.items():
            values = [part.strip() for part in filters[key].split(";") if part.strip()]
            if not values:
                continue
            terms = [f"{normalizer}(COALESCE({expression}, '')) LIKE ? ESCAPE '!'" for _ in values]
            clauses.append("(" + " OR ".join(terms) + ")")
            params.extend(_like(fold(value)) for value in values)
        exact = {
            "email": _EMAIL_STATUS,
            "stage": "COALESCE(NULLIF(p.stage, ''), 'new')",
            "source": "COALESCE(NULLIF(p.lead_source, ''), 'cold_email')",
        }
        for key, expression in exact.items():
            if filters[key]:
                clauses.append(f"{expression} = ?")
                params.append(filters[key])

        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        await db.execute("BEGIN")
        try:
            async with db.execute(f"SELECT COUNT(*) {_JOIN}{where}", params) as cursor:
                (total,) = await cursor.fetchone()
            page = min(page, max(1, (total + size - 1) // size))
            async with db.execute(
                f"""SELECT p.*, {_COMPANY} AS company_name,
                           c.location AS company_location, {_INDUSTRY} AS company_industry,
                           EXISTS (SELECT 1 FROM actions a
                               WHERE a.action_type = 'opt_out_undone' AND json_valid(a.details_json)
                               AND json_extract(a.details_json, '$.prospect_id') = p.id) AS opt_out_undone
                    {_JOIN}{where} ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?""",
                (*params, size, (page - 1) * size),
            ) as cursor:
                items = [dict(row) for row in await cursor.fetchall()]
            evidence = await _company_evidence(db, {row["company_id"] for row in items if row["company_id"]})
            await _attach_outreach(db, items)
        finally:
            await db.rollback()

    for item in items:
        item["company_evidence"] = evidence.get(item["company_id"])
    return {"items": items, "total": total, "page": page, "page_size": size}


async def _attach_outreach(db, items):
    """One read for the page, no message contents or outbox maintenance."""
    if not items:
        return
    if isinstance(db, aiosqlite.Connection):
        async with db.execute("PRAGMA table_info(outbox)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
        if not {"status", "sent_at", "prospect_id"} <= columns:
            return
    ids = [item["id"] for item in items]
    placeholders = ",".join("?" for _ in ids)
    async with db.execute(
        f"""SELECT prospect_id,
                   MAX(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent,
                   MAX(CASE WHEN status = 'sent' THEN sent_at END) AS last_sent,
                   MAX(CASE WHEN status IN ('pending_review', 'approved') THEN 1 ELSE 0 END) AS draft
            FROM outbox WHERE prospect_id IN ({placeholders}) GROUP BY prospect_id""", ids
    ) as cursor:
        history = {row["prospect_id"]: row for row in await cursor.fetchall()}
    for item in items:
        row = history.get(item["id"])
        item["outreach_state"] = ("sent" if row and row["sent"] else
                                  "draft" if row and row["draft"] else "none")
        item["outreach_last_sent"] = row["last_sent"] if row else None


async def _company_evidence(db, company_ids: set[str]) -> dict:
    if not company_ids:
        return {}
    placeholders = ", ".join("?" for _ in company_ids)
    async with db.execute(
        f"""SELECT company_id, label, evidence_url, observed_at FROM (
                SELECT o.company_id, COALESCE(NULLIF(s.label, ''), o.signal_code) AS label,
                       o.evidence_url, o.observed_at,
                       ROW_NUMBER() OVER (
                           PARTITION BY o.company_id ORDER BY o.observed_at DESC, o.id DESC
                       ) AS position
                FROM observations o LEFT JOIN signal_codes s ON s.code = o.signal_code
                WHERE o.company_id IN ({placeholders}) AND COALESCE(o.prospect_id, '') = ''
                  AND (o.evidence_url LIKE 'https://%' OR o.evidence_url LIKE 'http://%')
            ) ranked WHERE position = 1""",
        tuple(company_ids),
    ) as cursor:
        return {row["company_id"]: dict(row) for row in await cursor.fetchall()}
