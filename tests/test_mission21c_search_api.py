"""Mission 21C — Multilingual suggestions, Overpass refusals, measured coverage, and saved searches."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from starlette.testclient import TestClient

from sellbird import dashboard, directory
from sellbird.collectors.discover import OpenStreetMap
from sellbird.shared_catalog import suggest_local_roles
from tests.test_mission17_campagnes import _make_dashboard_app


def _seed_21c_db(db_path: Path, *, with_tech: bool = False) -> None:
    """Create a realistic local annuaire.sqlite3 covering seniority, dept, size, freshness, Arabic cities."""
    now = datetime.now(timezone.utc)
    recent_ts = (now - timedelta(days=5)).isoformat()
    old_ts = (now - timedelta(days=220)).isoformat()
    rows = [
        ("n1@a.example.test", "Nadia Benali", "Responsable RH", "Alpha", "Tanger", "MA", "Automobile", "11-50", recent_ts, "SAP" if with_tech else ""),
        ("n2@b.example.test", "Karim Mansouri", "Directeur technique", "Beta", "الدار البيضاء", "MA", "Aéronautique", "201-500", old_ts, "Salesforce" if with_tech else ""),
        ("n3@c.example.test", "Claire Dubois", "HR Manager", "Gamma", "Lyon", "FR", "Industrie", "1200", recent_ts, ""),
        ("n4@d.example.test", "Youssef Haddad", "مسؤول الصيانة", "Delta", "طنجة", "MA", "Automobile", "8", recent_ts, ""),
        ("n5@e.example.test", "Salma Chraibi", "CEO", "Epsilon", "Rabat", "MA", "Conseil", "", old_ts, ""),
    ]
    with directory.connect(db_path, True) as db:
        for email, name, title, comp, city, country, ind, size, obs, tech in rows:
            clean_city = directory.MA_CITIES.get(directory.fold(city), city) if country == "MA" else city
            payload = {
                **dict.fromkeys(directory.FIELDS, ""),
                "name": name,
                "title": title,
                "company": comp,
                "city": clean_city,
                "country": country,
                "industry": ind,
                "size": size,
                "email": email,
                "observed": obs,
            }
            if tech:
                payload["technologies"] = tech
            db.execute(
                "INSERT INTO cards(email,profile,business,payload,locked,source,updated,keywords,role,city,industry,country,company,contact_state) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    email, None, None,
                    json.dumps(payload, ensure_ascii=False),
                    "[]", "seed.csv", obs,
                    directory.fold(f"{name} {title} {comp} {clean_city} {ind}"),
                    directory.fold(title),
                    directory.fold(clean_city),
                    directory.fold(ind),
                    country,
                    directory.fold(comp),
                    "unknown",
                ),
            )


def test_21c_multilingual_role_and_arabic_city_suggestions(tmp_path):
    db_path = tmp_path / "annuaire.sqlite3"
    _seed_21c_db(db_path)

    for q, expected in [
        ("rh", "Responsable RH"),
        ("hr", "HR Manager"),
        ("الموارد البشرية", "Responsable RH"),
        ("الصيانة", "Responsable maintenance"),
        ("maint", "Maintenance Manager"),
        ("ceo", "Directeur général"),
        ("المدير العام", "CEO"),
    ]:
        hits = suggest_local_roles(q, local_directory_path=db_path)
        assert expected in hits, f"Expected {expected!r} in suggestions for {q!r}, got {hits}"

    # Arabic city normalization matches Tanger & Casablanca cleanly
    tanger = directory.search(db_path, {"city": "طنجة", "page": 1})
    assert tanger["total"] == 2
    casa = directory.search(db_path, {"city": "الدار البيضاء", "page": 1})
    assert casa["total"] == 1
    # Arabic role alias matches FR/EN HR
    hr = directory.search(db_path, {"role": "الموارد البشرية", "page": 1})
    assert hr["total"] == 2


def test_21c_overpass_refusals_walk_mirrors_and_raise_instead_of_empty(monkeypatch):
    collector = OpenStreetMap()
    collector.BACKOFF = 0.0
    query = SimpleNamespace(term="restaurant", coordinate="35.75,-5.83,10", location="Tanger, Morocco", limit=10, keyword=lambda: "restaurant tanger")

    # 1. Mirror 1 returns HTTP 200 timeout remark -> falls back to Mirror 2 valid JSON
    class _FakeResp:
        def __init__(self, status_code, payload=None, text=""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            if self._payload is None:
                raise ValueError("not json")
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=None, response=self)

    calls = []

    class _ClientFallback:
        async def post(self, url, **kwargs):
            calls.append(url)
            if len(calls) == 1:
                return _FakeResp(200, {"elements": [], "remark": "runtime error: Query timed out in \"query\"."})
            return _FakeResp(200, {"elements": [{"tags": {"name": "Café Atlas", "website": "https://atlas.example.test"}}]})

    res = asyncio.run(collector.fetch(_ClientFallback(), {}, query))
    assert len(calls) == 2
    assert len(res) == 1 and res[0].name == "Café Atlas"

    # 2. All mirrors returning HTTP 200 refusals / HTML / missing elements / rate remark must RAISE (never [])
    for bad_resp in [
        _FakeResp(200, {"elements": [], "remark": "too many requests"}),
        _FakeResp(200, {"remark": "memory limit exceeded"}),
        _FakeResp(200, None, text="<html>502 Bad Gateway</html>"),
        _FakeResp(200, {"error": "refused"}),
    ]:
        class _ClientBad:
            async def post(self, url, **kwargs):
                return bad_resp

        with pytest.raises(RuntimeError, match="Overpass"):
            asyncio.run(collector.fetch(_ClientBad(), {}, query))


def test_21c_advanced_filters_and_measured_coverage(tmp_path):
    db_no_tech = tmp_path / "no_tech.sqlite3"
    _seed_21c_db(db_no_tech, with_tech=False)

    base = directory.search(db_no_tech, {"page": 1})
    assert base["total"] == 5
    cov = base["field_coverage"]
    assert cov["total_cards"] == 5
    assert cov["with_size"] == 4
    assert cov["with_technologies"] == 0

    assert directory.search(db_no_tech, {"seniority": "executive"})["total"] == 2
    assert directory.search(db_no_tech, {"seniority": "manager"})["total"] == 3
    assert directory.search(db_no_tech, {"department": "hr"})["total"] == 2
    assert directory.search(db_no_tech, {"department": "maintenance"})["total"] == 2
    assert directory.search(db_no_tech, {"size_band": "1-10"})["total"] == 1
    assert directory.search(db_no_tech, {"size_band": "11-50"})["total"] == 1
    assert directory.search(db_no_tech, {"size_band": "201-1000"})["total"] == 1
    assert directory.search(db_no_tech, {"size_band": "1000+"})["total"] == 1
    assert directory.search(db_no_tech, {"freshness_days": 30})["total"] == 3

    db_tech = tmp_path / "with_tech.sqlite3"
    _seed_21c_db(db_tech, with_tech=True)
    res_tech = directory.search(db_tech, {"technology": "sap"})
    assert res_tech["field_coverage"]["with_technologies"] == 2
    assert res_tech["total"] == 1
    assert res_tech["items"][0]["name"] == "Nadia Benali"


def test_21c_saved_searches_migration_rollback_diff_and_api(tmp_path, monkeypatch):
    app, _home, state_db_path, tok = _make_dashboard_app(tmp_path)
    monkeypatch.setattr(dashboard, "DB_PATH", state_db_path)
    dir_db = Path(state_db_path).with_name(directory.FILE)
    _seed_21c_db(dir_db)
    headers = {"Authorization": f"Bearer {tok}"}

    # Idempotent migration
    m1 = directory.migrate_saved_searches(dir_db)
    m2 = directory.migrate_saved_searches(dir_db)
    assert m1["cards"] == 5 and m2 == m1

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # Create saved search (local)
        cr = tc.post(
            "/api/directory/saved_search_create",
            json={"scope": "local", "name": "RH Maroc", "criteria": {"department": "hr", "country": "MA"}},
            headers=headers,
        )
        assert cr.status_code == 200, cr.text
        ss = cr.json()["search"]

        # Duplicate name rejected with 409
        dup = tc.post(
            "/api/directory/saved_search_create",
            json={"scope": "local", "name": "rh maroc", "criteria": {"department": "hr"}},
            headers=headers,
        )
        assert dup.status_code == 409

        # First run creates baseline (0 new, 0 updated)
        r1 = tc.post(
            "/api/directory/search",
            json={"department": "hr", "country": "MA", "saved_search_id": ss["id"], "page": 1},
            headers=headers,
        )
        assert r1.status_code == 200
        d1 = r1.json()["saved_search_diff"]
        assert d1["is_first_run"] is True
        assert d1["new_count"] == 0 and d1["updated_count"] == 0 and d1["unchanged_count"] == 1

        # Add 1 new HR card in MA + update existing Nadia Benali
        with directory.connect(dir_db, True) as db:
            db.execute(
                "INSERT INTO cards(email,profile,business,payload,locked,source,updated,keywords,role,city,industry,country,company,contact_state) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "new-hr@z.example.test", None, None,
                    json.dumps({**dict.fromkeys(directory.FIELDS, ""), "name": "Amine RH", "title": "Responsable RH", "company": "Zeta", "city": "Fès", "country": "MA", "email": "new-hr@z.example.test"}, ensure_ascii=False),
                    "[]", "new.csv", datetime.now(timezone.utc).isoformat(),
                    "amine rh responsable rh zeta fes", "responsable rh", "fes", "", "MA", "zeta", "unknown",
                ),
            )
            db.execute("UPDATE cards SET updated=? WHERE email='n1@a.example.test'", (datetime.now(timezone.utc).isoformat(),))

        # Second explicit run accurately detects 1 new & 1 updated
        r2 = tc.post(
            "/api/directory/search",
            json={"department": "hr", "country": "MA", "saved_search_id": ss["id"], "page": 1},
            headers=headers,
        )
        assert r2.status_code == 200
        d2 = r2.json()["saved_search_diff"]
        assert d2["is_first_run"] is False
        assert d2["new_count"] == 1
        assert d2["updated_count"] == 1
        assert d2["unchanged_count"] == 0

    # Zero writes to community_sync_queue
    with sqlite3.connect(dir_db) as db:
        assert db.execute("SELECT count(*) FROM community_sync_queue").fetchone()[0] == 0

    # Reversible rollback drops ONLY saved_searches and preserves cards
    rb = directory.rollback_saved_searches(dir_db)
    assert rb["dropped"] == ["saved_searches"]
    with sqlite3.connect(dir_db) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "saved_searches" not in tables
        assert db.execute("SELECT count(*) FROM cards").fetchone()[0] == 6
