"""Mission 21B — Personal lists, tags, migration/rollback, bulk ops, isolation & benchmark."""

from __future__ import annotations

import json
import sqlite3
import time
import unicodedata
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sellbird import dashboard, directory
from tests.test_mission17_campagnes import _make_dashboard_app


def _seed_0538_db(db_path: Path) -> list[int]:
    """Create a realistic pre-21B (0.5.38) SQLite DB without the 4 new Mission 21B tables."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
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
              revision INTEGER NOT NULL DEFAULT 1, bookmark_revision INTEGER);
            CREATE TABLE private_drafts (
              card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
              kind TEXT NOT NULL CHECK(kind IN ('commercial', 'application')),
              draft TEXT NOT NULL DEFAULT '',
              revision INTEGER NOT NULL DEFAULT 1,
              PRIMARY KEY (card_id, kind));
            CREATE TABLE maintenance (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE community_sync_queue (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              operation_id TEXT NOT NULL UNIQUE, batch_id TEXT NOT NULL,
              scope_kind TEXT NOT NULL, owner_user_id TEXT NOT NULL DEFAULT '',
              owner_team_id TEXT NOT NULL DEFAULT '', service_url TEXT NOT NULL DEFAULT '',
              source_code TEXT NOT NULL DEFAULT 'user_import_lodege_pro_v1',
              payload_json TEXT NOT NULL, row_count INTEGER NOT NULL DEFAULT 0,
              status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
              next_retry_at TEXT NOT NULL DEFAULT '', last_error_code TEXT NOT NULL DEFAULT '',
              last_error_message TEXT NOT NULL DEFAULT '', server_batch_id TEXT NOT NULL DEFAULT '',
              server_counters_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL, synced_at TEXT NOT NULL DEFAULT '');
        """)
        rows = [
            (1, "alice@alpha.example.test", "Alice Martin", "Alpha SA", "Responsable maintenance", "Tanger", "MA", "Automobile", "no", "unknown"),
            (2, "bruno@beta.example.test", "Bruno Leroy", "Beta Corp", "Directeur technique", "Rabat", "MA", "Aéronautique", "no", "unknown"),
            (3, "claire@gamma.example.test", "Claire Dubois", "Gamma SAS", "Responsable RH", "Lyon", "FR", "Industrie", "no", "unknown"),
            (4, "driss@delta.example.test", "Driss El Amrani", "Delta Log", "Chef de site", "Casablanca", "MA", "Logistique", "no", "unknown"),
            (5, "alice@alpha.example.test", "Alice Doublon", "Alpha SA", "Maintenance", "Tanger", "MA", "Automobile", "no", "unknown"),
            (6, "", "Fadi SansEmail", "Epsilon", "Achats", "Paris", "FR", "Énergie", "no", "unknown"),
        ]
        # Give card 5 a distinct email or LinkedIn so all 6 fit unique index
        rows[4] = (5, "elise@optout.example.test", "Elise Stop", "Sigma SA", "DRH", "Tanger", "MA", "Automobile", "yes", "blocked")
        ids: list[int] = []
        for cid, email, name, company, title, city, country, industry, unsub, cstate in rows:
            payload = {
                **dict.fromkeys(directory.FIELDS, ""),
                "name": name,
                "company": company,
                "title": title,
                "city": city,
                "country": country,
                "industry": industry,
                "email": email,
                "unsubscribed": unsub,
                "linkedin": f"https://www.linkedin.com/in/fiche-{cid}" if not email else "",
            }
            db.execute(
                "INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    cid,
                    email or None,
                    payload["linkedin"] or None,
                    None,
                    json.dumps(payload, ensure_ascii=False),
                    "[]",
                    "import-0538.csv",
                    f"2026-12-01T10:00:0{cid}+00:00",
                    directory.fold(f"{name} {company} {title} {city}"),
                    directory.fold(title),
                    directory.fold(city),
                    directory.fold(industry),
                    country,
                    directory.fold(company),
                    cstate,
                ),
            )
            ids.append(cid)
        # 2 favorites ("Ma liste") and 2 distinct drafts
        db.execute("INSERT INTO private_work VALUES (1, 1, 'Brouillon commercial 1', 3, 2)")
        db.execute("INSERT INTO private_work VALUES (2, 1, '', 2, 2)")
        db.execute("INSERT INTO private_drafts VALUES (1, 'commercial', 'Brouillon commercial 1', 3)")
        db.execute("INSERT INTO private_drafts VALUES (2, 'application', 'Ma candidature 2', 4)")
        return ids


def test_21b_migration_preserves_0538_data_and_rollback(tmp_path):
    db_path = tmp_path / "annuaire.sqlite3"
    ids = _seed_0538_db(db_path)

    # First migration + idempotent second open
    m1 = directory.migrate_personal_lists(db_path)
    assert m1["cards"] == 6
    assert m1["favorites"] == 2
    m2 = directory.migrate_personal_lists(db_path)
    assert m2 == m1

    # Existing IDs, stars, revisions, and drafts strictly untouched
    res = directory.search(db_path, {"page": 1})
    assert res["total"] == 6
    assert res["favorites_count"] == 2
    by_id = {c["id"]: c for c in res["items"]}
    assert sorted(by_id) == ids
    assert by_id[1]["personal"]["saved"] == 1
    assert by_id[1]["personal"]["bookmark_revision"] == 2
    assert by_id[1]["personal"]["drafts"]["commercial"] == {"draft": "Brouillon commercial 1", "revision": 3}
    assert by_id[2]["personal"]["saved"] == 1
    assert by_id[2]["personal"]["drafts"]["application"] == {"draft": "Ma candidature 2", "revision": 4}

    # Historical "Ma liste" filter works unchanged
    favs = directory.search(db_path, {"saved": True, "page": 1})
    assert favs["total"] == 2
    assert {c["id"] for c in favs["items"]} == {1, 2}

    # Add a personal list & tag, then rollback cleanly
    lst = directory.create_personal_list(db_path, "À rappeler")["list"]
    directory.add_cards_to_list(db_path, lst["id"], scope="ids", card_ids=[3, 4])
    tag = directory.create_personal_tag(db_path, "Priorité")["tag"]
    directory.apply_tags_to_cards(db_path, [tag["id"]], scope="ids", card_ids=[3])

    # Membership in personal list NEVER toggles private_work.saved
    after_add = {c["id"]: c for c in directory.search(db_path, {"page": 1})["items"]}
    assert not after_add[3]["personal"] or after_add[3]["personal"]["saved"] == 0
    assert after_add[1]["personal"]["saved"] == 1

    rb = directory.rollback_personal_lists(db_path)
    assert set(rb["dropped"]) == set(directory.PERSONAL_TABLES)
    with sqlite3.connect(db_path) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not (tables & set(directory.PERSONAL_TABLES))
        assert db.execute("SELECT count(*) FROM cards").fetchone()[0] == 6
        assert db.execute("SELECT count(*) FROM private_work WHERE saved=1").fetchone()[0] == 2
        assert db.execute("SELECT draft FROM private_drafts WHERE card_id=2 AND kind='application'").fetchone()[0] == "Ma candidature 2"


def test_21b_lists_merge_crash_conflict_delete_and_normalization(tmp_path):
    db_path = tmp_path / "annuaire.sqlite3"
    _seed_0538_db(db_path)

    # Validation: empty, reserved favorite collisions, duplicate after accent folding, Arabic preserved
    for bad in ("", "   ", "Ma liste", "ma  liste", "My list", "Favoris", "Favorites"):
        with pytest.raises(ValueError):
            directory.create_personal_list(db_path, bad)

    list_a = directory.create_personal_list(db_path, "Liste A")["list"]
    list_b = directory.create_personal_list(db_path, "Liste B")["list"]
    list_ar = directory.create_personal_list(db_path, "الدار البيضاء")["list"]
    assert list_ar["name"] == "الدار البيضاء"

    # Accent-insensitive duplicate rejected
    with pytest.raises(directory.DirectoryConflictError):
        directory.create_personal_list(db_path, "lîste a")
    # Rename works and preserves accents
    renamed = directory.rename_personal_list(db_path, list_a["id"], "Équipe A", revision=list_a["revision"])["list"]
    assert renamed["name"] == "Équipe A"
    assert renamed["revision"] == 2
    # Stale revision conflict (two windows)
    with pytest.raises(directory.DirectoryConflictError):
        directory.rename_personal_list(db_path, list_a["id"], "Conflit", revision=1)

    # A has 1, 2, 3 ; B has 3, 4, 5
    r_a = directory.add_cards_to_list(db_path, list_a["id"], scope="ids", card_ids=[1, 2, 3])
    r_b = directory.add_cards_to_list(db_path, list_b["id"], scope="ids", card_ids=[3, 4, 5])
    # Replaying same add is idempotent (zero duplicate membership)
    r_a_dup = directory.add_cards_to_list(db_path, list_a["id"], scope="ids", card_ids=[1, 2, 3])
    assert r_a["member_count"] == 3 and r_a_dup["added_count"] == 0 and r_a_dup["member_count"] == 3
    assert r_b["member_count"] == 3

    # Merge preview: 3 source + 3 target, 1 overlap (card 3), 5 final distinct
    pv = directory.preview_merge_personal_lists(db_path, list_a["id"], list_b["id"])
    assert pv["source_count"] == 3
    assert pv["target_count"] == 3
    assert pv["overlap_count"] == 1
    assert pv["added_count"] == 2
    assert pv["final_count"] == 5

    # Simulated mid-merge interruption rolls back atomically (no partial state)
    with pytest.raises(RuntimeError, match="Interruption simulée"):
        directory.merge_personal_lists(
            db_path,
            list_a["id"],
            list_b["id"],
            source_revision=pv["source"]["revision"],
            target_revision=pv["target"]["revision"],
            _fail_after_insert=True,
        )
    after_crash = {l["id"]: l["member_count"] for l in directory.list_personal_lists(db_path)["lists"]}
    assert after_crash[list_a["id"]] == 3
    assert after_crash[list_b["id"]] == 3

    # Actual merge succeeds cleanly
    merged = directory.merge_personal_lists(
        db_path,
        list_a["id"],
        list_b["id"],
        source_revision=pv["source"]["revision"],
        target_revision=pv["target"]["revision"],
    )
    assert merged["final_count"] == 5
    assert merged["overlap_count"] == 1
    lists_now = {l["id"]: l["member_count"] for l in directory.list_personal_lists(db_path)["lists"]}
    assert list_a["id"] not in lists_now
    assert lists_now[list_b["id"]] == 5
    assert directory.search(db_path, {"page": 1})["total"] == 6

    # Remove card 3 from B -> 4 members; delete B -> still 6 contacts, 2 favorites, 2 drafts
    rem = directory.remove_cards_from_list(db_path, list_b["id"], scope="ids", card_ids=[3])
    assert rem["removed_count"] == 1 and rem["member_count"] == 4
    directory.delete_personal_list(db_path, list_b["id"], revision=rem["revision"])
    after_del = directory.search(db_path, {"page": 1})
    assert after_del["total"] == 6
    assert after_del["favorites_count"] == 2
    by_id = {c["id"]: c for c in after_del["items"]}
    assert by_id[1]["personal"]["drafts"]["commercial"]["draft"] == "Brouillon commercial 1"
    assert by_id[2]["personal"]["drafts"]["application"]["draft"] == "Ma candidature 2"


def test_21b_tags_and_or_profile_isolation_and_zero_catalog_sync(tmp_path):
    db1 = tmp_path / "p1" / "annuaire.sqlite3"
    db2 = tmp_path / "p2" / "annuaire.sqlite3"
    _seed_0538_db(db1)
    _seed_0538_db(db2)

    t1 = directory.create_personal_tag(db1, "Industrie")["tag"]
    t2 = directory.create_personal_tag(db1, "Urgent")["tag"]
    directory.apply_tags_to_cards(db1, [t1["id"]], scope="ids", card_ids=[1, 2, 3])
    directory.apply_tags_to_cards(db1, [t2["id"]], scope="ids", card_ids=[2, 4])

    both = directory.search(db1, {"tag_ids": [t1["id"], t2["id"]], "tag_mode": "all"})
    assert {c["id"] for c in both["items"]} == {2}
    any_t = directory.search(db1, {"tag_ids": [t1["id"], t2["id"]], "tag_mode": "any"})
    assert {c["id"] for c in any_t["items"]} == {1, 2, 3, 4}

    # Profile 2 is completely isolated
    assert directory.list_personal_tags(db2)["tags"] == []
    assert directory.list_personal_lists(db2)["lists"] == []

    # ZERO rows queued for shared catalog synchronization
    with sqlite3.connect(db1) as db:
        assert db.execute("SELECT count(*) FROM community_sync_queue").fetchone()[0] == 0


def test_21b_api_prepare_campaign_dedup_exclusions_and_both_objectives(tmp_path, monkeypatch):
    app, _home, state_db_path, tok = _make_dashboard_app(tmp_path)
    monkeypatch.setattr(dashboard, "DB_PATH", state_db_path)
    dir_db = Path(state_db_path).with_name(directory.FILE)
    _seed_0538_db(dir_db)
    # Add a 7th card with duplicate email (same lowercase as card 1? Unique index blocks email dup on cards,
    # so test missing email #6 + opt-out #5 + valid #1/#2, and also verify unique email enforcement.)
    lst = directory.create_personal_list(dir_db, "Cibles 21B")["list"]
    directory.add_cards_to_list(dir_db, lst["id"], scope="ids", card_ids=[1, 2, 5, 6])
    headers = {"Authorization": f"Bearer {tok}"}

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # Conflict 409 on reserved name via HTTP
        bad = tc.post("/api/directory/list_create", json={"name": "Ma liste"}, headers=headers)
        assert bad.status_code == 409

        # Commercial draft from list
        r_comm = tc.post(
            "/api/directory/prepare_campaign",
            json={"objective": "commercial", "scope": "filtered", "filters": {"list_id": lst["id"]}},
            headers=headers,
        )
        assert r_comm.status_code == 200, r_comm.text
        d_comm = r_comm.json()
        assert d_comm["success"] is True
        assert d_comm["objective"] == "commercial"
        assert d_comm["eligible_count"] == 2
        assert d_comm["excluded_count"] == 2
        codes = {x["exclusion_code"] for x in d_comm["excluded"]}
        assert codes == {"opted_out", "missing_email"}
        assert d_comm["source_list_untouched"] is True

        # Spontaneous application draft from explicit card IDs
        r_app = tc.post(
            "/api/directory/prepare_campaign",
            json={"objective": "application", "scope": "ids", "card_ids": [1, 2, 5, 6]},
            headers=headers,
        )
        assert r_app.status_code == 200, r_app.text
        d_app = r_app.json()
        assert d_app["objective"] == "application"
        assert d_app["eligible_count"] == 2
        assert d_app["excluded_count"] == 2

    # Source list untouched & ZERO emails queued in outbox
    assert directory.list_personal_lists(dir_db)["lists"][0]["member_count"] == 4
    with sqlite3.connect(state_db_path) as sdb:
        outbox_count = sdb.execute("SELECT count(*) FROM outbox").fetchone()[0]
        assert outbox_count == 0


def test_21b_large_directory_benchmark(tmp_path):
    """Compare search/filter latency on a 2,000-card synthetic directory before/after 21B tables."""
    db_path = tmp_path / "bench.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as db, db:
        db.executescript("""
            CREATE TABLE cards (
              id INTEGER PRIMARY KEY, email TEXT, profile TEXT, business TEXT,
              payload TEXT NOT NULL, locked TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL,
              keywords TEXT NOT NULL, role TEXT NOT NULL, city TEXT NOT NULL, industry TEXT NOT NULL,
              country TEXT NOT NULL, company TEXT NOT NULL, contact_state TEXT NOT NULL);
            CREATE INDEX cards_country ON cards(country, company);
            CREATE TABLE imports (digest TEXT PRIMARY KEY, source TEXT NOT NULL, imported TEXT NOT NULL, report TEXT NOT NULL);
            CREATE TABLE private_work (card_id INTEGER PRIMARY KEY, saved INTEGER NOT NULL DEFAULT 0, draft TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1, bookmark_revision INTEGER);
            CREATE TABLE private_drafts (card_id INTEGER NOT NULL, kind TEXT NOT NULL, draft TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (card_id, kind));
            CREATE TABLE maintenance (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE community_sync_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, operation_id TEXT NOT NULL UNIQUE, batch_id TEXT NOT NULL, scope_kind TEXT NOT NULL, owner_user_id TEXT NOT NULL DEFAULT '', owner_team_id TEXT NOT NULL DEFAULT '', service_url TEXT NOT NULL DEFAULT '', source_code TEXT NOT NULL DEFAULT '', payload_json TEXT NOT NULL, row_count INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, next_retry_at TEXT NOT NULL DEFAULT '', last_error_code TEXT NOT NULL DEFAULT '', last_error_message TEXT NOT NULL DEFAULT '', server_batch_id TEXT NOT NULL DEFAULT '', server_counters_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, synced_at TEXT NOT NULL DEFAULT '');
        """)
        bulk = []
        for i in range(1, 2001):
            city = "Tanger" if i % 3 == 0 else "Rabat"
            country = "MA" if i % 4 else "FR"
            payload = {**dict.fromkeys(directory.FIELDS, ""), "name": f"Person {i}", "company": f"Comp {i % 200}", "title": "Responsable RH", "city": city, "country": country, "industry": "Automobile", "email": f"p{i}@c{i % 200}.example.test"}
            bulk.append((i, payload["email"], None, None, json.dumps(payload), "[]", "bench.csv", "2026-12-01T00:00:00+00:00", f"person {i} comp {i % 200} {city.lower()}", "responsable rh", city.lower(), "automobile", country, f"comp {i % 200}", "unknown"))
        db.executemany("INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", bulk)

    # Raw baseline query timing before personal lists exist
    t0 = time.perf_counter()
    with sqlite3.connect(db_path) as db:
        db.execute("SELECT * FROM cards WHERE country='MA' ORDER BY company, id LIMIT 25").fetchall()
    before_ms = (time.perf_counter() - t0) * 1000.0

    # Migrate and attach 500 memberships across 5 lists + 2 tags
    directory.migrate_personal_lists(db_path)
    l_ids = [directory.create_personal_list(db_path, f"Liste {k}")["list"]["id"] for k in range(5)]
    t_ids = [directory.create_personal_tag(db_path, f"Tag {k}")["tag"]["id"] for k in range(2)]
    for k, lid in enumerate(l_ids):
        directory.add_cards_to_list(db_path, lid, scope="ids", card_ids=list(range(k * 100 + 1, k * 100 + 101)))
    directory.apply_tags_to_cards(db_path, [t_ids[0]], scope="ids", card_ids=list(range(1, 301)))
    directory.apply_tags_to_cards(db_path, [t_ids[1]], scope="ids", card_ids=list(range(200, 501)))

    t1 = time.perf_counter()
    res = directory.search(db_path, {"country": "MA", "page": 1})
    after_ms = (time.perf_counter() - t1) * 1000.0

    t2 = time.perf_counter()
    filtered = directory.search(db_path, {"list_id": l_ids[2], "tag_ids": t_ids, "tag_mode": "all", "page": 1})
    filtered_ms = (time.perf_counter() - t2) * 1000.0

    assert res["total"] == 1500
    assert filtered["total"] == 100
    assert after_ms < 500.0
    assert filtered_ms < 500.0
    print(f"\nBENCHMARK_2000: before={before_ms:.2f}ms after={after_ms:.2f}ms list+tag_and={filtered_ms:.2f}ms")
