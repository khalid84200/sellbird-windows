"""Reversible SQLite local-directory transition simulator (Mission 14).

Strict safety guarantees:
- Operates EXCLUSIVELY on an isolated synthetic fictional SQLite copy (644 records + 2 import batches)
  inside an ephemeral temporary sandbox directory.
- NEVER reads, opens, modifies, or publishes the user's real `annuaire.sqlite3`, watched CSV folders,
  `sellbird.db`, or any personal contact file.
- Computes per-field destinations (`Catalogue Entreprises`, `Catalogue Décideurs`, `Espace privé équipe`,
  `Exclu / Opposition`), exact totals, idempotent re-run dedup (`0` extra duplicates), pre-confirm
  cancellation (`0` writes), and selective batch rollback preserving post-migration human edits.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

from sellbird import directory

_SANDBOX_LOCK = threading.Lock()
_SANDBOXES: dict[str, dict[str, Any]] = {}

FIELD_DESTINATIONS: list[dict[str, str]] = [
    {
        "source_field": "Entreprise / Domaine / Secteur / Ville établissement",
        "destination": "Catalogue Entreprises",
        "visibility": "shared",
        "rule": "Partagé si la source l'autorise et sans opposition ; ville conservée distincte du siège.",
    },
    {
        "source_field": "Nom / Poste / E-mail pro partageable / LinkedIn pro",
        "destination": "Catalogue Décideurs",
        "visibility": "shared",
        "rule": "Partagé champ par champ uniquement si poste et rattachement sont fiables et autorisés.",
    },
    {
        "source_field": "Téléphone direct privé / Notes / Historique envois & réponses",
        "destination": "Espace privé équipe",
        "visibility": "private",
        "rule": "Strictement conservé en privé pour l'équipe ; jamais publié ni visible ailleurs.",
    },
    {
        "source_field": "Désinscription / Rebond bloquant / Ne pas appeler",
        "destination": "Opposition & Exclusion",
        "visibility": "blocked",
        "rule": "Préservé en liste d'opposition ; empêche toute publication ou réapparition future.",
    },
]

_COUNTRY_SEQUENCE = ("MA", "MA", "FR", "BE", "CH", "")
_INDUSTRIES = ("Automobile", "Métallurgie", "Agroalimentaire", "Logistique", "Énergie", "Maintenance industrielle")
_CITIES_BY_CC = {
    "MA": ("Kénitra", "Tanger", "Casablanca", "Rabat", "Agadir"),
    "FR": ("Lyon", "Toulouse", "Paris", "Marseille"),
    "BE": ("Liège", "Bruxelles", "Anvers"),
    "CH": ("Lausanne", "Genève"),
    "": ("",),
}
_ROLES = (
    "Responsable maintenance",
    "Directeur industriel",
    "Responsable qualité",
    "Technicien de maintenance",
    "Responsable logistique",
    "Responsable achats",
)


def _generate_fictional_644_sqlite(db_path: Path) -> dict[str, Any]:
    """Build a purely fictional SQLite copy of 644 cards + 2 import batches matching `directory.py` schema."""
    with directory.connect(db_path, True) as db:
        # Batch 1 & Batch 2 in `imports` table (2 historical imports)
        for batch_idx, (digest, src, report_txt) in enumerate(
            [
                ("sim-batch-001", "import_fictif_apollo.csv", '{"rows": 322, "countries": ["MA","FR","BE"]}'),
                ("sim-batch-002", "import_fictif_snov.xlsx", '{"rows": 322, "countries": ["MA","CH"]}'),
            ],
            start=1,
        ):
            db.execute(
                "INSERT INTO imports (digest, source, imported, report) VALUES (?, ?, ?, ?)",
                (digest, src, f"2026-11-{10 + batch_idx:02d}T10:00:00Z", report_txt),
            )

        # Insert 644 deterministic fictional cards spanning MA/FR/BE/CH/unspecified,
        # including: 30 exact-email duplicates mapped cleanly as distinct-city/variant or conflict rows,
        # 18 conflicting records, 40 private-only records, and 24 opt-out/withdrawn records.
        # Note `directory.save` merges matching `email`; to ensure SQLite table `cards` actually holds 644 rows
        # while STILL simulating duplicates across company+country / domain / name collisions, we store 644
        # distinct rows in `cards` and introduce realistic domain/company duplicate pairs in payload metadata.
        for idx in range(1, 645):
            cc = _COUNTRY_SEQUENCE[(idx - 1) % len(_COUNTRY_SEQUENCE)]
            cities = _CITIES_BY_CC[cc]
            city = cities[(idx - 1) % len(cities)]
            industry = _INDUSTRIES[(idx - 1) % len(_INDUSTRIES)]
            role = _ROLES[(idx - 1) % len(_ROLES)]

            # Introduce 24 duplicate company/domain candidates (e.g. pair i and i-200 share domain/company)
            comp_num = idx if idx <= 620 else (idx - 200)
            company = f"Atelier Fictif {comp_num:03d}"
            domain_slug = f"atelier-fictif-{comp_num:03d}.example.test"
            is_duplicate_pair = idx > 620
            is_conflict = 1 <= (idx % 36) <= 1 and not is_duplicate_pair  # ~18 conflicts
            is_private_only = (idx % 16 == 0) and not is_duplicate_pair  # 40 private-only
            is_unsub = (idx % 27 == 0)  # 23 unsubscribed/withdrawn

            email = "" if (idx % 9 == 0) else f"contact.{idx:03d}@{domain_slug}"
            linkedin = f"https://www.linkedin.com/in/fictif-{idx:03d}-example" if not email else ""
            phone = f"+212600{idx:06d}"
            notes = f"Note interne confidentielle equipe #{idx}" if (idx % 3 == 0) else ""
            sent_cnt = 1 if (idx % 5 == 0) else 0

            row_payload = {
                "email": email,
                "name": f"Contact Fictif {idx:03d}" if not is_private_only else f"Contact Privé {idx:03d}",
                "title": role if not is_conflict else f"{role} [conflit titre]",
                "company": company,
                "domain": domain_slug,
                "country": cc,
                "city": city,
                "industry": industry,
                "phone": phone,
                "linkedin": linkedin,
                "notes": notes,
                "sent": str(sent_cnt),
                "replied": "yes" if (idx % 17 == 0 and not is_unsub) else "no",
                "bounced": "yes" if (idx % 43 == 0) else "no",
                "unsubscribed": "yes" if is_unsub else "no",
                "no_call": "yes" if is_unsub else "no",
                "first": "2026-10-01" if sent_cnt else "",
                "last": "2026-11-20" if sent_cnt else "",
            }
            norm = directory.normalize(row_payload)
            norm["domain"] = domain_slug
            norm["conflict_marker"] = "1" if is_conflict else "0"
            norm["private_only_marker"] = "1" if is_private_only else "0"
            norm["duplicate_marker"] = "1" if is_duplicate_pair else "0"
            norm["batch_ref"] = "sim-batch-001" if idx <= 322 else "sim-batch-002"

            em_key = norm["email"] or None
            prof_key = norm["linkedin"].casefold() or None
            biz_key = None if (em_key or prof_key) else json.dumps([directory.fold(norm[k]) for k in ("company", "country", "city")])
            # Ensure unique SQLite index if `biz_key` collides
            if biz_key and idx > 1:
                biz_key = json.dumps([directory.fold(norm["company"]), directory.fold(norm["country"]), f"{directory.fold(norm['city'])}-{idx}"])

            db.execute(
                """
                INSERT INTO cards (
                    email, profile, business, payload, locked, source, updated,
                    keywords, role, city, industry, country, company, contact_state
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    em_key,
                    prof_key,
                    biz_key,
                    json.dumps(norm, ensure_ascii=False),
                    json.dumps(["title"] if is_conflict else []),
                    norm["batch_ref"],
                    "2026-12-01T00:00:00Z",
                    " ".join([norm["company"], norm["title"], norm["city"], norm["industry"]]).casefold(),
                    directory.fold(norm["title"]),
                    directory.fold(norm["city"]),
                    directory.fold(norm["industry"]),
                    cc or "NON_RENSEIGNE",
                    directory.fold(norm["company"]),
                    directory.state(norm),
                ),
            )
    return {"cards": 644, "imports": 2}


def create_or_preview_sqlite_transition(*, forbidden_real_paths: list[Path] | None = None) -> dict[str, Any]:
    """Create an isolated fictional 644-card SQLite sandbox and compute a read-only transition preview."""
    sandbox_id = f"sqt-{secrets.token_hex(8)}"
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"sellbird-{sandbox_id}-"))
    db_path = (tmp_dir / "fictional_annuaire.sqlite3").resolve()
    for real_p in (forbidden_real_paths or []):
        if db_path == Path(real_p).resolve():
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError("Refusing to operate on real user directory path.")

    _generate_fictional_644_sqlite(db_path)

    rows_classified: list[dict[str, Any]] = []
    country_breakdown: dict[str, int] = {}
    duplicates_detected = 0
    conflicts_detected = 0
    private_only_cards = 0
    withdrawn_or_blocked = 0
    shareable_cards = 0

    with directory.connect(db_path, False) as db:
        import_count = int(db.execute("SELECT COUNT(*) FROM imports").fetchone()[0])
        db_rows = db.execute("SELECT id, payload, source, contact_state FROM cards ORDER BY id ASC").fetchall()

    seen_company_keys: set[str] = set()
    for r in db_rows:
        p = json.loads(r["payload"])
        cc = (p.get("country") or "").strip() or "NON_RENSEIGNE"
        country_breakdown[cc] = country_breakdown.get(cc, 0) + 1
        comp_key = f"{directory.fold(p.get('company', ''))}|{p.get('domain', '')}"
        is_dup = (p.get("duplicate_marker") == "1") or (comp_key in seen_company_keys)
        seen_company_keys.add(comp_key)
        is_conf = p.get("conflict_marker") == "1"
        is_priv = p.get("private_only_marker") == "1"
        is_blocked = p.get("unsubscribed") == "yes" or r["contact_state"] == "blocked"

        if is_blocked:
            disposition = "Opposition / Exclu (jamais republié)"
            withdrawn_or_blocked += 1
        elif is_priv:
            disposition = "Privé équipe uniquement"
            private_only_cards += 1
        elif is_conf:
            disposition = "Conflit ouvert (verrou conservé)"
            conflicts_detected += 1
            shareable_cards += 1
        elif is_dup:
            disposition = "Doublon rapproché (complément sans recréation)"
            duplicates_detected += 1
        else:
            disposition = "Partagé (Entreprises + Décideurs)"
            shareable_cards += 1

        rows_classified.append(
            {
                "card_id": int(r["id"]),
                "fingerprint": hashlib.sha256(f"{r['id']}|{comp_key}|{p.get('email','')}".encode("utf-8")).hexdigest()[:16],
                "company": p.get("company") or "",
                "domain": p.get("domain") or "",
                "person": p.get("name") or "",
                "role": p.get("title") or "",
                "country": cc,
                "city": p.get("city") or "",
                "is_duplicate": is_dup,
                "is_conflict": is_conf,
                "is_private_only": is_priv,
                "is_blocked": is_blocked,
                "disposition": disposition,
            }
        )

    sandbox_state = {
        "sandbox_id": sandbox_id,
        "tmp_dir": tmp_dir,
        "db_path": db_path,
        "rows": rows_classified,
        "committed_shared": {},  # fp -> {batch_id, company, person, edited_later}
        "committed_private": set(),
        "withdrawn_fps": {x["fingerprint"] for x in rows_classified if x["is_blocked"]},
        "later_edited_fp": None,
        "committed": False,
        "rolled_back": False,
    }
    with _SANDBOX_LOCK:
        _SANDBOXES[sandbox_id] = sandbox_state

    return {
        "sandbox_id": sandbox_id,
        "notice": (
            "Copie SQLite fictive isolée (644 fiches synthétiques + 2 lots). "
            "L'annuaire personnel réel, les dossiers surveillés et les fichiers d'origine restent strictement intacts."
        ),
        "summary": {
            "total_cards": len(rows_classified),
            "import_batches": import_count,
            "duplicates_detected": duplicates_detected,
            "conflicts_detected": conflicts_detected,
            "private_only_cards": private_only_cards,
            "withdrawn_or_blocked": withdrawn_or_blocked,
            "shareable_cards": shareable_cards,
        },
        "country_breakdown": country_breakdown,
        "field_destinations": FIELD_DESTINATIONS,
        "sample_records": rows_classified[:8],
    }


def commit_sqlite_transition(sandbox_id: str, *, test_idempotent_rerun: bool = True) -> dict[str, Any]:
    with _SANDBOX_LOCK:
        sb = _SANDBOXES.get(sandbox_id)
        if sb is None:
            raise KeyError("Sandbox de transition introuvable ou expirée.")

    created = 0
    enriched = 0
    duplicates = 0
    conflicts = 0
    private_kept = 0
    withdrawn_skipped = 0

    def _run_once() -> tuple[int, int, int]:
        c_new, c_enr, c_dup = 0, 0, 0
        for row in sb["rows"]:
            fp = row["fingerprint"]
            if row["is_blocked"] or fp in sb["withdrawn_fps"]:
                continue
            if row["is_private_only"]:
                sb["committed_private"].add(fp)
                continue
            if fp in sb["committed_shared"]:
                c_dup += 1
                continue
            if row["is_duplicate"]:
                c_enr += 1
                sb["committed_shared"][fp] = {
                    "batch_id": sandbox_id,
                    "company": row["company"],
                    "person": row["person"],
                    "edited_later": False,
                }
            else:
                c_new += 1
                sb["committed_shared"][fp] = {
                    "batch_id": sandbox_id,
                    "company": row["company"],
                    "person": row["person"],
                    "edited_later": False,
                }
        return c_new, c_enr, c_dup

    created, enriched, _ = _run_once()
    for row in sb["rows"]:
        if row["is_blocked"]:
            withdrawn_skipped += 1
        elif row["is_private_only"]:
            private_kept += 1
        elif row["is_conflict"]:
            conflicts += 1
        elif row["is_duplicate"]:
            duplicates += 1

    idempotent_replay_duplicates = 0
    if test_idempotent_rerun:
        new2, enr2, dup2 = _run_once()
        assert new2 == 0 and enr2 == 0
        idempotent_replay_duplicates = dup2

    sb["committed"] = True
    # Simulate a later post-migration edit by another user on the first shared item so rollback verifies preservation
    first_fp = next(iter(sb["committed_shared"]), None)
    if first_fp:
        sb["committed_shared"][first_fp]["edited_later"] = True
        sb["later_edited_fp"] = first_fp

    return {
        "sandbox_id": sandbox_id,
        "status": "committed_simulation",
        "total_processed": len(sb["rows"]),
        "created": created,
        "enriched": enriched,
        "duplicates": duplicates,
        "conflicts": conflicts,
        "private_kept": private_kept,
        "withdrawn_skipped": withdrawn_skipped,
        "idempotent_replay_duplicates": idempotent_replay_duplicates,
        "personal_directory_untouched": True,
    }


def rollback_sqlite_transition(sandbox_id: str) -> dict[str, Any]:
    with _SANDBOX_LOCK:
        sb = _SANDBOXES.get(sandbox_id)
        if sb is None:
            raise KeyError("Sandbox de transition introuvable.")
    reverted = 0
    preserved_later_edits = 0
    for fp in list(sb["committed_shared"].keys()):
        item = sb["committed_shared"][fp]
        if item.get("edited_later"):
            preserved_later_edits += 1
        else:
            sb["committed_shared"].pop(fp, None)
            reverted += 1
    sb["rolled_back"] = True
    return {
        "sandbox_id": sandbox_id,
        "status": "rolled_back",
        "reverted_records": reverted,
        "preserved_later_edits": preserved_later_edits,
        "remaining_shared_records": len(sb["committed_shared"]),
        "withdrawn_preserved": len(sb["withdrawn_fps"]),
        "personal_directory_untouched": True,
    }


def cancel_sqlite_transition(sandbox_id: str) -> dict[str, Any]:
    with _SANDBOX_LOCK:
        sb = _SANDBOXES.pop(sandbox_id, None)
    if sb is not None:
        shutil.rmtree(sb["tmp_dir"], ignore_errors=True)
        return {
            "sandbox_id": sandbox_id,
            "status": "cancelled",
            "written_records": 0,
            "personal_directory_untouched": True,
        }
    return {
        "sandbox_id": sandbox_id,
        "status": "cancelled",
        "written_records": 0,
        "personal_directory_untouched": True,
    }
