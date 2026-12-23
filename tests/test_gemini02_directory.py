"""Mission 02 backend tests: multi-criteria targeting and two independent private drafts."""
import sqlite3

import pytest

from sellbird import directory as book
from tests.test_dashboard_signals import client  # noqa: F401


AUTO_CSV = """Name,Email,Company,Job title,City,Country,Industry,LinkedIn,Do Not Call,Unsubscribed
Salma Benani,salma@auto-k.test,Usine Kenitra SA,Directeur d’usine,Kenitra,Morocco,automotive,,no,no
Karim Tazi,karim@auto-t.test,Pieces Tanger,Technical Director,Tangier,MA,Automobile,,no,no
Nadia Chraibi,nadia@auto-k.test,Usine Kenitra SA,Responsable RH,Kénitra,MA,Automobile,,no,no
Omar Fassi,omar@auto-t.test,Pieces Tanger,Responsable des ressources humaines,Tanger,MA,automotive,,no,no
Youssef Alami,youssef@agro.test,Agro Kenitra,Directeur d'usine,Kénitra,MA,Agroalimentaire,,no,no
Hajar Idrissi,hajar@casa.test,Auto Casa,Directeur technique,Casablanca,MA,Automobile,,no,no
Mourad Kabbaj,mourad@free.test,Usine Kenitra SA,Architecte robotique ligne 3,Kénitra,MA,Automobile,,yes,yes
,,Atelier Tanger Only,,Tanger,MA,Automobile,,,
"""


def _import_auto(client):
    res = client.post("/api/directory/import", json={"filename": "auto-fictif.csv", "text": AUTO_CSV})
    assert res.status_code == 200
    assert res.json()["added"] == 8


def test_multicriteria_auto_kenitra_tanger_roles_or_and_dedup(client):
    _import_auto(client)
    result = client.post("/api/directory/search", json={
        "entity": "people",
        "country": "MA",
        "city": "Kénitra; Tanger",
        "industry": "automobile",
        "role": "Directeur d’usine; Directeur technique; Responsable RH",
    }).json()

    # Exact matches: Salma (directeur d'usine), Karim (Technical Director <-> directeur technique),
    # Nadia (Responsable RH), Omar (Responsable des ressources humaines <-> Responsable RH).
    # Excluded: Youssef (agroalimentaire), Hajar (Casablanca), Mourad (other role), Atelier (company-only).
    assert result["total"] == 4
    assert result["companies"] == 2
    names = [item["name"] for item in result["items"]]
    assert sorted(names) == ["Karim Tazi", "Nadia Chraibi", "Omar Fassi", "Salma Benani"]
    assert len(names) == len(set(names))

    # Reverse English/French aliases (Tangier + Automotive + HR Manager / Plant Manager).
    en_result = client.post("/api/directory/search", json={
        "entity": "people",
        "city": "Tangier; kenitra",
        "industry": "automotive",
        "role": "Plant Manager; HR Manager; Directeur technique",
    }).json()
    assert en_result["total"] == 4
    assert {item["id"] for item in en_result["items"]} == {item["id"] for item in result["items"]}

    # Free-text role works with accents and without any hiring/job-posting data.
    free = client.post("/api/directory/search", json={
        "entity": "people",
        "role": "architecte robotique",
        "city": "Kénitra",
    }).json()
    assert free["total"] == 1
    assert free["items"][0]["name"] == "Mourad Kabbaj"
    assert free["items"][0]["no_call"] == "yes"
    assert free["items"][0]["state"] == "blocked"


def test_people_vs_companies_never_applies_invisible_role_filter(client):
    _import_auto(client)
    people_miss = client.post("/api/directory/search", json={
        "entity": "people",
        "city": "Tanger",
        "industry": "Automobile",
        "role": "introuvable",
    }).json()
    assert people_miss["total"] == 0
    assert people_miss["matching_companies"] == 2  # Pieces Tanger + Atelier Tanger Only

    companies = client.post("/api/directory/search", json={
        "entity": "companies",
        "city": "Tanger",
        "industry": "Automobile",
        "role": "introuvable",
    }).json()
    assert companies["companies"] == 2
    assert companies["total"] == 3  # Karim, Omar, Atelier Tanger Only


def test_legacy_profile_upgrade_and_second_opening_preserve_commercial_draft(tmp_path):
    """Simulate an older annuaire.sqlite3 that only has private_work (no private_drafts)."""
    db_path = tmp_path / book.FILE
    with sqlite3.connect(db_path) as db:
        db.executescript("""
            CREATE TABLE cards (
              id INTEGER PRIMARY KEY, email TEXT, profile TEXT, business TEXT,
              payload TEXT NOT NULL, locked TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL,
              keywords TEXT NOT NULL, role TEXT NOT NULL, city TEXT NOT NULL, industry TEXT NOT NULL,
              country TEXT NOT NULL, company TEXT NOT NULL, contact_state TEXT NOT NULL);
            CREATE UNIQUE INDEX cards_email ON cards(email) WHERE email IS NOT NULL;
            CREATE UNIQUE INDEX cards_profile ON cards(profile) WHERE profile IS NOT NULL;
            CREATE UNIQUE INDEX cards_business ON cards(business) WHERE business IS NOT NULL;
            CREATE TABLE imports (
              digest TEXT PRIMARY KEY, source TEXT NOT NULL, imported TEXT NOT NULL, report TEXT NOT NULL);
            CREATE TABLE private_work (
              card_id INTEGER PRIMARY KEY REFERENCES cards(id) ON DELETE CASCADE,
              saved INTEGER NOT NULL DEFAULT 0, draft TEXT NOT NULL DEFAULT '',
              revision INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE maintenance (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        import json
        payload = {**dict.fromkeys(book.FIELDS, ""), "name": "Legacy Contact", "email": "old@example.test",
                   "company": "Old Co", "title": "Directeur technique", "city": "Kénitra", "country": "MA",
                   "industry": "Automobile", "no_call": "no", "sent": "0"}
        db.execute(
            "INSERT INTO cards VALUES (1,'old@example.test',NULL,NULL,?,'[]','old.csv','2026-10-01T00:00:00+00:00',"
            "'legacy contact old co directeur technique kenitra ma automobile','directeur technique','kenitra',"
            "'automobile','MA','old co','unknown')",
            (json.dumps(payload),),
        )
        db.execute("INSERT INTO private_work VALUES (1, 1, 'Ancien brouillon commercial', 3)")

    # First read upgrades schema idempotently without losing legacy draft or revision.
    first = book.search(db_path, {})["items"][0]
    assert first["personal"]["saved"] == 1
    assert first["personal"]["draft"] == "Ancien brouillon commercial"
    assert first["personal"]["revision"] == 3
    assert first["personal"]["drafts"]["commercial"] == {"draft": "Ancien brouillon commercial", "revision": 3}
    assert first["personal"]["drafts"]["application"] == {"draft": "", "revision": 0}

    # Add a spontaneous application draft independently.
    app_res = book.save_private_work(db_path, {
        "id": 1, "updated": first["updated"], "draft_kind": "application",
        "draft": "Candidature spontanée maintenance", "draft_revision": 0,
    })
    assert app_res["draft_revision"] == 1
    assert app_res["revision"] == 3

    # Second opening still shows both drafts intact and independent.
    second = book.search(db_path, {})["items"][0]
    assert second["personal"]["drafts"]["commercial"] == {"draft": "Ancien brouillon commercial", "revision": 3}
    assert second["personal"]["drafts"]["application"] == {"draft": "Candidature spontanée maintenance", "revision": 1}

    # Legacy client payload without draft_kind still updates commercial and never touches application.
    legacy_res = book.save_private_work(db_path, {
        "id": 1, "updated": first["updated"], "revision": 3, "saved": False,
        "draft": "Commercial via ancien client",
    })
    assert legacy_res["revision"] == 4
    third = book.search(db_path, {})["items"][0]
    assert third["personal"]["saved"] == 0
    assert third["personal"]["draft"] == "Commercial via ancien client"
    assert third["personal"]["drafts"]["application"] == {"draft": "Candidature spontanée maintenance", "revision": 1}


def test_independent_drafts_concurrency_favorite_and_zero_transfer(client):
    _import_auto(client)
    card = client.post("/api/directory/search", json={"keywords": "salma@auto-k.test"}).json()["items"][0]
    url = "/api/directory/personal"

    # Toggle favorite BEFORE saving any draft (ensures commercial revision does not falsely conflict).
    fav1 = client.post(url, json={
        "id": card["id"], "updated": card["updated"], "revision": 0, "saved": True,
    })
    assert fav1.status_code == 200
    assert fav1.json() == {"revision": 1, "saved": True}

    # Save commercial draft with draft_revision=0.
    comm_secret = "OFFRE_COMMERCIALE_PRIVEE_8841"
    c1 = client.post(url, json={
        "id": card["id"], "updated": card["updated"],
        "draft_kind": "commercial", "draft": comm_secret, "draft_revision": 0,
    })
    assert c1.status_code == 200
    assert c1.json()["draft_revision"] == 1

    # Concurrent save on application draft with draft_revision=0 succeeds independently.
    app_secret = "CANDIDATURE_SPONTANEE_PRIVEE_9923"
    a1 = client.post(url, json={
        "id": card["id"], "updated": card["updated"],
        "draft_kind": "application", "draft": app_secret, "draft_revision": 0,
    })
    assert a1.status_code == 200
    assert a1.json()["draft_revision"] == 1

    # Stale concurrent save on commercial draft fails with 400.
    c_conflict = client.post(url, json={
        "id": card["id"], "updated": card["updated"],
        "draft_kind": "commercial", "draft": "Ecrasement", "draft_revision": 0,
    })
    assert c_conflict.status_code == 400

    # Invalid draft_kind rejected.
    bad_kind = client.post(url, json={
        "id": card["id"], "updated": card["updated"],
        "draft_kind": "other", "draft": "x", "draft_revision": 0,
    })
    assert bad_kind.status_code == 400

    # Toggling favorite OFF never overwrites either draft.
    fav2 = client.post(url, json={
        "id": card["id"], "updated": card["updated"], "revision": 1, "saved": False,
    })
    assert fav2.status_code == 200
    assert fav2.json() == {"revision": 2, "saved": False}

    reloaded = client.post("/api/directory/search", json={"keywords": "salma@auto-k.test"}).json()["items"][0]
    assert reloaded["personal"]["saved"] == 0
    assert reloaded["personal"]["drafts"]["commercial"] == {"draft": comm_secret, "revision": 1}
    assert reloaded["personal"]["drafts"]["application"] == {"draft": app_secret, "revision": 1}

    # Zero transfer of drafts into card payload, CRM database, or CSV export.
    assert comm_secret not in reloaded.get("notes", "")
    assert app_secret not in reloaded.get("notes", "")
    assert not client.db_path.exists()
    db_path = client.db_path.with_name(book.FILE)
    exported = book.search(db_path, {}, export=True).decode("utf-8-sig")
    assert comm_secret not in exported
    assert app_secret not in exported
    with book.connect(db_path) as db:
        payload_text = db.execute("SELECT payload FROM cards WHERE id=?", (card["id"],)).fetchone()[0]
    assert comm_secret not in payload_text
    assert app_secret not in payload_text
