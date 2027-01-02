"""Mission 21D — Email finder by domain/person, single/bulk verify, paid gate, completion & HTTP routes."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

from starlette.testclient import TestClient

from sellbird import dashboard, directory, email_tools
from sellbird.integrations import email_finder
from tests.test_mission17_campagnes import _make_dashboard_app


def _seed_21d_db(db_path: Path) -> None:
    rows = [
        (1, "nadia.benali@alpha.ma", "Nadia Benali", "Responsable RH", "Alpha", "alpha.ma", "verified", "2026-12-10T10:00:00+00:00", "no", "unknown", "[]"),
        (2, "karim.mansouri@alpha.ma", "Karim Mansouri", "Directeur technique", "Alpha", "alpha.ma", "", "", "no", "unknown", "[]"),
        (3, "", "Claire Dubois", "Production Manager", "Alpha", "alpha.ma", "", "", "no", "unknown", "[]"),
        (4, "contact@beta.fr", "Contact Beta", "Accueil", "Beta", "beta.fr", "", "", "no", "unknown", "[]"),
        (5, "bounce@gamma.ma", "Paul Rebond", "Achats", "Gamma", "gamma.ma", "", "", "no", "bounce", "[]"),
        (6, "", "Salma Verrou", "DRH", "Alpha", "alpha.ma", "", "", "no", "unknown", '["email"]'),
    ]
    with directory.connect(db_path, True) as db:
        for cid, email, name, title, comp, dom, qual, checked, unsub, cstate, locked in rows:
            payload = {
                **dict.fromkeys(directory.FIELDS, ""),
                "name": name,
                "title": title,
                "company": comp,
                "domain": dom,
                "country": "MA",
                "city": "Tanger",
                "email": email,
                "email_quality": qual,
                "email_checked": checked,
                "unsubscribed": unsub,
                "bounced": "yes" if cstate == "bounce" else "no",
                "linkedin": f"https://www.linkedin.com/in/m21d-{cid}" if not email else "",
            }
            db.execute(
                "INSERT INTO cards(id,email,profile,business,payload,locked,source,updated,keywords,role,city,industry,country,company,contact_state) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    cid,
                    email or None,
                    payload["linkedin"] or None,
                    None,
                    json.dumps(payload, ensure_ascii=False),
                    locked,
                    "import-21d.csv",
                    "2026-12-10T10:00:00+00:00",
                    directory.fold(f"{name} {comp} {dom}"),
                    directory.fold(title),
                    "tanger",
                    "",
                    "MA",
                    directory.fold(comp),
                    cstate,
                ),
            )
        # Add 1 personal favorite + 1 draft + 1 personal list to verify zero collateral writes
        db.execute("INSERT INTO private_work VALUES (2, 1, 'Brouillon 2', 2)")
        db.execute("INSERT INTO private_drafts VALUES (2, 'commercial', 'Brouillon 2', 2)")
        db.execute("INSERT INTO personal_lists VALUES ('plist-1', 'Test 21D', 'test 21d', 1, '2026-12-10', '2026-12-10')")
        db.execute("INSERT INTO personal_list_members VALUES ('plist-1', 2, '2026-12-10')")


def test_21d_find_by_domain_and_person_reuse_first(tmp_path):
    db_path = tmp_path / "annuaire.sqlite3"
    _seed_21d_db(db_path)

    # Domain search reuses local records & infers {f}.{l} with 0 EUR / 0 network
    dom_res = asyncio.run(email_tools.find_emails_by_domain(db_path, "https://www.alpha.ma/about"))
    assert dom_res["domain"] == "alpha.ma"
    assert dom_res["pattern"] == "{f}.{l}"
    assert dom_res["pattern_source"] == "known_email"
    assert dom_res["reused_count"] == 2
    assert dom_res["requires_paid_confirmation"] is False
    assert "0 €" in dom_res["cost_note"]

    # Person search: exact local match is reused immediately (including verified status)
    hit = asyncio.run(email_tools.find_email_by_person(db_path, first_name="Nadia", last_name="Benali", company="Alpha"))
    assert hit["reused"] is True
    assert hit["email"] == "nadia.benali@alpha.ma"
    assert hit["status"] == "verified"

    # Person search: unknown colleague derives {f}.{l} and stays honestly 'guess' (never 'verified')
    guessed = asyncio.run(email_tools.find_email_by_person(db_path, first_name="Youssef", last_name="Haddad", domain="alpha.ma"))
    assert guessed["reused"] is False
    assert guessed["email"] == "youssef.haddad@alpha.ma"
    assert guessed["status"] == "guess"
    assert guessed["pattern"] == "{f}.{l}"


def test_21d_verify_single_five_states_and_paid_confirmation_gate(tmp_path, monkeypatch):
    db_path = tmp_path / "annuaire.sqlite3"
    _seed_21d_db(db_path)

    # 1. Invalid syntax, disposable domain, local bounce
    r_bad = asyncio.run(email_tools.verify_email_single(db_path, "not-an-email"))
    assert r_bad["status"] == "invalid"
    r_disp = asyncio.run(email_tools.verify_email_single(db_path, "foo@mailinator.com"))
    assert r_disp["status"] == "invalid"
    r_bnc = asyncio.run(email_tools.verify_email_single(db_path, "bounce@gamma.ma"))
    assert r_bnc["status"] == "invalid"

    # 2. Offline syntax-only -> 'unverified' (never 'verified'!) and role account -> 'risky'
    r_unv = asyncio.run(email_tools.verify_email_single(db_path, "karim.mansouri@alpha.ma"))
    assert r_unv["status"] == "unverified"
    r_role = asyncio.run(email_tools.verify_email_single(db_path, "contact@beta.fr"))
    assert r_role["status"] == "risky"

    # 3. Paid confirmation gate: even with key configured, ZERO external calls without confirm_paid=True
    calls = []

    async def fake_mx(domain):
        return "mail.alpha.ma"

    async def fake_verify(email, mx_type, env):
        calls.append((email, mx_type, bool(env)))
        return "verified", False

    monkeypatch.setattr(email_finder, "get_mx_host", fake_mx)
    monkeypatch.setattr(email_finder, "_verify_candidate", fake_verify)
    env = SimpleNamespace(reoon_api_key="rk-fake-key", zerobounce_api_key="")

    # Default mode (use_paid_provider=False) never auto-enables paid verifier
    r_default = asyncio.run(email_tools.verify_email_single(db_path, "karim.mansouri@alpha.ma", env=env, allow_network=False))
    assert not calls
    assert r_default["status"] == "unverified"

    # Requesting paid verifier without confirm_paid returns confirmation preview & 0 HTTP calls
    r_gate = asyncio.run(email_tools.verify_email_single(db_path, "karim.mansouri@alpha.ma", env=env, use_paid_provider=True, confirm_paid=False))
    assert r_gate["requires_paid_confirmation"] is True
    assert "Reoon" in r_gate["provider_names"]
    assert not calls

    # Explicit confirmation calls verifier once and returns honest 'verified' + source + date
    r_ok = asyncio.run(email_tools.verify_email_single(db_path, "karim.mansouri@alpha.ma", env=env, use_paid_provider=True, confirm_paid=True))
    assert len(calls) == 1
    assert r_ok["status"] == "verified"
    assert "Reoon" in r_ok["source"]
    assert r_ok["verified_at"]


def test_21d_bulk_verify_completion_and_quality_filters(tmp_path):
    db_path = tmp_path / "annuaire.sqlite3"
    _seed_21d_db(db_path)

    # Bulk verify preview returns counts with 0 DB writes
    pv = asyncio.run(email_tools.verify_cards_bulk(db_path, scope="ids", card_ids=[1, 2, 3, 4, 5], preview=True))
    assert pv["preview"] is True
    assert pv["reused_count"] == 1  # card 1 already verified
    assert pv["missing_count"] == 1  # card 3 has no email
    assert pv["to_verify_count"] == 3  # cards 2, 4, 5

    # Run offline bulk verify -> updates quality/checked/source, preserves favorites/drafts/lists
    res = asyncio.run(email_tools.verify_cards_bulk(db_path, scope="ids", card_ids=[1, 2, 3, 4, 5]))
    assert res["updated_cards"] == 3
    assert res["status_counts"]["risky"] == 1
    assert res["status_counts"]["invalid"] == 1
    assert res["status_counts"]["unverified"] == 1

    # Post-import completion preview -> proposes card 3, SKIPS locked card 6
    comp_pv = asyncio.run(email_tools.complete_missing_emails(db_path, scope="missing", preview=True))
    assert comp_pv["proposed_count"] == 1
    assert comp_pv["items"][0]["card_id"] == 3
    assert comp_pv["items"][0]["candidate_email"] == "claire.dubois@alpha.ma"
    assert comp_pv["items"][0]["status"] == "guess"  # NEVER verified!

    # Apply completion -> card 3 filled as guess, locked card 6 untouched
    comp_ap = asyncio.run(email_tools.complete_missing_emails(db_path, scope="missing", preview=False))
    assert comp_ap["applied_count"] == 1
    assert directory.search(db_path, {"quality": "verified"})["total"] == 1
    assert directory.search(db_path, {"quality": "risky"})["total"] == 1
    assert directory.search(db_path, {"quality": "estimated"})["total"] == 1
    assert directory.search(db_path, {"quality": "invalid"})["total"] == 1
    assert directory.search(db_path, {"quality": "unverified"})["total"] == 1

    # Favorites, drafts, personal lists & community_sync_queue untouched
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT saved FROM private_work WHERE card_id=2").fetchone()[0] == 1
        assert db.execute("SELECT draft FROM private_drafts WHERE card_id=2 AND kind='commercial'").fetchone()[0] == "Brouillon 2"
        assert db.execute("SELECT count(*) FROM personal_list_members WHERE list_id='plist-1'").fetchone()[0] == 1
        assert db.execute("SELECT email FROM cards WHERE id=6").fetchone()[0] is None
        assert db.execute("SELECT count(*) FROM community_sync_queue").fetchone()[0] == 0


def test_21d_http_routes(tmp_path, monkeypatch):
    app, _home, state_db_path, tok = _make_dashboard_app(tmp_path)
    monkeypatch.setattr(dashboard, "DB_PATH", state_db_path)
    dir_db = Path(state_db_path).with_name(directory.FILE)
    _seed_21d_db(dir_db)
    headers = {"Authorization": f"Bearer {tok}"}

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        r1 = tc.post("/api/directory/email_find_domain", json={"domain": "alpha.ma"}, headers=headers)
        assert r1.status_code == 200 and r1.json()["pattern"] == "{f}.{l}"

        r2 = tc.post("/api/directory/email_find_person", json={"first_name": "Nadia", "last_name": "Benali", "company": "Alpha"}, headers=headers)
        assert r2.status_code == 200 and r2.json()["email"] == "nadia.benali@alpha.ma"

        r3 = tc.post("/api/directory/email_verify", json={"email": "contact@beta.fr"}, headers=headers)
        assert r3.status_code == 200 and r3.json()["status"] == "risky"

        r4 = tc.post("/api/directory/email_complete_missing", json={"scope": "missing", "preview": True}, headers=headers)
        assert r4.status_code == 200 and r4.json()["proposed_count"] == 1

        r5 = tc.post("/api/directory/email_verify_bulk", json={"scope": "ids", "card_ids": [1, 2, 4, 5], "preview": True}, headers=headers)
        assert r5.status_code == 200 and r5.json()["to_verify_count"] == 3
