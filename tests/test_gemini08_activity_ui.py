"""Playwright UI verification for Gemini Mission 08 (Team Activity & centralized batch cancel).

Exercises the REAL `sellbird/web/prospection.js`, `index.html` and `prospection.css` inside Chrome.
All `/api/shared-catalog/*` HTTP routes are explicitly simulated in memory with contract-conformant
fictional payloads (zero real profiles, zero external network requests).
"""

import os
from pathlib import Path

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes

SECRET_IDEM_1 = "idem-secret-do-not-render-001"
SECRET_IDEM_2 = "idem-secret-do-not-render-002"
BATCH_A1 = "11111111-1111-4111-8111-111111111111"
BATCH_A2 = "22222222-2222-4222-8222-222222222222"
BATCH_B1 = "33333333-3333-4333-8333-333333333333"
JOB_COL_1 = "44444444-4444-4444-8444-444444444444"
JOB_COL_2 = "55555555-5555-4555-8555-555555555555"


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


def _open_shared(page, theme="dark"):
    page.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    page.evaluate(f"() => {{ if (typeof setTheme === 'function') setTheme('{theme}'); }}")
    expect(page.locator("#sc-open-activity-btn")).to_be_visible()


def _assert_zero_text_halo(page, selector):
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


def _assert_no_horizontal_overflow(page, selector):
    info = page.evaluate(
        """(sel) => {
            const dlg = document.querySelector(sel);
            if (!dlg) return {ok: false, reason: 'missing'};
            const body = dlg.querySelector('.sc-modal-body') || dlg;
            return {
                ok: dlg.scrollWidth <= dlg.clientWidth + 2 && body.scrollWidth <= body.clientWidth + 2,
                dlgScroll: dlg.scrollWidth,
                dlgClient: dlg.clientWidth,
                bodyScroll: body.scrollWidth,
                bodyClient: body.clientWidth,
            };
        }""",
        selector,
    )
    assert info["ok"], f"Horizontal overflow in {selector}: {info}"


def test_dedup_missing_vs_zero_no_idem_key_and_wizard_statuses(browser, tmp_path):
    """Row 1: Import seen in 2 sources deduplicated, incomplete op visible, missing '—' vs real 0, no idempotency_key."""
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    calls = {"batches": 0, "collections": 0, "pending": 0}
    replies = _base_replies(_status())
    replies["/api/shared-catalog/overview"] = {
        "shared_decision_makers": 142,
        "shared_companies": 38,
        "open_conflicts": 2,
        "team_import_batches": 2,
        "team_collection_jobs": 1,
    }
    replies["/api/shared-catalog/imports/batches"] = lambda r: (
        calls.__setitem__("batches", calls["batches"] + 1),
        r.fulfill(json={
            "items": [
                {
                    "batch_id": BATCH_A1,
                    "idempotency_key": SECRET_IDEM_1,
                    "file_name": "prospects_maroc_hier.csv",
                    "file_format": "csv",
                    "source_code": "user_import_apollo",
                    "destination_kind": "mixed",
                    "list_name": "Industrie Tanger",
                    "status": "committed",
                    "counters": {"created": 12, "enriched": 0, "duplicates": 2, "errors": 0},
                    "created_at": "2026-12-22T15:30:00Z",
                },
                {
                    "batch_id": BATCH_A2,
                    "file_name": "import_partiel.csv",
                    "file_format": "csv",
                    "source_code": "user_import_generic",
                    "destination_kind": "mixed",
                    "list_name": "",
                    "status": "partial",
                    "counters": {"created": 3, "enriched": None, "duplicates": 1, "errors": 2},
                    "created_at": "2026-12-21T10:15:00Z",
                },
            ]
        }),
    )
    replies["/api/shared-catalog/collections"] = lambda r: (
        calls.__setitem__("collections", calls["collections"] + 1),
        r.fulfill(json={
            "items": [
                {
                    "job_id": JOB_COL_1,
                    "source_code": "osm_overpass",
                    "directory_kind": "companies",
                    "status": "paused",
                    "last_completed_page": 2,
                    "total_pages": 5,
                    "counters": {"created": 8, "enriched": 0, "errors": 1},
                    "created_at": "2026-12-22T18:00:00Z",
                }
            ]
        }),
    )
    replies["/api/shared-catalog/operations/pending"] = lambda r: (
        calls.__setitem__("pending", calls["pending"] + 1),
        r.fulfill(json={
            "items": [
                {
                    "idempotency_key": SECRET_IDEM_1,
                    "expected_team_id": "team-a",
                    "kind": "import",
                    "status": "pending",
                    "source_code": "user_import_apollo",
                    "updated_at": "2026-12-22T15:31:00Z",
                },
                {
                    "idempotency_key": SECRET_IDEM_2,
                    "expected_team_id": "team-a",
                    "kind": "collection",
                    "status": "not_received",
                    "source_code": "external_b2b_http",
                    "directory_kind": "decision_makers",
                    "updated_at": "2026-12-22T14:00:00Z",
                },
            ],
            "has_unowned_legacy_entries": True,
        }),
    )
    errors, blocked = _setup_routes(page, replies)
    _open_shared(page, "dark")

    # Zero fetch before opening Activity dialog
    assert calls == {"batches": 0, "collections": 0, "pending": 0}
    page.screenshot(path=str(out / "apres-shared-actions-1093x614-dark.png"))

    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-dialog")).to_be_visible()
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_have_count(4)
    assert calls == {"batches": 1, "collections": 1, "pending": 1}

    txt = page.locator("#sc-activity-dialog").inner_text()
    # Deduplicated: batch A1 appears once with authoritative "Validé" status (not "En attente")
    assert txt.count("prospects_maroc_hier.csv") == 1
    assert "Non retrouvée côté serveur — ne prouve pas une absence d’écriture" in txt
    assert "anciennes opérations sans équipe propriétaire" in txt
    # Missing counter shown as '—', real 0 shown as '0'
    partial_card = page.locator("#sc-activity-list .sc-activity-card", has_text="import_partiel.csv")
    expect(partial_card).to_contain_text("Partiel")
    expect(partial_card).to_contain_text("Complétés : —")
    batch_a1_card = page.locator("#sc-activity-list .sc-activity-card", has_text="prospects_maroc_hier.csv")
    expect(batch_a1_card).to_contain_text("Validé")
    expect(batch_a1_card).to_contain_text("Complétés : 0")
    expect(batch_a1_card).to_contain_text("Erreurs : 0")
    # Never display idempotency keys
    html = page.locator("#sc-activity-dialog").inner_html()
    assert SECRET_IDEM_1 not in html
    assert SECRET_IDEM_2 not in html
    assert "idempotency_key" not in html

    # Typing/filtering does NOT trigger any network fetch
    page.select_option("#sc-activity-filter-type", "collection")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_have_count(2)
    page.select_option("#sc-activity-filter-type", "all")
    page.select_option("#sc-activity-filter-status", "attention")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_have_count(3)
    page.select_option("#sc-activity-filter-status", "all")
    assert calls == {"batches": 1, "collections": 1, "pending": 1}

    _assert_zero_text_halo(page, "#sc-activity-dialog")
    _assert_no_horizontal_overflow(page, "#sc-activity-dialog")
    page.screenshot(path=str(out / "apres-activity-1093x614-dark.png"))

    # Also verify wizard history distinguishes committed vs partial (no collapsing to Validé)
    page.keyboard.press("Escape")
    expect(page.locator("#sc-activity-dialog")).not_to_be_visible()
    page.click("#sc-import-options")
    expect(page.locator("#import-choice")).to_be_visible()
    page.click("#import-team")
    expect(page.locator("#sc-import-wizard")).to_be_visible()
    page.wait_for_selector("#sc-wiz-history table tbody tr", state="attached")
    page.evaluate(
        """() => {
            for (let i = 1; i <= 6; i++) {
                const el = document.getElementById('sc-wiz-step-' + i);
                if (el) el.hidden = (i !== 6);
            }
            const hist = document.getElementById('sc-wiz-history');
            if (hist) hist.scrollIntoView({ block: 'start' });
        }"""
    )
    expect(page.locator("#sc-wiz-history")).to_contain_text("Validé")
    expect(page.locator("#sc-wiz-history")).to_contain_text("Partiel")
    page.screenshot(path=str(out / "apres-wizard-history-1093x614-dark.png"))

    assert not errors and not blocked


def test_partial_outage_503_keeps_local_open_and_recovers_on_refresh(browser):
    """Row 2: Structured remote 503 on /collections keeps batches/pending visible, no #lock-screen, recovers on refresh."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    col_state = {"down": True, "calls": 0}
    replies = _base_replies(_status())
    replies["/api/shared-catalog/imports/batches"] = {
        "items": [
            {
                "batch_id": BATCH_A1,
                "file_name": "ok_batch.csv",
                "file_format": "csv",
                "source_code": "user_import_generic",
                "status": "committed",
                "counters": {"created": 4, "enriched": 0, "duplicates": 0, "errors": 0},
                "created_at": "2026-12-22T09:00:00Z",
            }
        ]
    }
    replies["/api/shared-catalog/operations/pending"] = {"items": []}

    def handle_cols(r):
        col_state["calls"] += 1
        if col_state["down"]:
            r.fulfill(
                status=503,
                json={"success": False, "error": "service_down", "message": "Service collectes en maintenance"},
            )
        else:
            r.fulfill(
                json={
                    "items": [
                        {
                            "job_id": JOB_COL_1,
                            "source_code": "osm_overpass",
                            "directory_kind": "companies",
                            "status": "completed",
                            "last_completed_page": 3,
                            "total_pages": 3,
                            "counters": {"created": 10, "enriched": 2, "errors": 0},
                            "created_at": "2026-12-22T11:00:00Z",
                        }
                    ]
                }
            )

    replies["/api/shared-catalog/collections"] = handle_cols
    errors, blocked = _setup_routes(page, replies)
    _open_shared(page)

    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-dialog")).to_be_visible()
    expect(page.locator("#lock-screen")).not_to_be_visible()
    expect(page.locator("#sc-activity-errors")).to_be_visible()
    expect(page.locator("#sc-activity-errors")).to_contain_text("Collectes")
    expect(page.locator("#sc-activity-errors")).to_contain_text("Service collectes en maintenance")
    expect(page.locator("#sc-activity-list .sc-activity-card", has_text="ok_batch.csv")).to_be_visible()
    expect(page.locator("#sc-activity-meta")).to_contain_text("Dernière actualisation réussie")

    # Recover on explicit Refresh (zero auto retry)
    assert col_state["calls"] == 1
    col_state["down"] = False
    page.click("#sc-activity-refresh")
    expect(page.locator("#sc-activity-errors")).to_be_hidden()
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_have_count(2)
    assert col_state["calls"] == 2
    assert not errors and not blocked


def test_malformed_success_is_not_empty_history(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _base_replies(_status())
    replies["/api/shared-catalog/imports/batches"] = {"items": None}
    replies["/api/shared-catalog/collections"] = {"items": [None]}
    replies["/api/shared-catalog/operations/pending"] = {"unexpected": True}
    errors, blocked = _setup_routes(page, replies)
    _open_shared(page)
    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-list")).to_contain_text("Impossible de charger l’activité")
    expect(page.locator("#sc-activity-meta")).to_contain_text("Aucune actualisation réussie")
    assert not errors and not blocked


def test_all_sources_down_shows_error_not_empty_history(browser):
    """If all 3 sources return structured remote 503, never display 'empty history' or lock local PC."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _base_replies(_status())
    down = lambda r: r.fulfill(
        status=503,
        json={"success": False, "error": "service_down", "message": "Serveur catalogue hors ligne"},
    )
    replies["/api/shared-catalog/imports/batches"] = down
    replies["/api/shared-catalog/collections"] = down
    replies["/api/shared-catalog/operations/pending"] = down
    errors, blocked = _setup_routes(page, replies)
    _open_shared(page)

    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-dialog")).to_be_visible()
    expect(page.locator("#lock-screen")).not_to_be_visible()
    expect(page.locator("#sc-activity-list")).to_contain_text("Impossible de charger l’activité")
    expect(page.locator("#sc-activity-list")).not_to_contain_text("Aucune activité enregistrée")
    expect(page.locator("#sc-activity-meta")).to_contain_text("Aucune actualisation réussie")
    assert not errors and not blocked


def test_team_switch_a_to_b_discards_stale_response_and_blocks_cancel_post(browser):
    """Row 3: Delayed Team A response and open cancel dialog invalidated cleanly on Team A → B switch."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    teams = [
        {"team_id": "team-a", "team_name": "Équipe Atlas", "role": "team_admin"},
        {"team_id": "team-b", "team_name": "Équipe Boréal", "role": "team_admin"},
    ]
    ctx = {"team": "team-a", "epoch": 1}
    held_routes = []
    cancel_posts = []

    replies = _base_replies(_status("team-a", "Équipe Atlas", 1, teams))
    replies["/api/shared-catalog/status"] = lambda r: r.fulfill(
        json=_status(ctx["team"], "Équipe Atlas" if ctx["team"] == "team-a" else "Équipe Boréal", ctx["epoch"], teams)
    )
    replies["/api/shared-catalog/team"] = lambda r: (
        ctx.__setitem__("team", r.request.post_data_json["team_id"]),
        ctx.__setitem__("epoch", ctx["epoch"] + 1),
        r.fulfill(json={"success": True, "context_epoch": ctx["epoch"]}),
    )

    def handle_batches(r):
        if ctx["team"] == "team-a" and len(held_routes) == 0:
            held_routes.append(r)
            return
        r.fulfill(
            json={
                "items": [
                    {
                        "batch_id": BATCH_B1,
                        "file_name": "equipe_b_secret.csv",
                        "file_format": "csv",
                        "source_code": "user_import_generic",
                        "status": "committed",
                        "counters": {"created": 1, "enriched": 0, "duplicates": 0, "errors": 0},
                        "created_at": "2026-12-22T12:00:00Z",
                    }
                ]
            }
        )

    replies["/api/shared-catalog/imports/batches"] = handle_batches
    replies["/api/shared-catalog/collections"] = {"items": []}
    replies["/api/shared-catalog/operations/pending"] = {"items": []}
    replies[f"/api/shared-catalog/imports/batches/{BATCH_A1}/cancel"] = lambda r: (
        cancel_posts.append(r.request.url),
        r.fulfill(json={"batch_id": BATCH_A1, "status": "cancelled"}),
    )

    errors, blocked = _setup_routes(page, replies)
    _open_shared(page)

    # Open Activity while Team A batches response is held
    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-dialog")).to_be_visible()
    page.wait_for_timeout(150)
    assert len(held_routes) == 1

    # Switch to Team B via DOM team selector
    page.evaluate(
        """() => {
            const dlg = document.getElementById('sc-activity-dialog');
            if (dlg && dlg.open) dlg.close();
            const sel = document.getElementById('sc-team-select');
            sel.value = 'team-b';
            sel.dispatchEvent(new Event('change', {bubbles: true}));
        }"""
    )
    expect(page.locator("#sc-team-select")).to_have_value("team-b")

    # Release stale Team A response now — must NOT pollute Team B
    held_routes[0].fulfill(
        json={
            "items": [
                {
                    "batch_id": BATCH_A1,
                    "file_name": "equipe_a_interdit.csv",
                    "file_format": "csv",
                    "source_code": "user_import_generic",
                    "status": "committed",
                    "counters": {"created": 99, "enriched": 0, "duplicates": 0, "errors": 0},
                    "created_at": "2026-12-22T12:00:00Z",
                }
            ]
        }
    )
    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-list")).to_contain_text("equipe_b_secret.csv")
    expect(page.locator("#sc-activity-list")).not_to_contain_text("equipe_a_interdit.csv")
    assert cancel_posts == []

    # Open cancel dialog for Team B, simulate external epoch switch, confirm must NOT send POST
    page.click("#sc-activity-list [data-act-cancel-batch='0']")
    expect(page.locator("#sc-cancel-batch-dialog")).to_be_visible()
    # Now mutate team on backend and refresh status while dialog stays open
    ctx["team"] = "team-a"
    ctx["epoch"] += 1
    page.evaluate("() => window.sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)
    expect(page.locator("#sc-cancel-batch-body")).to_contain_text("équipe active a changé")
    expect(page.locator("#sc-cancel-batch-confirm")).to_be_disabled()
    assert cancel_posts == []
    assert not errors and not blocked


def test_centralized_cancel_dialog_escape_double_click_403_502_and_confirm(browser, tmp_path):
    """Row 4: Escape writes nothing, double-click ≤ 1 POST, 403 error, 502 unknown + read-only reload, confirmed sync."""
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    mode = {"cancel": "hold_confirm", "batch_status": "committed", "posts": 0, "reloads": 0}
    held_cancel = []

    replies = _base_replies(_status())
    replies["/api/shared-catalog/imports/batches"] = lambda r: (
        mode.__setitem__("reloads", mode["reloads"] + 1),
        r.fulfill(
            json={
                "items": [
                    {
                        "batch_id": BATCH_A1,
                        "file_name": "lot_a_annuler.csv",
                        "file_format": "csv",
                        "source_code": "user_import_apollo",
                        "list_name": "Liste Nord",
                        "status": mode["batch_status"],
                        "counters": {"created": 7, "enriched": 2, "duplicates": 1, "errors": 0},
                        "created_at": "2026-12-22T15:00:00Z",
                    }
                ]
            }
        ),
    )
    replies["/api/shared-catalog/collections"] = {"items": []}
    replies["/api/shared-catalog/operations/pending"] = {"items": []}

    def handle_cancel(r):
        assert r.request.method == "POST"
        assert r.request.post_data_json == {"expected_team_id": "team-a"}
        mode["posts"] += 1
        if mode["cancel"] == "hold_confirm":
            held_cancel.append(r)
        elif mode["cancel"] == "wrong_batch":
            r.fulfill(json={"batch_id": BATCH_B1, "status": "cancelled"})
        elif mode["cancel"] == "403":
            r.fulfill(status=403, json={"success": False, "error": "forbidden", "message": "Admin requis"})
        elif mode["cancel"] == "502":
            r.fulfill(status=502, json={"success": False, "error": "bad_gateway", "message": "Connexion perdue"})

    replies[f"/api/shared-catalog/imports/batches/{BATCH_A1}/cancel"] = handle_cancel
    errors, blocked = _setup_routes(page, replies)
    _open_shared(page)

    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_have_count(1)

    # 1) Open cancel dialog and press Escape → 0 POST
    page.click("#sc-activity-list [data-act-cancel-batch='0']")
    expect(page.locator("#sc-cancel-batch-dialog")).to_be_visible()
    _assert_zero_text_halo(page, "#sc-cancel-batch-dialog")
    page.screenshot(path=str(out / "apres-cancel-dialog-1093x614-dark.png"))
    page.keyboard.press("Escape")
    expect(page.locator("#sc-cancel-batch-dialog")).not_to_be_visible()
    assert mode["posts"] == 0

    # 2) 403 denied
    mode["cancel"] = "403"
    page.click("#sc-activity-list [data-act-cancel-batch='0']")
    page.click("#sc-cancel-batch-confirm")
    expect(page.locator("#sc-cancel-batch-status")).to_contain_text("Droits insuffisants (403)")
    assert mode["posts"] == 1
    page.keyboard.press("Escape")

    # 3) 502 lost response → "Résultat inconnu", confirm disabled, no auto retry, read-only reload works
    mode["cancel"] = "502"
    reloads_before = mode["reloads"]
    page.click("#sc-activity-list [data-act-cancel-batch='0']")
    page.click("#sc-cancel-batch-confirm")
    expect(page.locator("#sc-cancel-batch-status")).to_contain_text("Résultat inconnu")
    expect(page.locator("#sc-cancel-batch-confirm")).to_be_disabled()
    expect(page.locator("#sc-cancel-batch-reload")).to_be_visible()
    assert mode["posts"] == 2
    assert mode["reloads"] == reloads_before
    # Now server actually cancelled it; click Reload batches (read-only)
    mode["batch_status"] = "cancelled"
    page.click("#sc-cancel-batch-reload")
    expect(page.locator("#sc-cancel-batch-status")).to_contain_text("confirmé après rechargement")
    assert mode["posts"] == 2
    assert mode["reloads"] > reloads_before
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("Annulé")
    page.keyboard.press("Escape")

    # 4) Reset batch active, test double-click during held POST → max 1 POST & Escape blocked
    mode["batch_status"] = "committed"
    mode["cancel"] = "wrong_batch"
    page.click("#sc-activity-refresh")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("Validé")
    page.click("#sc-activity-list [data-act-cancel-batch='0']")
    page.click("#sc-cancel-batch-confirm")
    expect(page.locator("#sc-cancel-batch-status")).to_contain_text("Résultat inconnu")
    expect(page.locator("#sc-cancel-batch-confirm")).to_be_disabled()
    page.keyboard.press("Escape")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("Validé")
    mode["cancel"] = "hold_confirm"
    posts_before = mode["posts"]
    page.click("#sc-activity-refresh")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("Validé")
    page.click("#sc-activity-list [data-act-cancel-batch='0']")
    page.click("#sc-cancel-batch-confirm")
    page.wait_for_timeout(100)
    # Escape must be blocked while POST is in flight
    page.keyboard.press("Escape")
    expect(page.locator("#sc-cancel-batch-dialog")).to_be_visible()
    expect(page.locator("#sc-cancel-batch-confirm")).to_be_disabled()
    assert mode["posts"] == posts_before + 1
    assert len(held_cancel) == 1
    mode["batch_status"] = "cancelled"
    held_cancel[0].fulfill(
        json={
            "batch_id": BATCH_A1,
            "status": "cancelled",
            "reverted_fields": 14,
            "preserved_later_edits": 3,
            "deactivated_private_records": 2,
        }
    )
    expect(page.locator("#sc-cancel-batch-status")).to_contain_text("14 champ(s) retiré(s)")
    expect(page.locator("#sc-cancel-batch-status")).to_contain_text("3 modification(s) ultérieure(s) préservée(s)")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("Annulé")
    assert not errors and not blocked


def test_preserves_search_filters_page_selection_focus_and_targeted_col_refresh(browser):
    """Row 5: Morocco search + selection + page 2 → Activity → targeted GET /collections/{id} → Escape restores all."""
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    collect_calls = []
    col_detail_calls = []
    col_detail_state = {"page": 1, "status": "running"}

    def make_items(pg):
        return [
            {
                "person_id": f"p-{pg}-{i}",
                "employment_id": f"e-{pg}-{i}",
                "full_name": f"Décideur {pg}-{i}",
                "title": "Responsable maintenance",
                "company_id": f"c-{pg}-{i}",
                "company_name": f"Atelier {pg}-{i}",
                "establishment_country": "MA",
                "establishment_city": "Tanger",
            }
            for i in range(1, 3)
        ]

    replies = _base_replies(_status())
    replies["/api/shared-catalog/search/decision-makers"] = lambda r: r.fulfill(
        json={
            "search_id": "s-ma",
            "total": 40,
            "page": r.request.post_data_json.get("page", 1),
            "page_size": 25,
            "has_more": r.request.post_data_json.get("page", 1) == 1,
            "items": make_items(r.request.post_data_json.get("page", 1)),
        }
    )
    replies["/api/shared-catalog/collections/run"] = lambda r: (
        collect_calls.append(r.request.post_data_json),
        r.fulfill(
            json={
                "search": {
                    "search_id": "s-ma",
                    "total": 40,
                    "page": r.request.post_data_json.get("page", 1),
                    "page_size": 25,
                    "has_more": True,
                    "items": make_items(1),
                },
                "collection": {"job_id": JOB_COL_2, "status": "completed"},
            }
        ),
    )
    replies["/api/shared-catalog/imports/batches"] = {"items": []}
    replies["/api/shared-catalog/operations/pending"] = {"items": []}
    replies["/api/shared-catalog/collections"] = {
        "items": [
            {
                "job_id": JOB_COL_1,
                "source_code": "osm_overpass",
                "directory_kind": "companies",
                "status": "running",
                "last_completed_page": 1,
                "total_pages": 4,
                "counters": {"created": 5, "enriched": 0, "errors": 0},
                "created_at": "2026-12-22T18:00:00Z",
            }
        ]
    }
    replies[f"/api/shared-catalog/collections/{JOB_COL_1}"] = lambda r: (
        col_detail_calls.append(r.request.url),
        r.fulfill(
            json={
                "job_id": JOB_COL_1,
                "source_code": "osm_overpass",
                "directory_kind": "companies",
                "status": col_detail_state["status"],
                "last_completed_page": col_detail_state["page"],
                "total_pages": 4,
                "counters": {"created": 18, "enriched": 2, "errors": 0},
                "created_at": "2026-12-22T18:00:00Z",
                "updated_at": "2026-12-22T18:05:00Z",
            }
        ),
    )

    errors, blocked = _setup_routes(page, replies)
    _open_shared(page)

    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 1")
    page.click("#sc-next-page")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")
    page.locator("#sc-results-area input[type='checkbox'][data-id='p-2-1']").check()
    expect(page.locator("#sc-sel-count")).to_contain_text("1 sélectionné")

    # Open Activity and refresh ONLY collection JOB_COL_1 read-only
    collect_count_before = len(collect_calls)
    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-dialog")).to_be_visible()
    col_detail_state["page"] = 4
    col_detail_state["status"] = "completed"
    page.click(f"[data-act-refresh-col='{JOB_COL_1}']")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("Terminée")
    expect(page.locator("#sc-activity-list .sc-activity-card")).to_contain_text("4 / 4")
    assert len(col_detail_calls) == 1
    assert len(collect_calls) == collect_count_before
    # Main search summary must NOT have been polluted with JOB_COL_1
    expect(page.locator("#sc-collection-summary")).not_to_contain_text("18")

    # Escape restores search page, selection, filter and focus on #sc-open-activity-btn
    page.keyboard.press("Escape")
    expect(page.locator("#sc-activity-dialog")).not_to_be_visible()
    expect(page.locator("#sc-f-country")).to_have_value("MA")
    expect(page.locator("#sc-page-info")).to_contain_text("Page 2")
    expect(page.locator("#sc-sel-count")).to_contain_text("1 sélectionné")
    expect(page.locator("#sc-open-activity-btn")).to_be_focused()
    assert not errors and not blocked


def test_edge_states_xss_arabic_long_name_themes_lang_and_viewports(browser, tmp_path):
    """Row 6: Empty team, server_absent, Arabic/long name, XSS escaped, AI-off, Standard/Premium, FR/EN, 4 viewports."""
    out = _capture_dir(tmp_path)

    # 1) Server absent: button disabled, local private base accessible
    page_off = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies_off = _base_replies({"enabled": False, "authenticated": False, "state_kind": "server_absent"})
    errors_off, blocked_off = _setup_routes(page_off, replies_off)
    page_off.goto(f"{ORIGIN}/#directory", wait_until="networkidle")
    expect(page_off.locator("#sc-open-activity-btn")).to_be_disabled()
    page_off.click("#scope-local")
    expect(page_off.locator("#private-space")).to_be_visible()
    assert not errors_off and not blocked_off
    page_off.close()

    # 2) Empty team
    page_empty = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies_empty = _base_replies(_status())
    replies_empty["/api/shared-catalog/imports/batches"] = {"items": []}
    replies_empty["/api/shared-catalog/collections"] = {"items": []}
    replies_empty["/api/shared-catalog/operations/pending"] = {"items": []}
    _setup_routes(page_empty, replies_empty)
    _open_shared(page_empty)
    page_empty.click("#sc-open-activity-btn")
    expect(page_empty.locator("#sc-activity-list")).to_contain_text("Aucune activité enregistrée")
    page_empty.close()

    # 3) XSS, Arabic, very long name, AI-off, FR/EN, Standard light & Premium dark, viewports & 200%
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    long_name = "import_très_long_" + ("atlas_" * 18) + "شركة_أطلس_العالمية.csv"
    xss_name = '<img src=x onerror="window.__xss=(window.__xss||0)+1">rapport.csv'
    replies = _base_replies(_status())
    replies["/api/shared-catalog/imports/batches"] = {
        "items": [
            {
                "batch_id": BATCH_A1,
                "file_name": xss_name,
                "file_format": "csv",
                "source_code": "user_import_generic",
                "list_name": long_name,
                "status": "committed",
                "counters": {"created": 1, "enriched": 0, "duplicates": 0, "errors": 0},
                "created_at": "2026-12-22T15:00:00Z",
            },
            {
                "batch_id": BATCH_A2,
                "file_name": long_name,
                "file_format": "xlsx",
                "source_code": "user_import_snov",
                "status": "partial",
                "counters": {"created": 2, "enriched": 1, "duplicates": 0, "errors": 1},
                "created_at": "2026-12-21T15:00:00Z",
            },
        ]
    }
    replies["/api/shared-catalog/collections"] = {"items": []}
    replies["/api/shared-catalog/operations/pending"] = {"items": []}
    errors, blocked = _setup_routes(page, replies)
    _open_shared(page, "light")
    page.evaluate("() => { window.__xss = 0; document.documentElement.setAttribute('data-ai', 'off'); }")

    page.click("#sc-open-activity-btn")
    expect(page.locator("#sc-activity-dialog")).to_be_visible()
    assert page.evaluate("() => window.__xss") == 0
    assert page.locator("#sc-activity-dialog img").count() == 0
    expect(page.locator("#sc-activity-list")).to_contain_text("<img src=x")
    expect(page.locator("#sc-activity-list")).to_contain_text("شركة_أطلس_العالمية")

    # Standard light at 1366x768
    _assert_zero_text_halo(page, "#sc-activity-dialog")
    _assert_no_horizontal_overflow(page, "#sc-activity-dialog")
    page.screenshot(path=str(out / "apres-activity-1366x768-light.png"))

    # English toggle while open
    page.evaluate("() => { if (window.sellbirdI18n && window.sellbirdI18n.setLang) window.sellbirdI18n.setLang('en'); }")
    expect(page.locator("#sc-activity-title")).to_contain_text("Team activity")
    expect(page.locator("#sc-activity-list")).to_contain_text("Committed")
    expect(page.locator("#sc-activity-list")).to_contain_text("Partial")
    page.screenshot(path=str(out / "apres-activity-1366x768-en-light.png"))

    # Switch back to FR + Premium dark + 768x512
    page.evaluate(
        """() => {
            if (window.sellbirdI18n && window.sellbirdI18n.setLang) window.sellbirdI18n.setLang('fr');
            if (typeof setTheme === 'function') setTheme('dark');
        }"""
    )
    page.set_viewport_size({"width": 768, "height": 512})
    _assert_zero_text_halo(page, "#sc-activity-dialog")
    _assert_no_horizontal_overflow(page, "#sc-activity-dialog")
    page.screenshot(path=str(out / "apres-activity-768x512-dark.png"))

    # 200% text scale at 1093x614
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
    _assert_no_horizontal_overflow(page, "#sc-activity-dialog")
    page.screenshot(path=str(out / "apres-activity-1093x614-200pct-dark.png"))

    assert not errors and not blocked
