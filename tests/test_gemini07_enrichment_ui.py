"""Playwright UI verification for Gemini Mission 07 (enrichment tracking & website analysis).

Exercises the REAL `sellbird/web/prospection.js`, `index.html` and `prospection.css` inside Chrome.
All `/api/shared-catalog/*` HTTP routes are explicitly simulated in memory with contract-conformant
fictional payloads (zero real profiles, zero external network requests).
"""

import os
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

COMP_ID = "33333333-3333-4333-8333-333333333333"
EST_KENITRA_ID = "44444444-4444-4444-8444-444444444444"
EST_TANGER_ID = "55555555-5555-4555-8555-555555555555"

ALLOWED_SITE_REQUEST_KEYS = {
    "company_id",
    "company_name",
    "domain",
    "hq_country",
    "mode",
    "force",
    "expected_team_id",
}


def _capture_dir(tmp_path: Path) -> Path:
    root = os.environ.get("LODEGE_QA_CAPTURE_DIR")
    target = Path(root) / "apres" if root else tmp_path / "apres"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _status(team_id="team-a", team_name="Équipe Atlas", epoch=1):
    return {
        "enabled": True,
        "authenticated": True,
        "context_epoch": epoch,
        "session": {
            "email": "user@exemple.test",
            "active_team_id": team_id,
            "active_team_role": "team_admin",
            "teams": [{"team_id": team_id, "team_name": team_name, "role": "team_admin"}],
        },
    }


def _connectors(with_site=True):
    items = [
        {
            "code": "osm_overpass",
            "name": "OpenStreetMap",
            "kind": "free_search",
            "available": True,
            "provides_companies": True,
            "provides_decision_makers": False,
            "required_filters": ["country", "city"],
        }
    ]
    if with_site:
        items.append(
            {
                "code": "company_website",
                "name": "Site officiel",
                "kind": "enrichment",
                "available": True,
                "provides_companies": True,
                "provides_decision_makers": False,
            }
        )
    return {"items": items}


def _company_card(**overrides):
    card = {
        "company_id": COMP_ID,
        "establishment_id": EST_KENITRA_ID,
        "company_name": "Atelier Atlas SA · شركة أطلس",
        "domain": "atlas.example",
        "hq_country": "FR",
        "establishment_country": "MA",
        "establishment_city": "Kénitra",
        "is_headquarters": False,
        "industry": "Maintenance industrielle",
        "industry_revision": 2,
        "shared_phone": "+212 5 37 00 11 22",
        "generic_emails": ["contact@atlas.example"],
        "verified_at": "2026-10-12T09:00:00Z",
    }
    card.update(overrides)
    return card


def test_maintenance_kenitra_states_distinct_and_jump_companies_internal(browser, tmp_path):
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    sent = []
    mode_state = {"case": "osm_completed"}

    def handle_collect(route):
        body = route.request.post_data_json
        sent.append(body)
        if body["directory_kind"] == "companies":
            route.fulfill(json={
                "search": {"search_id": "s-c", "total": 2, "page": 1, "page_size": 25, "has_more": False, "items": [_company_card()]},
                "collection": None,
            })
            return
        if mode_state["case"] == "osm_completed":
            col = {
                "job_id": None,
                "idempotency_key": "k-1",
                "source_code": "osm_overpass",
                "directory_kind": "decision_makers",
                "status": "completed",
                "total_pages": 1,
                "last_completed_page": 1,
                "mutualized": False,
                "replayed": True,
                "counters": {"created": 2, "enriched": 0, "confirmed": None, "conflicts": 0, "unchanged": 0, "human_locked": 0, "duplicates": 1, "excluded": 0},
                "provider_calls_made": 1,
                "source_limitation": "OpenStreetMap fournit les établissements et standards, mais aucun décideur nominatif.",
                "decision": "completed",
                "decision_reason": "Collecte pilote terminée.",
                "discovered_companies_count": 2,
            }
        elif mode_state["case"] == "skipped_sufficient":
            col = {
                "job_id": None, "idempotency_key": "k-2", "source_code": "internal",
                "directory_kind": "decision_makers", "status": "completed", "total_pages": 0, "last_completed_page": 0,
                "mutualized": False, "counters": {"created": 0, "enriched": 0, "confirmed": 0, "conflicts": 0},
                "provider_calls_made": 0, "decision": "skipped_sufficient",
                "decision_reason": "Le catalogue interne répond déjà à ces critères.",
            }
        elif mode_state["case"] == "mutualized":
            col = {
                "job_id": None, "idempotency_key": "k-3", "source_code": "osm_overpass",
                "directory_kind": "decision_makers", "status": "completed", "total_pages": 1, "last_completed_page": 1,
                "mutualized": True, "counters": {"created": 0, "enriched": 0, "confirmed": 0, "conflicts": 0},
                "provider_calls_made": 0, "decision": "mutualized",
            }
        else:
            col = {
                "job_id": None, "idempotency_key": "k-4", "source_code": "internal",
                "directory_kind": "decision_makers", "status": "completed", "total_pages": 0, "last_completed_page": 0,
                "mutualized": False, "counters": {},
                "provider_calls_made": 0, "decision": "unavailable",
                "decision_reason": "Limite atteinte sur 24 heures.",
            }
        route.fulfill(json={
            "search": {"search_id": f"s-{mode_state['case']}", "total": 0, "page": 1, "page_size": 25, "has_more": False, "items": []},
            "collection": col,
        })

    replies = _base_replies(_status())
    replies["/api/shared-catalog/overview"] = {"shared_decision_makers": 0, "shared_companies": 2, "open_conflicts": 0, "team_import_batches": 0, "team_collection_jobs": 1}
    replies["/api/shared-catalog/lists"] = {"items": []}
    replies["/api/shared-catalog/connectors"] = _connectors(True)
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}
    replies["/api/shared-catalog/collections/run"] = handle_collect
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus();")
    page.wait_for_timeout(150)
    page.locator("#scope-shared").click()
    page.locator("#sc-f-country").select_option("MA")
    page.evaluate("document.getElementById('sc-more').open = true")
    page.locator("#sc-f-city").fill("Kénitra")
    page.locator("#sc-f-role").fill("Responsable maintenance")
    page.locator("#sc-search-btn").click()

    box = page.locator("#sc-collection-summary")
    expect(box).to_be_visible()
    expect(box).to_contain_text("Collecte terminée")
    expect(box).to_contain_text("Confirmées : —")  # Absent stays "—", real 0 stays "0"
    expect(box).to_contain_text("Complétées : 0")
    # Technical 'Rejeu idempotent' MUST be hidden inside collapsed <details>, not on main summary line
    assert "Rejeu idempotent" not in box.locator(".sc-col-head").inner_text()
    assert page.evaluate("getComputedStyle(document.getElementById('sc-collection-summary')).textShadow") == "none"
    page.screenshot(path=str(out / "apres-collection-summary-1093x614-dark.png"))

    # Details open cleanly + FR/EN switch + 200% zoom + viewports
    box.locator("summary").click()
    expect(box).to_contain_text("Rejeu idempotent")
    page.screenshot(path=str(out / "apres-collection-details-1093x614-dark.png"))

    page.evaluate("setTheme('light'); sellbirdI18n.setLang('en')")
    expect(box).to_contain_text("Collection completed")
    expect(box).to_contain_text("View companies")
    page.screenshot(path=str(out / "apres-collection-en-light.png"))
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr')")

    for w, h in [(1366, 768), (1093, 614), (768, 512)]:
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(60)
        ov = page.evaluate("(() => { const b = document.getElementById('sc-collection-summary'); return b.scrollWidth - b.clientWidth; })()")
        assert ov <= 2
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("document.documentElement.style.fontSize = '200%'")
    page.wait_for_timeout(100)
    assert page.evaluate("(() => { const b = document.getElementById('sc-collection-summary'); return b.scrollWidth - b.clientWidth; })()") <= 2
    page.screenshot(path=str(out / "apres-collection-200pct-dark.png"))
    page.evaluate("document.documentElement.style.fontSize = ''")

    # Distinct state: skipped_sufficient
    mode_state["case"] = "skipped_sufficient"
    page.locator("#sc-search-btn").click()
    expect(box).to_contain_text("Catalogue suffisant")
    expect(box).to_contain_text("Aucun nouvel appel externe")

    # Distinct state: mutualized
    mode_state["case"] = "mutualized"
    page.locator("#sc-search-btn").click()
    expect(box).to_contain_text("Recherche récente réutilisée")
    expect(box).to_contain_text("Aucun nouvel appel à la source")

    # Distinct state: rate limit
    mode_state["case"] = "rate_limited"
    page.locator("#sc-search-btn").click()
    expect(box).to_contain_text("Catalogue uniquement")
    expect(box).to_contain_text("Plafond atteint")
    expect(box).not_to_contain_text("Collecte terminée")

    # Jump to companies: preserves country/city, drops role, strictly internal (no 2nd collection)
    mode_state["case"] = "osm_completed"
    page.locator("#sc-search-btn").click()
    expect(page.locator("#sc-jump-companies-btn")).to_be_visible()
    page.locator("#sc-jump-companies-btn").click()
    expect(page.locator("#sc-results-area")).to_contain_text("Atelier Atlas SA")
    last = sent[-1]
    assert last["directory_kind"] == "companies"
    assert last["source_mode"] == "internal"
    assert last["criteria"]["country"] == "MA"
    assert last["criteria"]["city"] == "Kénitra"
    assert "role" not in last["criteria"]
    assert not errors and not blocked
    page.close()


@pytest.mark.parametrize("failure_status", [502, 503])
def test_bounded_polling_interrupted_manual_refresh_and_team_switch(browser, failure_status):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    active = {"team_id": "team-a", "team_name": "Équipe A", "epoch": 1}
    poll_calls = []
    run_calls = []
    poll_mode = {"step": 0}
    held_poll = []

    def handle_status(route):
        route.fulfill(json=_status(active["team_id"], active["team_name"], active["epoch"]))

    def handle_collect(route):
        run_calls.append(route.request.post_data_json)
        route.fulfill(json={
            "search": {"search_id": "s-p1", "total": 1, "page": 1, "page_size": 25, "has_more": False, "items": [_company_card()]},
            "collection": {
                "job_id": "job-77",
                "idempotency_key": "k-77",
                "source_code": "osm_overpass",
                "directory_kind": "companies",
                "status": "running",
                "total_pages": 2,
                "last_completed_page": 0,
                "mutualized": False,
                "counters": {"created": 1, "enriched": 0, "confirmed": 0, "conflicts": 0},
                "provider_calls_made": 1,
            },
        })

    def handle_poll(route):
        poll_calls.append(route.request.url)
        poll_mode["step"] += 1
        if poll_mode["step"] == 1:
            # First poll drops network -> honest interruption + read-only refresh button
            route.fulfill(status=failure_status, json={"success": False, "error": "service_down", "message": "Réseau coupé"})
        elif poll_mode["step"] == 2:
            # Manual refresh returns partial completion (must NOT accumulate counters!)
            route.fulfill(json={
                "job_id": "job-77",
                "idempotency_key": "k-77",
                "source_code": "osm_overpass",
                "directory_kind": "companies",
                "status": "completed",
                "partial_response": True,
                "total_pages": 2,
                "last_completed_page": 1,
                "mutualized": False,
                "counters": {"created": 2, "enriched": 0, "confirmed": 0, "conflicts": 0},
                "provider_calls_made": 1,
            })
        else:
            held_poll.append(route)

    replies = _base_replies()
    replies["/api/shared-catalog/status"] = handle_status
    replies["/api/shared-catalog/overview"] = {"shared_decision_makers": 0, "shared_companies": 1, "open_conflicts": 0, "team_import_batches": 0, "team_collection_jobs": 1}
    replies["/api/shared-catalog/lists"] = {"items": []}
    replies["/api/shared-catalog/connectors"] = _connectors(True)
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}
    replies["/api/shared-catalog/collections/run"] = handle_collect
    replies["/api/shared-catalog/collections/job-77"] = handle_poll
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("window.__scPollConfig = {maxTicks: 4, intervalMs: 60}; setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus();")
    page.wait_for_timeout(120)
    page.locator("#scope-shared").click()
    page.locator('[data-sc-tab="companies"]').click()
    page.locator("#sc-f-country").select_option("MA")
    page.locator("#sc-search-btn").click()

    # After 503 poll drop: results preserved, honest notice, manual read-only refresh button
    expect(page.locator("#sc-collection-summary")).to_contain_text("Suivi interrompu")
    expect(page.locator("#lock-screen")).to_be_hidden()
    expect(page.locator("#sc-results-area")).to_contain_text("Atelier Atlas SA")
    assert len(run_calls) == 1

    # GET reads job status. Completion refreshes results using only the internal catalogue.
    with page.expect_response("**/api/shared-catalog/collections/run"):
        page.locator("#sc-poll-refresh-btn").click()
    assert len(run_calls) == 2
    assert run_calls[1]["source_mode"] == "internal"
    assert "idempotency_key" not in run_calls[1]
    assert run_calls[1]["confirm_paid"] is False
    expect(page.locator("#sc-collection-summary")).to_contain_text("Collecte partielle")
    expect(page.locator("#sc-collection-summary")).to_contain_text("Créées : 2")  # Replaced, NOT 1+2=3!
    assert len(poll_calls) == 2

    # Leave a real GET outstanding. Finishing it in team B must not refresh B.
    with page.expect_request("**/api/shared-catalog/collections/job-77"):
        page.locator("#sc-search-btn").click()
    expect(page.locator("#sc-results-area")).to_contain_text("Atelier Atlas SA")
    assert len(held_poll) == 1
    calls_before_switch = len(run_calls)
    assert calls_before_switch == 3
    active["team_id"] = "team-b"
    active["team_name"] = "Équipe B"
    active["epoch"] = 2
    page.evaluate("sellbirdProspection.refreshStatus()")
    held_poll[0].fulfill(json={"job_id": "job-77", "status": "completed", "counters": {"created": 777}})
    page.wait_for_timeout(120)
    assert len(run_calls) == calls_before_switch
    expect(page.locator("#sc-collection-summary")).to_be_hidden()
    expect(page.locator("#sc-results-area")).not_to_contain_text("Atelier Atlas SA")
    # Bound the number of status reads even when a server keeps returning running.
    replies["/api/shared-catalog/collections/job-77"] = lambda route: route.fulfill(
        json={"job_id": "job-77", "status": "running", "counters": {"created": 3}}
    )
    page.evaluate("window.__scPollConfig = {maxTicks: 2, intervalMs: 50}")
    page.locator("#sc-search-btn").click()
    expect(page.locator("#sc-collection-summary")).to_contain_text("Suivi automatique arrivé à sa limite")
    expect(page.locator("#sc-results-area")).to_contain_text("Atelier Atlas SA")
    # A catalogue session expiring during a read clears the team, not the local UI.
    replies["/api/shared-catalog/collections/job-77"] = lambda route: route.fulfill(
        status=401, json={"success": False, "error": "unauthorized", "message": "Session expirée"}
    )
    page.locator("#sc-poll-refresh-btn").click()
    expect(page.locator("#sc-collection-summary")).to_be_hidden()
    expect(page.locator("#sc-results-area")).not_to_contain_text("Atelier Atlas SA")
    expect(page.locator("#lock-screen")).to_be_hidden()
    page.locator("#scope-local").click()
    expect(page.locator("#private-space")).to_be_visible()
    assert not errors and not blocked
    page.close()


@pytest.mark.parametrize("failure_status", [502, 503])
def test_site_analysis_honest_statuses_double_click_and_split_network_drops(browser, tmp_path, failure_status):
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    site_calls = []
    proof_calls = []
    site_behavior = {"mode": "blocked", "proofs_fail": False}

    def handle_site(route):
        body = route.request.post_data_json
        site_calls.append(body)
        assert set(body.keys()).issubset(ALLOWED_SITE_REQUEST_KEYS)
        assert body["expected_team_id"] == "team-a"
        assert body["force"] is False
        m = site_behavior["mode"]
        if m == "missing_mode":
            route.fulfill(json={"status": "ok", "created": 4})
            return
        if m == "drop_before":
            route.fulfill(status=failure_status, json={"success": False, "error": "service_down", "message": "Coupure avant réponse"})
            return
        if m == "ok_slow":
            time.sleep(0.12)
            route.fulfill(json={
                "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": body["mode"],
                "decision": "applied", "decision_reason": "Vérification effectuée.", "status": "ok",
                "created": 0, "enriched": 1, "confirmed": 1, "unchanged": 0, "conflicts": 0, "human_locked_preserved": 1,
                "establishments": [
                    {"name": "Usine Kénitra", "city": "Kénitra", "country_code": "MA", "shared_phone": "+212 5 37 00 11 22"},
                    {"name": "Agence Tanger <img src=x onerror=window.__xss=1>", "city": "Tanger", "country_code": "MA"},
                ],
                "changes": [{
                    "field_name": "industry", "status": "human_locked",
                    "before": "Maintenance", "after": "Maintenance industrielle",
                    "original_value": "صيانة صناعية",
                    "evidence_url": "javascript:alert(1)",
                    "published_at": None, "observed_at": "2026-10-12T09:00:00Z",
                }],
            })
            return
        if m == "partial":
            route.fulfill(json={
                "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": "apply",
                "decision": "partial", "decision_reason": "Certaines pages ont échoué.", "status": "partial",
                "pages_fetched": 1, "pages_skipped_restricted": 1, "pages_skipped_deleted": 0, "pages_failed": 1,
                "created": 0, "enriched": 1, "confirmed": 0, "unchanged": 0, "conflicts": 0, "human_locked_preserved": 0,
                "changes": [],
            })
            return
        if m == "cache_hit":
            route.fulfill(json={
                "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": "apply",
                "decision": "cache_hit", "decision_reason": "Copie en cache.", "status": "cache_hit", "cache_hit": True,
                "created": 0, "enriched": 0, "confirmed": 0, "unchanged": 1, "conflicts": 0, "human_locked_preserved": 0,
                "changes": [],
            })
            return
        if m == "domain_mismatch":
            route.fulfill(json={
                "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": "apply",
                "decision": "domain_mismatch", "decision_reason": "Redirection vers autre-domaine.test.", "status": "domain_mismatch",
                "created": 0, "enriched": 0, "confirmed": 0, "unchanged": 0, "conflicts": 0, "human_locked_preserved": 0,
                "changes": [],
            })
            return
        if m == "deferred":
            route.fulfill(json={
                "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": "apply",
                "decision": "deferred", "decision_reason": "File occupée.", "status": "deferred",
                "next_retry_at": "2026-10-15T10:00:00Z", "changes": [],
            })
            return
        if m == "weird_status":
            route.fulfill(json={
                "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": "apply",
                "decision": "unknown", "decision_reason": "Réponse inconnue.", "status": "weird_status",
                "changes": [],
            })
            return
        # Default: blocked
        route.fulfill(json={
            "domain": "atlas.example", "company_name": "Atelier Atlas SA", "mode": "apply",
            "decision": "blocked", "decision_reason": "Accès HTTP 403.", "status": "blocked",
            "pages_fetched": 0, "pages_skipped_restricted": 1,
            "created": 0, "enriched": 0, "confirmed": 0, "unchanged": 0, "conflicts": 0, "human_locked_preserved": 0,
            "changes": [],
        })

    def handle_proofs(route):
        proof_calls.append(route.request.url)
        if site_behavior["proofs_fail"]:
            route.fulfill(status=failure_status, json={"success": False, "error": "service_down", "message": "Relecture preuves impossible"})
            return
        route.fulfill(json={"entity_type": "company", "entity_id": COMP_ID, "items": []})

    replies = _base_replies(_status())
    replies["/api/shared-catalog/overview"] = {"shared_decision_makers": 0, "shared_companies": 1, "open_conflicts": 0, "team_import_batches": 0, "team_collection_jobs": 0}
    replies["/api/shared-catalog/lists"] = {"items": []}
    replies["/api/shared-catalog/connectors"] = _connectors(False)  # company_website NOT available first
    replies["/api/shared-catalog/operations/reconcile"] = {"items": []}
    replies["/api/shared-catalog/collections/run"] = {
        "search": {"search_id": "s-site", "total": 1, "page": 1, "page_size": 25, "has_more": False, "items": [_company_card()]},
        "collection": None,
    }
    replies[f"/api/shared-catalog/entities/company/{COMP_ID}/proofs"] = handle_proofs
    replies["/api/shared-catalog/sites/analyze"] = handle_site
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus();")
    page.wait_for_timeout(120)
    page.locator("#scope-shared").click()
    page.locator('[data-sc-tab="companies"]').click()
    page.locator("#sc-f-country").select_option("MA")
    page.locator("#sc-search-btn").click()
    page.locator("[data-sc-view-company]").first.click()
    page.locator("#sc-drawer-proofs").click()

    # Without company_website connector, buttons are absent and proofs stay readable
    expect(page.locator("#sc-site-preview-btn")).to_have_count(0)
    expect(page.locator("#sc-site-apply-btn")).to_have_count(0)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")

    # Enable company_website connector and reopen
    replies["/api/shared-catalog/connectors"] = _connectors(True)
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)
    page.locator("[data-sc-view-company]").first.click()
    page.locator("#sc-drawer-proofs").click()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Équipe Atlas")

    # 1) blocked MUST NOT say 'Appliqué au catalogue'
    page.locator("#sc-site-apply-btn").click()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Accès bloqué par le site")
    expect(page.locator("#sc-proofs-body")).not_to_contain_text("Appliqué au catalogue")
    page.screenshot(path=str(out / "apres-site-apply-blocked-1093x614-dark.png"))

    # 2) domain_mismatch, cache_hit, partial, deferred, weird_status
    for mode_name, expected in [
        ("domain_mismatch", "Domaine incohérent"),
        ("cache_hit", "Résultat en cache"),
        ("partial", "Analyse partielle"),
        ("deferred", "Analyse différée"),
        ("weird_status", "Statut inconnu"),
    ]:
        site_behavior["mode"] = mode_name
        page.locator("#sc-site-apply-btn").click()
        expect(page.locator("#sc-proofs-body")).to_contain_text(expected)
        expect(page.locator("#sc-proofs-body")).not_to_contain_text("Appliqué au catalogue")

    # 3) Double-click + ok + two establishments + Arabic + untrusted URL + XSS + reload failure keeps siteRes!
    site_behavior["mode"] = "ok_slow"
    site_behavior["proofs_fail"] = True
    before_site_calls = len(site_calls)
    page.evaluate("document.getElementById('sc-site-apply-btn').click(); document.getElementById('sc-site-apply-btn').click();")
    expect(page.locator("#sc-proofs-body")).to_contain_text("Appliqué au catalogue")
    assert len(site_calls) == before_site_calls + 1  # Double click blocked!
    expect(page.locator("#sc-proofs-body")).to_contain_text("Usine Kénitra")
    expect(page.locator("#sc-proofs-body")).to_contain_text("صيانة صناعية")
    expect(page.locator("#sc-proofs-body")).to_contain_text("URL non fiable · texte seul")
    expect(page.locator("#sc-proofs-body")).to_contain_text("relecture des preuves a échoué")
    expect(page.locator("#lock-screen")).to_be_hidden()
    assert page.evaluate("window.__xss || 0") == 0
    page.screenshot(path=str(out / "apres-site-ok-partial-reload-1093x614-dark.png"))

    # Reload proofs ONLY (zero extra POST /sites/analyze!)
    site_behavior["proofs_fail"] = False
    before_reload = len(site_calls)
    page.locator("#sc-site-reload-proofs-btn").click()
    expect(page.locator("#sc-proofs-body")).not_to_contain_text("relecture des preuves a échoué")
    assert len(site_calls) == before_reload

    # 4) Network drop BEFORE response shows honest unknown result + read-only reload button
    site_behavior["mode"] = "drop_before"
    page.locator("#sc-site-apply-btn").click()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Résultat inconnu")
    expect(page.locator("#lock-screen")).to_be_hidden()
    expect(page.locator("#sc-proofs-body")).not_to_contain_text("Appliqué au catalogue")
    expect(page.locator("#sc-site-reload-proofs-btn")).to_be_visible()

    site_behavior["mode"] = "missing_mode"
    with page.expect_response("**/api/shared-catalog/sites/analyze"):
        page.locator("#sc-site-preview-btn").click()
    expect(page.locator("#sc-site-preview-btn")).to_be_enabled()
    expect(page.locator("#sc-proofs-body")).to_contain_text("Résultat inconnu")
    expect(page.locator("#sc-proofs-body")).not_to_contain_text("Appliqué au catalogue")

    assert not errors and not blocked
    page.close()
