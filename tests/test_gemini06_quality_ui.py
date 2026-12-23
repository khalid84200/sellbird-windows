"""Playwright UI verification for Gemini Mission 06 (records, proofs, corrections, conflicts).

Exercises the REAL `sellbird/web/prospection.js`, `index.html` and `prospection.css` inside Chrome.
All `/api/shared-catalog/*` HTTP routes are explicitly simulated in memory with contract-conformant
fictional payloads (zero real profiles, zero external network requests).
"""

import os
import threading
import time
from pathlib import Path

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

ALLOWED_CORRECTION_KEYS = {
    "entity_type",
    "entity_id",
    "field_name",
    "new_value",
    "expected_revision",
    "source_code",
    "lock_by_human",
}

PERSON_ID = "11111111-1111-4111-8111-111111111111"
EMP_ID = "22222222-2222-4222-8222-222222222222"
COMP_ID = "33333333-3333-4333-8333-333333333333"
EST_TANGER_ID = "44444444-4444-4444-8444-444444444444"
EST_CASA_ID = "55555555-5555-4555-8555-555555555555"


def _capture_dir(tmp_path: Path) -> Path:
    root = os.environ.get("LODEGE_QA_CAPTURE_DIR")
    target = Path(root) / "apres" if root else tmp_path / "apres"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _person_card(**overrides):
    card = {
        "person_id": PERSON_ID,
        "employment_id": EMP_ID,
        "company_id": COMP_ID,
        "establishment_id": EST_TANGER_ID,
        "full_name": "Salma Benali <img src=x onerror=window.__xss=1>",
        "title": "Responsable maintenance industrielle",
        "title_revision": 2,
        "company_name": "Atelier Atlas SA · شركة أطلس",
        "company_domain": "atlas.example",
        "company_hq_country": "FR",
        "work_country": "MA",
        "work_city": "Tanger",
        "establishment_city": "Tanger",
        "industry": "Métallurgie",
        "verified_at": "2026-10-12T09:00:00Z",
        "shared_emails": ["salma.benali@atlas.example"],
        "shared_phones": ["+212 5 39 10 20 30"],
        "shared_linkedin": ["https://linkedin.example/in/salma-benali"],
    }
    card.update(overrides)
    return card


def _company_card(**overrides):
    card = {
        "company_id": COMP_ID,
        "establishment_id": EST_TANGER_ID,
        "company_name": "Atelier Atlas SA · شركة أطلس",
        "domain": "atlas.example",
        "hq_country": "FR",
        "establishment_country": "MA",
        "establishment_city": "Tanger",
        "is_headquarters": False,
        "industry": "Métallurgie",
        "industry_revision": 2,
        "industry_from_establishment": True,
        "shared_phone": "+212 5 39 10 20 30",
        "generic_emails": [],
        "domain_status": "verified",
        "verified_at": None,  # Missing date must never be disguised as verified
    }
    card.update(overrides)
    return card


def _company_proofs(industry_value="Métallurgie", industry_rev=2):
    return {
        "entity_type": "company",
        "entity_id": COMP_ID,
        "items": [
            {
                "entity_type": "company",
                "entity_id": COMP_ID,
                "field_name": "canonical_name",
                "field_value": "Atelier Atlas SA",
                "original_value": None,
                "source_code": "company_website",
                "source_name": "Site officiel",
                "evidence_url": "https://atlas.example/a-propos",
                "observed_at": "2026-10-10T11:30:00Z",
                "published_at": "2026-09-01T00:00:00Z",
                "conflict_status": "clean",
                "locked_by_human": False,
                "revision": 1,
                "evidences": [],
            },
            {
                "entity_type": "establishment",
                "entity_id": EST_TANGER_ID,
                "field_name": "industry",
                "field_value": industry_value,
                "original_value": "Metalwork <b>raw</b>",
                "source_code": None,
                "source_name": None,  # Missing source must render honestly
                "evidence_url": "javascript:alert(1)",  # Untrusted URL must stay plain text
                "observed_at": "2026-10-10T11:30:00Z",
                "published_at": None,
                "conflict_status": "conflict",
                "locked_by_human": False,
                "revision": industry_rev,
                "evidences": [
                    {
                        "value": "Mécanique de précision",
                        "original_value": None,
                        "observed_at": "2026-10-15T14:00:00Z",
                        "published_at": "2026-10-01T00:00:00Z",
                        "evidence_url": "https://atlas.example/industries",
                        "is_human_override": False,
                        "source_code": "company_website",
                        "source_name": "Site officiel",
                    }
                ],
            },
            {
                "entity_type": "establishment",
                "entity_id": EST_CASA_ID,
                "field_name": "city",
                "field_value": "Casablanca",
                "original_value": None,
                "source_code": "manual_entry",
                "source_name": "Saisie manuelle",
                "evidence_url": None,
                "observed_at": None,
                "published_at": None,
                "conflict_status": "clean",
                "locked_by_human": True,
                "revision": 3,
                "evidences": [],
            },
        ],
    }


def _status_payload(team_id="team-a", team_name="Équipe Atlas", epoch=1, can_moderate=True):
    return {
        "enabled": True,
        "authenticated": True,
        "context_epoch": epoch,
        "session": {
            "email": "user@exemple.test",
            "active_team_id": team_id,
            "active_team_role": "team_admin" if can_moderate else "member",
            "can_moderate": can_moderate,
            "teams": [{"team_id": team_id, "team_name": team_name, "role": "team_admin" if can_moderate else "member"}],
        },
    }


def test_person_and_two_site_company_proofs_xss_urls_dates_and_focus(browser, tmp_path):
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    proofs_calls = []

    replies = _base_replies(_status_payload())
    replies["/api/shared-catalog/overview"] = {
        "shared_decision_makers": 1,
        "shared_companies": 2,
        "open_conflicts": 1,
        "team_import_batches": 0,
        "team_collection_jobs": 0,
    }
    replies["/api/shared-catalog/lists"] = {"items": [{"id": "l1", "name": "Cibles MA", "item_count": 1}]}
    replies["/api/shared-catalog/connectors"] = {"items": []}
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}

    def handle_collect(route):
        body = route.request.post_data_json
        if body.get("directory_kind") == "companies":
            route.fulfill(json={"search": {"search_id": "s-comp", "total": 2, "page": 1, "page_size": 25, "has_more": False, "items": [_company_card()]}, "collection": None})
        else:
            route.fulfill(json={"search": {"search_id": "s-pers", "total": 26, "page": 1, "page_size": 25, "has_more": True, "items": [_person_card()]}, "collection": None})

    def handle_page(route):
        route.fulfill(json={"search_id": "s-pers", "total": 26, "page": 2, "page_size": 25, "has_more": False, "items": [_person_card(full_name="Karim El Fassi", title="Directeur usine", title_revision=None)]})

    def handle_proofs(route):
        proofs_calls.append(route.request.url)
        if "/entities/person/" in route.request.url:
            route.fulfill(json={
                "entity_type": "person",
                "entity_id": PERSON_ID,
                "items": [{
                    "entity_type": "person",
                    "entity_id": PERSON_ID,
                    "field_name": "full_name",
                    "field_value": "Salma Benali",
                    "original_value": None,
                    "source_code": "manual_entry",
                    "source_name": "Saisie manuelle",
                    "evidence_url": None,
                    "observed_at": "2026-10-12T09:00:00Z",
                    "published_at": None,
                    "conflict_status": "clean",
                    "locked_by_human": True,
                    "revision": 1,
                    "evidences": [],
                }],
            })
        else:
            route.fulfill(json=_company_proofs())

    replies["/api/shared-catalog/collections/run"] = handle_collect
    replies["/api/shared-catalog/search/decision-makers"] = handle_page
    replies[f"/api/shared-catalog/entities/person/{PERSON_ID}/proofs"] = handle_proofs
    replies[f"/api/shared-catalog/entities/company/{COMP_ID}/proofs"] = handle_proofs
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus();")
    page.wait_for_timeout(150)
    page.locator("#scope-shared").click()

    page.locator("#sc-f-country").select_option("MA")
    page.locator("#sc-search-btn").click()
    expect(page.locator("[data-sc-view-person]").first).to_be_visible()
    # Zero per-row /proofs requests!
    assert len(proofs_calls) == 0
    expect(page.locator("#sc-results-area")).to_contain_text("Observation")
    expect(page.locator("#sc-results-area")).not_to_contain_text("Vérifié le")

    # Go to page 2 and verify record without revision blocks correction
    page.locator("#sc-next-page").click()
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")
    view_p2 = page.locator("[data-sc-view-person]").first
    view_p2.focus()
    view_p2.press("Enter")
    expect(page.locator("#sc-detail-drawer")).to_be_visible()
    expect(page.locator("#sc-drawer-correct")).to_be_disabled()
    expect(page.locator("#sc-drawer-body")).to_contain_text("révision vérifiable absent")
    page.keyboard.press("Escape")
    expect(page.locator("#sc-detail-drawer")).to_be_hidden()
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")
    expect(page.locator("#sc-f-country")).to_have_value("MA")
    expect(view_p2).to_be_focused()

    # Back to page 1 person drawer + XSS + zero halo + captures
    page.locator("#sc-prev-page").click()
    page.locator("[data-sc-view-person]").first.click()
    expect(page.locator("#sc-detail-drawer")).to_be_visible()
    assert page.evaluate("window.__xss || 0") == 0
    assert page.evaluate("getComputedStyle(document.getElementById('sc-drawer-title')).textShadow") == "none"
    expect(page.locator("#sc-drawer-body")).to_contain_text("Pays du siège")
    expect(page.locator("#sc-drawer-body")).to_contain_text("Lieu de travail")
    expect(page.locator("#sc-drawer-body")).to_contain_text("privés")
    page.screenshot(path=str(out / "apres-drawer-person-1093x614-dark.png"))

    # Older servers may only have person proofs. Show a plain-language empty state.
    page.locator("#sc-drawer-proofs").click()
    expect(page.locator("#sc-proofs-dialog")).to_be_visible()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Aucune source disponible pour ce poste.")
    expect(page.locator("#sc-proofs-body")).not_to_contain_text("/entities/")
    assert len(proofs_calls) == 1
    page.locator("#sc-proofs-load-company").click()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Établissements de l’employeur")
    expect(page.locator('#sc-proofs-body [data-proof-correct^="linked_est_"]')).to_have_count(2)
    page.locator('[data-proof-correct="linked_est_0:0"]').click()
    expect(page.locator("#sc-corr-entity-id")).to_have_value(EST_TANGER_ID)
    expect(page.locator("#sc-corr-label")).to_contain_text("Tanger")
    page.keyboard.press("Escape")
    expect(page.locator("#sc-correct-dialog")).to_be_hidden()
    assert len(proofs_calls) == 2
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")

    # Two-site company drawer + missing date + proofs grouped by entity + untrusted URL
    page.locator('[data-sc-tab="companies"]').click()
    page.locator("#sc-search-btn").click()
    expect(page.locator("#sc-results-area")).to_contain_text("Date non renseignée")
    page.locator("[data-sc-view-company]").first.click()
    expect(page.locator("#sc-drawer-body")).to_contain_text("Aucun décideur")
    expect(page.locator("#sc-drawer-body")).to_contain_text("Standard du site")
    page.screenshot(path=str(out / "apres-drawer-company-1093x614-dark.png"))

    page.locator("#sc-drawer-proofs").click()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Établissement affiché · Tanger")
    expect(page.locator("#sc-proofs-body")).to_contain_text("Autre établissement · Casablanca")
    expect(page.locator("#sc-proofs-body")).to_contain_text("Source non renseignée")
    expect(page.locator("#sc-proofs-body")).to_contain_text("URL non fiable · texte seul")
    expect(page.locator('#sc-proofs-body a[href^="javascript:"]')).to_have_count(0)
    assert page.evaluate("window.__xss || 0") == 0
    page.screenshot(path=str(out / "apres-proofs-1093x614-dark.png"))

    # Light mode & multi-viewport & 200% overflow checks
    page.keyboard.press("Escape")
    page.evaluate("setTheme('light'); sellbirdI18n.setLang('en')")
    expect(page.locator("#sc-drawer-body")).to_contain_text("No decision-maker")
    page.screenshot(path=str(out / "apres-drawer-en-light.png"))

    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr')")
    for w, h in [(1366, 768), (1093, 614), (768, 512)]:
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(80)
        ov = page.evaluate("(() => { const b = document.getElementById('sc-drawer-body'); return b.scrollWidth - b.clientWidth; })()")
        assert ov <= 2
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("document.documentElement.style.fontSize = '200%'")
    page.wait_for_timeout(120)
    ov200 = page.evaluate("(() => { const b = document.getElementById('sc-drawer-body'); return b.scrollWidth - b.clientWidth; })()")
    assert ov200 <= 2
    page.screenshot(path=str(out / "apres-drawer-200pct-dark.png"))

    assert not errors and not blocked
    page.close()


def test_correction_double_submit_409_compare_network_drop_and_withdrawal(browser, tmp_path):
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    corrections_sent = []
    withdrawals_sent = []
    server_state = {"industry": "Métallurgie", "rev": 2, "mode": "conflict"}

    replies = _base_replies(_status_payload(can_moderate=True))
    replies["/api/shared-catalog/overview"] = {
        "shared_decision_makers": 0,
        "shared_companies": 1,
        "open_conflicts": 0,
        "team_import_batches": 0,
        "team_collection_jobs": 0,
    }
    replies["/api/shared-catalog/lists"] = {"items": []}
    replies["/api/shared-catalog/connectors"] = {"items": []}
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}

    def handle_collect(route):
        route.fulfill(json={"search": {"search_id": "s1", "total": 1, "page": 1, "page_size": 25, "has_more": False, "items": [_company_card(industry=server_state["industry"], industry_revision=server_state["rev"])]}, "collection": None})

    def handle_proofs(route):
        route.fulfill(json=_company_proofs(industry_value=server_state["industry"], industry_rev=server_state["rev"]))

    def handle_corr(route):
        body = route.request.post_data_json
        corrections_sent.append(body)
        # Strict contract: ManualFieldCorrectionInput has extra="forbid"
        assert set(body.keys()) == ALLOWED_CORRECTION_KEYS
        if server_state["mode"] == "conflict":
            server_state["industry"] = "Chaudronnerie"
            server_state["rev"] = 3
            route.fulfill(status=409, json={"message": "Optimistic concurrency conflict: expected revision 2, actual 3."})
            return
        if server_state["mode"] == "drop":
            route.fulfill(status=503, json={"message": "Réseau indisponible"})
            return
        time.sleep(0.12)
        server_state["industry"] = body["new_value"]
        server_state["rev"] = body["expected_revision"] + 1
        route.fulfill(json={
            "entity_type": body["entity_type"],
            "entity_id": body["entity_id"],
            "field_name": body["field_name"],
            "new_value": body["new_value"],
            "revision": server_state["rev"],
            "locked_by_human": True,
        })

    def handle_withdraw(route):
        withdrawals_sent.append(route.request.post_data_json)
        route.fulfill(json={"entity_type": "company", "entity_id": COMP_ID, "withdrawn": True, "fingerprints_recorded": 1})

    replies["/api/shared-catalog/collections/run"] = handle_collect
    replies[f"/api/shared-catalog/entities/person/{PERSON_ID}/proofs"] = handle_proofs
    replies[f"/api/shared-catalog/entities/company/{COMP_ID}/proofs"] = handle_proofs
    replies["/api/shared-catalog/corrections"] = handle_corr
    replies["/api/shared-catalog/withdrawals"] = handle_withdraw
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus();")
    page.wait_for_timeout(150)
    page.locator("#scope-shared").click()
    page.locator('[data-sc-tab="companies"]').click()
    page.locator("#sc-f-country").select_option("MA")
    page.locator("#sc-search-btn").click()
    page.locator("[data-sc-view-company]").first.click()
    page.locator("#sc-drawer-correct").click()

    # 1) Conflict 409 preserves draft, reloads & compares server revision 3
    page.locator("#sc-corr-value").fill("Aéronautique")
    page.locator("#sc-corr-submit").click()
    expect(page.locator("#sc-corr-conflict-box")).to_be_visible()
    expect(page.locator("#sc-corr-submit")).to_be_disabled()
    expect(page.locator("#sc-corr-value")).to_have_value("Aéronautique")
    page.locator("#sc-corr-reload-btn").click()
    expect(page.locator("#sc-corr-conflict-box")).to_contain_text("Chaudronnerie")
    expect(page.locator("#sc-corr-conflict-box")).to_contain_text("rév. 3")
    expect(page.locator("#sc-corr-rev")).to_have_value("3")
    expect(page.locator("#sc-corr-submit")).to_be_enabled()
    expect(page.locator("#sc-corr-submit")).to_be_in_viewport(ratio=1)
    page.screenshot(path=str(out / "apres-correct-conflict-1093x614-dark.png"))

    # FR -> EN switch keeps draft intact
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(page.locator("#sc-corr-value")).to_have_value("Aéronautique")
    expect(page.locator("#sc-corr-context")).to_contain_text("Expected revision")
    page.evaluate("sellbirdI18n.setLang('fr')")

    # 2) Network drop (503) is honest and keeps draft
    server_state["mode"] = "drop"
    page.locator("#sc-corr-submit").click()
    expect(page.locator("#sc-corr-error")).to_contain_text("ni confirmée ni annulée")
    expect(page.locator("#sc-corr-value")).to_have_value("Aéronautique")

    # 3) Success with double-click guard sends only ONCE & re-reads drawer coherently
    server_state["mode"] = "ok"
    before = len(corrections_sent)
    page.evaluate("document.getElementById('sc-corr-submit').click(); document.getElementById('sc-corr-submit').click();")
    expect(page.locator("#sc-correct-dialog")).to_be_hidden()
    assert len(corrections_sent) == before + 1
    assert corrections_sent[-1]["entity_type"] == "establishment"
    assert corrections_sent[-1]["entity_id"] == EST_TANGER_ID
    assert corrections_sent[-1]["expected_revision"] == 3
    expect(page.locator("#sc-drawer-body")).to_contain_text("Aéronautique")

    # 4) Withdrawal preserved for moderator
    page.locator("#sc-drawer-withdraw").click()
    expect(page.locator("#sc-detail-drawer")).to_be_hidden()
    assert len(withdrawals_sent) == 1
    assert withdrawals_sent[0]["entity_id"] == COMP_ID

    assert not errors and not blocked
    page.close()


def test_conflicts_states_and_slow_response_invalidation_on_team_switch(browser, tmp_path):
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    active = {"team_id": "team-a", "team_name": "Équipe A", "epoch": 1, "conf_mode": "empty"}
    held_routes = []

    def handle_status(route):
        route.fulfill(json=_status_payload(team_id=active["team_id"], team_name=active["team_name"], epoch=active["epoch"]))

    def handle_conflicts(route):
        if active["conf_mode"] == "empty":
            route.fulfill(json={"items": []})
        elif active["conf_mode"] == "forbidden":
            route.fulfill(status=403, json={"message": "Droits insuffisants"})
        elif active["conf_mode"] == "slow":
            held_routes.append(route)
        else:
            route.fulfill(json={"items": [{
                "id": "conf-1",
                "entity_type": "establishment",
                "entity_id": EST_TANGER_ID,
                "entity_label": "Atelier Atlas SA — Tanger",
                "field_name": "industry",
                "current_value": "Métallurgie",
                "verified_at": "2026-10-10T11:30:00Z",
                "locked_by_human": False,
                "revision": 2,
                "evidences": [
                    {
                        "value": "Mécanique de précision",
                        "original_value": None,
                        "observed_at": "2026-10-15T14:00:00Z",
                        "published_at": "2026-10-01T00:00:00Z",
                        "evidence_url": "https://atlas.example/industries",
                        "is_human_override": False,
                        "source_code": "company_website",
                        "source_name": "Site officiel",
                    }
                ],
            }]})

    replies = _base_replies()
    replies["/api/shared-catalog/status"] = handle_status
    replies["/api/shared-catalog/overview"] = {
        "shared_decision_makers": 0,
        "shared_companies": 1,
        "open_conflicts": 1,
        "team_import_batches": 0,
        "team_collection_jobs": 0,
    }
    replies["/api/shared-catalog/lists"] = {"items": []}
    replies["/api/shared-catalog/connectors"] = {"items": []}
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}
    replies["/api/shared-catalog/conflicts"] = handle_conflicts
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#settings")
    page.locator("#settings.active").wait_for()
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus(); goFix('settings', 'sc-conflicts-btn');")
    page.wait_for_timeout(150)

    # Empty state
    page.locator("#sc-conflicts-btn").click()
    expect(page.locator("#sc-conflicts-body")).to_contain_text("Aucun conflit en attente")
    page.keyboard.press("Escape")

    # 403 forbidden state
    active["conf_mode"] = "forbidden"
    page.locator("#sc-conflicts-btn").click()
    expect(page.locator("#sc-conflicts-body")).to_contain_text("Accès refusé (403)")
    page.keyboard.press("Escape")

    # Filled state -> opens human correction dialog without auto-resolution
    active["conf_mode"] = "ready"
    page.locator("#sc-conflicts-btn").click()
    expect(page.locator("#sc-conflicts-body")).to_contain_text("Mécanique de précision")
    page.screenshot(path=str(out / "apres-conflicts-1093x614-dark.png"))
    page.locator('[data-conf-propose="0:0"]').click()
    expect(page.locator("#sc-correct-dialog")).to_be_visible()
    expect(page.locator("#sc-corr-value")).to_have_value("Mécanique de précision")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")

    # Slow response from Team A discarded after Team B switch
    active["conf_mode"] = "slow"
    page.locator("#sc-conflicts-btn").click()
    expect(page.locator("#sc-conflicts-body")).to_contain_text("Chargement des conflits")
    page.wait_for_timeout(100)
    assert len(held_routes) == 1
    active["team_id"] = "team-b"
    active["team_name"] = "Équipe B"
    active["epoch"] = 2
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)
    # Now resolve the stale Team A response after Team B is active
    held_routes[0].fulfill(json={"items": [{
        "id": "stale-a", "entity_type": "company", "entity_id": COMP_ID,
        "entity_label": "FUITE_EQUIPE_A", "field_name": "industry",
        "current_value": "Valeur A", "verified_at": "2026-10-01T00:00:00Z",
        "locked_by_human": False, "revision": 2, "evidences": [],
    }]})
    page.wait_for_timeout(150)
    expect(page.locator("#sc-conflicts-body")).not_to_contain_text("FUITE_EQUIPE_A")
    expect(page.locator("#sc-conflicts-body")).to_contain_text("équipe active a changé")

    assert not errors and not blocked
    page.close()
