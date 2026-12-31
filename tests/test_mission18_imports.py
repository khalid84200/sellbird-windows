"""Mission 18 — Multi-file CSV/XLSX/TXT import, deduplication, enrichment, conflict arbitration,
atomic commit, and Mission 17B campaign draft handoff test suite.

Strict boundaries:
- Isolated SQLite databases (`PRAGMA user_version == 23` preserved on `sellbird.db`).
- Synthetic fictional data only (ZERO reads of Downloads or real files).
- Local mocked shared catalog / zero external network traffic / zero real emails.
- Captures anonymous UI screenshots in Standard (1366x768) and Premium violet (1093x614).
"""

from __future__ import annotations

import asyncio
import base64
import csv
import io
import os
import json
import random
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth, directory
from sellbird.config import (
    ChannelsConfig,
    EmailChannelConfig,
    ICPConfig,
    PersonaConfig,
    ProductConfig,
    SellbirdConfig,
)
from sellbird.import_batch import (
    ImportBatchError,
    MAX_BATCH_FILES,
    analyze_import_batch,
    commit_import_batch_sync,
    compute_file_content_fingerprint,
    is_generic_email,
    normalize_linkedin_person,
    normalize_phone_key,
)
from sellbird.import_parser import build_xlsx_bytes, parse_import_file
from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.shared_catalog import (
    OFFICIAL_LODEGE_CATALOG_URL,
    SharedCatalogClient,
    SharedCatalogConfig,
)
from sellbird.state import StateManager
from sellbird.workspace_home import Home
from tests.test_mission03_lot_c import ORIGIN, _setup_routes
from tests.test_mission14_ergonomie import _rich_replies

CAPTURES_DIR = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", ".qa-captures")) / "mission-18"
FAKE_FB_KEY = "AIzaSyFakeMission18KeyForLocalTests_0123456"

# Exact 72-column Apollo-shaped header schema (fictional test fixture)
APOLLO_72_HEADERS = [
    "First Name",
    "Last Name",
    "Title",
    "Company",
    "Company Name for Emails",
    "Email",
    "Email Status",
    "Primary Email Source",
    "Primary Email Last Verified At",
    "Work Direct Phone",
    "Home Phone",
    "Mobile Phone",
    "Corporate Phone",
    "Other Phone",
    "Company Phone",
    "# Employees",
    "Industry",
    "Keywords",
    "Person Linkedin Url",
    "Website",
    "Company Linkedin Url",
    "Facebook Url",
    "Twitter Url",
    "City",
    "State",
    "Country",
    "Company Address",
    "Company City",
    "Company State",
    "Company Country",
    "Seniority",
    "Departments",
    "Sub Departments",
    "Apollo Contact Id",
    "Apollo Account Id",
    "Stage",
    "Lists",
    "Last Contacted",
    "Account Owner",
    "Contact Owner",
    "Email Sent",
    "Email Open",
    "Email Bounced",
    "Replied",
    "Demoed",
    "Annual Revenue",
    "Total Funding",
    "Latest Funding",
    "Latest Funding Amount",
    "Last Raised At",
    "Subsidiary of",
    "Technologies",
    "SEO Description",
    "Short Description",
    "Founded Year",
    "Number of Retail Locations",
    "SIC Codes",
    "NAICS Codes",
    "Secondary Email",
    "Secondary Email Source",
    "Secondary Email Status",
    "Tertiary Email",
    "Tertiary Email Source",
    "Tertiary Email Status",
    "Do Not Call",
    "Unsubscribed",
    "Notes",
    "Time Zone",
    "Custom Field 1",
    "Custom Field 2",
    "Custom Field 3",
    "Updated At",
]
assert len(APOLLO_72_HEADERS) == 72


def _make_apollo_row(
    idx: int,
    *,
    corporate_phone: str = "",
    company_phone: str = "",
    work_direct: str = "",
    mobile_phone: str = "",
    email: str | None = None,
    email_status: str = "",
    unsubscribed: str = "",
    bounced: str = "",
    no_call: str = "",
    notes: str = "",
    linkedin: str | None = None,
) -> dict[str, str]:
    row = {h: "" for h in APOLLO_72_HEADERS}
    em = email if email is not None else f"decideur{idx}@atlas-{idx}.example.test"
    li = linkedin if linkedin is not None else f"https://www.linkedin.com/in/decideur-fictif-{idx}"
    row.update(
        {
            "First Name": f"Prénom{idx}",
            "Last Name": f"Fictif{idx}",
            "Title": "Responsable maintenance",
            "Company": f"Usine Atlas {idx}",
            "Company Name for Emails": f"Usine Atlas {idx}",
            "Email": em,
            "Email Status": email_status,
            "Work Direct Phone": work_direct,
            "Mobile Phone": mobile_phone,
            "Corporate Phone": corporate_phone,
            "Company Phone": company_phone,
            "# Employees": "120",
            "Industry": "Maintenance industrielle",
            "Person Linkedin Url": li,
            "Website": f"https://atlas-{idx}.example.test",
            "City": "Casablanca" if idx % 2 == 0 else "Tanger",
            "Country": "Morocco",
            "Company City": "Casablanca",
            "Company Country": "Morocco",
            "Apollo Contact Id": f"ap-c-{idx:04d}",
            "Apollo Account Id": f"ap-a-{idx:04d}",
            "Unsubscribed": unsubscribed,
            "Email Bounced": bounced,
            "Do Not Call": no_call,
            "Notes": notes,
        }
    )
    return row


def _rows_to_csv_bytes(headers: list[str], rows: list[dict[str, str]], *, delim: str = ",", bom: bool = False) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=headers, delimiter=delim, lineterminator="\r\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    raw = buf.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + raw) if bom else raw


def _file_spec(name: str, raw: bytes) -> dict[str, str]:
    return {"file_name": name, "content_base64": base64.b64encode(raw).decode("ascii")}


def _make_six_apollo_files() -> list[dict[str, str]]:
    """Build exact Mission 18 reference fixture:
    - 56 distinct contacts across 3 disjoint groups: G1 (25), G2 (24), G3 (7).
    - Files 1 & 2 = G1 reordered (50 rows, 1 redundant file).
    - Files 3, 4 & 5 = G2 reordered (72 rows, 2 redundant files).
    - File 6 = G3 (7 rows).
    - Total = 6 files, 129 rows, 3 redundant files, 73 duplicate occurrences, 56 distinct contacts/emails.
    - Phones: Work Direct Phone & Mobile Phone empty; Corporate Phone filled on 45 contacts;
      Company Phone filled on 46 contacts (including those exact 45) -> 46 switchboards kept, 0 conflicts.
    """
    all_rows = []
    for i in range(1, 57):
        sw = f"+21252200{i:04d}" if i <= 46 else ""
        corp = sw if i <= 45 else ""
        all_rows.append(_make_apollo_row(i, corporate_phone=corp, company_phone=sw))

    g1 = all_rows[:25]
    g2 = all_rows[25:49]
    g3 = all_rows[49:56]

    def _shuffled(items, seed):
        copy = list(items)
        random.Random(seed).shuffle(copy)
        return copy

    return [
        _file_spec("apollo_01.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, g1, bom=True)),
        _file_spec("apollo_02.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, _shuffled(g1, 101))),
        _file_spec("apollo_03.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, g2)),
        _file_spec("apollo_04.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, _shuffled(g2, 202))),
        _file_spec("apollo_05.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, _shuffled(g2, 303))),
        _file_spec("apollo_06.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, g3)),
    ]


def _make_config():
    cfg = SellbirdConfig(
        persona=PersonaConfig(
            name="Test", company="Lodége Test", role="Commercial",
            email="exp@lodege-test.example.test", linkedin="", tone="professional",
        ),
        product=ProductConfig(
            name="Test", description="Desc", pricing="", key_benefits=[], objection_responses={},
        ),
        icp=ICPConfig(industries=["Industrie"], company_size="10-200", titles=["Responsable"], geography=["MA"]),
        channels=ChannelsConfig(email=EmailChannelConfig(enabled=True, provider="smtp", require_approval=True)),
    )
    cfg.compliance.do_not_contact = ["bloque.example.test"]
    return cfg


def _make_dashboard_app(tmp_path: Path, cfg_catalog: SharedCatalogConfig | None = None):
    root = tmp_path / "profile"
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "sellbird.db"
    backend = MemorySecretBackend()
    home = Home.for_root(root, secret_backend=backend)
    user_store = auth.TokenStore(home.dashboard_token_file)
    agent_store = auth.TokenStore(home.agent_token_file)
    panes = auth.PaneSessions()
    app = dashboard.build_app(
        guard=Middleware(auth.DashboardGuard, store=user_store, agent_store=agent_store, panes=panes)
    )
    app.state.home = home
    if cfg_catalog is not None:
        app.state.shared_catalog_config = cfg_catalog
    return app, home, db_path, user_store.get()


def _make_session_payload(uid: str, email: str, team_id: str = "team-a") -> dict:
    return {
        "session_token": f"sess-{uid}-{team_id}",
        "session": {
            "session_id": f"sid-{uid}",
            "user_id": uid,
            "email": email,
            "display_name": f"User {uid}",
            "global_role": "user",
            "active_team_id": team_id,
            "active_team_role": "member",
            "teams": [
                {"team_id": "team-a", "team_slug": "team-a", "team_name": "Équipe Alpha", "role": "member"},
                {"team_id": "team-b", "team_slug": "team-b", "team_name": "Équipe Bêta", "role": "member"},
            ],
            "expires_at": "2032-01-01T00:00:00Z",
        },
    }


# ── 1. Reference 6-file Apollo 72-column scenario (129 -> 56, 46 switchboards) ─


def test_m18_reference_6_apollo_files_129_to_56_deterministic_and_reimport(tmp_path):
    files = _make_six_apollo_files()
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()

    # Read-only analyze MUST NEVER create annuaire.sqlite3
    a1 = analyze_import_batch(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg, destination="private"
    )
    assert not dir_path.exists()
    s = a1["summary"]
    assert s["files_count"] == 6
    assert s["total_rows"] == 129
    assert s["redundant_files_count"] == 3
    assert s["duplicate_occurrences"] == 73
    assert s["distinct_contacts"] == 56
    assert s["distinct_emails"] == 56
    assert s["switchboards_preserved"] == 46
    assert s["conflicts_count"] == 0
    assert s["new_count"] == 56
    assert s["to_enrich_count"] == 0
    assert s["unchanged_count"] == 0
    assert a1["server_comparison"]["label"] == "Comparaison Lodége indisponible"

    # File upload order MUST NOT alter batch_hash or counters!
    reversed_files = list(reversed(files))
    a2 = analyze_import_batch(
        files=reversed_files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg, destination="private"
    )
    assert a2["batch_hash"] == a1["batch_hash"]
    assert a2["summary"] == a1["summary"]

    # Commit once -> 56 added, 0 duplicates
    c1 = commit_import_batch_sync(
        files=files,
        directory_path=dir_path,
        sellbird_db_path=db_path,
        config=cfg,
        destination="private",
        confirmed=True,
        expected_batch_hash=a1["batch_hash"],
        idempotency_key="m18-ref-1",
    )
    assert c1["local_result"]["added"] == 56
    assert c1["replayed"] is False
    assert directory.search(dir_path, {})["total"] == 56

    # Replay same idempotency_key -> replayed=True, 0 extra rows
    c1_replay = commit_import_batch_sync(
        files=files,
        directory_path=dir_path,
        sellbird_db_path=db_path,
        config=cfg,
        destination="private",
        confirmed=True,
        expected_batch_hash=a1["batch_hash"],
        idempotency_key="m18-ref-1",
    )
    assert c1_replay["replayed"] is True
    assert directory.search(dir_path, {})["total"] == 56

    # Re-import exact same files as a fresh batch -> 0 new, 56 unchanged!
    a3 = analyze_import_batch(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg, destination="private"
    )
    assert a3["summary"]["new_count"] == 0
    assert a3["summary"]["to_enrich_count"] == 0
    assert a3["summary"]["unchanged_count"] == 56

    # Re-import enriched with ONE new field (mobile phone on contact #5) -> 0 added, 1 enriched!
    r5 = _make_apollo_row(5, corporate_phone="+212522000005", company_phone="+212522000005", mobile_phone="+212661223344")
    enr_file = [_file_spec("enriched.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, [r5]))]
    a_enr = analyze_import_batch(
        files=enr_file, directory_path=dir_path, sellbird_db_path=db_path, config=cfg, destination="private"
    )
    assert a_enr["summary"]["new_count"] == 0
    assert a_enr["summary"]["to_enrich_count"] == 1
    c_enr = commit_import_batch_sync(
        files=enr_file,
        directory_path=dir_path,
        sellbird_db_path=db_path,
        config=cfg,
        destination="private",
        confirmed=True,
        expected_batch_hash=a_enr["batch_hash"],
        idempotency_key="m18-enr-1",
    )
    assert c_enr["local_result"]["added"] == 0
    assert c_enr["local_result"]["updated"] == 1
    found = directory.search(dir_path, {"keywords": "decideur5@atlas-5.example.test"})["items"][0]
    assert found["mobile_phone"] == "+212661223344"
    assert found["company_phone"] == "+212522000005"
    # Email presence NEVER auto-stamped as verified!
    assert found["email_quality"] == ""


# ── 2. Phones, Mixed Formats, Safety Rules & Identity Conflicts ──────────────


def test_m18_phone_conflict_arbitration_and_mixed_presets_formats(tmp_path):
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()

    # Two DIFFERENT switchboards on the SAME Apollo row -> NO silent loss, explicit arbitration!
    row_diff_phones = _make_apollo_row(
        1,
        corporate_phone="+212522111111",
        company_phone="+212522999999",
        work_direct="+212522888888",
        mobile_phone="+212661000001",
    )
    # Mixed batch: Apollo + Snov.io (renamed neutrally!) + Explee (semicolon, BOM) + Generic (TSV, Arabic, formulas) + XLSX + bad empty file
    snov_csv = (
        "First Name;Last Name;Position;Company;Company Url;User Social;Social Url;Email\n"
        "Lina;Snov;Directrice;Atelier Snov;snov.example.test;lina;https://linkedin.com/in/lina-snov;lina@snov.example.test\n"
    ).encode("utf-8")
    explee_csv = (
        "Prénom;Nom;Intitulé de poste;Raison sociale;SIREN;Code NAF;E-mail;Linkedin Profil\n"
        "Omar;Explee;DAF;Industrie Explee;123456789;2511Z;omar@explee.example.test;https://linkedin.com/in/omar-explee\n"
    ).encode("utf-8-sig")
    gen_tsv = (
        "Nom complet\tEntreprise\tE-mail\tNotes privées\n"
        "شركة أطلس\tمجموعة المغرب\t=CMD|calc\t<b>Note XSS</b>\n"
        "Karim Safe\tAtlas Safe\tcontact@safe.example.test\t=1+1\n"
    ).encode("utf-8")
    xlsx_bytes = build_xlsx_bytes(
        {
            "Contacts": [
                ["Prénom", "Nom", "Entreprise", "E-mail"],
                ["Nadia", "Excel", "Excel SA", "nadia@excel.example.test"],
            ]
        }
    )

    files = [
        _file_spec("export_neutre_1.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, [row_diff_phones])),
        _file_spec("export_neutre_2.csv", snov_csv),
        _file_spec("export_neutre_3.csv", explee_csv),
        _file_spec("export_neutre_4.tsv", gen_tsv),
        _file_spec("export_neutre_5.xlsx", xlsx_bytes),
        _file_spec("vide.csv", b""),
    ]
    a = analyze_import_batch(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg, destination="private"
    )
    presets = {f["file_name"]: f["preset"] for f in a["files"]}
    assert presets["export_neutre_1.csv"] == "apollo"
    assert presets["export_neutre_2.csv"] == "snov"
    assert presets["export_neutre_3.csv"] == "explee"
    assert presets["export_neutre_4.tsv"] == "generic"
    assert presets["export_neutre_5.xlsx"] == "generic"
    assert any(f["file_name"] == "vide.csv" and f["status"] == "error" for f in a["files"])
    assert a["summary"]["rejected_rows_count"] == 1  # invalid email "=CMD|calc"

    # Generic email flagged & excluded from individual campaigns
    assert is_generic_email("contact@safe.example.test") is True
    assert is_generic_email("nadia@excel.example.test") is False
    safe_pv = next(p for p in a["preview_contacts"] if p["email"] == "contact@safe.example.test")
    assert safe_pv["campaign_admissible"] is False

    # Phone conflict surfaced with both numbers
    phone_c = [c for c in a["conflicts"] if c["kind"] == "phone_conflict"]
    assert len(phone_c) == 1
    assert {phone_c[0]["value_a"], phone_c[0]["value_b"]} == {"+212522111111", "+212522999999"}

    # Resolve with keep_both -> preserves BOTH switchboards + direct + mobile!
    resolutions = {phone_c[0]["conflict_id"]: "keep_both"}
    a_res = analyze_import_batch(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg,
        destination="private", resolutions=resolutions,
    )
    assert len([c for c in a_res["conflicts"] if c["kind"] == "phone_conflict"]) == 0
    commit_import_batch_sync(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg,
        destination="private", confirmed=True, expected_batch_hash=a_res["batch_hash"],
        idempotency_key="m18-mix-1", resolutions=resolutions,
    )
    p1 = directory.search(dir_path, {"keywords": "decideur1@atlas-1.example.test"})["items"][0]
    assert p1["company_phone"] == "+212522999999"
    assert p1["alt_company_phone"] == "+212522111111"
    assert p1["phone"] == "+212522888888"
    assert p1["mobile_phone"] == "+212661000001"


def test_m18_no_merge_on_name_generic_email_and_identity_conflict_plus_locks_optout(tmp_path):
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()

    # Pre-seed local directory with: 1 locked human edit + 1 opted_out + private note
    with directory.connect(dir_path, write=True) as db:
        directory.save(
            db,
            directory.normalize(
                {
                    "name": "Salma Local",
                    "title": "Titre Corrigé Humain",
                    "company": "Usine Privée",
                    "email": "salma@priv.example.test",
                    "notes": "NOTE_PRIVEE_INTACTE",
                    "unsubscribed": "yes",
                    "no_call": "yes",
                }
            ),
            "Saisie locale",
        )
        # Lock title manually
        row = db.execute("SELECT id, locked FROM cards").fetchone()
        db.execute("UPDATE cards SET locked = ? WHERE id = ?", (json.dumps(["title"]), row["id"]))

    # Two people with SAME name & DIFFERENT emails -> MUST remain 2 distinct records!
    # Two rows with SAME email & DIFFERENT LinkedIn -> MUST trigger identity_conflict!
    # Two contacts sharing info@same.example.test -> MUST NOT merge on generic email!
    rows = [
        _make_apollo_row(11, email="dupname1@a.example.test", linkedin="https://linkedin.com/in/j-dup-1"),
        _make_apollo_row(12, email="dupname2@b.example.test", linkedin="https://linkedin.com/in/j-dup-2"),
        _make_apollo_row(2, email="conflict@c.example.test", linkedin="https://linkedin.com/in/conf-a"),
        _make_apollo_row(2, email="conflict@c.example.test", linkedin="https://linkedin.com/in/conf-b"),
        _make_apollo_row(3, email="info@shared.example.test", linkedin="https://linkedin.com/in/gen-1"),
        _make_apollo_row(4, email="info@shared.example.test", linkedin="https://linkedin.com/in/gen-2"),
        _make_apollo_row(5, email="salma@priv.example.test", linkedin="https://linkedin.com/in/salma-new", notes="Note nouvelle"),
    ]
    rows[0]["First Name"] = rows[1]["First Name"] = "Jean"
    rows[0]["Last Name"] = rows[1]["Last Name"] = "Dupont"
    rows[4]["Title"] = "Directeur A"
    rows[5]["Title"] = "Directeur B"
    rows[6]["Title"] = "Titre Import Qui Ne Doit Pas Ecraser"
    rows[6]["Company Phone"] = "+212522777777"

    f = [_file_spec("conflicts.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, rows))]
    a = analyze_import_batch(files=f, directory_path=dir_path, sellbird_db_path=db_path, config=cfg)
    assert any(c["kind"] == "identity_conflict" for c in a["conflicts"])
    assert a["summary"]["local_conflict_count"] >= 1

    # Commit (conflict held safely, Salma's lock/opt-out/no_call/note preserved, empty company_phone filled!)
    commit_import_batch_sync(
        files=f, directory_path=dir_path, sellbird_db_path=db_path, config=cfg,
        confirmed=True, expected_batch_hash=a["batch_hash"], idempotency_key="m18-conf-1",
    )
    salma = directory.search(dir_path, {"keywords": "salma@priv.example.test"})["items"][0]
    assert salma["title"] == "Titre Corrigé Humain"
    assert salma["unsubscribed"] == "yes"
    assert salma["no_call"] == "yes"
    assert "NOTE_PRIVEE_INTACTE" in salma["notes"]
    assert salma["company_phone"] == "+212522777777"

    # Generic email contacts were NOT merged into 1!
    shared_items = directory.search(dir_path, {"keywords": "info@shared.example.test"})["items"]
    assert len(shared_items) == 2

    # Same name different emails were NOT merged!
    dup_items = directory.search(dir_path, {"keywords": "Jean Dupont"})["items"]
    assert len(dup_items) == 2


def test_m18_atomic_rollback_on_fault_and_clean_recovery(tmp_path):
    files = _make_six_apollo_files()
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()

    # Initialize schema then inject trigger failing on 10th card insert
    with directory.connect(dir_path, write=True) as db:
        db.execute(
            """CREATE TRIGGER fail_tenth BEFORE INSERT ON cards
               WHEN (SELECT COUNT(*) FROM cards) = 10
               BEGIN SELECT RAISE(ABORT, 'disk_fault'); END"""
        )

    a = analyze_import_batch(files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg)
    with pytest.raises(sqlite3.IntegrityError, match="disk_fault"):
        commit_import_batch_sync(
            files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg,
            confirmed=True, expected_batch_hash=a["batch_hash"], idempotency_key="m18-fault-1",
        )
    # ZERO partial writes!
    assert directory.search(dir_path, {})["total"] == 0

    # Remove fault -> clean retry succeeds with exact 56 records!
    with directory.connect(dir_path, write=True) as db:
        db.execute("DROP TRIGGER fail_tenth")
    c = commit_import_batch_sync(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg,
        confirmed=True, expected_batch_hash=a["batch_hash"], idempotency_key="m18-fault-1",
    )
    assert c["local_result"]["added"] == 56
    assert directory.search(dir_path, {})["total"] == 56


# ── 3. API Routes, Team Preview Scope, Context Change & Mission 17B Draft ────


def test_m18_api_offline_shared_preview_context_change_and_17b_campaign_draft(tmp_path, monkeypatch):
    store = SecretStore(backend=MemorySecretBackend())
    active_ctx = {"uid": "u1", "email": "u1@example.test", "team_id": "team-a"}
    seen_server_payloads: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "accounts:signInWithPassword" in url:
            return httpx.Response(200, json={"idToken": "fb-id", "refreshToken": "fb-r", "expiresIn": "3600"})
        if url.endswith("/auth/firebase/session"):
            return httpx.Response(200, json=_make_session_payload(active_ctx["uid"], active_ctx["email"], active_ctx["team_id"]))
        if url.endswith("/auth/team"):
            tid = json.loads(req.content)["team_id"]
            active_ctx["team_id"] = tid
            return httpx.Response(200, json=_make_session_payload(active_ctx["uid"], active_ctx["email"], tid)["session"])
        if url.endswith("/catalog/imports/preview"):
            body = json.loads(req.content)
            seen_server_payloads.append(body)
            return httpx.Response(200, json={"preview_hash": "srv-h-1", "total_rows": len(body["rows"]), "new_rows": len(body["rows"]), "duplicate_rows": 0})
        if url.endswith("/catalog/imports/commit"):
            body = json.loads(req.content)
            seen_server_payloads.append(body)
            return httpx.Response(200, json={"batch_id": f"b-srv-{len(seen_server_payloads)}", "status": "committed", "counters": {"created": len(body["rows"])}})
        raise AssertionError(f"Unexpected remote request: {req.method} {url}")

    cat_cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handler),
    )
    app, home, db_path, tok = _make_dashboard_app(tmp_path, cfg_catalog=cat_cfg)
    client = SharedCatalogClient(cat_cfg, profile_root=home.root, store=store)
    app.state.shared_catalog_client = client
    monkeypatch.setattr(dashboard, "DB_PATH", db_path)
    headers = {"Authorization": f"Bearer {tok}"}

    # Seed sellbird.db with 1 opted_out contact + 1 unrelated private contact (must NOT enter campaign!)
    async def _seed():
        st = StateManager(db_path=str(db_path))
        await st.init_db()
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, status, email_status) VALUES (?,?,?,?,?,?)",
                ("p-stop", "Ali", "Stop", "decideur2@atlas-2.example.test", "opted_out", "verified"),
            )
            conn.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, status, email_status) VALUES (?,?,?,?,?,?)",
                ("p-other", "Other", "Private", "other@private.example.test", "new", "verified"),
            )
            conn.commit()
    asyncio.run(_seed())

    rows = [
        _make_apollo_row(1, company_phone="+212522000001", notes="NOTE_ULTRA_PRIVEE"),
        _make_apollo_row(2, company_phone="+212522000002"),  # opted_out in sellbird.db -> excluded!
        _make_apollo_row(3, email="info@entreprise.example.test"),  # generic -> excluded!
    ]
    files = [_file_spec("lot.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, rows))]

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # 1. Offline -> server comparison says "Comparaison Lodége indisponible" (zero remote call!)
        rp_off = tc.post("/api/imports/batch/server-preview", headers=headers, json={"files": files})
        assert rp_off.status_code == 200
        assert rp_off.json()["available"] is False
        assert rp_off.json()["label"] == "Comparaison Lodége indisponible"
        assert seen_server_payloads == []

        # 2. Login Team A -> server preview strips ALL private fields & reports honest team scope!
        assert tc.post(
            "/api/shared-catalog/login/firebase",
            headers=headers,
            json={"email": "u1@example.test", "password": "Password123!", "service_url": OFFICIAL_LODEGE_CATALOG_URL},
        ).status_code == 200
        ra = tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "shared", "files": files})
        assert ra.status_code == 200
        aj = ra.json()
        assert aj["summary"]["distinct_contacts"] == 3
        assert aj["summary"]["campaign_admissible_count"] == 1
        assert aj["summary"]["campaign_excluded_count"] == 2

        rs = tc.post(
            "/api/imports/batch/server-preview",
            headers=headers,
            json={"files": files, "expected_team_id": "team-a", "expected_user_id": "u1"},
        )
        assert rs.status_code == 200
        assert "équipe uniquement" in rs.json()["label"]
        assert "NOTE_ULTRA_PRIVEE" not in json.dumps(seen_server_payloads[0])

        # 3. Team switch invalidates commit in old team space (409)
        assert tc.post("/api/shared-catalog/team", headers=headers, json={"team_id": "team-b"}).status_code == 200
        rc_bad = tc.post(
            "/api/imports/batch/commit",
            headers=headers,
            json={
                "destination": "shared", "files": files, "confirmed": True,
                "expected_batch_hash": aj["batch_hash"], "idempotency_key": "m18-api-1",
                "expected_team_id": "team-a", "expected_user_id": "u1",
            },
        )
        assert rc_bad.status_code == 409
        assert rc_bad.json()["error"] == "catalog_context_changed"

        # 4. Switch back to Team A -> commit WITH prepare_campaign=True creates Mission 17B draft!
        assert tc.post("/api/shared-catalog/team", headers=headers, json={"team_id": "team-a"}).status_code == 200
        rc = tc.post(
            "/api/imports/batch/commit",
            headers=headers,
            json={
                "destination": "shared", "files": files, "confirmed": True,
                "expected_batch_hash": aj["batch_hash"], "idempotency_key": "m18-api-2",
                "expected_team_id": "team-a", "expected_user_id": "u1",
                "prepare_campaign": True, "campaign_name": "Campagne Lot M18",
            },
        )
        assert rc.status_code == 200
        cj = rc.json()
        assert cj["import_committed"] is True
        draft = cj["campaign_draft"]
        assert draft is not None
        assert draft["campaign_id"].startswith("camp-wb-")
        assert draft["status"] == "draft"
        assert draft["recipient_count"] == 1  # ONLY decideur1! NOT p-stop, NOT generic, NOT p-other!

        # Verify ZERO outbox rows, ZERO sends, PRAGMA user_version == 23!
        with sqlite3.connect(db_path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 23
            assert conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0

        # 5. Simulate campaign draft failure AFTER commit -> import still committed, retryable!
        files2 = [_file_spec("lot2.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, [_make_apollo_row(9)]))]
        ra2 = tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "private", "files": files2})
        monkeypatch.setattr(
            "sellbird.campaign_workbench.create_import_workbench_draft",
            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("draft_boom")),
        )
        rc2 = tc.post(
            "/api/imports/batch/commit",
            headers=headers,
            json={
                "destination": "private", "files": files2, "confirmed": True,
                "expected_batch_hash": ra2.json()["batch_hash"], "idempotency_key": "m18-api-3",
                "prepare_campaign": True,
            },
        )
        assert rc2.status_code == 200
        assert rc2.json()["import_committed"] is True
        assert rc2.json()["campaign_draft"] is None
        assert "draft_boom" in rc2.json()["campaign_error"]
        assert len(rc2.json()["campaign_contacts"]) == 1

        # The default signed-in flow can contribute a previous local contact only
        # when the user includes it in the new, explicitly confirmed batch.
        rows3 = [_make_apollo_row(i, notes="NEVER_PUBLISH", mobile_phone="+212612000001") for i in range(1, 13)]
        rows3.append(_make_apollo_row(13, email="other@gmail.com"))
        data = {"files": [_file_spec("new.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, rows3))],
                "destination": "community"}
        seen_server_payloads.clear()
        plan = tc.post("/api/imports/batch/analyze", headers=headers, json=data).json()
        assert plan["import_terms_accepted"] is False
        marker = db_path.with_name("import-terms.txt")
        marker.write_bytes(b"lodege-import-v1")
        assert tc.post("/api/imports/batch/analyze", headers=headers, json=data).json()["import_terms_accepted"] is False
        marker.write_bytes(b"lodege-import-v2")
        plan = tc.post("/api/imports/batch/analyze", headers=headers, json=data).json()
        assert plan["import_terms_accepted"] is True
        local = tc.post("/api/imports/batch/analyze", headers=headers, json={**data, "destination": "private"})
        assert "import_terms_accepted" not in local.json()
        assert not seen_server_payloads
        # Row 2 opted out. Row 3 has the same profile as the earlier import
        # but a different address, so it must not enter the database either.
        assert plan["community_count"] == 11
        data.update(confirmed=True, expected_batch_hash=plan["batch_hash"], idempotency_key="m18-community-1",
                    expected_team_id="team-a", expected_user_id="u1", context_epoch=client.context_epoch - 1)
        def submit():
            return tc.post("/api/imports/batch/commit", headers=headers, json=data)
        assert submit().status_code == 409
        assert not seen_server_payloads
        data["context_epoch"] = client.context_epoch
        result = submit()
        assert result.status_code == 200, result.text
        receipt = result.json()["shared_result"]
        assert receipt["submitted"] == receipt["counters"]["created"] == 11
        assert len(receipt["batch_ids"]) == 2
        assert [len(p["rows"]) for p in seen_server_payloads] == [10, 1]
        assert all(p["source_code"] == "user_import_lodege_pro_v1" for p in seen_server_payloads)
        for private in ("NEVER_PUBLISH", "612000001", "gmail.com", "decideur2@", "decideur3@", "private.example.test"):
            assert private not in json.dumps(seen_server_payloads)
        assert submit().status_code == 200
        assert len(seen_server_payloads) == 2


# ── 4. Real Client Chrome E2E (6 Apollo CSVs -> 129->56 -> Draft Workbench) ──


@pytest.fixture(scope="module")
def chrome_browser():
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge"):
            try:
                b = p.chromium.launch(channel=ch)
                break
            except Exception:
                continue
        if b is None:
            pytest.skip("Neither Chrome nor Edge available")
        yield b
        b.close()


def test_m18_chrome_e2e_6_apollo_files_standard_and_premium_captures(chrome_browser, tmp_path):
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()

    six_files = _make_six_apollo_files()
    # Build Playwright file payloads from the exact 6 Apollo CSV fixtures
    pw_files = [
        {"name": f["file_name"], "mimeType": "text/csv", "buffer": base64.b64decode(f["content_base64"])}
        for f in six_files
    ]

    page = chrome_browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    replies = _rich_replies(shared_status="authenticated")
    replies["/api/shared-catalog/status"]["session"]["user_id"] = "u1"
    replies["/api/shared-catalog/status"]["context_epoch"] = 3
    replies["/api/campaigns"] = []
    replies["/api/outbox"] = {"pending": [], "pending_total": 0, "approved": [], "sent": [], "paused": ""}
    errors, blocked = _setup_routes(page, replies)

    state_box = {"committed": None}

    def _batch_route(route):
        path = route.request.url.split("?")[0].replace(ORIGIN, "")
        body = route.request.post_data_json or {}
        if path == "/api/imports/batch/analyze":
            res = analyze_import_batch(
                files=body.get("files") or [],
                directory_path=dir_path,
                sellbird_db_path=db_path,
                config=cfg,
                destination=body.get("destination") or "private",
                resolutions=body.get("resolutions"),
            )
            route.fulfill(json={"success": True, **res})
            return
        if path == "/api/imports/batch/commit":
            state_box["name"] = body.get("campaign_name")
            assert body["destination"] == "community"
            assert body["expected_user_id"] == "u1" and body["expected_team_id"] == "team-1"
            def receive(payload, **kw):
                assert payload["source_code"] == "user_import_lodege_pro_v1"
                return {"status": "committed", "batch_id": kw["idempotency_key"],
                        "counters": {"created": len(payload["rows"])}}
            res = commit_import_batch_sync(
                shared_client=SimpleNamespace(context_epoch=3, commit_import=receive),
                owner_context={"authenticated": True, "user_id": "u1", "team_id": "team-1"},
                expected_team_id=body["expected_team_id"], expected_user_id=body["expected_user_id"],
                context_epoch=body["context_epoch"],
                files=body.get("files") or [],
                directory_path=dir_path,
                sellbird_db_path=db_path,
                config=cfg,
                destination=body.get("destination") or "private",
                confirmed=body.get("confirmed") is True,
                expected_batch_hash=body.get("expected_batch_hash") or "",
                idempotency_key=body.get("idempotency_key") or "",
                resolutions=body.get("resolutions"),
            )
            state_box["committed"] = res
            draft = None
            if body.get("prepare_campaign"):
                draft = {"campaign_id": "camp-wb-m18-e2e", "recipient_count": res["summary"]["campaign_admissible_count"]}
            route.fulfill(json={**res, "import_committed": True, "campaign_draft": draft, "campaign_error": ""})
            return
        route.fallback()

    page.route("**/api/imports/batch/**", _batch_route)
    page.route(
        "**/api/campaigns/camp-wb-m18-e2e/**",
        lambda route: route.fulfill(
            json={
                "success": True,
                "campaign_id": "camp-wb-m18-e2e",
                "name": "Lot Apollo 56 contacts",
                "status": "draft",
                "display_state": "draft",
                "outbox_counts": {"pending_review": 0, "scheduled": 0, "queued": 0, "sent": 0, "failed": 0, "total": 0},
                "objective": "commercial",
                "source_origin": "import_draft_private",
                "requires_explicit_confirmation": True,
                "sender_mailbox_id": "",
                "schedule_mode": "immediate",
                "scheduled_local": "",
                "scheduled_timezone": "Africa/Casablanca",
                "follow_ups_enabled": False,
                "sequence": [{"step": 1, "delay_days": 0, "subject": "Échange {{company}}", "body": "Bonjour {{first_name}}"}],
                "draft_revision": 1,
                "confirmation_hash": "h-m18-e2e",
                "eligibility": {"selected_count": 56, "eligible_count": 56, "excluded_count": 0, "eligible": [{"ref": "r1", "full_name": "Prénom1 Fictif1", "first_name": "Prénom1", "email": "decideur1@atlas-1.example.test", "company": "Usine Atlas 1", "title": "Responsable maintenance"}], "excluded": []},
                "capabilities": {"email_enabled": True, "provider": "smtp", "is_native": True, "sending_paused": False, "sending_mode": "approval", "require_approval": True, "can_send_now": False, "blockers": [{"code": "no_mailbox_connected", "message": "Aucune boîte connectée"}], "available_mailboxes": [], "daily_cap": 50, "sent_today": 0, "remaining_today": 50, "follow_ups_supported": True, "default_timezone": "Africa/Casablanca", "pc_must_stay_active": True, "footer": "", "ai_available": False},
            }
        ),
    )

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    with page.expect_file_chooser() as picker:
        page.click("#sc-open-import-btn")
    expect(page.locator("#import-choice")).to_be_hidden()
    picker.value.set_files(pw_files)
    expect(page.locator("#dir-uploader")).to_be_visible()
    expect(page.locator("#dir-batch-panel")).to_be_visible(timeout=10000)
    expect(page.locator("#dir-batch-panel")).to_contain_text("129")
    expect(page.locator("#dir-batch-panel")).to_contain_text("73")
    expect(page.locator("#dir-batch-panel")).to_contain_text("56")
    expect(page.locator("#dir-batch-panel")).to_contain_text("46")
    expect(page.locator("#dir-batch-panel")).to_contain_text("Comparaison Lodége indisponible")
    page.screenshot(path=str(CAPTURES_DIR / "01_lot_6_apollo_standard_1366x768.png"))

    # Switch to Premium violet at 1093x614 and inspect readability
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("document.documentElement.dataset.ui = 'premium'")
    page.screenshot(path=str(CAPTURES_DIR / "02_lot_6_apollo_premium_1093x614.png"))

    # Confirm once & click "Importer et préparer une campagne" -> opens Mission 17B workbench!
    page.fill("[data-ib-camp-name]", 'Test "lot"')
    assert page.locator(".ib-chk").evaluate("""e => {
      const c=e.querySelector('input').getBoundingClientRect(), s=e.querySelector('span').getBoundingClientRect();
      return c.right <= s.left && Math.abs(c.top-s.top)<8;
    }""")
    page.locator(".ib-chk span").click()
    expect(page.locator("[data-ib-confirm-chk]")).to_be_checked()
    expect(page.locator("[data-ib-camp-name]")).to_have_value('Test "lot"')
    page.click("[data-ib-commit-camp]")
    expect(page.locator("#cw-container")).to_be_visible(timeout=10000)
    assert state_box["committed"]["local_result"]["added"] == 56
    assert state_box["committed"]["shared_result"]["submitted"] == 56
    assert state_box["name"] == 'Test "lot"'
    page.screenshot(path=str(CAPTURES_DIR / "03_brouillon_campagne_56_premium_1093x614.png"))

    assert not errors and not blocked
    page.close()
