import asyncio
import os
import time

from sellbird import directory as d
from sellbird.dashboard import _watch_directory
from tests.test_dashboard_signals import client  # noqa: F401


APOLLO = """First Name,Last Name,Title,Company Name,Email,Email Status,Primary Email Last Verified At,# Employees,Industry,Person Linkedin Url,Website,City,Country,Company City,Company Country,Corporate Phone,Company Phone,Do Not Call,Email Bounced,Replied
Nora,Test,Manager,Demo,nora@example.test,Verified,2026-10-27T11:42:32Z,100,automotive,https://linkedin.com/in/nora/?x=1,https://www.example.test,Kenitra,Morocco,Rabat,Morocco,'+212 500-000000,,true,false,false
Sam,Test,Manager,Demo,,Unavailable,,100,automotive,http://www.linkedin.com/in/sam,https://example.test,,Morocco,Rabat,Morocco,,+212500000000,false,false,false
"""


def test_apollo_preview_and_roundtrip(client):
    url = "/api/directory/"
    body = {"filename":"apollo.csv", "text":APOLLO, "modified":1700000000}
    r = client.post(url+"preview",json=body).json()
    assert (r["ma"],r["without_email"]) == (2,1)
    assert client.post(url+"search",json={}).json()["total"] == 0
    assert client.post(url+"import",json=body).json()["added"] == 2
    items = client.post(url+"search",json={"industry":"Automobile"}).json()["items"]
    assert items[0]["no_call"] == "yes" and items[0]["company_phone"] == "+212500000000"
    assert items[0]["city"] == "Kénitra" and items[0]["company_city"] == "Rabat"
    assert not items[1]["city"] and not items[1]["phone"]
    assert items[0]["linkedin"] == "https://www.linkedin.com/in/nora"
    assert client.post(url+"search",json={"quality":"missing"}).json()["total"] == 1
    assert client.post(url+"search",json={"quality":"verified"}).json()["total"] == 1
    exported = client.post(url+"export",json={})
    assert exported.status_code == 403
    assert exported.json()["error"] == "export_disabled"


def test_only_supported_inference_and_manual_protection(tmp_path):
    p = tmp_path / d.FILE
    csv = "Name,Email,Company,Domain,Industry,Country\n"
    d.ingest(p, (csv + "A,a@example.test,Example,example.test,,MA\n"
                 "B,b@example.test,Example,example.test,,MA\n"
                 "C,c@example.test,Other,example.test,,MA").encode(),"initial.csv")
    r = d.ingest(p,(csv+"D,d@example.test,Example,example.test,Automobile,MA").encode(),"new.csv")
    assert r["corrected"] == 2
    data = d.search(p,{"quality":"inferred"})
    assert data["total"]==2
    a = data["items"][0]
    with d.connect(p, True) as db:
        d.save(db, {**a,"industry":"Services"}, "", a["id"], a["updated"])
        assert d.repair(db) == 1
        assert d.repair(db) == 0
    assert d.search(p,{"quality":"inferred"})["total"] == 0
    assert d.search(p,{"industry":"Services"})["total"] == 1
    assert d.search(p,{"industry":"Automobile"})["total"] == 1


def test_dated_updates_no_downgrade_or_new_person_using_an_old_mailbox(tmp_path):
    p=tmp_path/d.FILE
    d.ingest(p, APOLLO.encode(), "original.csv",modified=1710000000)
    changed = APOLLO.replace("Manager","Director").replace("true","false")
    d.ingest(p, changed.encode(), "recent.csv",modified=1730000000)
    d.ingest(p, (APOLLO+"\n").encode(), "old.csv",modified=1720000000)
    assert d.search(p,{"role":"Director"})["total"]==2
    assert d.search(p,{})["items"][0]["no_call"]=="yes"
    assert d.ingest(p,b"Name,Email\nAnother,nora@example.test","other.csv")["conflict_rows"]==[1]
    r = d.ingest(p,b"Name,Email,LinkedIn\nSam Test,sam@example.test,https://linkedin.com/in/sam","email.csv")
    assert r["updated"] == 1 and d.search(p,{"quality":"missing"})["total"]==0


def test_repairs_legacy_data_with_no_file_and_imports_while_other_screen_is_open(tmp_path):
    p=tmp_path/d.FILE
    d.ingest(p,APOLLO.encode(),"local.csv")
    with d.connect(p, True) as db:
        db.execute("""UPDATE cards SET city='old', payload=json_set(payload,'$.city','  Meknes  ')
                    WHERE email IS NOT NULL""")
    assert d.scan(p)["corrected"]==1
    assert d.search(p,{"city":"meknes"})["items"][0]["city"]=="Meknès"
    async def run():
        task = asyncio.create_task(_watch_directory(p, interval=.03))
        try:
            await asyncio.sleep(.1)
            f = tmp_path/d.INBOX/"new.csv"
            f.write_bytes(b"Company,Country\nNew,MA")
            os.utime(f,(time.time()-10,)*2)
            for _ in range(50):
                await asyncio.sleep(.04)
                if d.search(p,{})["total"] == 3:
                    break
            assert d.search(p,{})["total"]==3
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
    asyncio.run(run())
