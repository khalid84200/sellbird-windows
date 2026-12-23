import os
import time

import pytest

from sellbird import directory as book
from tests.test_dashboard_signals import client  # noqa: F401


CSV = """Name,Email,Company,Job title,Country,Emails sent,Last email at,Replied,Bounced,Unsubscribed,Last reply
A,A@example.test,Test,Maintenance Manager,MA,1,2026-10-10,yes,no,no,"Merci,
à bientôt"
B,b@example.test,Test,CEO,MA,3,2026-11-10,no,yes,no,
C,c@example.test,Deux,CEO,CH,2,2026-11-10,no,no,yes,
"""


def test_inbox_metadata_without_any_search_or_database(client, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Folder metadata must not open the directory")
    monkeypatch.setattr(book, "connect", unexpected)
    result = client.post("/api/directory/metadata", json={}).json()
    assert result["inbox"] == str(client.db_path.parent / book.INBOX)
    assert "items" not in result


def test_private_preview_columns_and_duplicates(client):
    body = {"filename": "test.csv", "text": "Name,Email,Unused\nA,a@example.test,x\nA,a@example.test,x\n"}
    result = client.post("/api/directory/preview", json=body).json()
    assert len(result["recognized"]) == 2 and result["ignored"] == 1
    assert result["added"] == result["unchanged"] == 1
    assert client.post("/api/directory/search", json={}).json()["total"] == 0
    assert "recognized" not in client.post("/api/directory/import", json=body).json()


def test_private_preview_is_reversible_and_independent_of_crm(client):
    body = {"text": CSV, "filename": "test.csv"}
    url = "/api/directory/"
    assert client.post(url+"preview", json=body).json()["ma"] == 2
    assert client.post(url+"search", json={}).json()["total"] == 0
    result = client.post(url+"import", json=body).json()
    assert result["added"] == result["sent"] == 3
    assert client.post(url+"import", json=body).json()["known"]
    ma = client.post(url+"search", json={"country":"MA"}).json()
    assert (ma["total"], ma["companies"], ma["missing"], ma["replies"]) == (2,1,2,1)
    assert not client.db_path.exists()
    assert client.post(url+"search", json={"country":"CH", "state":"blocked"}).json()["total"] == 1
    export_resp = client.post(url+"export", json={"role":"Responsable maintenance"})
    assert export_resp.status_code == 403
    assert export_resp.json()["error"] == "export_disabled"
    assert client.post(url+"import", json={"text":CSV+"broken\n","filename":"test.csv"}).status_code == 400
    assert client.post(url+"search",json={}).json()["total"] == 3


def test_directory_separates_company_cards_and_counts_distinct_companies(client):
    url = "/api/directory/"
    rows = CSV.replace("Name,", "full_name,", 1) + ",,Atelier,,MA,0,,,,,\n"
    result = client.post(url+"import", json={"text": rows, "filename": "roles.csv"})
    assert result.status_code == 200

    def search(entity, **fields):
        return client.post(url+"search", json={"entity": entity, "country": "MA", **fields}).json()

    people = search("people")
    assert {c["name"] for c in people["items"]} == {"A", "B"}
    companies = search("companies")
    assert (companies["companies"], companies["total"]) == (2, 3)
    assert search("people", company="ATELIER")["matching_companies"] == 1
    assert search("people", role="unknown")["matching_companies"] == 2
    assert search("companies", company="atelier")["total"] == 1
    for bad in ({"company": []}, {"company": "a"*257}, {"entity": "other"}):
        assert client.post(url+"search", json=bad).status_code == 400


def test_update_history_and_manual_edits_survive_older_or_sparser_exports(tmp_path):
    p = tmp_path / book.FILE
    book.ingest(p, CSV.encode(), "original.csv")
    def card():
        return book.search(p, {"keywords":"a@example.test"})["items"][0]
    a = card()
    with book.connect(p, True) as db:
        book.save(db, {**a, "city":"Kénitra", "industry":"Métallurgie", "notes":"=2+2"}, "", a["id"], a["updated"])
    with book.connect(p, True) as db, pytest.raises(ValueError):
        book.save(db, a, "", a["id"], a["updated"])
    new = "Nom;E-mail;Ville;Pays;Téléphone;Envois;Dernier envoi;Poste;Désinscrit\nA;a@example.test;Rabat;MA;+212;2;2026-12-10;CEO;oui"
    assert book.ingest(p, new.encode(), "2.csv")["updated"] == 1
    assert book.ingest(p, (CSV+"\n").encode(), "3.csv")["updated"] == 0
    c = card()
    assert (c["city"],c["title"],c["phone"],c["sent"],c["state"]) == ("Kénitra","CEO","+212","2","blocked")
    assert c["reply"] == "Merci,\nà bientôt"
    assert book.search(p, {"city":"Kenitra","industry":"Metallurgie","role":"PDG"})["total"] == 1
    raw = book.search(p, {"city":"kenitra"}, export=True)
    assert "'=2+2" in raw.decode("utf-8-sig")
    assert list(book.parse_csv(raw))[0]["phone"] == "+212"


def test_inbox_updates_only_inside_dedicated_folder_and_rolls_back_bad_files(tmp_path):
    p = tmp_path / book.FILE
    f = tmp_path / "outside.csv"
    f.write_text(CSV)
    assert book.scan(p)["files"] == 0
    def put(name, text):
        f = tmp_path / book.INBOX / name
        f.write_text(text, encoding="utf-8")
        os.utime(f, (time.time()-15, time.time()-15))
    put("1.csv", CSV)
    put("2.csv", "Entreprise;Ville;Pays\nNouvelle;Fès;MA\ninvalid")
    result = book.scan(p)
    assert result["added"] == 3 and len(result["errors"]) == 1
    assert book.scan(p)["files"] == 0
    put("2.csv", "Entreprise;Ville;Pays\nNouvelle;Fès;MA")
    assert book.scan(p)["added"] == 1
    assert book.search(p,{})["total"] == 4


def test_duplicate_keys_do_not_join_contacts(tmp_path):
    p = tmp_path / book.FILE
    initial = "Name,Email,LinkedIn\nN,a@example.test,linkedin.com/in/a\nN,b@example.test,linkedin.com/in/b"
    assert book.ingest(p, initial.encode(), "a.csv")["added"] == 2
    other = "Name,Email,LinkedIn\nN,a@example.test,linkedin.com/in/b"
    assert book.ingest(p, other.encode(), "b.csv")["conflicts"] == 1
    with book.connect(p, True) as db, pytest.raises(ValueError):
        book.save(db, {"name":"A", "email":"a@example.test"}, "Saisie",0)
    assert book.search(p,{})["total"] == 2

def test_private_selection_draft_and_concurrent_edits(client):
    url = "/api/directory/"
    body = {"text": CSV, "filename": "test.csv"}
    client.post(url+"import", json=body).raise_for_status()
    record = client.post(url+"search",json={"country":"CH"}).json()["items"][0]
    edit = {"id":record["id"],"updated":record["updated"],"revision":0,
            "saved":True,"draft":"Mon brouillon privé"}
    assert client.post(url+"personal",json=edit).json()["revision"] == 1
    assert client.post(url+"personal",json=edit).status_code == 400
    assert client.post(url+"personal",json=dict(edit,revision=1,draft="x"*10001)).status_code == 400
    assert client.post(url+"import", json=body).json()["known"]
    hits = client.post(url+"search",json={"saved":True}).json()
    assert hits["total"] == 1 and hits["items"][0]["personal"]["draft"] == edit["draft"]
    criteria = {"saved": True, "entity": "people", "role": "Responsable maintenance", "country": "MA"}
    miss = client.post(url+"search", json=criteria).json()
    assert not miss["list_empty"] and miss["local_matches"] == 1 and not miss["items"]
    assert client.post(url+"search", json=dict(criteria, country="CH")).json()["local_matches"] == 0
    assert client.post(url+"personal",json=dict(edit,revision=1,saved=False)).json()["revision"] == 2
    assert not client.post(url+"search",json={"saved":True}).json()["items"]
    assert not client.db_path.exists()
