"""Mission 19 (19A + 19B) — Universal account-free import, hardened local quality control,
persistent offline sync queue, automatic resume, and UI verification (T01-T10, T12-T19, T22-T25).

Strict guarantees:
- Isolated temporary profiles and SQLite databases (`PRAGMA user_version == 23` preserved on `sellbird.db`).
- Synthetic fictional data only (zero real contacts, zero network calls outside httpx.MockTransport).
- Captures screenshots to `LODEGE_QA_CAPTURE_DIR/mission-19` (outside Git).
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import sqlite3
import zipfile
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth, directory
from sellbird.community_sync import (
    COMMUNITY_SAFE_FIELDS,
    flush_sync_queue,
    get_sync_status,
    recover_interrupted_sync_jobs,
)
from sellbird.config import (
    ChannelsConfig,
    EmailChannelConfig,
    ICPConfig,
    PersonaConfig,
    ProductConfig,
    SellbirdConfig,
)
from sellbird.import_batch import (
    analyze_import_batch,
    build_community_rows,
    commit_import_batch_sync,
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
from tests.test_mission18_imports import (
    APOLLO_72_HEADERS,
    _file_spec,
    _make_apollo_row,
    _make_six_apollo_files,
    _rows_to_csv_bytes,
)

CAPTURES_DIR = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", ".qa-captures")) / "mission-19"
FAKE_FB_KEY = "AIzaSyFakeMission19KeyForLocalTests_0123456"


def _make_config() -> SellbirdConfig:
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


def _make_app(tmp_path: Path, *, cat_cfg: SharedCatalogConfig | None = None):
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
    if cat_cfg is not None:
        app.state.shared_catalog_config = cat_cfg
    return app, home, db_path, backend, user_store.get()


def _make_visitor_client(home: Home, backend: MemorySecretBackend, handler):
    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handler),
    )
    store = SecretStore(backend=backend)
    return cfg, SharedCatalogClient(cfg, profile_root=home.root, store=store)


# ── T13: File Security Hardening (EXE, ZIP bomb, macro XLSX, XXE, HTML, formulas) ─


def test_t13_file_security_rejects_disguised_malicious_and_corrupted_files():
    # EXE renamed .csv
    with pytest.raises(ValueError, match="Exécutable Windows"):
        parse_import_file(file_name="contacts.csv", raw_bytes=b"MZ\x90\x00\x03\x00\x00\x00fake-exe")

    # PDF renamed .csv
    with pytest.raises(ValueError, match="PDF"):
        parse_import_file(file_name="contacts.csv", raw_bytes=b"%PDF-1.7\n1 0 obj\n")

    # Legacy binary .xls renamed .xlsx
    with pytest.raises(ValueError, match="Ancien format binaire Office"):
        parse_import_file(file_name="contacts.xlsx", raw_bytes=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1payload")

    # HTML/script disguised as .csv
    with pytest.raises(ValueError, match="HTML/XML"):
        parse_import_file(file_name="contacts.csv", raw_bytes=b"<html><script>alert(1)</script></html>")

    # Plain CSV renamed .xlsx
    with pytest.raises(ValueError, match="signature Excel absente"):
        parse_import_file(file_name="fake.xlsx", raw_bytes=b"Name;Email\nAli;ali@atlas.example.test\n")

    # Valid ZIP renamed .csv
    valid_xlsx = build_xlsx_bytes({"Feuille": [["Company", "Email"], ["Atlas", "a@atlas.example.test"]]})
    with pytest.raises(ValueError, match="archive ZIP/Excel déguisée"):
        parse_import_file(file_name="disguised.csv", raw_bytes=valid_xlsx)

    # NUL bytes in CSV (both import_parser and directory._decode_csv_text)
    with pytest.raises(ValueError, match="binaire"):
        parse_import_file(file_name="nul.csv", raw_bytes=b"Name;Email\nAli\x00;a@atlas.example.test\n")
    with pytest.raises(ValueError, match="binaire"):
        directory._decode_csv_text(b"Name;Email\nAli\x00;a@atlas.example.test\n")

    # XLSX containing VBA macros (vbaProject.bin)
    macro_buf = io.BytesIO()
    with zipfile.ZipFile(macro_buf, "w") as zf:
        with zipfile.ZipFile(io.BytesIO(valid_xlsx), "r") as src:
            for item in src.infolist():
                zf.writestr(item, src.read(item.filename))
        zf.writestr("xl/vbaProject.bin", b"fake-macro-binary")
    with pytest.raises(ValueError, match="macros"):
        parse_import_file(file_name="macro.xlsx", raw_bytes=macro_buf.getvalue())

    # XLSX containing XXE <!DOCTYPE ...>
    xxe_buf = io.BytesIO()
    with zipfile.ZipFile(xxe_buf, "w") as zf:
        with zipfile.ZipFile(io.BytesIO(valid_xlsx), "r") as src:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename == "xl/workbook.xml":
                    data = b'<!DOCTYPE foo [<!ENTITY xxe "boom">]>' + data
                zf.writestr(item, data)
    with pytest.raises(ValueError, match="XML dangereuse"):
        parse_import_file(file_name="xxe.xlsx", raw_bytes=xxe_buf.getvalue())

    # XLSX high compression ratio zip bomb (2 MB of zeros compresses tightly)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        with zipfile.ZipFile(io.BytesIO(valid_xlsx), "r") as src:
            for item in src.infolist():
                zf.writestr(item, src.read(item.filename))
        zf.writestr("xl/worksheets/big.xml", b"A" * (2 * 1024 * 1024))
    with pytest.raises(ValueError, match="taux de compression"):
        parse_import_file(file_name="bomb.xlsx", raw_bytes=bomb_buf.getvalue())


# ── T14 & T15: Quality Filtering, Normalization & Private Field Exclusion ─────


def test_t14_t15_quality_control_normalization_and_private_exclusion(tmp_path):
    rows = [
        _make_apollo_row(1, company_phone="+212522000001", mobile_phone="+212611223344", notes="SECRET_NOTE_1"),
        _make_apollo_row(2, email="user@mailinator.com"),  # disposable -> rejected
        _make_apollo_row(3, email="test@test.com"),  # artificial -> rejected
        _make_apollo_row(4, email="bad..email@atlas.example.test"),  # invalid syntax -> rejected
        _make_apollo_row(5, email="ok@atlas-5.example.test"),
    ]
    # Inject zero-width char and placeholder name
    rows[4]["First Name"] = "Salma\u200b"
    rows[4]["Last Name"] = "Benali"
    rows.append(_make_apollo_row(6))
    rows[-1]["First Name"] = "John"
    rows[-1]["Last Name"] = "Doe"  # placeholder -> rejected
    rows.append(_make_apollo_row(7))
    rows[-1]["First Name"] = "123456"
    rows[-1]["Last Name"] = ""  # pure digits -> rejected
    # Corporate email without explicit website/domain should derive corporate domain cleanly
    no_dom = _make_apollo_row(8, email="karim@soc-maroc.example.test", linkedin="")
    no_dom["Website"] = ""
    rows.append(no_dom)
    # Formula injection neutralized
    rows[0]["Title"] = "=CMD|' /C calc'!A0"

    files = [_file_spec("qual.csv", _rows_to_csv_bytes(APOLLO_72_HEADERS, rows))]
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()

    analysis = analyze_import_batch(
        files=files, directory_path=dir_path, sellbird_db_path=db_path, config=cfg, destination="community"
    )
    assert not dir_path.exists()
    assert analysis["summary"]["rejected_rows_count"] == 5
    assert analysis["summary"]["distinct_contacts"] == 3
    assert analysis["community_count"] == 3

    # Verify zero private fields leak into community rows
    plan_rows = build_community_rows(
        [
            {
                "record": {
                    "name": "Salma Benali", "company": "Atlas", "domain": "",
                    "email": "salma@atlas.example.test", "title": "DRH",
                    "country": "Morocco", "city": "Casablanca",
                    "notes": "SUPER_PRIVATE", "phone": "+212600000000", "mobile_phone": "+212699999999",
                    "custom_fields": {"secret": "XYZ"}, "campaign_admissible": True,
                },
                "local_status": "new", "campaign_admissible": True,
            }
        ]
    )
    assert len(plan_rows) == 1
    assert set(plan_rows[0].keys()).issubset(COMMUNITY_SAFE_FIELDS)
    assert plan_rows[0]["domain"] == "atlas.example.test"
    assert plan_rows[0]["work_country"] == "MA"
    assert "SUPER_PRIVATE" not in json.dumps(plan_rows)
    assert "699999999" not in json.dumps(plan_rows)


# ── T01–T04, T05–T10, T12, T16–T19, T22, T23: Full Visitor Offline & Sync Lifecycle ─


@pytest.mark.parametrize("partial", [False, True])
def test_t01_to_t23_visitor_import_offline_sync_resume_and_terms(tmp_path, monkeypatch, partial):
    sent_guest_calls: list[dict] = []
    mode = {"offline": True, "drop_after_write": False}

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "accounts:signUp" in url:
            return httpx.Response(200, json={"idToken": "guest-jwt-1", "refreshToken": "guest-r-1", "expiresIn": "3600"})
        if url.endswith("/trial/imports/commit"):
            if mode["offline"]:
                raise httpx.ConnectError("offline")
            payload = json.loads(req.content)
            # T22: raw file bytes / private fields must NEVER appear
            raw_txt = json.dumps(payload)
            assert "content_base64" not in raw_txt
            assert "SECRET_VISITOR_NOTE" not in raw_txt
            assert "612345678" not in raw_txt
            assert set(payload.keys()) == {"idempotency_key", "rows"}
            sent_guest_calls.append(payload)
            if mode["drop_after_write"]:
                mode["drop_after_write"] = False
                raise httpx.ReadTimeout("lost response after server commit")
            return httpx.Response(
                200,
                json={
                    "status": "committed",
                    "batch_id": f"vb-{len(sent_guest_calls)}",
                    "replayed": False,
                    "received": len(payload["rows"]),
                    "accepted": len(payload["rows"]) - int(partial),
                    "rejected": int(partial),
                    "row_errors": [{"row_number": payload["rows"][0]["row_number"]}] if partial else [],
                },
            )
        raise AssertionError(f"Unexpected remote call: {req.method} {url}")

    app, home, db_path, backend, tok = _make_app(tmp_path)
    cat_cfg, client = _make_visitor_client(home, backend, handler)
    app.state.shared_catalog_config = cat_cfg
    app.state.shared_catalog_client = client
    monkeypatch.setattr(dashboard, "DB_PATH", db_path)
    headers = {"Authorization": f"Bearer {tok}"}

    # Initialize sellbird.db & simulate visitor with exhausted 20/20 discovery quota
    asyncio.run(StateManager(db_path=str(db_path)).init_db())
    client._write_trial_meta(remaining=0, trial_limit=20)

    # T01 + T02 + T03 + T08 + T09: 6-file Apollo reference (129 -> 56 distinct, 73 dupes) + XLSX visitor import
    six_files = _make_six_apollo_files()
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # T23: Check import-terms.txt versioning for visitor vs member
        marker = db_path.with_name("import-terms.txt")
        ra = tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "community", "files": six_files})
        assert ra.status_code == 200
        assert ra.json()["import_terms_accepted"] is False
        marker.write_bytes(b"lodege-import-v2")
        assert tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "community", "files": six_files}).json()["import_terms_accepted"] is False
        marker.write_bytes(b"lodege-import-v3")
        ra_v3 = tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "community", "files": six_files}).json()
        assert ra_v3["import_terms_accepted"] is True
        assert ra_v3["summary"]["total_rows"] == 129
        assert ra_v3["summary"]["distinct_contacts"] == 56
        assert ra_v3["summary"]["duplicate_occurrences"] == 73
        assert ra_v3["summary"]["switchboards_preserved"] == 46
        assert ra_v3["community_count"] == 56
        assert sent_guest_calls == []  # ZERO network calls during analysis!

        # T04 + T05 + T19: Commit OFFLINE with quota exhausted + prepare campaign draft (0 sends!)
        rc = tc.post(
            "/api/imports/batch/commit",
            headers=headers,
            json={
                "destination": "community",
                "files": six_files,
                "confirmed": True,
                "expected_batch_hash": ra_v3["batch_hash"],
                "idempotency_key": "m19-visitor-offline-1",
                "prepare_campaign": True,
                "campaign_name": "Campagne visiteur hors ligne",
            },
        )
        assert rc.status_code == 200, rc.text
        cj = rc.json()
        assert cj["local_result"]["added"] == 56
        assert cj["sync_state"] == "pending"
        assert cj["sync_scope"] == "visitor"
        assert cj["shared_result"] is None
        assert cj["sync_summary"]["pending_rows"] == 56
        assert cj["sync_summary"]["pending_chunks"] == 6
        assert cj["campaign_draft"]["recipient_count"] == 56
        assert sent_guest_calls == []

        # T16: Double-click replay with same idempotency_key -> replayed=True, 0 duplicates
        rc_dup = tc.post(
            "/api/imports/batch/commit",
            headers=headers,
            json={
                "destination": "community",
                "files": six_files,
                "confirmed": True,
                "expected_batch_hash": ra_v3["batch_hash"],
                "idempotency_key": "m19-visitor-offline-1",
            },
        )
        assert rc_dup.status_code == 200
        assert rc_dup.json()["replayed"] is True
        assert directory.search(db_path.with_name(directory.FILE), {})["total"] == 56

        # T18: Opt out decideur1 BEFORE sync resumes -> must NEVER be transmitted!
        with directory.connect(db_path.with_name(directory.FILE), write=True) as db:
            db.execute(
                "UPDATE cards SET contact_state='blocked' WHERE email='decideur1@atlas-1.example.test'"
            )

        # T07: Simulate abrupt close leaving one chunk stuck in 'syncing'
        with directory.connect(db_path.with_name(directory.FILE), write=True) as db:
            db.execute(
                "UPDATE community_sync_queue SET status='syncing' WHERE operation_id='m19-visitor-offline-1:pro:0'"
            )
        recovered = recover_interrupted_sync_jobs(db_path.with_name(directory.FILE))
        assert recovered == 1

        # T06 + T17: Reconnect with lost response on first attempt -> stays pending, next flush succeeds cleanly
        mode["offline"] = False
        mode["drop_after_write"] = True
        rf1 = tc.post("/api/imports/sync/flush", headers=headers, json={"force_due": True})
        assert rf1.status_code == 200
        assert rf1.json()["state"] == "pending"

        # Retry flush -> all 6 chunks synced, decideur1 excluded!
        rf2 = tc.post("/api/imports/sync/flush", headers=headers, json={"force_due": True})
        assert rf2.status_code == 200
        if partial:
            assert rf2.json()["state"] == "needs_correction"
            with directory.connect(db_path.with_name(directory.FILE), write=False) as db:
                retained = [json.loads(r[0]) for r in db.execute(
                    "SELECT payload_json FROM community_sync_queue WHERE status='needs_correction'")]
            assert retained and all(len(rows) == 1 for rows in retained)
            assert {rows[0]["email"] for rows in retained} == {
                call["rows"][0]["email"] for call in sent_guest_calls}
            return
        assert rf2.json()["state"] == "synced"
        all_sent_emails = {
            r.get("email") for call in sent_guest_calls for r in call["rows"] if r.get("email")
        }
        assert "decideur1@atlas-1.example.test" not in all_sent_emails
        assert "decideur2@atlas-2.example.test" in all_sent_emails

        # Payloads purged after confirmation!
        with directory.connect(db_path.with_name(directory.FILE), write=False) as db:
            payloads = [r[0] for r in db.execute("SELECT payload_json FROM community_sync_queue WHERE status='synced'").fetchall()]
            assert payloads and all(p == "[]" for p in payloads)

        # T02: Standalone XLSX visitor import with private notes/phone
        xlsx_bytes = build_xlsx_bytes(
            {
                "Prospects": [
                    ["Entreprise", "Nom complet", "Poste", "E-mail", "Pays", "Ville", "Téléphone direct", "Notes"],
                    ["Industrie X", "Youssef Test", "DRH", "youssef@ind-x.example.test", "Morocco", "Rabat", "+212612345678", "SECRET_VISITOR_NOTE"],
                ]
            }
        )
        xlsx_files = [_file_spec("prospects.xlsx", xlsx_bytes)]
        rx_a = tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "community", "files": xlsx_files}).json()
        assert rx_a["summary"]["distinct_contacts"] == 1
        assert rx_a["community_count"] == 1
        rx_c = tc.post(
            "/api/imports/batch/commit",
            headers=headers,
            json={
                "destination": "community",
                "files": xlsx_files,
                "confirmed": True,
                "expected_batch_hash": rx_a["batch_hash"],
                "idempotency_key": "m19-xlsx-1",
            },
        )
        assert rx_c.status_code == 200
        assert rx_c.json()["sync_state"] == "synced"
        assert rx_c.json()["shared_result"]["accepted"] == 1

        # T10 + T12: Re-import exact same XLSX -> 0 added, 1 unchanged
        rx_a2 = tc.post("/api/imports/batch/analyze", headers=headers, json={"destination": "community", "files": xlsx_files}).json()
        assert rx_a2["summary"]["new_count"] == 0
        assert rx_a2["summary"]["unchanged_count"] == 1

        # Verify sellbird.db PRAGMA user_version == 23 and ZERO emails sent!
        with sqlite3.connect(db_path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 23
            assert conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0

        # T21: Verify member chunk is NEVER sent while anonymous/unauthenticated
        with directory.connect(db_path.with_name(directory.FILE), write=True) as db:
            db.execute(
                """
                INSERT INTO community_sync_queue (
                    operation_id, batch_id, scope_kind, owner_user_id, owner_team_id,
                    service_url, source_code, payload_json, row_count,
                    status, attempts, next_retry_at, created_at, updated_at
                ) VALUES ('mem-op-1', 'mem-bat-1', 'member', 'user-a', 'team-a', ?, 'user_import_lodege_pro_v1',
                          '[{"row_number":1,"full_name":"Mem","company_name":"Co","email":"m@co.example.test"}]',
                          1, 'pending', 0, '', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
                """,
                (OFFICIAL_LODEGE_CATALOG_URL,),
            )
        before_calls = len(sent_guest_calls)
        rf_iso = tc.post("/api/imports/sync/flush", headers=headers, json={"force_due": True}).json()
        assert len(sent_guest_calls) == before_calls
        assert rf_iso["processed"] == 0


# ── T24 & T25: Playwright E2E — Visitor Account-Free Import in Standard & Premium (FR/EN) ─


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


def test_t24_t25_visitor_offline_import_standard_premium_fr_en_captures(chrome_browser, tmp_path):
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    dir_path = tmp_path / directory.FILE
    db_path = tmp_path / "sellbird.db"
    cfg = _make_config()
    six_files = _make_six_apollo_files()
    pw_files = [
        {"name": f["file_name"], "mimeType": "text/csv", "buffer": base64.b64decode(f["content_base64"])}
        for f in six_files
    ]

    page = chrome_browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    replies = _rich_replies(shared_status="offline")
    replies["/api/shared-catalog/status"] = {
        "enabled": True, "authenticated": False, "state_kind": "unauthenticated", "context_epoch": 1,
    }
    replies["/api/imports/sync/status"] = {
        "success": True, "state": "idle",
        "summary": {"pending_chunks": 0, "syncing_chunks": 0, "synced_chunks": 0, "needs_correction_chunks": 0, "pending_rows": 0, "synced_rows": 0, "needs_correction_rows": 0},
        "last_message": "",
    }
    errors, blocked = _setup_routes(page, replies)

    def _batch_route(route):
        path = route.request.url.split("?")[0].replace(ORIGIN, "")
        body = route.request.post_data_json or {}
        if path == "/api/imports/batch/analyze":
            res = analyze_import_batch(
                files=body.get("files") or [],
                directory_path=dir_path,
                sellbird_db_path=db_path,
                config=cfg,
                destination=body.get("destination") or "community",
                resolutions=body.get("resolutions"),
            )
            # Simulate Setup v3 terms accepted -> ZERO extra confirmation checkbox!
            res["import_terms_accepted"] = True
            route.fulfill(json={"success": True, **res})
            return
        if path == "/api/imports/batch/commit":
            res = commit_import_batch_sync(
                files=body.get("files") or [],
                directory_path=dir_path,
                sellbird_db_path=db_path,
                config=cfg,
                destination="community",
                confirmed=True,
                expected_batch_hash=body.get("expected_batch_hash") or "",
                idempotency_key=body.get("idempotency_key") or "",
                shared_client=None,  # offline visitor!
                owner_context={"authenticated": False},
            )
            route.fulfill(json={**res, "import_committed": True, "campaign_draft": None, "campaign_error": ""})
            return
        route.fallback()

    page.route("**/api/imports/batch/**", _batch_route)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")

    # Visitor clicks "Importer un fichier" -> opens file chooser directly (NO #import-choice!)
    with page.expect_file_chooser() as picker:
        page.click("#sc-open-import-btn")
    expect(page.locator("#import-choice")).to_be_hidden()
    picker.value.set_files(pw_files)
    expect(page.locator("#dir-batch-panel")).to_be_visible(timeout=10000)
    expect(page.locator("[data-ib-sharing]")).to_contain_text("Synchronisation automatique")
    expect(page.locator("[data-ib-confirm-chk]")).to_have_count(0)  # v3 terms already accepted!
    expect(page.locator("[data-ib-commit-only]")).to_be_enabled()
    expect(page.locator("#dir-batch-panel")).to_contain_text("129")
    expect(page.locator("#dir-batch-panel")).to_contain_text("73")
    expect(page.locator("#dir-batch-panel")).to_contain_text("56")
    page.screenshot(path=str(CAPTURES_DIR / "01_visiteur_apercu_standard_1366x768_fr.png"))

    # Switch to Premium violet at 1093x614
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("document.documentElement.dataset.ui = 'premium'")
    page.screenshot(path=str(CAPTURES_DIR / "02_visiteur_apercu_premium_1093x614_fr.png"))

    # Commit offline -> displays honest "Importé" + "En attente de synchronisation" (zero jargon!)
    page.click("[data-ib-commit-only]")
    expect(page.locator("[data-ib-local-state='imported']")).to_be_visible(timeout=10000)
    expect(page.locator("[data-ib-sync-state='pending']")).to_be_visible()
    expect(page.locator("[data-ib-retry-sync]")).to_be_visible()
    txt = page.locator("#dir-batch-panel").inner_text().lower()
    for jargon in ("postgresql", "neon", "firebase", "cloud run"):
        assert jargon not in txt
    page.screenshot(path=str(CAPTURES_DIR / "03_visiteur_attente_sync_premium_1093x614_fr.png"))

    # Verify English UI translation cleanly on a fresh visitor viewport
    page.evaluate("window.sellbirdI18n.setLang('en')")
    page.set_viewport_size({"width": 1366, "height": 768})
    page.evaluate("document.documentElement.dataset.ui = 'standard'")
    page.click("[data-ib-reset]")
    page.set_input_files("[data-ib-add-input]", pw_files)
    expect(page.locator("[data-ib-sharing]")).to_contain_text("Automatic sync")
    page.screenshot(path=str(CAPTURES_DIR / "04_visiteur_apercu_standard_1366x768_en.png"))

    assert not errors and not blocked
    page.close()
