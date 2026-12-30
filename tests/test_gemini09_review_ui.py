"""Playwright UI verification for Gemini Mission 09 ("Fiches à vérifier").

Exercises the REAL `sellbird/web/prospection.js`, `index.html` and `prospection.css` inside Chrome.
All `/api/shared-catalog/*` HTTP routes are explicitly simulated in memory with contract-conformant
fictional payloads (zero real profiles, zero external network requests).
"""

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

P1 = "11111111-1111-4111-8111-111111111101"
E1 = "22222222-2222-4222-8222-222222222201"
C1 = "33333333-3333-4333-8333-333333333301"
EST1 = "44444444-4444-4444-8444-444444444401"

P2 = "11111111-1111-4111-8111-111111111102"
E2 = "22222222-2222-4222-8222-222222222202"
C2 = "33333333-3333-4333-8333-333333333302"
EST2 = "44444444-4444-4444-8444-444444444402"

P3 = "11111111-1111-4111-8111-111111111103"
E3 = "22222222-2222-4222-8222-222222222203"
C3 = "33333333-3333-4333-8333-333333333303"

P_OTHER = "99999999-9999-4999-8999-999999999999"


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


def _person_multi_reason():
    # Has 4 reasons simultaneously (conflict, no_contact, empty_field, missing_date) -> MUST count as 1 card
    return {
        "person_id": P1,
        "employment_id": E1,
        "company_id": C1,
        "establishment_id": EST1,
        "full_name": "Nadia Benali",
        "title": "Responsable maintenance",
        "title_revision": 2,
        "company_name": "Atelier Atlas SA",
        "company_domain": "",
        "company_hq_country": "FR",
        "work_country": "MA",
        "work_city": "Tanger",
        "industry": "Maintenance industrielle",
        "shared_emails": [],
        "shared_phones": [],
        "shared_linkedin": [],
        "verified_at": None,
    }


def _person_complete():
    return {
        "person_id": P2,
        "employment_id": E2,
        "company_id": C2,
        "establishment_id": EST2,
        "full_name": "Karim Idrissi",
        "title": "Responsable maintenance site",
        "title_revision": 1,
        "company_name": "Industrie Maghrébine SARL",
        "company_domain": "maghreb.example",
        "company_hq_country": "MA",
        "work_country": "MA",
        "work_city": "Kénitra",
        "industry": "Automobile",
        "shared_emails": ["k.idrissi@maghreb.example"],
        "shared_phones": ["+212 5 37 00 11 22"],
        "shared_linkedin": ["https://linkedin.example/in/karim"],
        "verified_at": "2026-12-10T09:00:00Z",
    }


def _person_no_email_only():
    return {
        "person_id": P3,
        "employment_id": E3,
        "company_id": C3,
        "full_name": "Salma Tazi",
        "title": "Cheffe maintenance",
        "title_revision": 3,
        "company_name": "MecaNord",
        "company_domain": "mecanord.example",
        "company_hq_country": "MA",
        "work_country": "MA",
        "work_city": "Rabat",
        "industry": "Métallurgie",
        "shared_emails": [],
        "shared_phones": ["+212 5 37 99 00 11"],
        "shared_linkedin": ["https://linkedin.example/in/salma"],
        "verified_at": "2026-12-12T10:00:00Z",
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
            return {ok: el.scrollWidth <= el.clientWidth + 2, sw: el.scrollWidth, cw: el.clientWidth};
        }""",
        selector,
    )
    assert info["ok"], f"Horizontal overflow in {selector}: {info}"


def test_review_bar_distinct_count_separate_team_conflicts_and_no_auto_fetch(browser, tmp_path):
    """Step 1 & 2: Distinct count per page (multi-reason=1), zero fetch before activation, team conflicts separated."""
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    calls = {"conflicts": 0, "site_analyze": 0, "imports": 0, "collect_runs": 0}

    replies = _base_replies(_status())
    replies["/api/shared-catalog/overview"] = {
        "shared_decision_makers": 42,
        "shared_companies": 18,
        "open_conflicts": 3,
        "team_import_batches": 2,
        "team_collection_jobs": 1,
    }
    replies["/api/shared-catalog/collections/run"] = lambda r: (
        calls.__setitem__("collect_runs", calls["collect_runs"] + 1),
        r.fulfill(json={
            "search": {
                "search_id": "s-ma",
                "total": 42,
                "page": 1,
                "page_size": 25,
                "has_more": True,
                "items": [_person_multi_reason(), _person_complete(), _person_no_email_only()],
            },
            "collection": None,
        }),
    )
    replies["/api/shared-catalog/conflicts"] = lambda r: (
        calls.__setitem__("conflicts", calls["conflicts"] + 1),
        r.fulfill(json={
            "items": [
                {
                    "id": "conf-1",
                    "entity_type": "employment",
                    "entity_id": E1,
                    "entity_label": "Nadia Benali",
                    "field_name": "title",
                    "current_value": "Responsable maintenance",
                    "verified_at": "2026-12-01T10:00:00Z",
                    "locked_by_human": False,
                    "revision": 2,
                    "evidences": [
                        {
                            "value": "Directrice maintenance industrielle",
                            "observed_at": "2026-12-15T09:00:00Z",
                            "published_at": None,
                            "source_code": "user_import_apollo",
                            "source_name": "Import Apollo",
                            "is_human_override": False,
                        }
                    ],
                },
                {
                    "id": "conf-outside",
                    "entity_type": "person",
                    "entity_id": P_OTHER,
                    "entity_label": "Autre Personne Hors Page",
                    "field_name": "full_name",
                    "current_value": "Ancien nom",
                    "revision": 1,
                    "evidences": [],
                },
            ]
        }),
    )
    replies["/api/shared-catalog/sites/analyze"] = lambda r: (
        calls.__setitem__("site_analyze", calls["site_analyze"] + 1),
        r.fulfill(json={}),
    )
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.evaluate("() => { if (typeof setTheme === 'function') setTheme('dark'); }")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(3)

    # Multi-reason card P1 + no_email card P3 = 2 distinct cards flagged (P2 is complete)
    expect(page.locator("#sc-review-bar")).to_be_visible()
    expect(page.locator("#sc-review-toggle")).to_contain_text("À vérifier (sur cette page) : 2 fiche(s)")
    # Team overview conflict count is separated from page count, zero auto GET /conflicts
    assert calls["conflicts"] == 0
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("portée équipe, pas uniquement cette page")

    # Activating "À vérifier" loads GET /conflicts read-only once
    page.click("#sc-review-toggle")
    expect(page.locator("#sc-review-toggle")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(2)
    assert calls["conflicts"] == 1
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("1 conflit(s) sur cette page")
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("1 conflit(s) d’équipe hors de cette page")
    assert calls["site_analyze"] == 0
    assert calls["imports"] == 0
    assert calls["collect_runs"] == 1

    # No name-only matching & direct phone privacy note inside drawer
    page.locator("[data-sc-view-person='0']").click()
    expect(page.locator("#sc-detail-drawer")).to_be_visible()
    expect(page.locator("#sc-drawer-review-section")).to_contain_text("téléphones directs restent privés")
    expect(page.locator("#sc-drawer-body")).to_contain_text("distinct du lieu de travail")
    expect(page.locator("#sc-drawer-review-section")).to_contain_text("Directrice maintenance industrielle")
    _assert_zero_halo(page, "#sc-detail-drawer")
    page.screenshot(path=str(out / "apres-review-drawer-1366x768-dark.png"))
    page.keyboard.press("Escape")

    _assert_zero_halo(page, "#sc-review-bar")
    _assert_no_h_overflow(page, "#sc-review-bar")
    page.locator("#sc-review-bar").scroll_into_view_if_needed()
    page.screenshot(path=str(out / "apres-review-1366x768-dark.png"))

    # Also verify 1093x614 and 768x512 captures
    page.set_viewport_size({"width": 1093, "height": 614})
    _assert_no_h_overflow(page, "#sc-review-bar")
    page.locator("#sc-review-bar").scroll_into_view_if_needed()
    page.screenshot(path=str(out / "apres-review-1093x614-dark.png"))
    page.set_viewport_size({"width": 768, "height": 512})
    # The compact rail closes over 180 ms when crossing the breakpoint.
    expect(page.locator(".shell .navlist")).to_be_hidden()
    _assert_no_h_overflow(page, "#sc-review-bar")
    page.locator("#sc-review-bar").scroll_into_view_if_needed()
    page.locator("#sc-review-toggle").click(trial=True, position={"x": 8, "y": 12})
    page.screenshot(path=str(out / "apres-review-768x512-dark.png"))

    # Verify Standard light theme + EN toggle + 200% zoom
    page.set_viewport_size({"width": 1366, "height": 768})
    page.evaluate("() => { if (typeof setTheme === 'function') setTheme('light'); }")
    page.locator("#sc-review-bar").scroll_into_view_if_needed()
    page.screenshot(path=str(out / "apres-review-1366x768-light.png"))
    page.evaluate("() => { if (window.sellbirdI18n) window.sellbirdI18n.setLang('en'); }")
    expect(page.locator("#sc-review-toggle")).to_contain_text("To review (this page): 2 record(s)")
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("outside this page")
    page.locator("#sc-review-bar").scroll_into_view_if_needed()
    page.screenshot(path=str(out / "apres-review-1366x768-en-light.png"))
    page.evaluate("() => { if (window.sellbirdI18n) window.sellbirdI18n.setLang('fr'); if (typeof setTheme === 'function') setTheme('dark'); document.documentElement.style.fontSize = '200%'; }")
    page.set_viewport_size({"width": 1093, "height": 614})
    _assert_no_h_overflow(page, "#sc-review-bar")
    page.locator("#sc-review-bar").scroll_into_view_if_needed()
    page.screenshot(path=str(out / "apres-review-1093x614-200pct-dark.png"))
    assert not errors and not blocked


def test_same_person_two_jobs_never_saves_hidden_job(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    hidden = _person_complete()
    visible = dict(_person_no_email_only(), person_id=hidden["person_id"])
    assert hidden["employment_id"] != visible["employment_id"]
    replies = _base_replies(_status())
    replies["/api/shared-catalog/collections/run"] = {
        "search": {"search_id": "two-jobs", "total": 2, "page": 1, "page_size": 25,
                   "has_more": False, "items": [hidden, visible]},
        "collection": None,
    }
    replies["/api/shared-catalog/conflicts"] = {"items": []}
    sent = []
    replies["/api/shared-catalog/save-to-crm"] = lambda r: (
        sent.append(r.request.post_data_json), r.fulfill(json={"saved_count": 1}))
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    page.locator(".sc-row-chk").first.check()
    page.click("#sc-review-toggle")
    expect(page.locator(".sc-row-chk")).to_have_count(1)
    expect(page.locator(".sc-row-chk")).not_to_be_checked()
    expect(page.locator("#sc-add-crm-btn")).to_be_disabled()
    page.locator(".sc-row-chk").check()
    page.click("#sc-add-crm-btn")
    expect(page.locator("#sc-banner")).to_contain_text("1 fiche(s) ajoutée(s)")
    assert [row["employment_id"] for row in sent[0]["items"]] == [visible["employment_id"]]
    assert not errors and not blocked


def test_reason_filter_empty_state_and_selection_isolation(browser):
    """Step 2: Filtering preserves hidden selections and actions NEVER extend to hidden rows."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    saved_crm = []
    added_list = []

    replies = _base_replies(_status())
    replies["/api/shared-catalog/lists"] = {"items": [{"id": "list-1", "name": "Cibles MA", "item_count": 0}]}
    replies["/api/shared-catalog/collections/run"] = {
        "search": {
            "search_id": "s-iso",
            "total": 3,
            "page": 1,
            "page_size": 25,
            "has_more": False,
            "items": [_person_multi_reason(), _person_complete(), _person_no_email_only()],
        },
        "collection": None,
    }
    replies["/api/shared-catalog/conflicts"] = {"items": []}
    replies["/api/shared-catalog/save-to-crm"] = lambda r: (
        saved_crm.append(r.request.post_data_json),
        r.fulfill(json={"saved_count": len(r.request.post_data_json["items"])}),
    )
    replies["/api/shared-catalog/lists/list-1/items"] = lambda r: (
        added_list.append(r.request.post_data_json),
        r.fulfill(json={"list_id": "list-1", "added": len(r.request.post_data_json["entity_ids"]), "name": "Cibles MA"}),
    )
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(3)

    # Select P2 (complete card) and P3 (no work email)
    page.locator(f"input.sc-row-chk[data-id='{P2}']").check()
    page.locator(f"input.sc-row-chk[data-id='{P3}']").check()
    expect(page.locator("#sc-sel-count")).to_contain_text("2 sélectionné(s)")

    # Filter to "À vérifier" -> P2 becomes hidden, P3 stays visible
    page.click("#sc-review-toggle")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(2)
    expect(page.locator("#sc-sel-count")).to_contain_text("1 sélectionné(s) dans cette vue")
    expect(page.locator("#sc-sel-count")).to_contain_text("1 autre(s) hors filtre (préservé(s))")

    # Save to CRM and add to list must send ONLY visible selected P3, NEVER hidden P2!
    page.click("#sc-add-crm-btn")
    expect(page.locator("#sc-banner")).to_contain_text("1 fiche(s) ajoutée(s)")
    assert [it["person_id"] for it in saved_crm[0]["items"]] == [P3]

    page.select_option("#sc-target-list-select", "list-1")
    page.click("#sc-add-list-btn")
    expect(page.locator("#sc-add-list-confirm")).to_be_visible()
    assert not added_list
    page.click("#sc-add-list-confirm")
    expect(page.locator("#sc-add-list-status")).to_contain_text("1 fiche(s) ajoutée(s)")
    assert len(added_list) == 1
    assert added_list[0]["entity_ids"] == [P3]
    page.keyboard.press("Escape")
    expect(page.locator("#sc-add-list-dialog")).to_be_hidden()

    # Reason with 0 matching cards -> honest empty state + "Voir toute la page" restores P2 checked
    page.select_option("#sc-review-reason", "conflict")
    expect(page.locator("#sc-results-area")).to_contain_text("Aucune fiche ne correspond à ce motif sur cette page")
    expect(page.locator("#sc-add-crm-btn")).to_be_disabled()
    page.click("#sc-review-show-all")
    expect(page.locator("#sc-results-area table tbody tr")).to_have_count(3)
    expect(page.locator(f"input.sc-row-chk[data-id='{P2}']")).to_be_checked()
    expect(page.locator(f"input.sc-row-chk[data-id='{P3}']")).to_be_checked()
    assert not errors and not blocked


@pytest.mark.parametrize("readback", ["stale", "wrong_value", "confirmed"])
def test_walkthrough_page2_three_state_correction_and_unresolvable_conflict(browser, readback):
    """Step 3: Prev/Next walkthrough from page 2, Escape restores state/focus, Proposal->Accepted->Re-read, malformed."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    corr_posts = []
    corr_mode = {"reply": "ok", "reread_fail": False}

    def current_card():
        card = _person_multi_reason()
        if len(corr_posts) == 3 and readback != "stale":
            card["title_revision"] = 3
            if readback == "confirmed":
                card["title"] = corr_posts[-1]["new_value"]
        return card

    replies = _base_replies(_status())
    replies["/api/shared-catalog/collections/run"] = lambda r: (
        r.fulfill(status=503, json={"success": False, "error": "service_down", "message": "refresh down"})
        if corr_mode["reread_fail"]
        else r.fulfill(json={
            "search": {
                "search_id": "s-p2",
                "total": 28,
                "page": r.request.post_data_json.get("page", 1),
                "page_size": 25,
                "has_more": True,
                "items": [current_card(), _person_no_email_only()],
            },
            "collection": None,
        })
    )
    replies["/api/shared-catalog/search/decision-makers"] = lambda r: (
        r.fulfill(status=503, json={"success": False, "error": "service_down", "message": "refresh down"})
        if corr_mode["reread_fail"]
        else r.fulfill(json={
            "search_id": "s-p2",
            "total": 28,
            "page": 2,
            "page_size": 25,
            "has_more": False,
            "items": [current_card(), _person_no_email_only()],
        })
    )
    replies["/api/shared-catalog/conflicts"] = {
        "items": [
            {
                "id": "c-edit",
                "entity_type": "employment",
                "entity_id": E1,
                "entity_label": "Nadia Benali",
                "field_name": "title",
                "current_value": "Responsable maintenance",
                "revision": 2,
                "evidences": [{"value": "Directrice maintenance", "source_code": "user_import_apollo"}],
            },
            {
                "id": "c-no-rev",
                "entity_type": "person",
                "entity_id": P3,
                "entity_label": "Salma Tazi",
                "field_name": "full_name",
                "current_value": "Salma Tazi",
                "revision": None,
                "evidences": [{"value": "Salma El Tazi", "source_code": "user_import_generic"}],
            },
        ]
    }

    def handle_corr(r):
        corr_posts.append(r.request.post_data_json)
        if corr_mode["reply"] == "malformed":
            r.fulfill(json={"weird": True})
        else:
            r.fulfill(json={
                "entity_type": "employment",
                "entity_id": E1,
                "field_name": "title",
                "new_value": r.request.post_data_json["new_value"],
                "revision": 3,
                "locked_by_human": True,
            })

    replies["/api/shared-catalog/corrections"] = handle_corr
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    page.click("#sc-next-page")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")

    page.click("#sc-review-toggle")
    page.locator("[data-sc-view-person='0']").click()
    expect(page.locator("#sc-drawer-nav")).to_be_visible()
    expect(page.locator("#sc-drawer-pos")).to_contain_text("1 / 2")

    # Step Next -> P3 has conflict without revision: consultable with honest contract limit
    page.click("#sc-drawer-next")
    expect(page.locator("#sc-drawer-pos")).to_contain_text("2 / 2")
    expect(page.locator("#sc-drawer-review-section")).to_contain_text("Salma El Tazi")
    expect(page.locator("#sc-drawer-review-section")).to_contain_text("révision vérifiable absent")

    # Step Prev -> back to P1, open proposal dialog, cancel with Escape -> 0 POST
    page.click("#sc-drawer-prev")
    expect(page.locator("#sc-drawer-pos")).to_contain_text("1 / 2")
    page.click("[data-drawer-conf-propose='0:0']")
    expect(page.locator("#sc-correct-dialog")).to_be_visible()
    expect(page.locator("#sc-corr-context")).to_contain_text("proposition non envoyée")
    page.keyboard.press("Escape")
    assert corr_posts == []

    # Malformed POST 200 response -> treated as unconfirmed, zero auto retry
    corr_mode["reply"] = "malformed"
    page.click("[data-drawer-conf-propose='0:0']")
    page.click("#sc-corr-submit")
    expect(page.locator("#sc-corr-error")).to_contain_text("mal formée")
    assert len(corr_posts) == 1
    page.keyboard.press("Escape")

    # Valid POST 200 followed by failed read-only reload -> "acceptée ... relecture non confirmée"
    corr_mode["reply"] = "ok"
    corr_mode["reread_fail"] = True
    page.click("[data-drawer-conf-propose='0:0']")
    page.click("#sc-corr-submit")
    expect(page.locator("#sc-banner")).to_contain_text("acceptée côté serveur (rév. 3), mais relecture non confirmée")
    assert len(corr_posts) == 2

    # Valid POST 200 + successful reload -> "acceptée par le serveur et relue (rév. 3)"
    corr_mode["reread_fail"] = False
    # Do not let the previous failed refresh satisfy the next assertion.
    page.locator("#sc-banner").evaluate("node => node.textContent = ''")
    page.locator("[data-sc-view-person='0']").click()
    page.click("[data-drawer-conf-propose='0:0']")
    page.click("#sc-corr-submit")
    expected = "acceptée par le serveur et relue (rév. 3)" if readback == "confirmed" else "relecture non confirmée"
    expect(page.locator("#sc-banner")).to_contain_text(expected)
    assert len(corr_posts) == 3
    # Verify exact POST body contract
    last_post = corr_posts[-1]
    assert last_post["entity_type"] == "employment"
    assert last_post["entity_id"] == E1
    assert last_post["field_name"] == "title"
    assert last_post["expected_revision"] == 2
    assert last_post["lock_by_human"] is True

    # Escape closes drawer and restores page 2 and filter
    page.keyboard.press("Escape")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")
    expect(page.locator("#sc-f-country")).to_have_value("MA")
    assert not errors and not blocked


def test_resilience_403_409_503_malformed_and_team_switch_a_to_b(browser):
    """Step 4: 403/503/malformed conflicts never lock PC or claim 'all complete'; delayed Team A discarded."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    teams = [
        {"team_id": "team-a", "team_name": "Équipe Atlas", "role": "team_admin"},
        {"team_id": "team-b", "team_name": "Équipe Boréal", "role": "team_admin"},
    ]
    ctx = {"team": "team-a", "epoch": 1, "mode": "503"}
    held = []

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
            "search_id": "s-res",
            "total": 1,
            "page": 1,
            "page_size": 25,
            "has_more": False,
            "items": [_person_multi_reason()],
        },
        "collection": None,
    }

    def handle_conflicts(r):
        if ctx["mode"] == "503":
            r.fulfill(status=503, json={"success": False, "error": "service_down", "message": "Serveur conflits KO"})
        elif ctx["mode"] == "403":
            r.fulfill(status=403, json={"success": False, "error": "forbidden", "message": "Interdit"})
        elif ctx["mode"] == "malformed":
            r.fulfill(json={"items": "not-a-list"})
        elif ctx["mode"] == "hold_a":
            held.append(r)
        else:
            r.fulfill(json={"items": []})

    replies["/api/shared-catalog/conflicts"] = handle_conflicts
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")

    # 1) 503 structured remote outage -> no #lock-screen, never claims "complete"
    page.click("#sc-review-toggle")
    expect(page.locator("#lock-screen")).not_to_be_visible()
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("ne signifie pas que les fiches sont complètes")

    # 2) 403
    ctx["mode"] = "403"
    page.click("#sc-review-refresh-conflicts-btn")
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("Accès refusé (403)")

    # 3) Malformed response
    ctx["mode"] = "malformed"
    page.click("#sc-review-refresh-conflicts-btn")
    expect(page.locator("#sc-review-team-conflicts-strip")).to_contain_text("mal formée")

    # 4) Delayed Team A response discarded after Team B switch
    ctx["mode"] = "hold_a"
    page.click("#sc-review-refresh-conflicts-btn")
    page.wait_for_timeout(120)
    assert len(held) == 1
    page.evaluate(
        """() => {
            const sel = document.getElementById('sc-team-select');
            sel.value = 'team-b';
            sel.dispatchEvent(new Event('change', {bubbles: true}));
        }"""
    )
    expect(page.locator("#sc-team-select")).to_have_value("team-b")
    held[0].fulfill(json={"items": [{"entity_type": "employment", "entity_id": E1, "field_name": "title", "entity_label": "FUITE TEAM A"}]})
    page.wait_for_timeout(100)
    expect(page.locator("#sc-review-bar")).to_be_hidden()
    assert not errors and not blocked


def test_companies_inaccessible_xss_arabic_long_name_and_ai_off(browser):
    """Step 5: Companies domain_status, XSS escaped, Arabic/long names, AI-off."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    xss_name = '<img src=x onerror="window.__xss=(window.__xss||0)+1">Atelier شركة_أطلس_' + ('x' * 60)
    replies = _base_replies(_status())
    replies["/api/shared-catalog/collections/run"] = {
        "search": {
            "search_id": "s-c",
            "total": 1,
            "page": 1,
            "page_size": 25,
            "has_more": False,
            "items": [{
                "company_id": C1,
                "establishment_id": EST1,
                "company_name": xss_name,
                "domain": "blocked.example",
                "hq_country": "FR",
                "establishment_country": "MA",
                "establishment_city": "Casablanca",
                "is_headquarters": False,
                "industry": "Industrie",
                "domain_status": "blocked",
                "shared_phone": None,
                "generic_emails": [],
                "verified_at": "2026-12-01T00:00:00Z",
            }],
        },
        "collection": None,
    }
    replies["/api/shared-catalog/conflicts"] = {"items": []}
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.evaluate("() => { window.__xss = 0; document.documentElement.setAttribute('data-ai', 'off'); }")
    page.click("#sc-tab-companies")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    expect(page.locator("#sc-review-toggle")).to_contain_text("À vérifier (sur cette page) : 1 fiche(s)")
    assert page.evaluate("() => window.__xss") == 0
    assert page.locator("#sc-results-area img").count() == 0
    expect(page.locator("#sc-results-area")).to_contain_text("Site inaccessible")
    expect(page.locator("#sc-results-area")).to_contain_text("شركة_أطلس_")
    page.click("#sc-review-toggle")
    expect(page.locator("#sc-review-reason")).to_contain_text("Site inaccessible / à revoir (1)")
    assert not errors and not blocked
