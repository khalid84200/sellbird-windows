"""Mission 10 client-only tests (zero PostgreSQL, zero catalog_service, zero authlib).

Verifies:
- CSV (comma/semicolon), delimited TXT (tab), and multi-sheet XLSX parsing (stdlib only!).
- Accents, Arabic, `+` phone numbers, leading-zero IDs, Excel title row before headers,
  zip-bomb size cap, formula-injection neutralization.
- Apollo, Snov.io, and Explee header auto-detection and mapping.
- Blank CSV & XLSX template generators (headers only, zero contact data).
- Local FR & EN prefix role suggestions for `resp`, `dir`, `tech` (zero network, zero contacts).
- Strict anti-export on ALL historical routes (403) + CRM provenance + team-original restitution
  excluding shared catalog cards AND catalog-enriched fields even after selection or merge.
"""

from __future__ import annotations

import asyncio
import csv
import io
import zipfile

import pytest

from sellbird.catalog_provenance import (
    export_team_original_restitution_csv,
    save_catalog_person_to_crm,
)
from sellbird.import_parser import (
    apply_mapping_to_rows,
    build_xlsx_bytes,
    generate_blank_csv_template,
    generate_blank_xlsx_template,
    parse_import_file,
    sanitize_imported_cell,
)
from sellbird.models.prospect import Prospect
from sellbird.shared_catalog import suggest_local_roles
from sellbird.state import StateManager
from tests.test_dashboard_signals import client  # noqa: F401


def test_parse_apollo_csv_preserves_accents_arabic_plus_phones_leading_zeros_and_neutralizes_formulas():
    csv_text = (
        "First Name,Last Name,Title,Company Name for Emails,Website,Company Country,City,ICE,Email,Work Direct Phone,Person LinkedIn Url,Notes\r\n"
        "Salma,Mansouri,Responsable maintenance,شركة طنجة للصناعة,https://tanger.example.test,MA,Tanger,001458900000042,s.mansouri@tanger.example.test,+212661998877,https://linkedin.com/in/salma-m,=CMD|' /C calc'!A0\r\n"
    )
    parsed = parse_import_file(file_name="apollo_export.csv", raw_bytes=csv_text.encode("utf-8-sig"))
    assert parsed.file_format == "csv"
    assert parsed.delimiter == ","
    assert parsed.detected_preset == "apollo"
    assert parsed.recommended_source_code == "user_import_apollo"
    assert parsed.total_data_rows == 1

    mapped = apply_mapping_to_rows(parsed, parsed.suggested_mapping)
    row = mapped[0]
    assert row["company_name"] == "شركة طنجة للصناعة"
    assert row["registry_id"] == "001458900000042"
    assert row["registry_scheme"] == "ICE"
    assert row["phone"] == "+212661998877"
    assert row["phone_private"] is True
    assert row["notes"].startswith("'=")  # Formula injection neutralized!


def test_parse_snov_txt_and_explee_xlsx_with_title_banner_and_multiple_sheets():
    # Snov.io tab-delimited TXT
    snov_txt = (
        "First Name\tLast Name\tPosition\tCompany Name\tCompany URL\tCountry\tCity\tEmail\tSocial URL\r\n"
        "Marc\tLefèvre\tDirecteur technique\tWallonie Usinage SA\thttps://wallonie.example.test\tBE\tLiège\tm.lefevre@wallonie.example.test\thttps://linkedin.com/in/marc-lefevre\r\n"
    )
    parsed_snov = parse_import_file(file_name="snov_be.txt", raw_bytes=snov_txt.encode("utf-8"))
    assert parsed_snov.file_format == "txt"
    assert parsed_snov.delimiter == "\t"
    assert parsed_snov.detected_preset == "snov"
    assert parsed_snov.recommended_source_code == "user_import_snov"
    rows_snov = apply_mapping_to_rows(parsed_snov, parsed_snov.suggested_mapping)
    assert rows_snov[0]["last_name"] == "Lefèvre"
    assert rows_snov[0]["work_city"] == "Liège"

    # Explee multi-sheet XLSX with title banner on row 1 and real headers on row 2
    xlsx_bytes = build_xlsx_bytes(
        {
            "Notes": [["Feuille d'accueil"]],
            "Prospects_Explee": [
                ["Export Explee — Prospection Industrielle Q4"],  # Row 1 banner!
                ["Raison sociale", "SIREN", "Secteur", "Pays", "Ville", "Intitulé de poste", "Nom complet", "E-mail", "Téléphone"],
                ["Rhône Systèmes SAS", "008123456", "Automatisme", "FR", "Lyon", "Responsable technique", "Claire Moreau", "c.moreau@rhone.example.test", "+33612345678"],
            ],
        }
    )
    parsed_explee = parse_import_file(
        file_name="explee_fr.xlsx",
        raw_bytes=xlsx_bytes,
        sheet_name="Prospects_Explee",
    )
    assert parsed_explee.file_format == "xlsx"
    assert parsed_explee.sheets == ["Notes", "Prospects_Explee"]
    assert parsed_explee.selected_sheet == "Prospects_Explee"
    assert parsed_explee.header_row == 2  # Auto-detected title banner!
    assert parsed_explee.detected_preset == "explee"
    assert parsed_explee.recommended_source_code == "user_import_explee"
    rows_ex = apply_mapping_to_rows(parsed_explee, parsed_explee.suggested_mapping)
    assert len(rows_ex) == 1
    assert rows_ex[0]["row_number"] == 3
    assert rows_ex[0]["registry_id"] == "008123456"
    assert rows_ex[0]["registry_scheme"] == "SIREN"
    assert rows_ex[0]["phone"] == "+33612345678"


def test_xlsx_zip_bomb_protection_and_formula_neutralization():
    assert sanitize_imported_cell("=SUM(A1:A5)") == "'=SUM(A1:A5)"
    assert sanitize_imported_cell("@SUM(1,2)") == "'@SUM(1,2)"
    assert sanitize_imported_cell("-1+1") == "'-1+1"
    assert sanitize_imported_cell("+CMD|x") == "'+CMD|x"
    assert sanitize_imported_cell("+212600001122", field_hint="phone") == "+212600001122"

    # Build a highly compressible zip exceeding MAX_XLSX_UNCOMPRESSED_BYTES (32 MB)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", b"<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", b"A" * (33 * 1024 * 1024))
    with pytest.raises(ValueError, match="décompressée"):
        parse_import_file(file_name="bomb.xlsx", raw_bytes=buf.getvalue())


def test_blank_templates_contain_headers_only_zero_contacts():
    csv_bytes = generate_blank_csv_template("mixed")
    lines = csv_bytes.decode("utf-8-sig").splitlines()
    assert len(lines) == 1
    assert "Entreprise" in lines[0] and "@" not in lines[0]

    xlsx_bytes = generate_blank_xlsx_template("companies")
    parsed = parse_import_file(file_name="modele.xlsx", raw_bytes=xlsx_bytes)
    assert parsed.total_data_rows == 0
    assert "Entreprise" in parsed.headers


def test_local_role_suggestions_fr_and_en_for_resp_dir_tech():
    resp = suggest_local_roles("resp")
    dir_ = suggest_local_roles("dir")
    tech = suggest_local_roles("tech")

    assert any("Responsable maintenance" == t for t in resp)
    assert any("Directeur technique" == t for t in dir_)
    assert any("Director of Maintenance" == t for t in dir_)
    assert any("Technicien de maintenance" == t for t in tech)
    assert any("Technical Director" == t for t in tech)
    # Strictly prefix-only and zero contact data
    for group, pref in ((resp, "resp"), (dir_, "dir"), (tech, "tech")):
        assert all("@" not in t for t in group)
        assert all(t.lower().startswith(pref) for t in group)


def test_anti_export_routes_blocked_and_team_original_restitution_strips_catalog_after_merge(client):
    # 1. Seed one team-original contact AND one shared-catalog contact + merge catalog email into team-original!
    state = StateManager(str(client.db_path))
    asyncio.run(state.init_db())
    team_pid = asyncio.run(
        state.add_prospect(
            Prospect(
                first_name="Lina",
                last_name="TeamOrig",
                company="Mon Client Privé",
                title="Acheteuse",
                email="",  # empty initially — will be merged from catalog!
                personalization_notes="=2+2 Note privée équipe",
                source="import",
                status="new",
            )
        )
    )
    # Save a purely shared-catalog contact
    asyncio.run(
        save_catalog_person_to_crm(
            state,
            {
                "person_id": "cat-p-1",
                "company_id": "cat-c-1",
                "full_name": "Karim CatalogOnly",
                "title": "Responsable maintenance",
                "company_name": "Détroit Tanger",
                "company_domain": "detroit-tanger.example.test",
                "work_city": "Tanger",
                "work_country": "MA",
                "shared_emails": ["karim@detroit-tanger.example.test"],
            },
        )
    )
    # Merge catalog email & LinkedIn into the existing team_original contact!
    merge_res = asyncio.run(
        save_catalog_person_to_crm(
            state,
            {
                "person_id": "cat-p-merge",
                "company_id": "cat-c-merge",
                "full_name": "Lina TeamOrig",
                "title": "Acheteuse",
                "company_name": "Mon Client Privé",
                "shared_emails": ["lina-from-catalog@priv.example.test"],
                "shared_linkedin": ["https://linkedin.com/in/lina-catalog"],
            },
        )
    )
    assert merge_res["prospect_id"] == team_pid
    assert merge_res["merged"] is True

    # 2. ALL historical prospecting download routes MUST return 403 export_disabled!
    for method, path, kwargs in (
        ("GET", "/api/export/companies.csv", {}),
        ("GET", "/api/export/prospects.csv", {}),
        ("GET", "/api/export/prospects.csv?all=true", {}),
        ("POST", "/api/export/selected-prospects.csv", {"json": {"ids": [team_pid]}}),
        ("POST", "/api/directory/export", {"json": {}}),
        ("GET", "/api/cohort.csv", {}),
    ):
        resp = client.request(method, path, **kwargs)
        assert resp.status_code == 403, f"{method} {path} returned {resp.status_code}"
        assert resp.json()["error"] == "export_disabled"

    # 3. Blank templates remain available (zero contacts!)
    tpl_csv = client.get("/api/shared-catalog/templates/blank.csv")
    assert tpl_csv.status_code == 200
    assert len(tpl_csv.text.strip().splitlines()) == 1
    tpl_xlsx = client.get("/api/shared-catalog/templates/blank.xlsx")
    assert tpl_xlsx.status_code == 200
    assert tpl_xlsx.content[:2] == b"PK"

    # 4. Distinct team-original restitution returns ONLY Lina TeamOrig WITHOUT catalog-merged email/linkedin
    #    and WITHOUT Karim CatalogOnly, and neutralizes formula in notes!
    rest = client.get("/api/team-data/restitution.csv")
    assert rest.status_code == 200
    assert rest.headers["x-sellbird-restitution-count"] == "1"
    rows = list(csv.DictReader(io.StringIO(rest.text.lstrip("\ufeff")), delimiter=";"))
    assert len(rows) == 1
    assert rows[0]["first_name"] == "Lina"
    assert rows[0]["last_name"] == "TeamOrig"
    assert rows[0]["email"] == ""  # Catalog-enriched email STRIPPED!
    assert rows[0]["linkedin_url"] == ""  # Catalog-enriched LinkedIn STRIPPED!
    assert rows[0]["personalization"].startswith("'=")  # Formula neutralized!
    assert "Karim" not in rest.text
    assert "detroit-tanger.example.test" not in rest.text
    assert "lina-from-catalog" not in rest.text


def test_mission11_client_no_hardcoded_demo_data_and_presend_operation_journal(tmp_path):
    """Client contains zero hardcoded demo fixtures and persists key/team/profile/state BEFORE send."""
    import json
    import httpx
    from sellbird.catalog_collectors import sanitize_public_criteria
    from sellbird.shared_catalog import (
        SharedCatalogClient,
        SharedCatalogConfig,
        SharedCatalogSourceUnavailableError,
        SharedCatalogTransportError,
    )

    # 1. Pure public criteria sanitization (strips private/unknown fields)
    sanitized = sanitize_public_criteria(
        {"country": "ma", "city": "Tanger", "role": "Responsable maintenance", "private_note": "SECRET", "team_id": "T1"}
    )
    assert sanitized == {"country": "MA", "city": "Tanger", "role": "Responsable maintenance"}

    # 2. Durable pre-send persistence even when transport drops before response arrives!
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/catalog/collections/start":
            body = json.loads(request.content.decode("utf-8"))
            if body["source_code"] == "apollo_api":
                return httpx.Response(503, json={"detail": "Apollo non configuré", "error_code": "source_unavailable"})
            raise httpx.ReadTimeout("Simulated response loss after server write")
        return httpx.Response(404)

    class _MemStore:
        def __init__(self) -> None:
            self.data: dict[str, str] = {}

        def get(self, key: str) -> str | None:
            return self.data.get(key)

        def set(self, key: str, value: str) -> None:
            self.data[key] = value

        def delete(self, key: str) -> None:
            self.data.pop(key, None)

    store = _MemStore()
    cfg = SharedCatalogConfig(
        enabled=True,
        service_url="http://127.0.0.1:18999",
        http_transport=httpx.MockTransport(handler),
    )
    profile_dir = tmp_path / "profil_a"
    client = SharedCatalogClient(cfg, profile_root=profile_dir, store=store)
    client._creds.set_token("fake-session-token")
    client._cached_active_team_id = "team-uuid-a"
    client._operation_owner = client._owner_for("alice")
    client._cached_team_count = 1

    # Transport error -> operation key + team + profile + pending state ALREADY persisted on disk!
    with pytest.raises(SharedCatalogTransportError) as exc_info:
        client.start_autonomous_collection(
            source_code="external_b2b_http",
            directory_kind="decision_makers",
            criteria={"country": "MA"},
            idempotency_key="col-persist-01",
            expected_team_id="team-uuid-a",
        )
    assert exc_info.value.idempotency_key == "col-persist-01"
    journal_file = profile_dir / "data" / "shared_catalog_ops.json"
    assert journal_file.is_file()
    saved = json.loads(journal_file.read_text(encoding="utf-8"))
    op = saved["operations"]["col-persist-01"]
    assert op["expected_team_id"] == "team-uuid-a"
    assert op["status"] == "pending"
    assert op["profile_id"] == saved["profile_id"]
    assert len(client.list_persisted_operations()) == 1
    client._cached_active_team_id = None
    assert not client.list_persisted_operations()
    client._cached_active_team_id = "team-uuid-a"
    client._operation_owner = client._owner_for("bob")
    assert not client.list_persisted_operations()
    client._operation_owner = client._owner_for("alice")
    store.data.clear()
    assert not client.list_persisted_operations()
    client._creds.set_token("fake-session-token")
    tmp_journal = journal_file.with_suffix(".json.tmp")
    tmp_journal.mkdir()
    count = len(calls)
    with pytest.raises(SharedCatalogTransportError, match="sauvegarder"):
        client.start_autonomous_collection(
            source_code="external_b2b_http", directory_kind="decision_makers", criteria={"country": "MA"},
            idempotency_key="col-unwritable", expected_team_id="team-uuid-a",
        )
    assert len(calls) == count
    assert len(client.list_persisted_operations()) == 1
    tmp_journal.rmdir()

    # Reopen client from disk -> persisted H01 binding blocks cross-team retry!
    reopened = SharedCatalogClient(cfg, profile_root=profile_dir, store=store)
    reopened._cached_active_team_id = "team-uuid-b"
    reopened._cached_team_count = 2
    from sellbird.shared_catalog import SharedCatalogConflictError

    with pytest.raises(SharedCatalogConflictError):
        reopened.start_autonomous_collection(
            source_code="external_b2b_http",
            directory_kind="decision_makers",
            criteria={"country": "MA"},
            idempotency_key="col-persist-01",
            expected_team_id="team-uuid-b",
        )

    # Unconfigured source -> explicit 503 SharedCatalogSourceUnavailableError!
    with pytest.raises(SharedCatalogSourceUnavailableError):
        client.start_autonomous_collection(
            source_code="apollo_api",
            directory_kind="companies",
            criteria={"country": "MA"},
            idempotency_key="col-unconf-01",
            expected_team_id="team-uuid-a",
        )


def test_mission12_reconcile_without_key_injection_and_strict_context_isolation(tmp_path: Path, monkeypatch):
    """Mission 12 Section 2: automatic recovery on restart without key injection, errored import,
    ownerless legacy quarantine, server URL change, second user in same team, and logout isolation."""
    import json
    from sellbird.shared_catalog import (
        SharedCatalogClient,
        SharedCatalogConfig,
        SharedCatalogTransportError,
        SharedCatalogValidationError,
    )

    class _MemStore:
        def __init__(self) -> None:
            self.data: dict[str, str] = {}

        def get(self, key: str):
            return self.data.get(key)

        def set(self, key: str, value: str) -> None:
            self.data[key] = value

        def delete(self, key: str) -> None:
            self.data.pop(key, None)

    profile_dir = tmp_path / "profile-m12-rec"
    (profile_dir / "data").mkdir(parents=True, exist_ok=True)
    # Seed a legacy ownerless entry on disk BEFORE opening client (must NEVER be disclosed or reassigned!)
    journal_path = profile_dir / "data" / "shared_catalog_ops.json"
    journal_path.write_text(
        json.dumps(
            {
                "profile_id": "legacy",
                "operations": {
                    "legacy-unowned-key": {
                        "idempotency_key": "legacy-unowned-key",
                        "expected_team_id": "team-uuid-a",
                        "profile_id": "legacy",
                        "kind": "collection",
                        "status": "pending",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    store = _MemStore()
    cfg_s1 = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:19011")
    reconcile_calls: list[list[str]] = []

    def _fake_req(self, method: str, path: str, *, json_body=None, bearer_token=None, timeout=None):
        if path == "/catalog/collections/start":
            # Simulate response lost AFTER server committed!
            raise SharedCatalogTransportError("Connexion interrompue après envoi.")
        if path == "/catalog/imports/commit":
            raise SharedCatalogValidationError("Ligne invalide lors de l'import.")
        if path == "/catalog/operations/reconcile":
            keys = list((json_body or {}).get("idempotency_keys") or [])
            reconcile_calls.append(keys)
            items = []
            for k in keys:
                if k == "col-lost-m12":
                    items.append(
                        {
                            "idempotency_key": k,
                            "kind": "collection",
                            "found": True,
                            "status": "completed",
                            "job_id": "job-1234",
                            "source_code": "osm_overpass",
                            "directory_kind": "companies",
                            "total_pages": 1,
                            "last_completed_page": 1,
                            "mutualized": False,
                            "provider_calls_made": 1,
                            "counters": {"created": 3},
                        }
                    )
                else:
                    items.append({"idempotency_key": k, "kind": "import", "found": False, "status": "not_received"})
            return {"items": items}
        return {}

    monkeypatch.setattr(SharedCatalogClient, "_request_json", _fake_req)

    # 1. Alice starts collection (response lost!) + import (validation error) -> persisted on disk
    c1 = SharedCatalogClient(cfg_s1, profile_root=profile_dir, store=store)
    c1._creds.set_token("tok-alice")
    c1._cached_active_team_id = "team-uuid-a"
    c1._operation_owner = c1._owner_for("alice")
    c1._cached_team_count = 2

    with pytest.raises(SharedCatalogTransportError):
        c1.start_autonomous_collection(
            source_code="osm_overpass",
            directory_kind="companies",
            criteria={"country": "MA"},
            idempotency_key="col-lost-m12",
            expected_team_id="team-uuid-a",
        )
    with pytest.raises(SharedCatalogValidationError):
        c1.commit_import(
            {"file_name": "bad.csv", "rows": []},
            idempotency_key="imp-err-m12",
            expected_team_id="team-uuid-a",
        )

    # 2. Second account in the SAME team (BobSameTeam) opens same profile -> ZERO operations disclosed!
    c_other_user = SharedCatalogClient(cfg_s1, profile_root=profile_dir, store=store)
    c_other_user._creds.set_token("tok-colleague")
    c_other_user._cached_active_team_id = "team-uuid-a"
    c_other_user._operation_owner = c_other_user._owner_for("colleague")
    rec_other = c_other_user.reconcile_persisted_operations()
    assert rec_other["items"] == []
    assert len(reconcile_calls) == 0

    # 3. Same user on a DIFFERENT server URL -> ZERO operations disclosed!
    cfg_s2 = SharedCatalogConfig(enabled=True, service_url="http://127.0.0.1:19022")
    c_other_srv = SharedCatalogClient(cfg_s2, profile_root=profile_dir, store=store)
    c_other_srv._creds.set_token("tok-alice-s2")
    c_other_srv._cached_active_team_id = "team-uuid-a"
    c_other_srv._operation_owner = c_other_srv._owner_for("alice")
    assert c_other_srv.reconcile_persisted_operations()["items"] == []

    # 4. Same user, SAME team, SAME server, SAME profile restarts -> AUTOMATICALLY recovers BOTH without key injection!
    #    Legacy ownerless entry is quarantined (never sent to server, never disclosed, never reassigned).
    c_restarted = SharedCatalogClient(cfg_s1, profile_root=profile_dir, store=store)
    c_restarted._creds.set_token("tok-alice")
    c_restarted._cached_active_team_id = "team-uuid-a"
    c_restarted._operation_owner = c_restarted._owner_for("alice")
    rec = c_restarted.reconcile_persisted_operations()
    assert rec["has_unowned_legacy_entries"] is True
    by_k = {it["idempotency_key"]: it for it in rec["items"]}
    assert set(by_k.keys()) == {"col-lost-m12", "imp-err-m12"}
    assert "legacy-unowned-key" not in by_k
    assert "legacy-unowned-key" not in reconcile_calls[0]
    assert by_k["col-lost-m12"]["status"] == "completed"
    assert by_k["col-lost-m12"]["job_id"] == "job-1234"
    assert by_k["imp-err-m12"]["status"] == "failed"

    # Legacy ownerless entry remains untouched without owner on disk
    disk = json.loads(journal_path.read_text(encoding="utf-8"))
    assert disk["operations"]["legacy-unowned-key"].get("owner") is None

    # A response for the first 50 keys cannot establish the status of key 51.
    reconcile_calls.clear()
    for i in range(51):
        c_restarted._record_operation_state(
            idempotency_key=f"extra-{i}", expected_team_id="team-uuid-a",
            kind="collection", status="pending",
        )
    recovered = c_restarted.reconcile_persisted_operations()
    assert [len(batch) for batch in reconcile_calls] == [50, 1]
    assert reconcile_calls[-1] == ["extra-50"]
    assert len(recovered["items"]) == 51
