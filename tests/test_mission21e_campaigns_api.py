"""Mission 21E — Editable templates, pause/resume vs cancel, per-step stats & A/B subject tests."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from sellbird import dashboard
from sellbird.agents.sender import Sender
from sellbird.campaign_workbench import (
    CampaignWorkbenchError,
    assign_ab_variants,
    cancel_workbench_campaign,
    confirm_workbench_campaign,
    create_workbench_draft,
    delete_campaign_template,
    get_workbench_draft,
    list_campaign_templates,
    pause_workbench_campaign,
    preview_workbench_recipient,
    resume_workbench_campaign,
    save_campaign_template,
    update_workbench_draft,
)
from sellbird.state import StateManager
from tests.test_mission17_campagnes import (
    _CapturingMailProvider,
    _fake_person,
    _make_config,
    _make_dashboard_app,
    _make_env,
)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_21e_templates_crud_for_both_usages(tmp_path):
    async def _run():
        db_path = tmp_path / "sellbird.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()

        with sqlite3.connect(db_path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 23

        all_tpl = await list_campaign_templates(state, lang="fr")
        assert len(all_tpl) == 6
        assert len([t for t in all_tpl if t["objective"] == "commercial"]) == 3
        assert len([t for t in all_tpl if t["objective"] == "application"]) == 3
        assert all(t["builtin"] and not t["modified"] for t in all_tpl)

        # Override a built-in template
        mod = await save_campaign_template(
            state,
            {
                "id": "tpl-application-intro",
                "name": "Candidature modifiée",
                "objective": "application",
                "subject": "Candidature ciblée chez {{company}}",
                "body": "Bonjour {{first_name}},\n\nVersion modifiée pour {{company}}.",
            },
            lang="fr",
        )
        assert mod["builtin"] is True and mod["modified"] is True

        apps = await list_campaign_templates(state, objective="application", lang="fr")
        assert any(t["id"] == "tpl-application-intro" and t["modified"] is True for t in apps)

        # Reset built-in back to default
        reset_res = await delete_campaign_template(state, "tpl-application-intro", lang="fr")
        assert reset_res["reset"] is True
        assert reset_res["template"]["modified"] is False

        # Create & delete custom template
        custom = await save_campaign_template(
            state,
            {
                "name": "Mon modèle industriel",
                "objective": "commercial",
                "subject": "Point maintenance {{company}}",
                "body": "Bonjour {{first_name}}, échange rapide sur {{company}} ?",
            },
            lang="fr",
        )
        assert custom["id"].startswith("tpl-custom-")
        assert custom["builtin"] is False
        assert len(await list_campaign_templates(state, lang="fr")) == 7

        del_res = await delete_campaign_template(state, custom["id"], lang="fr")
        assert del_res["deleted"] is True
        assert len(await list_campaign_templates(state, lang="fr")) == 6

        # Validation error on empty fields
        with pytest.raises(CampaignWorkbenchError) as exc:
            await save_campaign_template(state, {"name": "", "subject": "S", "body": "B"})
        assert exc.value.code == "template_name_required"

        # Schema version unchanged
        with sqlite3.connect(db_path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 23

    asyncio.run(_run())


def test_21e_pause_resume_vs_cancel_with_real_sender(tmp_path, monkeypatch):
    async def _run():
        db_path = tmp_path / "sellbird.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg = _make_config(require_approval=False, follow_ups=True)
        env = _make_env()
        provider = _CapturingMailProvider()
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda _c, _e: provider)
        sender = Sender(None, state, cfg, env)
        sender.provider = provider
        sender.send_pacing = False

        wb = await create_workbench_draft(
            state, cfg, env,
            name="Campagne Pause vs Annulation",
            objective="commercial",
            recipients=[_fake_person(1, email_status="verified"), _fake_person(2, email_status="verified")],
            source_origin="shared_catalog_trial",
        )
        cid = wb["campaign_id"]
        wb = await update_workbench_draft(
            state, cfg, env, cid,
            {
                "subject": "Premier échange {{company}}",
                "body": "Bonjour {{first_name}}, voici notre proposition pour {{company}}.",
                "follow_ups_enabled": True,
                "sequence": [
                    {"step": 1, "delay_days": 0, "subject": "Premier échange {{company}}", "body": "Bonjour {{first_name}}, proposition pour {{company}}."},
                    {"step": 2, "delay_days": 1, "subject": "Relance {{company}}", "body": "Bonjour {{first_name}}, courte relance pour {{company}}."},
                ],
            },
        )
        conf = await confirm_workbench_campaign(
            state, cfg, env, cid,
            confirm=True,
            confirmation_hash=wb["confirmation_hash"],
            idempotency_key="m21e-pause-cancel-1",
        )
        assert conf["staged_messages"] == 4

        # Pause BEFORE first drain -> 0 sent, all 4 outbox rows remain approved
        paused_wb = await pause_workbench_campaign(state, cfg, env, cid, reason="Pause test")
        assert paused_wb["status"] == "paused"
        assert paused_wb["display_state"] == "paused"
        await sender._drain_due()
        assert len(provider.sent) == 0
        with sqlite3.connect(db_path) as conn:
            statuses = [r[0] for r in conn.execute("SELECT status FROM outbox WHERE campaign_id = ?", (cid,)).fetchall()]
        assert statuses == ["approved"] * 4

        # Resume -> step 1 sends (2 emails)
        resumed_wb = await resume_workbench_campaign(state, cfg, env, cid)
        assert resumed_wb["status"] == "active"
        await sender._drain_due()
        assert len(provider.sent) == 2

        # Cancel requires explicit confirm=True
        with pytest.raises(CampaignWorkbenchError) as exc_req:
            await cancel_workbench_campaign(state, cfg, env, cid, confirm=False)
        assert exc_req.value.code == "cancel_confirmation_required"

        # Cancel permanently -> cancels 2 pending follow-ups, preserves 2 sent step-1 rows
        cancelled_wb = await cancel_workbench_campaign(state, cfg, env, cid, confirm=True, reason="Arrêt définitif")
        assert cancelled_wb["status"] == "cancelled"
        assert cancelled_wb["display_state"] == "cancelled"
        assert cancelled_wb["cancelled_outbox_count"] == 2

        # Idempotent second cancel
        cancelled_again = await cancel_workbench_campaign(state, cfg, env, cid, confirm=True)
        assert cancelled_again["already_cancelled"] is True

        # Force follow-ups send_at into past -> Sender MUST send 0 more emails!
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(tzinfo=None).isoformat()
        with sqlite3.connect(db_path) as conn:
            conn.execute("UPDATE outbox SET send_at = ? WHERE campaign_id = ? AND step = 2", (past, cid))
            # Even a pending_review row manually inserted under a cancelled campaign cannot be approved!
            conn.execute(
                "INSERT INTO outbox (id, campaign_id, prospect_id, step, kind, to_email, subject, body, status, send_at, provider) "
                "VALUES ('ob-ghost', ?, 'p-ghost', 3, 'sequence', 'ghost@example.test', 'S', 'B', 'pending_review', ?, 'smtp')",
                (cid, past),
            )
            conn.commit()
        assert await state.approve_outbox("ob-ghost") == 0
        assert await state.approve_outbox() == 0
        await sender._drain_due()
        assert len(provider.sent) == 2  # ZERO emails sent after cancel

        # Cancelled campaign rejects resume, pause, confirm, update
        for coro, expected_code in [
            (resume_workbench_campaign(state, cfg, env, cid), "campaign_cancelled"),
            (pause_workbench_campaign(state, cfg, env, cid), "campaign_cancelled"),
            (update_workbench_draft(state, cfg, env, cid, {"name": "Nope"}), "campaign_cancelled"),
            (confirm_workbench_campaign(state, cfg, env, cid, confirm=True, confirmation_hash="x", idempotency_key="k2"), "campaign_cancelled"),
        ]:
            with pytest.raises(CampaignWorkbenchError) as exc:
                await coro
            assert exc.value.code == expected_code

    asyncio.run(_run())


def test_21e_step_stats_honest_denominators_and_ab_subject_split(tmp_path, monkeypatch):
    async def _run():
        db_path = tmp_path / "sellbird.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg = _make_config(require_approval=False, follow_ups=True)
        env = _make_env()
        provider = _CapturingMailProvider()
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda _c, _e: provider)
        sender = Sender(None, state, cfg, env)
        sender.provider = provider
        sender.send_pacing = False

        people = [_fake_person(i, email_status="verified") for i in range(1, 5)]
        wb = await create_workbench_draft(
            state, cfg, env,
            name="Test AB 21E",
            objective="commercial",
            recipients=people,
            source_origin="shared_catalog_trial",
        )
        cid = wb["campaign_id"]

        # Before any send -> reply_rate_pct is None (NOT 0.0!)
        assert wb["step_stats"]["steps"][0]["reply_rate_pct"] is None
        assert wb["step_stats"]["no_open_tracking"] is True

        # Missing subject_b refused on confirm
        wb_bad = await update_workbench_draft(state, cfg, env, cid, {"ab_test_enabled": True, "subject_b": ""})
        with pytest.raises(CampaignWorkbenchError) as exc_ab:
            await confirm_workbench_campaign(
                state, cfg, env, cid,
                confirm=True,
                confirmation_hash=wb_bad["confirmation_hash"],
                idempotency_key="m21e-ab-missing",
            )
        assert exc_ab.value.code == "ab_subject_b_required"

        # Enable full A/B test with 1 follow-up
        wb = await update_workbench_draft(
            state, cfg, env, cid,
            {
                "ab_test_enabled": True,
                "subject_b": "Question rapide pour {{company}}",
                "follow_ups_enabled": True,
                "sequence": [
                    {"step": 1, "delay_days": 0, "subject": "Proposition A pour {{company}}", "body": "Bonjour {{first_name}}, texte neutre pour {{company}}."},
                    {"step": 2, "delay_days": 2, "subject": "Relance {{company}}", "body": "Bonjour {{first_name}}, relance pour {{company}}."},
                ],
            },
        )
        # Check deterministic 50/50 split (2 A, 2 B)
        ab_map = assign_ab_variants(cid, [p["shared_emails"][0] for p in people])
        assert sorted(ab_map.values()) == ["A", "A", "B", "B"]

        # Preview exposes ab_variant matching assignment
        pv_variants = []
        for idx in range(4):
            pv = await preview_workbench_recipient(state, cfg, env, cid, index=idx)
            pv_variants.append(pv["steps"][0]["ab_variant"])
        assert sorted(pv_variants) == ["A", "A", "B", "B"]

        # Confirm -> verify step-1 outbox subjects actually split 2 A / 2 B
        await confirm_workbench_campaign(
            state, cfg, env, cid,
            confirm=True,
            confirmation_hash=wb["confirmation_hash"],
            idempotency_key="m21e-ab-confirm",
        )
        await sender._drain_due()
        assert len(provider.sent) == 4
        subj_a_count = sum(1 for m in provider.sent if m["subject"].startswith("Proposition A"))
        subj_b_count = sum(1 for m in provider.sent if m["subject"].startswith("Question rapide"))
        assert subj_a_count == 2 and subj_b_count == 2

        # After send with 0 replies -> reply_rate_pct is 0.0 (NOT None!)
        wb_after_send = await get_workbench_draft(state, cfg, env, cid)
        assert wb_after_send["step_stats"]["steps"][0]["reply_rate_pct"] == 0.0

        # Simulate 1 reply on variant A and 1 opt-out on variant B
        email_a = next(em for em, v in ab_map.items() if v == "A")
        email_b = next(em for em, v in ab_map.items() if v == "B")
        with sqlite3.connect(db_path) as conn:
            conn.execute("UPDATE prospects SET status = 'replied' WHERE LOWER(email) = ?", (email_a,))
            conn.execute("UPDATE prospects SET status = 'opted_out' WHERE LOWER(email) = ?", (email_b,))
            conn.commit()

        wb_stats = await get_workbench_draft(state, cfg, env, cid)
        st1 = wb_stats["step_stats"]["steps"][0]
        assert st1["unique_recipients_sent"] == 4
        assert st1["replied"] == 1
        assert st1["opted_out"] == 1
        assert st1["reply_rate_pct"] == 25.0

        ab_stats = wb_stats["step_stats"]["ab_test"]
        assert ab_stats["sample_size"] == 4
        assert "indicatif" in ab_stats["sample_warning"].lower()
        assert ab_stats["variants"]["A"]["reply_rate_pct"] == 50.0
        assert ab_stats["variants"]["B"]["reply_rate_pct"] == 0.0
        assert ab_stats["variants"]["B"]["opted_out"] == 1

    asyncio.run(_run())


def test_21e_http_routes_templates_lifecycle_and_report(tmp_path, monkeypatch):
    app, _home, db_path, token = _make_dashboard_app(tmp_path)
    monkeypatch.setattr(dashboard, "DB_PATH", db_path)
    cfg = _make_config(require_approval=True, follow_ups=True)
    env = _make_env()
    monkeypatch.setattr(dashboard, "_workbench_config_and_env", lambda: (cfg, env))
    monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda _c, _e: _CapturingMailProvider(configured=True))

    with TestClient(app, base_url="http://127.0.0.1") as client:
        h = _headers(token)
        # Templates CRUD
        r_list = client.get("/api/campaign-templates?lang=fr", headers=h)
        assert r_list.status_code == 200
        assert len(r_list.json()["templates"]) == 6

        r_save = client.post(
            "/api/campaign-templates",
            headers=h,
            json={
                "name": "Modèle HTTP 21E",
                "objective": "application",
                "subject": "Candidature {{company}}",
                "body": "Bonjour {{first_name}}, candidature pour {{company}}.",
            },
        )
        assert r_save.status_code == 200
        tid = r_save.json()["template"]["id"]

        r_del = client.delete(f"/api/campaign-templates/{tid}", headers=h)
        assert r_del.status_code == 200 and r_del.json()["deleted"] is True

        # Create draft via HTTP, confirm, pause, resume, report, cancel
        r_draft = client.post(
            "/api/campaigns/draft-from-selection",
            headers=h,
            json={
                "name": "HTTP 21E",
                "objective": "commercial",
                "recipients": [_fake_person(1, email_status="verified"), _fake_person(2, email_status="verified")],
                "source_origin": "local_test",
            },
        )
        assert r_draft.status_code == 200
        cid = r_draft.json()["campaign_id"]
        c_hash = r_draft.json()["confirmation_hash"]

        r_conf = client.post(
            f"/api/campaigns/{cid}/confirm",
            headers=h,
            json={"confirm": True, "confirmation_hash": c_hash, "idempotency_key": "http-21e-1"},
        )
        assert r_conf.status_code == 200

        r_pause = client.post(f"/api/campaigns/{cid}/pause", headers=h, json={"reason": "Pause HTTP"})
        assert r_pause.status_code == 200 and r_pause.json()["status"] == "paused"

        r_resume = client.post(f"/api/campaigns/{cid}/resume", headers=h)
        assert r_resume.status_code == 200 and r_resume.json()["status"] == "active"

        r_rep = client.get(f"/api/campaigns/{cid}/report", headers=h)
        assert r_rep.status_code == 200
        rep = r_rep.json()
        for key in ("id", "name", "status", "people", "reached", "sent", "waiting", "scheduled", "replied", "meetings", "reply_rate", "step_stats", "no_open_tracking"):
            assert key in rep
        assert rep["no_open_tracking"] is True

        r_list_c = client.get("/api/campaigns", headers=h)
        assert r_list_c.status_code == 200
        assert any(c["id"] == cid and "step_stats" in c for c in r_list_c.json())

        r_cancel = client.post(f"/api/campaigns/{cid}/cancel", headers=h, json={"confirm": True})
        assert r_cancel.status_code == 200 and r_cancel.json()["status"] == "cancelled"

        r_res_bad = client.post(f"/api/campaigns/{cid}/resume", headers=h)
        assert r_res_bad.status_code == 409
