"""Playwright UI verification for Gemini Mission 10 (Team lists & private outreach deduplication).

Exercises the REAL `sellbird/web/prospection.js`, `app.js`, `index.html` and `prospection.css` inside Chrome.
All `/api/shared-catalog/*` and local dashboard HTTP routes are simulated in memory with fictional payloads
(zero real profiles, zero external network requests, zero sends).
"""

import os
from pathlib import Path

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

P1 = "11111111-1111-4111-8111-111111111101"
P2 = "11111111-1111-4111-8111-111111111102"
P3 = "11111111-1111-4111-8111-111111111103"
E1 = "22222222-2222-4222-8222-222222222201"
E2 = "22222222-2222-4222-8222-222222222202"
E3 = "22222222-2222-4222-8222-222222222203"
C1 = "33333333-3333-4333-8333-333333333301"
C2 = "33333333-3333-4333-8333-333333333302"
EST1 = "44444444-4444-4444-8444-444444444401"
EST2 = "44444444-4444-4444-8444-444444444402"
LIST_1 = "55555555-5555-4555-8555-555555555501"
LIST_2 = "55555555-5555-4555-8555-555555555502"
LIST_B = "66666666-6666-4666-8666-666666666601"


def _capture_dir(tmp_path: Path) -> Path:
    root = os.environ.get("LODEGE_QA_CAPTURE_DIR")
    target = Path(root) / "apres" if root else tmp_path / "apres"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _status(team_id="team-a", team_name="Équipe Atlas", epoch=1, teams=None):
    return {
        "enabled": True,
        "authenticated": True,
        "context_epoch": epoch,
        "session": {
            "email": "user@exemple.test",
            "active_team_id": team_id,
            "active_team_role": "team_admin",
            "teams": teams or [{"team_id": team_id, "team_name": team_name, "role": "team_admin"}],
        },
    }


def _person(pid, eid, name, title, company="Atelier Atlas", city="Tanger", email="a@atlas.example", verified="2026-12-10T09:00:00Z"):
    return {
        "person_id": pid,
        "employment_id": eid,
        "company_id": C1,
        "establishment_id": EST1,
        "full_name": name,
        "title": title,
        "title_revision": 2,
        "company_name": company,
        "company_domain": "atlas.example",
        "company_hq_country": "FR",
        "work_country": "MA",
        "work_city": city,
        "industry": "Maintenance",
        "shared_emails": [email] if email else [],
        "shared_phones": [],
        "shared_linkedin": [],
        "verified_at": verified,
    }


def _company(cid, est_id, name, city):
    return {
        "company_id": cid,
        "establishment_id": est_id,
        "company_name": name,
        "domain": "atlas.example",
        "hq_country": "FR",
        "establishment_country": "MA",
        "establishment_city": city,
        "is_headquarters": False,
        "industry": "Maintenance",
        "shared_phone": "+212 5 39 00 00 01",
        "generic_emails": ["contact@atlas.example"],
        "verified_at": "2026-12-10T09:00:00Z",
    }


def _assert_zero_halo(page, selector):
    shadows = page.evaluate(
        """(sel) => {
            const root = document.querySelector(sel);
            if (!root) return [];
            const out = [];
            for (const el of [root, ...root.querySelectorAll('*')]) {
                const s = getComputedStyle(el).textShadow;
                if (s && s !== 'none') out.push({tag: el.tagName, shadow: s});
            }
            return out;
        }""",
        selector,
    )
    assert shadows == [], f"Unexpected text-shadow inside {selector}: {shadows}"


def _assert_no_h_overflow(page, selector):
    info = page.evaluate(
        """(sel) => {
            const el = document.querySelector(sel);
            if (!el) return {ok: false, reason: 'missing'};
            const body = el.querySelector('.sc-modal-body') || el;
            return {
                ok: el.scrollWidth <= el.clientWidth + 2 && body.scrollWidth <= body.clientWidth + 2,
                sw: el.scrollWidth, cw: el.clientWidth, bsw: body.scrollWidth, bcw: body.clientWidth,
            };
        }""",
        selector,
    )
    assert info["ok"], f"Horizontal overflow in {selector}: {info}"


def test_lists_panel_zero_100_accents_arabic_xss_errors_and_preserve_context(browser, tmp_path):
    """Section 1: 0/100 lists cap, accent/case/Arabic search, sort, XSS, 403/503/malformed, focus & context preserved."""
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    list_mode = {"state": "empty", "calls": 0}
    xss_name = '<img src=x onerror="window.__xss=(window.__xss||0)+1">Réseau أطلس ' + ("long_" * 14)

    replies = _base_replies(_status())
    replies["/api/shared-catalog/collections/run"] = {
        "search": {
            "search_id": "s-l",
            "total": 30,
            "page": 1,
            "page_size": 25,
            "has_more": True,
            "items": [_person(P1, E1, "Nadia Benali", "Resp maintenance", email=""), _person(P2, E2, "Karim Idrissi", "Dir tech")],
        },
        "collection": None,
    }
    replies["/api/shared-catalog/search/decision-makers"] = {
        "search_id": "s-l",
        "total": 30,
        "page": 2,
        "page_size": 25,
        "has_more": False,
        "items": [_person(P1, E1, "Nadia Benali", "Resp maintenance", email=""), _person(P2, E2, "Karim Idrissi", "Dir tech")],
    }
    replies["/api/shared-catalog/conflicts"] = {"items": []}

    def handle_lists(r):
        list_mode["calls"] += 1
        st = list_mode["state"]
        if st == "empty":
            r.fulfill(json={"items": []})
        elif st == "403":
            r.fulfill(status=403, json={"success": False, "error": "forbidden", "message": "Accès refusé"})
        elif st == "503":
            r.fulfill(status=503, json={"success": False, "error": "service_down", "message": "Service indisponible"})
        elif st == "malformed":
            r.fulfill(json={"items": "bad"})
        elif st == "hundred":
            items = [
                {"id": f"list-{i:03d}", "name": f"Liste {i:03d}" if i != 0 else xss_name, "item_count": i, "created_at": f"2026-12-{(i % 20) + 1:02d}T10:00:00Z"}
                for i in range(100)
            ]
            items[2] = {"id": "list-acc", "name": "Équipe Maintenance — Tanger", "item_count": 0, "created_at": "2026-12-22T09:00:00Z"}
            items[3] = {"id": "list-null", "name": "Liste sans compteur", "item_count": None, "created_at": None}
            r.fulfill(json={"items": items})

    replies["/api/shared-catalog/lists"] = handle_lists
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.evaluate("() => { window.__xss = 0; if (typeof setTheme === 'function') setTheme('dark'); if (typeof closeNavDrawer === 'function') closeNavDrawer(false); }")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    page.click("#sc-next-page")
    page.click("#sc-review-toggle")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")

    # 0 lists
    page.click("#sc-open-lists-btn")
    expect(page.locator("#sc-lists-dialog")).to_be_visible()
    expect(page.locator("#sc-lists-body")).to_contain_text("Aucune liste enregistrée")

    # 403 / 503 / malformed never fake "0 lists" or lock local PC
    for st, expected in [("403", "Accès refusé (403)"), ("503", "Service indisponible"), ("malformed", "mal formée")]:
        list_mode["state"] = st
        page.click("#sc-lists-refresh")
        expect(page.locator("#lock-screen")).not_to_be_visible()
        expect(page.locator("#sc-lists-errors")).to_contain_text(expected)
        expect(page.locator("#sc-lists-body")).to_contain_text("Listes indisponibles")
        expect(page.locator("#sc-lists-body")).not_to_contain_text("Aucune liste enregistrée")

    # 100 lists cap + XSS + Arabic + 0 vs — + accent-insensitive search + sort
    list_mode["state"] = "hundred"
    page.click("#sc-lists-refresh")
    expect(page.locator("#sc-lists-meta")).to_contain_text("100 listes récentes")
    assert page.evaluate("() => window.__xss") == 0
    assert page.locator("#sc-lists-dialog img").count() == 0
    _assert_zero_halo(page, "#sc-lists-dialog")
    _assert_no_h_overflow(page, "#sc-lists-dialog")
    page.screenshot(path=str(out / "apres-lists-1366x768-dark.png"))

    # Accent/case-tolerant search
    page.fill("#sc-lists-search", "equipe maintenance")
    expect(page.locator("#sc-lists-body .sc-list-card")).to_have_count(1)
    expect(page.locator("#sc-lists-body")).to_contain_text("Membres : 0")

    # Arabic search
    page.fill("#sc-lists-search", "أطلس")
    expect(page.locator("#sc-lists-body .sc-list-card")).to_have_count(1)

    # Missing count/date shown honestly as — / Date non renseignée
    page.fill("#sc-lists-search", "sans compteur")
    expect(page.locator("#sc-lists-body")).to_contain_text("Membres : —")
    expect(page.locator("#sc-lists-body")).to_contain_text("Date non renseignée")

    # Sort by count_desc
    page.fill("#sc-lists-search", "")
    page.select_option("#sc-lists-sort", "count_desc")
    expect(page.locator("#sc-lists-body .sc-list-card").first).to_contain_text("Liste 099")

    # Pick list -> selects in #sc-target-list-select, preserves page 2, review filter & focus
    page.fill("#sc-lists-search", "equipe maintenance")
    page.click("[data-pick-list='0']")
    expect(page.locator("#sc-lists-dialog")).not_to_be_visible()
    expect(page.locator("#sc-target-list-select")).to_have_value("list-acc")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")
    expect(page.locator("#sc-review-toggle")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#sc-open-lists-btn")).to_be_focused()

    # Standard light & EN toggle + 1093x614 + 768x512 (wait for compact nav close!) + 200%
    page.click("#sc-open-lists-btn")
    page.evaluate("() => { if (typeof setTheme === 'function') setTheme('light'); if (window.sellbirdI18n) window.sellbirdI18n.setLang('en'); }")
    expect(page.locator("#sc-lists-title")).to_contain_text("Team lists")
    page.screenshot(path=str(out / "apres-lists-1366x768-en-light.png"))
    page.evaluate("() => { if (window.sellbirdI18n) window.sellbirdI18n.setLang('fr'); if (typeof setTheme === 'function') setTheme('dark'); }")
    page.set_viewport_size({"width": 768, "height": 512})
    page.evaluate("() => { if (typeof closeNavDrawer === 'function') closeNavDrawer(false); }")
    page.wait_for_timeout(400)
    _assert_no_h_overflow(page, "#sc-lists-dialog")
    page.screenshot(path=str(out / "apres-lists-768x512-dark.png"))
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
    _assert_no_h_overflow(page, "#sc-lists-dialog")
    page.screenshot(path=str(out / "apres-lists-1093x614-200pct-dark.png"))
    assert not errors and not blocked


def test_add_list_dedup_homonyms_multisite_hidden_selection_reuse_and_partial_added(browser, tmp_path):
    """Section 2: 2 jobs=1 person, homonyms stay 2, multi-site=1 company, hidden preserved, reuse match, partial added."""
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    create_posts = []
    item_posts = []
    add_mode = {"added": 1, "tab": "people"}

    replies = _base_replies(_status())
    replies["/api/shared-catalog/lists"] = lambda r: (
        (
            create_posts.append(r.request.post_data_json),
            r.fulfill(json={"id": LIST_1, "name": r.request.post_data_json["name"], "item_count": 3, "created_at": "2026-12-20T10:00:00Z"}),
        )
        if r.request.method == "POST"
        else r.fulfill(json={
            "items": [
                {"id": LIST_1, "name": "Maintenance Tanger", "item_count": 3, "created_at": "2026-12-20T10:00:00Z"},
                {"id": LIST_2, "name": "Maintenance Nord", "item_count": 5, "created_at": "2026-12-19T10:00:00Z"},
            ]
        })
    )
    replies[f"/api/shared-catalog/lists/{LIST_1}/items"] = lambda r: (
        item_posts.append(r.request.post_data_json),
        r.fulfill(json={"list_id": LIST_1, "name": "Maintenance Tanger", "added": add_mode["added"],
                        "already_present": int(len(r.request.post_data_json["entity_ids"]) == 2 and not add_mode.get("skip")),
                        "skipped_unavailable": int(bool(add_mode.get("skip")))}),
    )
    replies["/api/shared-catalog/conflicts"] = {"items": []}

    def handle_run(r):
        if r.request.post_data_json["directory_kind"] == "companies":
            r.fulfill(json={
                "search": {
                    "search_id": "s-c", "total": 2, "page": 1, "page_size": 25, "has_more": False,
                    "items": [_company(C1, EST1, "Atelier Atlas", "Tanger"), _company(C1, EST2, "Atelier Atlas", "Kénitra")],
                },
                "collection": None,
            })
        else:
            # P1 appears with 2 jobs (E1 incomplete, E2 incomplete), P2 is complete (hidden when review on), P3 is homonym of P1
            r.fulfill(json={
                "search": {
                    "search_id": "s-p", "total": 4, "page": 1, "page_size": 25, "has_more": False,
                    "items": [
                        _person(P1, E1, "Nadia Benali", "Resp maintenance", email=""),
                        _person(P1, E2, "Nadia Benali", "Chef atelier", email=""),
                        _person(P3, E3, "Nadia Benali", "Dir technique", company="Autre SA", email=""),
                        _person(P2, "22222222-2222-4222-8222-222222222299", "Karim Idrissi", "Dir maintenance"),
                    ],
                },
                "collection": None,
            })

    replies["/api/shared-catalog/collections/run"] = handle_run
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.evaluate("() => { if (typeof setTheme === 'function') setTheme('dark'); }")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(4)

    # Select all 4 rows (includes P1x2, homonym P3, complete P2)
    page.locator("#sc-chk-all").check()
    # Turn on "À vérifier" -> P2 becomes hidden & preserved, 3 rows remain visible
    page.click("#sc-review-toggle")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(3)

    # Enter exact existing name -> recap proposes reusing LIST_1, Escape cancels with 0 POST
    page.fill("#sc-new-list-input", "maintenance tanger")
    page.click("#sc-add-list-btn")
    expect(page.locator("#sc-add-list-dialog")).to_be_visible()
    expect(page.locator("#sc-add-list-summary")).to_contain_text("3 ligne(s) visible(s) sélectionnée(s) → 2 personne(s) distincte(s)")
    expect(page.locator("#sc-add-list-summary")).to_contain_text("1 autre(s) ligne(s) hors filtre (préservée(s), non envoyée(s))")
    expect(page.locator("#sc-add-list-matches")).to_contain_text("Nom identique")
    _assert_zero_halo(page, "#sc-add-list-dialog")
    page.screenshot(path=str(out / "apres-add-list-1093x614-dark.png"))
    page.keyboard.press("Escape")
    assert create_posts == [] and item_posts == []

    # Re-open, click "Réutiliser cette liste" -> 0 POST /lists, 1 POST /lists/{LIST_1}/items with [P1, P3] only (no P2!)
    page.click("#sc-add-list-btn")
    page.click(f"[data-reuse-list='{LIST_1}']")
    page.click("#sc-add-list-confirm")
    expect(page.locator("#sc-add-list-status")).to_contain_text("1 ajoutée(s), 1 déjà présente(s)")
    assert create_posts == []
    assert len(item_posts) == 1
    assert item_posts[0]["entity_type"] == "person"
    assert sorted(item_posts[0]["entity_ids"]) == sorted([P1, P3])
    page.keyboard.press("Escape")

    add_mode["skip"] = True
    page.click("#sc-add-list-btn")
    page.click("#sc-add-list-confirm")
    expect(page.locator("#sc-add-list-status")).to_contain_text("1 fiche(s) indisponible(s)")
    expect(page.locator("#sc-add-list-status")).not_to_contain_text("déjà présente")
    page.keyboard.press("Escape")
    add_mode["skip"] = False

    # Multi-site company deduplication (2 establishments of C1 -> 1 company_id)
    page.click("#sc-tab-companies")
    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(2)
    page.locator("#sc-chk-all").check()
    page.select_option("#sc-target-list-select", LIST_1)
    page.fill("#sc-new-list-input", "")
    page.click("#sc-add-list-btn")
    expect(page.locator("#sc-add-list-summary")).to_contain_text("2 ligne(s) visible(s) sélectionnée(s) → 1 entreprise(s) distincte(s)")
    add_mode["added"] = 1
    page.click("#sc-add-list-confirm")
    expect(page.locator("#sc-add-list-status")).to_contain_text("1 fiche(s) ajoutée(s)")
    assert len(item_posts) == 3
    assert item_posts[2] == {"entity_type": "company", "entity_ids": [C1], "expected_team_id": "team-a"}
    assert not errors and not blocked


def test_two_step_failure_keeps_list_no_recreate_and_team_switch_aborts_items(browser):
    """Section 2: POST /items failure keeps resolved list (no recreate), double-click <=1, Team A->B aborts step 2."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    teams = [
        {"team_id": "team-a", "team_name": "Équipe Atlas", "role": "team_admin"},
        {"team_id": "team-b", "team_name": "Équipe Boréal", "role": "team_admin"},
    ]
    ctx = {"team": "team-a", "epoch": 1, "items_mode": "502", "hold_create": False}
    create_calls = []
    item_calls = []
    held_create = []

    replies = _base_replies(_status("team-a", "Équipe Atlas", 1, teams))
    replies["/api/shared-catalog/status"] = lambda r: r.fulfill(
        json=_status(ctx["team"], "Équipe Atlas" if ctx["team"] == "team-a" else "Équipe Boréal", ctx["epoch"], teams)
    )
    replies["/api/shared-catalog/team"] = lambda r: (
        ctx.__setitem__("team", r.request.post_data_json["team_id"]),
        ctx.__setitem__("epoch", ctx["epoch"] + 1),
        r.fulfill(json={"success": True, "context_epoch": ctx["epoch"]}),
    )
    replies["/api/shared-catalog/collections/run"] = {
        "search": {
            "search_id": "s-2s", "total": 1, "page": 1, "page_size": 25, "has_more": False,
            "items": [_person(P1, E1, "Nadia Benali", "Resp maintenance")],
        },
        "collection": None,
    }
    replies["/api/shared-catalog/lists"] = lambda r: (
        (
            create_calls.append((ctx["team"], r.request.post_data_json)),
            held_create.append(r) if ctx["hold_create"] else r.fulfill(json={"id": LIST_1, "name": "Nouvelle Liste", "item_count": 0, "created_at": "2026-12-24T10:00:00Z"}),
        )
        if r.request.method == "POST"
        else r.fulfill(json={"items": [{"id": LIST_1, "name": "Nouvelle Liste", "item_count": 0, "created_at": "2026-12-24T10:00:00Z"}]})
    )

    def handle_items(r):
        item_calls.append((ctx["team"], r.request.post_data_json))
        if ctx["items_mode"] == "502":
            r.fulfill(status=502, json={"success": False, "error": "bad_gateway", "message": "Perdu"})
        elif ctx["items_mode"] == "malformed":
            r.fulfill(json={"list_id": "wrong-id", "name": "Nouvelle Liste", "added": 99})
        else:
            r.fulfill(json={"list_id": LIST_1, "name": "Nouvelle Liste", "added": 1})

    replies[f"/api/shared-catalog/lists/{LIST_1}/items"] = handle_items
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    page.locator("#sc-chk-all").check()

    # 1) Step 1 succeeds, Step 2 fails with 502 -> keeps resolved list, NO auto retry, Refresh lists enables retry without recreating!
    page.fill("#sc-new-list-input", "Nouvelle Liste")
    page.click("#sc-add-list-btn")
    page.click("#sc-add-list-confirm")
    expect(page.locator("#sc-add-list-status")).to_contain_text("Résultat inconnu")
    expect(page.locator("#sc-add-list-status")).to_contain_text("ne sera pas recréée")
    expect(page.locator("#sc-add-list-confirm")).to_be_disabled()
    assert len(create_calls) == 1 and len(item_calls) == 1
    assert create_calls[0][1]["expected_team_id"] == item_calls[0][1]["expected_team_id"] == "team-a"

    # Refresh lists read-only, then retry step 2 with malformed response first -> rejected honestly
    ctx["items_mode"] = "malformed"
    page.click("#sc-add-list-refresh-btn")
    expect(page.locator("#sc-add-list-confirm")).to_be_enabled()
    page.click("#sc-add-list-confirm")
    expect(page.locator("#sc-add-list-status")).to_contain_text("mal formée")
    assert len(create_calls) == 1 and len(item_calls) == 2
    page.keyboard.press("Escape")

    # 2) Team A -> B switch while POST /lists is held -> Step 2 POST /items must NEVER run!
    ctx["hold_create"] = True
    ctx["items_mode"] = "ok"
    item_calls_before = len(item_calls)
    page.fill("#sc-new-list-input", "Liste Team A")
    page.click("#sc-add-list-btn")
    page.click("#sc-add-list-confirm")
    page.wait_for_timeout(120)
    assert len(held_create) == 1
    # Escape blocked while busy
    page.keyboard.press("Escape")
    expect(page.locator("#sc-add-list-dialog")).to_be_visible()
    # Switch team A -> B
    page.evaluate(
        """() => {
            const sel = document.getElementById('sc-team-select');
            sel.value = 'team-b';
            sel.dispatchEvent(new Event('change', {bubbles: true}));
        }"""
    )
    expect(page.locator("#sc-team-select")).to_have_value("team-b")
    held_create[0].fulfill(json={"id": LIST_B, "name": "Liste Team A", "item_count": 0, "created_at": "2026-12-24T10:00:00Z"})
    page.wait_for_timeout(150)
    assert len(item_calls) == item_calls_before
    assert not errors and not blocked


def test_private_contacts_outreach_status_and_hide_confirmed_contacted(browser, tmp_path):
    """Section 3: Distinguishes sent (with date), draft (not sent), unknown, no name matching, hides only confirmed."""
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    outbox_mode = {"ok": True}
    contacts = [
        {"id": "c-sent", "first_name": "Youssef", "last_name": "Alaoui", "email": "y@nord.example", "title": "Resp maint", "company_name": "Nord Ind", "status": "contacted", "stage": "new", "source": "import"},
        {"id": "c-draft", "first_name": "Amine", "last_name": "Berrada", "email": "a@sud.example", "title": "Dir tech", "company_name": "Sud Meca", "status": "new", "stage": "new", "source": "import"},
        # Homonym of c-sent with different id -> MUST NOT be marked contacted!
        {"id": "c-homo", "first_name": "Youssef", "last_name": "Alaoui", "email": "y2@autre.example", "title": "Resp prod", "company_name": "Autre SA", "status": "new", "stage": "new", "source": "import"},
    ]
    replies = _base_replies(_status())
    replies["/api/pipeline"] = {}
    contacts[2]["status"] = "contacted"  # A label alone is not proof.
    summaries = [
        {"outreach_state": "sent", "outreach_last_sent": "2026-12-18T14:30:00Z"},
        {"outreach_state": "draft"},
        {"outreach_state": "none"},
    ]
    replies["/api/contact-search"] = lambda r: r.fulfill(json={
        "items": [dict(c, **summary) for c, summary in zip(contacts, summaries)] if outbox_mode["ok"] else contacts,
        "total": 3, "page": 1, "page_size": 25,
    })
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#prospects", wait_until="networkidle")
    page.evaluate("() => { if (typeof setTheme === 'function') setTheme('dark'); }")
    expect(page.locator("#contact-rows .contact-result")).to_have_count(3)

    rows = page.locator("#contact-rows .contact-result")
    expect(rows.nth(0)).to_contain_text("Déjà contacté")
    expect(rows.nth(0)).to_contain_text("18/12/2026")
    expect(rows.nth(1)).to_contain_text("Brouillon / en attente (non envoyé)")
    expect(rows.nth(2)).to_contain_text("Aucun envoi attesté")
    _assert_zero_halo(page, "#contact-rows")
    page.locator("#contact-rows").scroll_into_view_if_needed()
    page.screenshot(path=str(out / "apres-contacts-1093x614-dark.png"))

    # Select c-sent and c-draft, then hide confirmed contacted -> c-sent preserved, only 2 rows visible
    rows.nth(0).locator(".contact-box").check()
    rows.nth(1).locator(".contact-box").check()
    page.locator("#contact-hide-contacted").check()
    expect(page.locator("#contact-rows .contact-result")).to_have_count(2)
    expect(page.locator("#contact-hidden-note")).to_contain_text("1 masqué(s) (préservé(s))")

    # Outbox error -> unknown history (never faked as "no send")
    outbox_mode["ok"] = False
    page.locator("#contact-hide-contacted").uncheck()
    page.evaluate("() => loadProspects()")
    expect(page.locator("#contact-rows .contact-result").nth(2)).to_contain_text("Historique inconnu")
    assert not errors and not blocked
