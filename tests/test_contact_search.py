import asyncio
import csv
import io
import sqlite3
from contextlib import closing

from sellbird.state import StateManager
from tests.test_dashboard_signals import client  # noqa: F401


def test_contacts_during_first_startup_before_crm_schema(client):
    client.db_path.parent.mkdir(parents=True, exist_ok=True)
    client.db_path.touch()
    assert client.get("/api/contact-search?size=12").json() == {
        "items": [], "total": 0, "page": 1, "page_size": 12,
    }
    assert client.get("/api/prospects").json() == []
    with closing(sqlite3.connect(client.db_path)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='prospects'").fetchone()


def seed_contacts(db):
    asyncio.run(StateManager(str(db)).init_db())
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            "INSERT INTO companies (id, name, industry, location) VALUES (?, ?, ?, ?)",
            ("steel", "Atelier Démo", "Métallurgie", "Kénitra, Maroc"),
        )
        conn.executemany(
            "INSERT INTO prospects (id, first_name, created_at) VALUES (?, ?, '2026-10-01')",
            [(f"p{i:03}", f"Contact {i}") for i in range(210)],
        )
        conn.executemany(
            """INSERT INTO prospects
               (id, company_id, first_name, title, email, email_verified, status, stage, created_at)
               VALUES (?, 'steel', ?, ?, ?, 1, ?, ?, '2026-09-01')""",
            [
                ("older", "Inès", "Directrice technique", "ines@example.test", "new", "talking"),
                ("blocked", "Anne", "Responsable maintenance", "anne@example.test", "opted_out", "lost"),
                ("missing", "Paul", "Comptable", "", "new", "new"),
            ],
        )
        conn.execute("UPDATE prospects SET email_status = 'verified' WHERE id IN ('older', 'blocked')")
        conn.execute("INSERT INTO signal_codes (code, label) VALUES ('DEMO', 'Job posting')")
        conn.executemany(
            """INSERT INTO observations (id, company_id, prospect_id, signal_code, evidence_url, observed_at)
               VALUES (?, 'steel', ?, 'DEMO', ?, ?)""",
            [
                ("old", "", "https://example.test/old", "2026-09-01"),
                ("latest", "", "https://example.test/jobs", "2026-10-01"),
                ("personal", "older", "https://example.test/personal", "2026-11-01"),
            ],
        )


def test_contact_history_is_private_and_not_limited_to_25_latest_sends(client):
    seed_contacts(client.db_path)
    with closing(sqlite3.connect(client.db_path)) as db, db:
        db.executemany(
            "INSERT INTO outbox(id, prospect_id, status, sent_at, body) VALUES (?, ?, ?, ?, 'private content')",
            [("old", "p209", "sent", "2025-01-01"), ("draft", "p208", "pending_review", None),
             ("failed", "p207", "failed", None), ("later", "p209", "sent", "2025-02-01")]
            + [(f"new-{i}", f"p{i:03}", "sent", "2026-01-01") for i in range(30)],
        )
    result = client.get("/api/contact-search")
    assert "private content" not in result.text
    rows = {row["id"]: row for row in result.json()["items"]}
    assert rows["p209"]["outreach_state"] == "sent"
    assert rows["p209"]["outreach_last_sent"] == "2025-02-01"
    assert rows["p208"]["outreach_state"] == "draft"
    assert rows["p207"]["outreach_state"] == "none"


def test_searches_all_saved_contacts_and_labels_company_location(client):
    seed_contacts(client.db_path)
    assert len(client.get("/api/prospects").json()) == 200
    assert client.get("/api/contact-search").json()["total"] == 213
    page = client.get("/api/contact-search", params={"page": 9}).json()
    assert page["page"] == 9 and len(page["items"]) == 13
    assert client.get("/api/contact-search", params={"page": 99}).json()["page"] == 9

    filters = {"q": "inès", "title": "Maintenance; Directrice", "location": "kenitra",
               "industry": "metallurgie", "email": "verified", "stage": "talking"}
    result = client.get("/api/contact-search", params=filters).json()
    assert result["total"] == 1 and result["page"] == 1
    row = result["items"][0]
    assert row["id"] == "older"
    assert row["company_location"] == "Kénitra, Maroc"
    assert row["company_evidence"]["label"] == "Job posting"
    assert row["company_evidence"]["evidence_url"] == "https://example.test/jobs"
    assert client.get("/api/contact-search", params={"q": "%_"}).json()["total"] == 0
    missing = client.get("/api/contact-search", params={"email": "missing", "location": "kenitra"}).json()
    assert [p["id"] for p in missing["items"]] == ["missing"]


def test_selected_prospect_export_route_is_disabled(client):
    seed_contacts(client.db_path)
    path = "/api/export/selected-prospects.csv"
    response = client.post(path, json={"ids": ["older", "blocked", "missing", "older"]})
    assert response.status_code == 403
    assert response.json()["error"] == "export_disabled"


def test_discovery_estimate_applies_only_the_requested_industry_and_city(client, monkeypatch):
    from sellbird import config

    fixture = config.load_config()
    saved = fixture.icp.model_copy(deep=True)
    monkeypatch.setattr(config, "load_config", lambda: fixture)
    response = client.post("/api/discover/estimate", json={
        "provider": "osm", "industries": ["maintenance industrielle"], "cities": ["Kénitra"],
        "limit": 10, "depth": 10, "max_spend": 0,
    })
    assert response.status_code == 200
    data = response.json()
    assert data["free"] and data["query_count"] == 1
    assert "maintenance industrielle" in data["queries"][0] and "Kénitra" in data["queries"][0]
    assert fixture.icp == saved
    assert client.post("/api/discover/estimate", json={"provider": "osm", "cities": "Kénitra"}).status_code == 400


def test_targeted_search_previews_public_people_then_saves_only_the_selection(client, monkeypatch):
    import httpx

    from sellbird import dashboard
    from sellbird.collectors import discover, profile
    from sellbird.models.company import Company
    from tests.test_discover import FakeProvider, biz

    state = StateManager(str(client.db_path))
    asyncio.run(state.init_db())
    asyncio.run(state.add_company(Company(name="Old company", domain="old-company.test",
                                          location="Rabat", industry="Transport")))
    assert client.post("/api/signals/status", json={"code": "FOUND_IN_SERP",
                                                   "status": "confirmed"}).json()["changed"] == 1
    provider = FakeProvider([[biz(name="Atelier Démo", domain="atelier-demo.test",
                                  website="https://atelier-demo.test", location="Kénitra")]])
    finish = asyncio.Event()
    fetch = provider.fetch
    count_unprofiled = StateManager.count_companies_needing_profile

    async def fetch_when_polled(*args):
        await finish.wait()
        return await fetch(*args)

    async def count_after_search(db):
        # Finish the run while the dashboard is reading the provider status.
        finish.set()
        await dashboard._discovery_task
        return await count_unprofiled(db)

    monkeypatch.setattr(provider, "fetch", fetch_when_polled)
    monkeypatch.setattr(StateManager, "count_companies_needing_profile", count_after_search)
    monkeypatch.setitem(discover.PROVIDERS, "fake", provider)
    urls = []

    def website(request):
        urls.append(str(request.url))
        assert request.url.host == "atelier-demo.test"
        content = '<a href="/team">Our team</a>' if request.url.path == "/" else """
            <div><h2>Alice Durand</h2><p>Responsable maintenance</p></div>
            <div><h2>Claire Martin</h2><p>Directrice technique</p></div>
            <div><h2>John Miller</h2><p>Comptable</p></div>
        """
        return httpx.Response(200, text=content, headers={"Content-Type": "text/html"})

    monkeypatch.setattr(profile, "public_http_client", lambda **kwargs: httpx.AsyncClient(
        transport=httpx.MockTransport(website), **kwargs))
    body = {"provider": "fake", "cities": ["Kénitra"], "industries": ["Métallurgie"],
            "titles": ["Responsable maintenance", "Directrice technique"], "max_spend": 0}
    estimate = client.post("/api/discover/estimate", json=body).json()
    assert estimate["titles"] == body["titles"] and estimate["people_site_limit"] > 0
    assert "Métallurgie" in estimate["queries"][0] and "Kénitra" in estimate["queries"][0]
    assert provider.calls == 0 and urls == []
    assert client.post("/api/discover/run", json={**body, "titles": "wrong"}).status_code == 400
    assert client.post("/api/discover/run", json=body).json()["success"]
    data = client.get("/api/discover/providers").json()
    assert not data["running"]
    preview = data["last_report"]["people"]
    assert preview["sites_read"] == 1
    assert urls == ["https://atelier-demo.test", "https://atelier-demo.test/team"]
    assert {person["first_name"] for person in preview["candidates"]} == {"Alice", "Claire"}
    assert client.get("/api/contact-search").json()["total"] == 0
    selected = next(person for person in preview["candidates"] if person["first_name"] == "Claire")
    assert selected["location"] == "Kénitra"
    assert selected["source_url"] == "https://atelier-demo.test/team"

    path = "/api/discover/contacts"
    selection = {"run_id": preview["id"], "ids": [selected["id"]]}
    assert client.post(path, json={**selection, "run_id": "stale"}).status_code == 409
    assert client.post(path, json={**selection, "ids": [99]}).status_code == 400
    assert client.post(path, json=selection).json()["success"]
    assert client.post(path, json=selection).json()["success"]
    contacts = client.get("/api/contact-search").json()["items"]
    assert len(contacts) == 1 and contacts[0]["first_name"] == "Claire"
    assert not contacts[0]["email"]
    assert client.get("/api/outbox").json()["pending"] == []
