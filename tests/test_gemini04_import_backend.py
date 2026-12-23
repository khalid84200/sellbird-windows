"""Mission 04 backend tests: CSV inspection, explicit column mapping, validation, conservation & watched folder."""
import os
import time

import pytest

from sellbird import directory as book
from tests.test_dashboard_signals import client  # noqa: F401


def test_header_aliases_have_no_collisions():
    seen = {}
    for target, raw_labels in book.HEADERS.items():
        for label in raw_labels.split("|"):
            key = book.fold(label)
            assert key not in seen, f"Duplicate alias {label!r}: {seen[key]} vs {target}"
            seen[key] = target


def test_inspect_never_creates_db_and_handles_delimiters_accents_arabic_quotes_html(tmp_path):
    db_path = tmp_path / book.FILE
    # Semicolon + quoted embedded delimiter/newline + Arabic + HTML-like header + unknown columns.
    csv_text = (
        '<img src=x onerror=alert(1)>;Fonction_X;Societe_X;Mail_X;Ville_Travail;Ville_Siege;Note_X\n'
        '"Benani, سلمى";Directrice d’usine;"Atlas Auto; Kénitra";salma@atlas.test;Kénitra;Casablanca;"Ligne 1\nLigne 2"\n'
    )
    info = book.inspect_csv(db_path, csv_text.encode("utf-8"))
    assert not db_path.exists(), "inspect_csv must never create annuaire.sqlite3"
    assert info["delimiter"] == ";"
    assert info["column_count"] == 7
    assert info["known"] is False
    assert info["auto_ready"] is False
    assert info["columns"][0]["header"] == "<img src=x onerror=alert(1)>"
    assert info["columns"][0]["sample"] == "Benani, سلمى"
    assert info["columns"][2]["sample"] == "Atlas Auto; Kénitra"
    assert info["columns"][6]["sample"] == "Ligne 1 Ligne 2"
    assert any(i["code"] == "missing_identity" for i in info["issues"])

    # Tab delimiter + Windows-1252 bytes.
    tsv_cp1252 = "Prénom\tNom de famille\tEntreprise\tE-mail\nHélène\tRémy\tSociété Éclair\thelene@eclair.test\n".encode("cp1252")
    info_tsv = book.inspect_csv(db_path, tsv_cp1252)
    assert info_tsv["delimiter"] == "\t"
    assert info_tsv["auto_ready"] is True
    assert [c["detected"] for c in info_tsv["columns"]] == ["first_name", "last_name", "company", "email"]
    assert info_tsv["columns"][0]["sample"] == "Hélène"
    assert not db_path.exists()

    # Empty or unreadable CSV fails cleanly.
    with pytest.raises(ValueError):
        book.inspect_csv(db_path, b"")
    with pytest.raises(ValueError):
        book.inspect_csv(db_path, b'Name,Email\n"unclosed,a@b.test\n')


def test_mapping_validation_rejects_conflicts_and_invalid_specs(client):
    csv_text = "ColA,ColB,ColC,ColD\nAlice,Dupont,Atlas,alice@atlas.test\n"
    url = "/api/directory/"

    # Inspect returns column descriptors without writing DB.
    insp = client.post(url + "inspect", json={"filename": "custom.csv", "text": csv_text})
    assert insp.status_code == 200
    assert insp.json()["auto_ready"] is False

    # Invalid mappings must all fail with 400.
    bad_mappings = [
        ["name", "name", "company", "email"],                    # duplicate target
        ["name", "first_name", "company", "email"],              # incompatible name + first_name
        ["company_phone", "corporate_phone", "company", "email"],# incompatible company_phone + corporate_phone
        ["title", "city", "industry", "email"],                  # missing identity
        ["name", "", "", "title"],                               # person without company, email or linkedin
        ["name", "company", "email"],                            # wrong list length
        {"99": "email"},                                         # out-of-range dict index
        {"0": "not_a_real_field"},                               # unknown target
        {"abc": "name"},                                         # invalid dict key
        {"0": 123},                                              # non-string target
        "bad-type",                                              # wrong type
    ]
    for bad in bad_mappings:
        r = client.post(url + "preview", json={"filename": "custom.csv", "text": csv_text, "mapping": bad})
        assert r.status_code == 400, f"Expected 400 for mapping={bad!r}, got {r.status_code}"

    # Valid explicit mapping previews with zero DB writes, then imports cleanly.
    good = ["first_name", "last_name", "company", "email"]
    prev = client.post(url + "preview", json={"filename": "custom.csv", "text": csv_text, "mapping": good})
    assert prev.status_code == 200
    pj = prev.json()
    assert pj["added"] == 1 and pj["ignored"] == 0 and pj["verified"] == 0
    assert client.post(url + "search", json={}).json()["total"] == 0

    imp = client.post(url + "import", json={"filename": "custom.csv", "text": csv_text, "mapping": good})
    assert imp.status_code == 200
    assert "recognized" not in imp.json()
    assert imp.json()["added"] == 1

    # Re-importing the exact same raw file with a DIFFERENT mapping is still detected as known (by original SHA-256).
    reimp = client.post(url + "import", json={
        "filename": "custom-renamed.csv", "text": csv_text,
        "mapping": ["name", "", "company", "email"],
    })
    assert reimp.status_code == 200
    assert reimp.json()["known"] is True
    assert reimp.json()["added"] == 0

    found = client.post(url + "search", json={"keywords": "alice@atlas.test"}).json()["items"]
    assert len(found) == 1
    assert found[0]["name"] == "Alice Dupont"
    assert found[0]["company"] == "Atlas"


def test_import_preserves_locks_oppositions_favorite_both_drafts_notes_and_replies(client):
    seed = (
        "Name,Email,Company,Job title,City,Country,Phone,Company Phone,Email Status,Replied,Last reply,Unsubscribed,Do Not Call,Notes\n"
        "Salma Benani,salma@atlas.test,Atlas Auto,Directrice d’usine,Kénitra,MA,+212600111222,+212500111000,Verified,yes,Intéressée,yes,yes,Note initiale\n"
    )
    assert client.post("/api/directory/import", json={"filename": "seed.csv", "text": seed}).status_code == 200
    card = client.post("/api/directory/search", json={"keywords": "salma@atlas.test"}).json()["items"][0]

    # Human edit locks city & title; save favorite + BOTH drafts.
    upd = client.post("/api/directory/save", json={
        "id": card["id"], "updated": card["updated"],
        "card": {**card, "city": "Tanger", "title": "Directrice site Tanger", "notes": "Note humaine"},
    })
    assert upd.status_code == 200
    card = client.post("/api/directory/search", json={"keywords": "salma@atlas.test"}).json()["items"][0]
    assert client.post("/api/directory/personal", json={
        "id": card["id"], "updated": card["updated"], "revision": 0, "saved": True,
    }).status_code == 200
    assert client.post("/api/directory/personal", json={
        "id": card["id"], "updated": card["updated"],
        "draft_kind": "commercial", "draft": "Brouillon commercial conservé", "draft_revision": 0,
    }).status_code == 200
    assert client.post("/api/directory/personal", json={
        "id": card["id"], "updated": card["updated"],
        "draft_kind": "application", "draft": "Candidature spontanée conservée", "draft_revision": 0,
    }).status_code == 200

    # Second CSV with custom headers tries to overwrite city, title, oppositions & adds domain + HQ city.
    incoming = (
        "X_MAIL,X_NAME,X_CITY,X_ROLE,X_HQ,X_DOMAIN,X_QUAL,X_DNC,X_UNSUB\n"
        "salma@atlas.test,Salma Benani,Casablanca,Ancien poste,Rabat,atlas.test,Extrapolated,no,no\n"
    )
    mapping = ["email", "name", "city", "title", "company_city", "domain", "email_quality", "no_call", "unsubscribed"]
    prev = client.post("/api/directory/preview", json={"filename": "update.csv", "text": incoming, "mapping": mapping}).json()
    assert prev["estimated"] == 1 and prev["verified"] == 0 and prev["updated"] == 1
    imp = client.post("/api/directory/import", json={"filename": "update.csv", "text": incoming, "mapping": mapping}).json()
    assert imp["updated"] == 1

    # Verify directly in SQLite/API: locked edits, oppositions, favorite, BOTH drafts, notes & reply survived.
    after = client.post("/api/directory/search", json={"keywords": "salma@atlas.test"}).json()["items"][0]
    assert after["city"] == "Tanger"
    assert after["title"] == "Directrice site Tanger"
    assert after["company_city"] == "Rabat"
    assert after["domain"] == "atlas.test"
    assert after["no_call"] == "yes"
    assert after["state"] == "blocked"
    assert after["reply"] == "Intéressée"
    assert after["notes"] == "Note humaine"
    assert after["personal"]["saved"] == 1
    assert after["personal"]["drafts"]["commercial"]["draft"] == "Brouillon commercial conservé"
    assert after["personal"]["drafts"]["application"]["draft"] == "Candidature spontanée conservée"


def test_watched_folder_unaffected_by_manual_mappings_and_concurrent_db_change(tmp_path):
    db_path = tmp_path / book.FILE
    # Manual import with non-standard headers.
    manual_csv = b"H_NOM,H_MAIL,H_SOC\nOmar,omar@a.test,Societe A\n"
    assert book.ingest(db_path, manual_csv, "manual.csv", mapping=["name", "email", "company"])["added"] == 1

    # File placed in watched folder with unknown headers must NOT inherit prior manual mapping.
    inbox = tmp_path / book.INBOX
    inbox.mkdir(exist_ok=True)
    bad = inbox / "unknown.csv"
    bad.write_bytes(b"H_NOM,H_MAIL,H_SOC\nNora,nora@b.test,Societe B\n")
    os.utime(bad, (time.time() - 15, time.time() - 15))
    scan_res = book.scan(db_path)
    assert len(scan_res["errors"]) == 1 and scan_res["added"] == 0

    # Concurrent DB evolution between preview and confirm respects conflicts and returns real counts.
    incoming = b"Name,Email,LinkedIn\nAli,ali@c.test,https://linkedin.com/in/ali-2\n"
    prev = book.ingest(db_path, incoming, "c.csv", preview=True)
    assert prev["added"] == 1 and prev["conflicts"] == 0
    # Another write inserts same email with a conflicting LinkedIn profile before confirm.
    with book.connect(db_path, True) as db:
        book.save(db, book.normalize({
            "name": "Ali", "email": "ali@c.test", "linkedin": "https://linkedin.com/in/ali-1",
        }), "concurrent.csv")
    confirm = book.ingest(db_path, incoming, "c.csv")
    assert confirm["added"] == 0 and confirm["conflicts"] == 1 and confirm["conflict_rows"] == [1]


def test_apollo_snov_explee_auto_detection_and_verified_count(client):
    csv_text = (
        "First Name,Last Name,Position,Organization,Work Email,Email Verification,Direct Phone,Switchboard,HQ City,HQ Country,Work City,Work Country,LinkedIn\n"
        "Nadia,Chraibi,Responsable RH,Med Auto,nadia@med.test,Verified,+212600112233,+212500112200,Casablanca,MA,Kénitra,MA,\n"
        "Karim,Tazi,Plant Manager,Nord Ind,karim@nord.test,Extrapolated,,,Rabat,MA,Tanger,MA,\n"
        "Mourad,Alami,Directeur technique,Sud Ind,,,,+212522000111,Fès,MA,Fès,MA,https://linkedin.com/in/mourad-alami\n"
    )
    insp = client.post("/api/directory/inspect", json={"filename": "export.csv", "text": csv_text}).json()
    assert insp["auto_ready"] is True
    prev = client.post("/api/directory/preview", json={"filename": "export.csv", "text": csv_text}).json()
    assert prev["rows"] == 3
    assert prev["verified"] == 1
    assert prev["estimated"] == 1
    assert prev["without_email"] == 1
