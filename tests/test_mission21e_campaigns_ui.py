"""Mission 21E — Accessible Campaigns Workbench, editable templates, A/B subject, stats, pause vs cancel & visuals."""

from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def _capture(page, name: str) -> None:
    d = os.getenv("LODEGE_QA_CAPTURE_DIR")
    if not d:
        return
    out = Path(d)
    out.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=out / f"{name}.png", animations="disabled")


def test_21e_campaigns_templates_ab_stats_lifecycle_and_visual_matrix(browser):
    templates = [
        {"id": "tpl-commercial-intro", "name": "Prise de contact courte", "objective": "commercial", "subject": "Échange au sujet de {{company}}", "body": "Bonjour {{first_name}},\n\nÉchange rapide au sujet de {{company}} ?", "builtin": True, "modified": False, "updated_at": ""},
        {"id": "tpl-application-intro", "name": "Candidature spontanée directe", "objective": "application", "subject": "Candidature spontanée : {{company}}", "body": "Bonjour {{first_name}},\n\nJe vous adresse ma candidature spontanée chez {{company}}.", "builtin": True, "modified": False, "updated_at": ""},
    ]
    draft = {
        "campaign_id": "camp-wb-ui21e",
        "name": "Campagne Recette 21E",
        "status": "draft",
        "display_state": "draft",
        "outbox_counts": {"pending_review": 0, "scheduled": 0, "queued": 0, "sending": 0, "sent": 0, "failed": 0, "cancelled": 0, "rejected": 0, "total": 0},
        "step_stats": {"steps": [{"step": 1, "delay_days": 0, "subject": "Initial {{company}}", "total": 0, "pending_review": 0, "scheduled": 0, "queued": 0, "sending": 0, "sent": 0, "failed": 0, "cancelled": 0, "rejected": 0, "unique_recipients_sent": 0, "replied": 0, "opted_out": 0, "bounced": 0, "reply_rate_pct": None}], "no_open_tracking": True},
        "objective": "commercial",
        "source_origin": "shared_catalog_trial",
        "requires_explicit_confirmation": True,
        "sender_mailbox_id": "main",
        "schedule_mode": "immediate",
        "scheduled_local": "",
        "scheduled_timezone": "Africa/Casablanca",
        "follow_ups_enabled": False,
        "ab_test_enabled": False,
        "subject_b": "",
        "sequence": [{"step": 1, "delay_days": 0, "subject": "Initial {{company}}", "body": "Bonjour {{first_name}}, texte initial pour {{company}}."}],
        "draft_revision": 1,
        "confirmation_hash": "hash-21e-1",
        "confirmed_at": None,
        "paused_at": None,
        "paused_reason": "",
        "cancelled_at": None,
        "cancelled_reason": "",
        "eligibility": {
            "selected_count": 2,
            "eligible_count": 2,
            "excluded_count": 0,
            "eligible": [
                {"ref": "r1", "full_name": "Nadia Benali", "first_name": "Nadia", "title": "DRH", "company": "Alpha", "email": "nadia@alpha.example.test", "email_status": "verified"},
                {"ref": "r2", "full_name": "Karim Mansouri", "first_name": "Karim", "title": "Maint", "company": "Beta", "email": "karim@beta.example.test", "email_status": "verified"},
            ],
            "excluded": [],
        },
        "capabilities": {
            "email_enabled": True,
            "provider": "smtp",
            "is_native": True,
            "sending_paused": False,
            "sending_paused_reason": "",
            "sending_mode": "autopilot",
            "require_approval": False,
            "can_send_now": True,
            "blockers": [],
            "available_mailboxes": [{"id": "main", "label": "expediteur@example.test", "address": "expediteur@example.test", "provider": "smtp", "paused": False, "is_main": True}],
            "daily_cap": 50,
            "sent_today": 0,
            "remaining_today": 50,
            "follow_ups_supported": True,
            "max_follow_ups": 3,
            "default_timezone": "Africa/Casablanca",
            "pc_must_stay_active": True,
            "footer": "10 Rue Test, Casablanca",
            "ai_available": False,
        },
    }

    def tpl_handler(route):
        req = route.request
        method = req.method
        if method == "GET":
            route.fulfill(json={"templates": templates})
            return
        if method == "POST":
            body = req.post_data_json or {}
            tid = body.get("id") or f"tpl-custom-{len(templates) + 1}"
            existing = next((t for t in templates if t["id"] == tid), None)
            item = {
                "id": tid,
                "name": body.get("name", ""),
                "objective": body.get("objective", "commercial"),
                "subject": body.get("subject", ""),
                "body": body.get("body", ""),
                "builtin": bool(existing and existing["builtin"]),
                "modified": bool(existing and existing["builtin"]),
                "updated_at": "2027-01-02T12:00:00Z",
            }
            if existing:
                templates[templates.index(existing)] = item
            else:
                templates.append(item)
            route.fulfill(json={"success": True, "template": item})
            return
        if method == "DELETE":
            tid = req.url.rsplit("/", 1)[-1].split("?", 1)[0]
            templates[:] = [t for t in templates if t["id"] != tid]
            route.fulfill(json={"success": True, "deleted": True, "id": tid})

    def cw_handler(route):
        req = route.request
        url = req.url.split("?", 1)[0]
        method = req.method
        body = req.post_data_json or {} if method in ("POST", "PATCH") else {}
        if url.endswith("/workbench"):
            if method == "PATCH":
                if "name" in body:
                    draft["name"] = body["name"]
                if "objective" in body:
                    draft["objective"] = body["objective"]
                if "sequence" in body:
                    draft["sequence"] = body["sequence"]
                if "ab_test_enabled" in body:
                    draft["ab_test_enabled"] = bool(body["ab_test_enabled"])
                if "subject_b" in body:
                    draft["subject_b"] = body["subject_b"]
                draft["draft_revision"] += 1
            route.fulfill(json=draft)
            return
        if url.endswith("/preview"):
            idx = int(body.get("index", 0))
            rec = draft["eligibility"]["eligible"][idx]
            variant = "A" if idx == 0 else "B"
            subj = draft["subject_b"] if (draft["ab_test_enabled"] and draft["subject_b"] and variant == "B") else draft["sequence"][0]["subject"]
            subj = subj.replace("{{company}}", rec["company"])
            step = {"step": 1, "delay_days": 0, "subject": subj, "body": draft["sequence"][0]["body"].replace("{{first_name}}", rec["first_name"]).replace("{{company}}", rec["company"]), "footer": "10 Rue Test, Casablanca", "leftover_tags": [], "gate_warnings": []}
            if draft["ab_test_enabled"] and draft["subject_b"]:
                step["ab_variant"] = variant
            route.fulfill(json={"recipient": rec, "steps": [step]})
            return
        if url.endswith("/confirm"):
            draft["status"] = "active"
            draft["display_state"] = "queued"
            draft["confirmed_at"] = "2027-01-02T12:00:00Z"
            draft["outbox_counts"] = {"pending_review": 0, "scheduled": 0, "queued": 1, "sending": 0, "sent": 1, "failed": 0, "cancelled": 0, "rejected": 0, "total": 2}
            draft["step_stats"] = {
                "steps": [
                    {"step": 1, "delay_days": 0, "subject": draft["sequence"][0]["subject"], "total": 2, "pending_review": 0, "scheduled": 0, "queued": 1, "sending": 0, "sent": 1, "failed": 0, "cancelled": 0, "rejected": 0, "unique_recipients_sent": 1, "replied": 1, "opted_out": 0, "bounced": 0, "reply_rate_pct": 100.0},
                    {"step": 2, "delay_days": 3, "subject": "Relance", "total": 2, "pending_review": 0, "scheduled": 2, "queued": 0, "sending": 0, "sent": 0, "failed": 0, "cancelled": 0, "rejected": 0, "unique_recipients_sent": 0, "replied": 0, "opted_out": 0, "bounced": 0, "reply_rate_pct": None},
                ],
                "no_open_tracking": True,
                "ab_test": {
                    "enabled": True,
                    "sample_size": 2,
                    "sample_warning": "Échantillon réduit (2 destinataires < 20) : écart purement indicatif.",
                    "variants": {
                        "A": {"variant": "A", "subject": draft["sequence"][0]["subject"], "unique_recipients_sent": 1, "replied": 1, "opted_out": 0, "bounced": 0, "reply_rate_pct": 100.0},
                        "B": {"variant": "B", "subject": draft["subject_b"], "unique_recipients_sent": 0, "replied": 0, "opted_out": 0, "bounced": 0, "reply_rate_pct": None},
                    },
                },
            }
            route.fulfill(json={"success": True, "campaign_id": draft["campaign_id"], "staged_messages": 2, "display_state": "queued"})
            return
        if url.endswith("/pause"):
            draft["status"] = "paused"
            draft["display_state"] = "paused"
            draft["paused_at"] = "2027-01-02T12:01:00Z"
            route.fulfill(json=draft)
            return
        if url.endswith("/resume"):
            draft["status"] = "active"
            draft["display_state"] = "queued"
            draft["paused_at"] = None
            route.fulfill(json=draft)
            return
        if url.endswith("/cancel"):
            draft["status"] = "cancelled"
            draft["display_state"] = "cancelled"
            draft["cancelled_at"] = "2027-01-02T12:02:00Z"
            draft["outbox_counts"]["cancelled"] = 3
            draft["outbox_counts"]["queued"] = 0
            draft["outbox_counts"]["scheduled"] = 0
            draft["step_stats"]["steps"][0]["queued"] = 0
            draft["step_stats"]["steps"][0]["cancelled"] = 1
            draft["step_stats"]["steps"][1]["scheduled"] = 0
            draft["step_stats"]["steps"][1]["cancelled"] = 2
            route.fulfill(json={**draft, "success": True, "cancelled_outbox_count": 3})
            return
        route.fulfill(json=draft)

    replies = _base_replies({"enabled": True, "authenticated": False, "state_kind": "unauthenticated", "trial_remaining": 0, "trial_limit": 20})
    replies["/api/today"] = {"items": [], "paused": "", "stats": {"prospects": 2, "outbox_pending": 0, "outbox_approved": 0, "needs_human": 0}}
    replies["/api/setup-status"] = {"ai_enabled": False, "checks": []}
    replies["/api/sellbird/status"] = {"running": False, "ai_enabled": False}
    replies["/api/agent/report"] = {"day": {}, "log": [], "engine_running": False}
    replies["/api/pipeline"] = {"sequence_length": 3}
    replies["/api/campaigns"] = [
        {"id": draft["campaign_id"], "name": draft["name"], "status": "draft", "display_state": "draft", "is_workbench_draft": True, "workbench_recipient_count": 2, "sequence": draft["sequence"], "prospect_ids": [], "recipients": [], "created_at": "2027-01-02T11:00:00Z", "outbox_counts": {}, "step_stats": {"steps": [], "no_open_tracking": True}}
    ]

    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors, external = _setup_routes(page, replies)
    page.route("**/api/campaign-templates*", tpl_handler)
    page.route("**/api/campaigns/camp-wb-ui21e/*", cw_handler)

    page.goto(ORIGIN + "/#campaigns")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.evaluate("setTheme('light')")

    page.locator('.navitem[data-place="campaigns"]').click()
    expect(page.locator("#campaigns-toolbar")).to_be_visible()

    # Open editable templates modal & create a custom template
    page.click("#campaigns-templates-btn")
    expect(page.locator("#cw-templates-dialog")).to_be_visible()
    page.click("#cw-tpl-new")
    page.fill("#cw-tpl-name", "Relance industrielle QA")
    page.select_option("#cw-tpl-objective", "application")
    page.fill("#cw-tpl-subject", "Candidature rapide : {{company}}")
    page.fill("#cw-tpl-body", "Bonjour {{first_name}},\n\nSuite à mes recherches sur {{company}}.")
    page.click("#cw-tpl-save")
    expect(page.locator("#cw-tpl-feedback")).to_contain_text("Modèle enregistré")
    _capture(page, "campagnes_modeles_dialog_fr_1366_standard")
    page.keyboard.press("Escape")
    expect(page.locator("#cw-templates-dialog")).to_be_hidden()

    # Open draft workbench
    page.evaluate("window.sellbirdCampaignWorkbench.openDraft('camp-wb-ui21e')")
    expect(page.locator("#cw-container")).to_be_visible()
    expect(page.locator("#campaigns-toolbar")).to_be_hidden()
    expect(page.locator(".cw-stage-bar")).to_contain_text("1. Préparation (brouillon)")
    expect(page.locator(".cw-stage-bar")).to_contain_text("2. Confirmation explicite")
    expect(page.locator(".cw-stage-bar")).to_contain_text("3. Mode d’approbation")

    # Apply template & enable A/B subject test
    page.select_option("#cw-objective", "application")
    page.wait_for_timeout(450)
    page.select_option("#cw-template-select", "tpl-application-intro")
    page.click("#cw-template-apply")
    expect(page.locator("#cw-subject")).to_have_value("Candidature spontanée : {{company}}")

    page.check("#cw-ab-toggle")
    page.fill("#cw-subject-b", "Question rapide chez {{company}}")
    page.wait_for_timeout(500)
    expect(page.locator("#cw-preview-box")).to_contain_text("Variante A")
    page.click("#cw-pv-next")
    expect(page.locator("#cw-preview-box")).to_contain_text("Variante B")

    # Free-only check
    txt = page.locator("body").inner_text().lower()
    for banned in ("abonnement", "offre payante", "passer pro", "upgrade", "billing"):
        assert banned not in txt

    _capture(page, "campagnes_workbench_21e_fr_1366_standard")

    # Confirm -> inspect per-step stats + A/B table -> Pause -> Resume -> Cancel inline
    page.check("#cw-confirm-chk")
    page.click("#cw-confirm-btn")
    expect(page.locator("#cw-step-stats-card")).to_be_visible()
    expect(page.locator("#cw-step-stats-card")).to_contain_text("100 %")
    expect(page.locator("#cw-step-stats-card")).to_contain_text("—")
    expect(page.locator("#cw-step-stats-card")).to_contain_text("Aucun pixel d’ouverture")
    expect(page.locator("#cw-step-stats-card")).to_contain_text("Comparaison A/B")

    # Pause is reversible (Resume button appears)
    page.click("#cw-pause-btn")
    expect(page.locator("#cw-resume-btn")).to_be_visible()
    expect(page.locator("#cw-container")).to_contain_text("Campagne en pause")

    # Resume -> back to active -> Cancel requires inline confirmation
    page.click("#cw-resume-btn")
    expect(page.locator("#cw-pause-btn")).to_be_visible()
    page.click("#cw-cancel-btn")
    expect(page.locator("#cw-cancel-confirm-box")).to_be_visible()
    page.click("#cw-cancel-confirm-yes")
    expect(page.locator("#cw-container")).to_contain_text("Campagne annulée définitivement")
    expect(page.locator("#cw-resume-btn")).to_have_count(0)
    _capture(page, "campagnes_stats_annulation_fr_1366_standard")

    # EN Premium 1093x614 200% zoom overflow check
    draft["status"] = "draft"
    draft["display_state"] = "draft"
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("window.sellbirdI18n.setLang('en')")
    page.evaluate("setTheme('dark')")
    page.evaluate("window.sellbirdCampaignWorkbench.openDraft('camp-wb-ui21e')")
    expect(page.locator("#cw-container")).to_be_visible()
    page.evaluate("document.documentElement.style.fontSize = '200%'")
    page.wait_for_timeout(150)
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 2, f"Horizontal overflow at 200% zoom: {overflow}px"
    _capture(page, "campagnes_workbench_en_1093_premium_200")

    assert errors == [], f"Console/page errors: {errors}"
    assert external == [], f"Unexpected external calls: {external}"
