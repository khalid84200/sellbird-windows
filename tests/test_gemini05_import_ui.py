"""Playwright UI verification for Gemini Mission 05 (#import-choice & #sc-import-wizard).

Local parsing runs through the REAL `sellbird.import_parser` module; remote catalog HTTP routes
(`/api/shared-catalog/*`) are explicitly simulated in memory with fictional data only and zero
external network requests.
"""

import base64
import os
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from sellbird.import_parser import TARGET_FIELDS, build_xlsx_bytes, parse_import_file
from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def _capture_dir(tmp_path: Path) -> Path:
    root = os.environ.get("LODEGE_QA_CAPTURE_DIR")
    target = Path(root) / "apres" if root else tmp_path / "apres"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _real_parse_route(route):
    body = route.request.post_data_json
    raw = base64.b64decode(body["content_base64"])
    parsed = parse_import_file(
        file_name=body["file_name"],
        raw_bytes=raw,
        sheet_name=body.get("sheet_name"),
        delimiter=body.get("delimiter"),
        header_row=body.get("header_row"),
    )
    route.fulfill(
        json={
            "file_name": parsed.file_name,
            "file_format": parsed.file_format,
            "sheets": parsed.sheets,
            "selected_sheet": parsed.selected_sheet,
            "delimiter": parsed.delimiter,
            "header_row": parsed.header_row,
            "headers": parsed.headers,
            "raw_preview_rows": parsed.raw_preview_rows,
            "sample_records": parsed.sample_records,
            "total_data_rows": parsed.total_data_rows,
            "detected_preset": parsed.detected_preset,
            "recommended_source_code": parsed.recommended_source_code,
            "suggested_mapping": parsed.suggested_mapping,
            "target_fields": [{"key": k, "label": lbl, "scope": sc} for k, lbl, sc in TARGET_FIELDS],
        }
    )


def _assert_footer_visible_in_dialog(page):
    geom = page.evaluate(
        """() => {
            const dlg = document.getElementById('sc-import-wizard').getBoundingClientRect();
            const btn = document.getElementById('sc-wiz-next').getBoundingClientRect();
            return {
                dlgBottom: dlg.bottom, dlgRight: dlg.right, dlgTop: dlg.top,
                btnBottom: btn.bottom, btnRight: btn.right, btnTop: btn.top, btnLeft: btn.left,
                btnH: btn.height, btnW: btn.width
            };
        }"""
    )
    assert geom["btnH"] > 0 and geom["btnW"] > 0
    assert geom["btnTop"] >= geom["dlgTop"] - 1
    assert geom["btnBottom"] <= geom["dlgBottom"] + 2
    assert geom["btnRight"] <= geom["dlgRight"] + 2


def test_import_choice_offline_keeps_private_base_accessible_and_focus_returns(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    replies = _base_replies({"enabled": False, "authenticated": False, "state_kind": "server_absent"})
    errors, blocked = _setup_routes(page, replies)
    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)

    trigger = page.locator("#sc-import-options")
    trigger.focus()
    trigger.press("Enter")
    expect(page.locator("#import-choice")).to_be_visible()
    expect(page.locator("#import-local, #import-local-hint")).to_have_count(0)
    expect(page.locator("#import-choice")).to_contain_text("base commune Lodége")
    expect(page.locator("#import-team")).to_be_disabled()
    expect(page.locator("#import-team-hint")).to_contain_text("connexion")
    expect(page.locator("#import-connect")).to_contain_text("Configurer le serveur")

    page.keyboard.press("Escape")
    expect(page.locator("#import-choice")).to_be_hidden()
    expect(trigger).to_be_focused()
    page.locator("#sc-open-import-btn").click()
    expect(page.locator("#import-choice")).to_be_visible()
    expect(page.locator("#dir-uploader")).to_be_hidden()
    expect(page.locator("#import-team")).to_be_disabled()
    assert not errors and not blocked
    page.close()


def test_wizard_full_flow_xss_repeated_headers_row_exclusion_null_counters_and_captures(browser, tmp_path):
    out = _capture_dir(tmp_path)
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    preview_payloads = []
    commit_payloads = []

    xss_csv = (
        "Entreprise;Email;Email;Pays siège;Ville de travail;Standard entreprise;Téléphone direct;Notes privées\n"
        "Atlas <img src=x onerror=window.__xss=1> Industrie;contact@atlas.test;alt@atlas.test;FR;Casablanca;+212522112233;+212611223344;<b>Note privée</b>\n"
        "شركة أطلس;salma@atlas.test;;MA;Tanger;+212539001122;+212699887766;Confidentiel équipe\n"
        "À Exclure SARL;skip@atlas.test;;BE;Bruxelles;+3220001122;+32470001122;Ne pas importer\n"
    ).encode("utf-8")

    def handle_preview(route):
        body = route.request.post_data_json
        preview_payloads.append(body)
        rows = body.get("rows") or []
        route.fulfill(
            json={
                "preview_hash": f"h-{len(preview_payloads)}",
                "total_rows": len(rows),
                "new_rows": len(rows),
                "duplicate_rows": 0,
                "error_count": None,  # Absent counter must render "—", NOT fake "0"
                "country_breakdown": {"FR": 1, "MA": 1},
                "shared_preview": [
                    {
                        "row_number": r.get("row_number", 2),
                        "status": "nouveau",
                        "fields": {
                            "company_name": r.get("company_name", ""),
                            "hq_country": r.get("hq_country", ""),
                            "work_city": r.get("work_city", ""),
                            "company_phone": r.get("company_phone", ""),
                        },
                    }
                    for r in rows
                ],
                "private_preview": [
                    {
                        "row_number": r.get("row_number", 2),
                        "fields": {"phone": r.get("phone", ""), "notes": r.get("notes", "")},
                    }
                    for r in rows
                ],
                "exclusions": [],
            }
        )

    def handle_commit(route):
        body = route.request.post_data_json
        commit_payloads.append(body)
        route.fulfill(
            json={
                "batch_id": "b-g05-1",
                "counters": {
                    "created": len(body.get("rows") or []),
                    "enriched": 0,
                    "confirmed": None,  # Must show "—"
                    "duplicates": 0,
                    "conflicts": 0,
                    "errors": 0,
                },
                "error_rows": [],
            }
        )

    replies = _base_replies(
        {
            "enabled": True,
            "authenticated": True,
            "context_epoch": 1,
            "session": {
                "email": "user@exemple.test",
                "active_team_id": "team-a",
                "active_team_role": "team_admin",
                "teams": [{"team_id": "team-a", "team_name": "Équipe Atlas", "role": "team_admin"}],
            },
        }
    )
    replies["/api/shared-catalog/lists"] = {"items": [{"id": "l1", "name": "Prospection MA T2", "item_count": 3}]}
    replies["/api/shared-catalog/imports/templates"] = {"items": []}
    replies["/api/shared-catalog/imports/batches"] = {"items": []}
    replies["/api/shared-catalog/imports/parse"] = _real_parse_route
    replies["/api/shared-catalog/imports/preview"] = handle_preview
    replies["/api/shared-catalog/imports/commit"] = handle_commit
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("setTheme('dark'); sellbirdI18n.setLang('fr'); sellbirdProspection.refreshStatus();")
    page.wait_for_timeout(150)

    page.locator("#sc-import-options").click()
    expect(page.locator("#import-choice")).to_be_visible()
    expect(page.locator("#import-team")).to_contain_text("Équipe Atlas")
    expect(page.locator("#import-team-hint")).to_contain_text("2 → 3")
    page.screenshot(path=str(out / "apres-import-choice-1093x614-dark.png"))

    page.locator("#import-team").click()
    expect(page.locator("#sc-import-wizard")).to_be_visible()
    expect(page.locator("#sc-wiz-team-bar")).to_contain_text("Équipe Atlas")

    page.locator("#sc-wiz-file").set_input_files(
        {"name": "fictional-team.csv", "mimeType": "text/csv", "buffer": xss_csv}
    )
    expect(page.locator("#sc-wiz-raw-preview")).to_contain_text("شركة أطلس")
    assert page.evaluate("window.__xss || 0") == 0
    page.screenshot(path=str(out / "apres-wizard-step1-1093x614-dark.png"))

    # Step 2: repeated header "Email" blocks until confirmed or reassigned
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-step-2")).to_be_visible()
    expect(page.locator("#sc-wiz-mapping-alerts")).to_contain_text("En-tête répété")
    expect(page.locator("#sc-wiz-next")).to_be_disabled()
    page.screenshot(path=str(out / "apres-wizard-step2-1093x614-dark.png"))

    # Light mode + duplicate target conflict check
    page.evaluate("setTheme('light')")
    page.locator("#sc-map-2").select_option("email")
    expect(page.locator("#sc-wiz-mapping-alerts")).to_contain_text("Plusieurs colonnes")
    expect(page.locator("#sc-map-2")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#sc-wiz-next")).to_be_disabled()
    page.screenshot(path=str(out / "apres-wizard-step2-conflicts-1093x614-light.png"))

    # Resolve conflict by setting Email (2) back to ignore
    page.locator("#sc-map-2").select_option("ignore")
    expect(page.locator("#sc-wiz-next")).to_be_enabled()

    # Dynamic FR -> EN switch preserves file & mapping
    page.evaluate("sellbirdI18n.setLang('en')")
    expect(page.locator("#sc-wiz-team-bar")).to_contain_text("Target team")
    expect(page.locator("#sc-wiz-mapping-body")).to_contain_text("Shared catalog")
    expect(page.locator("#sc-wiz-mapping-body")).to_contain_text("Team private")
    page.screenshot(path=str(out / "apres-wizard-step2-en-light.png"))
    page.evaluate("sellbirdI18n.setLang('fr'); setTheme('dark')")

    # Multi-viewport & 200% zoom reachability for #sc-wiz-next
    page.set_viewport_size({"width": 768, "height": 512})
    page.wait_for_timeout(100)
    _assert_footer_visible_in_dialog(page)
    page.screenshot(path=str(out / "apres-wizard-step2-768x512-dark.png"))

    page.set_viewport_size({"width": 1366, "height": 768})
    page.wait_for_timeout(80)
    _assert_footer_visible_in_dialog(page)

    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("document.documentElement.style.fontSize = '200%'")
    page.wait_for_timeout(120)
    _assert_footer_visible_in_dialog(page)
    page.screenshot(path=str(out / "apres-wizard-step2-1093x614-200pct.png"))
    page.evaluate("document.documentElement.style.fontSize = ''")
    page.wait_for_timeout(100)

    # Exclude row 4 locally BEFORE remote preview
    page.locator('input[data-keep-row="4"]').uncheck()
    expect(page.locator("#sc-wiz-row-review")).to_contain_text("2 / 3")

    # Advance to Step 3: remote preview receives ONLY kept rows [2, 3]
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-step-3")).to_be_visible()
    assert len(preview_payloads) == 1
    assert [r["row_number"] for r in preview_payloads[0]["rows"]] == [2, 3]
    assert page.evaluate("window.__xss || 0") == 0
    expect(page.locator("#sc-wiz-shared-preview")).to_contain_text("Standard entreprise")
    expect(page.locator("#sc-wiz-shared-preview")).not_to_contain_text("Confidentiel équipe")
    expect(page.locator("#sc-wiz-private-preview")).to_contain_text("Téléphone direct (privé)")
    page.screenshot(path=str(out / "apres-wizard-step3-1093x614-dark.png"))

    # Step 4 -> Step 5: verify absent counter shows "—" and NOT "0"
    page.locator("#sc-wiz-next").click()
    page.locator('[name="sc-wiz-strategy"][value="skip_duplicates"]').check()
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-step-5")).to_be_visible()
    assert page.locator("#sc-wiz-country-summary .sc-kpi").nth(3).locator("strong").text_content() == "—"
    page.screenshot(path=str(out / "apres-wizard-step5-1093x614-dark.png"))

    # Confirm & Step 6
    page.locator("#sc-wiz-confirm-chk").check()
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-step-6")).to_be_visible()
    assert [r["row_number"] for r in commit_payloads[0]["rows"]] == [2, 3]
    assert page.locator("#sc-wiz-final-summary .sc-kpi").nth(2).locator("strong").text_content() == "—"
    page.screenshot(path=str(out / "apres-wizard-step6-1093x614-dark.png"))

    assert not errors and not blocked
    page.close()


def test_two_team_isolation_and_mid_flight_team_switch_blocks_commit(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    active = {"id": "team-a", "name": "Équipe A", "epoch": 1}

    def handle_status(route):
        route.fulfill(
            json={
                "enabled": True,
                "authenticated": True,
                "context_epoch": active["epoch"],
                "session": {
                    "email": "u@test.ma",
                    "active_team_id": active["id"],
                    "active_team_role": "member",
                    "teams": [{"team_id": active["id"], "team_name": active["name"], "role": "member"}],
                },
            }
        )

    def handle_lists(route):
        items = (
            [{"id": "la", "name": "Liste Secrète A", "item_count": 1}]
            if active["id"] == "team-a"
            else [{"id": "lb", "name": "Liste Secrète B", "item_count": 1}]
        )
        route.fulfill(json={"items": items})

    def handle_preview(route):
        route.fulfill(
            json={
                "preview_hash": f"h-{active['id']}",
                "total_rows": 1,
                "new_rows": 1,
                "duplicate_rows": 0,
                "error_count": 0,
                "country_breakdown": {"MA": 1},
                "shared_preview": [{"row_number": 2, "status": "nouveau", "fields": {"company_name": "Alpha"}}],
                "private_preview": [],
                "exclusions": [],
            }
        )

    replies = _base_replies()
    replies["/api/shared-catalog/status"] = handle_status
    replies["/api/shared-catalog/lists"] = handle_lists
    replies["/api/shared-catalog/imports/templates"] = {"items": []}
    replies["/api/shared-catalog/imports/batches"] = {"items": []}
    replies["/api/shared-catalog/imports/parse"] = _real_parse_route
    replies["/api/shared-catalog/imports/preview"] = handle_preview
    errors, blocked = _setup_routes(page, replies)

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)

    page.locator("#sc-import-options").click()
    page.locator("#import-team").click()
    page.locator("#sc-wiz-file").set_input_files(
        {"name": "a.csv", "mimeType": "text/csv", "buffer": b"Entreprise;Email\nAlpha;a@alpha.test\n"}
    )
    expect(page.locator("#sc-wiz-raw-preview")).to_contain_text("Alpha")
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-pre-list-select")).to_contain_text("Liste Secrète A")
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-step-3")).to_be_visible()

    # Team switches externally from A -> B while wizard is open
    active["id"] = "team-b"
    active["name"] = "Équipe B"
    active["epoch"] = 2
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(180)

    expect(page.locator("#sc-wiz-team-bar")).to_contain_text("session ou l’équipe a changé")
    expect(page.locator("#sc-wiz-next")).to_be_disabled()
    expect(page.locator("#sc-wiz-pre-list-select")).not_to_contain_text("Liste Secrète B")
    expect(page.locator("#sc-wiz-list-select")).not_to_contain_text("Liste Secrète A")
    assert not errors and not blocked
    page.close()


def test_network_drop_preserves_idempotency_key_and_xlsx_row_limit_is_honest(browser):
    page = browser.new_page(viewport={"width": 1093, "height": 614}, locale="fr-FR")
    commit_keys = []

    def handle_commit(route):
        body = route.request.post_data_json
        commit_keys.append(body.get("idempotency_key"))
        if len(commit_keys) == 1:
            route.fulfill(status=503, json={"message": "Réseau temporairement indisponible"})
            return
        time.sleep(0.1)
        route.fulfill(
            json={
                "batch_id": "b-retry-1",
                "counters": {"created": 1, "enriched": 0, "confirmed": 0, "duplicates": 0, "conflicts": 0, "errors": 0},
                "error_rows": [],
            }
        )

    replies = _base_replies(
        {
            "enabled": True,
            "authenticated": True,
            "context_epoch": 1,
            "session": {
                "email": "u@test.ma",
                "active_team_id": "t1",
                "active_team_role": "team_admin",
                "teams": [{"team_id": "t1", "team_name": "Équipe Retry", "role": "team_admin"}],
            },
        }
    )
    replies["/api/shared-catalog/lists"] = {"items": []}
    replies["/api/shared-catalog/imports/templates"] = {"items": []}
    replies["/api/shared-catalog/imports/batches"] = {"items": []}
    replies["/api/shared-catalog/imports/parse"] = _real_parse_route
    replies["/api/shared-catalog/imports/preview"] = {
        "preview_hash": "h-retry",
        "total_rows": 10,
        "new_rows": 10,
        "duplicate_rows": 0,
        "error_count": 0,
        "country_breakdown": {"MA": 10},
        "shared_preview": [{"row_number": 2, "status": "nouveau", "fields": {"company_name": "Atlas 1"}}],
        "private_preview": [],
        "exclusions": [],
    }
    replies["/api/shared-catalog/imports/commit"] = handle_commit
    errors, blocked = _setup_routes(page, replies)

    # XLSX with 10 data rows -> honest local selection limit notice
    xlsx_rows = [["Entreprise", "Email"]] + [[f"Atlas {i}", f"a{i}@atlas.test"] for i in range(1, 11)]
    xlsx_bytes = build_xlsx_bytes({"Contacts": xlsx_rows})

    page.goto(f"{ORIGIN}/#directory")
    page.locator("#directory.active").wait_for()
    page.evaluate("sellbirdProspection.refreshStatus()")
    page.wait_for_timeout(150)

    page.locator("#sc-import-options").click()
    page.locator("#import-team").click()
    page.locator("#sc-wiz-file").set_input_files(
        {
            "name": "dix.xlsx",
            "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "buffer": xlsx_bytes,
        }
    )
    expect(page.locator("#sc-wiz-raw-preview")).to_contain_text("10")
    page.locator("#sc-wiz-next").click()
    expect(page.locator("#sc-wiz-row-review")).to_contain_text("Limite du contrat local Excel")

    # Go to Step 5 and confirm -> 503 network drop
    page.locator("#sc-wiz-next").click()
    page.locator("#sc-wiz-next").click()
    page.locator("#sc-wiz-next").click()
    page.locator("#sc-wiz-confirm-chk").check()
    page.locator("#sc-wiz-next").click()

    expect(page.locator("#sc-wiz-retry-notice")).to_be_visible()
    expect(page.locator("#sc-wiz-retry-notice")).to_contain_text("rien n’est annoncé comme annulé")
    expect(page.locator("#sc-wiz-next")).to_contain_text("Reprendre la confirmation (même clé)")

    # Retry + double-click guard sends the EXACT SAME idempotency_key once
    page.evaluate("document.getElementById('sc-wiz-next').click(); document.getElementById('sc-wiz-next').click();")
    expect(page.locator("#sc-wiz-step-6")).to_be_visible()
    assert len(commit_keys) == 2
    assert commit_keys[0] and commit_keys[0] == commit_keys[1]
    assert not errors and not blocked
    page.close()
