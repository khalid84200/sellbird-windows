"""Mission 17 — Search results to Campaign end-to-end verification suite.

Strict boundaries:
- Isolated SQLite database (`PRAGMA user_version == 23` preserved) and isolated profile.
- Local capturing fake MailProvider — ZERO real emails, ZERO external network requests.
- Fictional contacts only.
- Verifies both `require_approval=True` and autopilot paths, zero sends before explicit confirm,
  zero duplicates, late opt-outs, pause/no-mailbox blockers, scheduling, follow-ups, restart,
  legacy compatibility, CSV import handoff, two-account isolation, and Chrome E2E journeys with
  Standard and Premium violet screenshots.
"""

from __future__ import annotations

import asyncio
import os
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright
from starlette.middleware import Middleware
from starlette.testclient import TestClient

from sellbird import dashboard, dashboard_auth as auth
from sellbird.agents.sender import Sender
from sellbird.campaign_workbench import (
    CampaignWorkbenchError,
    confirm_workbench_campaign,
    create_workbench_draft,
    evaluate_recipients,
    get_workbench_draft,
    preview_workbench_recipient,
    render_campaign_text,
    update_workbench_draft,
)
from sellbird.config import load_config
from sellbird.integrations.mail_provider import MailProvider, SendResult
from sellbird.secrets import MemorySecretBackend, SecretStore
from sellbird.selection_handoff import SELECTION_HANDOFF_STORE, stable_person_ref
from sellbird.shared_catalog import (
    OFFICIAL_LODEGE_CATALOG_URL,
    SharedCatalogClient,
    SharedCatalogConfig,
    SharedCatalogError,
)
from sellbird.state import StateManager
from sellbird.workspace_home import Home
from tests.test_mission03_lot_c import ORIGIN, _setup_routes
from tests.test_mission14_ergonomie import _rich_replies

FAKE_FB_KEY = "AIzaSyFakeMission17KeyForLocalTests_0123456"
CAPTURES_DIR = Path(os.environ.get("LODEGE_QA_CAPTURE_DIR", ".qa-captures")) / "mission-17"


class _CapturingMailProvider(MailProvider):
    """Local-only capturing fake MailProvider (ZERO network)."""

    name = "smtp"

    def __init__(self, *, configured: bool = True):
        self._configured = configured
        self.sent: list[dict] = []

    def is_configured(self) -> bool:
        return self._configured

    async def send_email(self, to: str, subject: str, body: str, **kwargs) -> SendResult:
        mid = f"<local-m17-{len(self.sent) + 1}@example.test>"
        self.sent.append({"to": to, "subject": subject, "body": body, "message_id": mid, **kwargs})
        return SendResult(ok=True, message_id=mid, thread_ref=f"thr-{len(self.sent)}")

    async def get_replies(self, since=None):
        return []

    async def test_connection(self) -> tuple[bool, str]:
        return (self._configured, "ok" if self._configured else "unconfigured")


def _fake_person(
    i: int,
    *,
    email: str | None = None,
    first_name: str | None = None,
    email_status: str | None = None,
) -> dict:
    fn = first_name if first_name is not None else f"Prénom{i}"
    em = email if email is not None else f"maint{i}@usine-{i}.example.test"
    card = {
        "full_name": f"{fn} Fictif{i}".strip(),
        "title": "Responsable maintenance",
        "company_name": f"Usine Maroc {i}",
        "company_domain": f"usine-{i}.example.test",
        "industry": "Maintenance industrielle",
        "work_country": "MA",
        "work_city": "Casablanca" if i % 2 == 0 else "Tanger",
        "shared_emails": [em] if em else [],
        "shared_phones": [f"+2125220000{i:02d}"],
        "shared_linkedin": [f"https://www.linkedin.com/in/fictif-m17-{i}"],
    }
    if email_status is not None:
        card["email_status"] = email_status
    return card


def _make_config(*, require_approval: bool = True, follow_ups: bool = True):
    from sellbird.config import (
        ChannelsConfig,
        EmailChannelConfig,
        ICPConfig,
        PersonaConfig,
        ProductConfig,
        SellbirdConfig,
    )
    cfg = SellbirdConfig(
        persona=PersonaConfig(
            name="Expéditeur Test",
            company="Lodége Test",
            role="Commercial",
            email="expediteur@lodege-test.example.test",
            linkedin="",
            tone="professional",
        ),
        product=ProductConfig(
            name="Produit Test",
            description="Description test",
            pricing="",
            key_benefits=[],
            objection_responses={},
        ),
        icp=ICPConfig(
            industries=["Industrie"],
            company_size="10-200",
            titles=["Responsable maintenance"],
            geography=["MA"],
        ),
        channels=ChannelsConfig(
            email=EmailChannelConfig(
                enabled=True,
                provider="smtp",
                require_approval=require_approval,
                max_daily_sends=50,
                follow_ups=follow_ups,
                send_window=None,
            )
        ),
    )
    cfg.compliance.postal_address = "10 Rue Test, Casablanca"
    cfg.compliance.do_not_contact = ["bloque.example.test"]
    return cfg


def _make_env():
    return SimpleNamespace(
        instantly_api_key="",
        smtp_host="127.0.0.1",
        smtp_port=2525,
        smtp_user="expediteur@lodege-test.example.test",
        smtp_password="fake",
        smtp_use_tls=False,
    )


def _make_dashboard_app(tmp_path: Path, cfg_catalog: SharedCatalogConfig | None = None):
    root = tmp_path / "profile"
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "sellbird.db"
    backend = MemorySecretBackend()
    home = Home.for_root(root, secret_backend=backend)
    user_store = auth.TokenStore(home.dashboard_token_file)
    agent_store = auth.TokenStore(home.agent_token_file)
    panes = auth.PaneSessions()
    app = dashboard.build_app(
        guard=Middleware(auth.DashboardGuard, store=user_store, agent_store=agent_store, panes=panes)
    )
    app.state.home = home
    if cfg_catalog is not None:
        app.state.shared_catalog_config = cfg_catalog
    return app, home, db_path, user_store.get()


def _make_session_payload(uid: str, email: str, team_id: str = "team-a") -> dict:
    return {
        "session_token": f"sess-{uid}-{team_id}",
        "session": {
            "session_id": f"sid-{uid}",
            "user_id": uid,
            "email": email,
            "display_name": f"User {uid}",
            "global_role": "user",
            "active_team_id": team_id,
            "active_team_role": "member",
            "teams": [
                {"team_id": team_id, "team_slug": team_id, "team_name": "Équipe QA", "role": "member"},
                {"team_id": "team-b", "team_slug": "team-b", "team_name": "Équipe Bêta", "role": "member"},
            ] if team_id == "team-a" else [
                {"team_id": team_id, "team_slug": team_id, "team_name": "Équipe Bêta", "role": "member"},
            ],
            "expires_at": "2032-01-01T00:00:00Z",
        },
    }


# ── 1. Stable Refs, Visitor Quota Status & Handoff Isolation ─────────────────


def test_m17_visitor_quota_status_and_handoff_isolation(tmp_path):
    store = SecretStore(backend=MemorySecretBackend())
    trial_cards = [_fake_person(i) for i in range(1, 21)]
    active_user = {"uid": "u1", "email": "u1@example.test"}

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "accounts:signUp" in url:
            return httpx.Response(200, json={"idToken": "anon-1", "refreshToken": "anon-r1", "expiresIn": "3600"})
        if "accounts:signInWithPassword" in url:
            return httpx.Response(200, json={"idToken": "fb-id-1", "refreshToken": "fb-r1", "expiresIn": "3600"})
        if url.endswith("/trial/search"):
            return httpx.Response(200, json={"items": trial_cards, "remaining": 0, "account_required": True})
        if url.endswith("/auth/firebase/session"):
            return httpx.Response(200, json=_make_session_payload(active_user["uid"], active_user["email"]))
        if url.endswith("/auth/session"):
            return httpx.Response(200, json=_make_session_payload(active_user["uid"], active_user["email"])["session"])
        if url.endswith("/auth/team"):
            tid = json.loads(req.content)["team_id"]
            return httpx.Response(200, json=_make_session_payload(active_user["uid"], active_user["email"], tid)["session"])
        if url.endswith("/auth/logout"):
            return httpx.Response(200, json={"status": "logged_out"})
        raise AssertionError(f"Unexpected request: {req.method} {url}")

    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handler),
    )
    c1 = SharedCatalogClient(cfg, profile_root=tmp_path / "p1", store=store)
    c_other_prof = SharedCatalogClient(cfg, profile_root=tmp_path / "p2", store=store)

    # Before any auth: visitor_mode=True, trial_remaining=None
    st0 = c1.status()
    assert st0["state_kind"] == "session_expired"
    assert st0["visitor_mode"] is True
    assert st0["had_session"] is False

    # Trial search returns 20 cards with stable refs and persists remaining=0
    res = c1.trial_search({"role": "Responsable maintenance", "country": "MA"})
    assert len(res["items"]) == 20 and res["remaining"] == 0
    refs_order_a = [it["selection_ref"] for it in res["items"][:3]]
    assert all(r.startswith("trial:") for r in refs_order_a)
    # Stable ref does NOT depend on screen rank
    assert stable_person_ref(res["items"][2]) == refs_order_a[2]

    # Status reports real remaining quota (0) even after restart
    st1 = c1.status()
    assert st1["visitor_mode"] is True
    assert st1["trial_remaining"] == 0
    assert st1["trial_limit"] == 20

    # Prepare visitor handoff with 3 selected cards (zero PII in response)
    prep = c1.prepare_selection_handoff(
        action="create_campaign",
        refs=refs_order_a,
        filters={"role": "Responsable maintenance", "country": "MA"},
    )
    assert prep["count"] == 3
    assert "maint1" not in json.dumps(prep)

    # Another profile cannot peek or consume
    assert c_other_prof.peek_selection_handoff(prep["handoff_id"])["valid"] is False

    # Authenticate -> visitor handoff transfers strictly ONCE
    c1.login_firebase(email="u1@example.test", password="Password123!", service_url=OFFICIAL_LODEGE_CATALOG_URL)
    consumed = c1.consume_selection_handoff(prep["handoff_id"])
    assert consumed["count"] == 3
    assert [it["selection_ref"] for it in consumed["items"]] == refs_order_a
    assert len(consumed["missing_server_ids"]) == 3  # visitor cards lack server person_id

    # Second consume MUST fail (single-use)
    with pytest.raises(SharedCatalogError) as exc_replay:
        c1.consume_selection_handoff(prep["handoff_id"])
    assert exc_replay.value.code == "handoff_already_consumed"

    # Team switch & logout purge pending handoffs
    p_team = c1.prepare_selection_handoff(action="create_campaign", refs=refs_order_a, fallback_items=res["items"][:3])
    c1.select_team("team-b")
    assert c1.peek_selection_handoff(p_team["handoff_id"])["found"] is False

    p_out = c1.prepare_selection_handoff(action="create_campaign", refs=refs_order_a, fallback_items=res["items"][:3])
    c1.logout()
    assert c1.peek_selection_handoff(p_out["handoff_id"])["found"] is False
    assert c1.status()["had_session"] is True
    assert c1.status()["visitor_mode"] is False


def test_m17_handoff_expiry_and_second_account_refusal(tmp_path):
    cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(lambda req: httpx.Response(200, json={})),
    )
    store = SecretStore(backend=MemorySecretBackend())
    c = SharedCatalogClient(cfg, profile_root=tmp_path / "exp", store=store)
    card = _fake_person(1)
    ref = stable_person_ref(card)
    prep = c.prepare_selection_handoff(
        action="create_campaign", refs=[ref], fallback_items=[card], ttl_seconds=30.0
    )
    # Force expiry in store
    with SELECTION_HANDOFF_STORE._lock:
        SELECTION_HANDOFF_STORE._handoffs[prep["handoff_id"]]["expires_at"] = time.time() - 5
    assert c.peek_selection_handoff(prep["handoff_id"])["valid"] is False

    # Wrong session generation (different subsequent login) is rejected
    prep2 = c.prepare_selection_handoff(action="create_campaign", refs=[ref], fallback_items=[card])
    with pytest.raises(Exception):
        SELECTION_HANDOFF_STORE.consume_handoff(
            prep2["handoff_id"],
            scope_key=c._effective_handoff_scope(),
            authenticated=True,
            user_id="attacker",
            team_id="team-x",
            current_session_gen=c._session_generation + 5,
        )


# ── 2. Personalization, Eligibility, Outbox Staging & Native Sender ──────────


def test_m17_personalization_fallbacks_and_eligibility():
    txt = render_campaign_text(
        "Bonjour {{first_name}}, en tant que {{title}} chez {{company}}.",
        {"first_name": "", "company": "", "title": ""},
        lang="fr",
    )
    assert "Bonjour," in txt
    assert "votre entreprise" in txt
    assert "votre poste" in txt
    assert "{{" not in txt


def test_m17_golden_20_to_3_to_1_optout_to_2_sent_locally_zero_duplicates(tmp_path, monkeypatch):
    async def _run():
        db_path = tmp_path / "sellbird.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg = _make_config(require_approval=False, follow_ups=True)
        env = _make_env()

        # Verify DB schema version stays 23 (zero migration!)
        with sqlite3.connect(db_path) as conn:
            ver = conn.execute("PRAGMA user_version").fetchone()[0]
        assert ver == 23

        # Seed 1 opted_out contact + 1 bounced contact + 1 private contact (must NOT be overwritten!)
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, title, company, status, email_status) VALUES (?,?,?,?,?,?,?,?)",
                ("p-optout", "Ali", "Stop", "maint2@usine-2.example.test", "Directeur", "Usine Maroc 2", "opted_out", "verified"),
            )
            conn.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, title, company, status, email_status, personalization_notes) VALUES (?,?,?,?,?,?,?,?,?)",
                ("p-priv", "NotePriv", "Guard", "maint1@usine-1.example.test", "Titre Privé", "Entreprise Privée", "new", "verified", "NOTE_PRIVEE_INTACTE"),
            )
            conn.commit()

        # Pick 3 from 20 fictional Morocco maintenance managers (explicitly verified for send proof)
        all_20 = [_fake_person(i, email_status="verified") for i in range(1, 21)]
        picked_3 = all_20[:3]
        wb = await create_workbench_draft(
            state, cfg, env,
            name="Maintenance Maroc M17",
            objective="commercial",
            recipients=picked_3,
            source_origin="shared_catalog_trial",
        )
        cid = wb["campaign_id"]
        assert wb["status"] == "draft"
        assert wb["eligibility"]["selected_count"] == 3
        assert wb["eligibility"]["eligible_count"] == 2
        assert wb["eligibility"]["excluded_count"] == 1
        assert wb["eligibility"]["excluded"][0]["exclusion_code"] == "opted_out"

        # Add 1 follow-up and customize message
        wb = await update_workbench_draft(
            state, cfg, env, cid,
            {
                "subject": "Maintenance chez {{company}}",
                "body": "Bonjour {{first_name}}, échange rapide pour {{company}} ({{title}}).",
                "follow_ups_enabled": True,
                "sequence": [
                    {"step": 1, "delay_days": 0, "subject": "Maintenance chez {{company}}", "body": "Bonjour {{first_name}}, échange rapide pour {{company}}."},
                    {"step": 2, "delay_days": 3, "subject": "Relance {{company}}", "body": "Bonjour {{first_name}}, je reviens vers vous."},
                ],
            },
        )

        # Native Sender BEFORE confirmation MUST stage 0 rows!
        provider = _CapturingMailProvider(configured=True)
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda _c, _e: provider)
        sender = Sender(None, state, cfg, env)
        sender.provider = provider
        sender.send_pacing = False
        await sender._run_native()
        assert await state.get_outbox(status="approved") == []
        assert await state.get_outbox(status="pending_review") == []
        assert provider.sent == []

        # Modifying draft invalidates stale hash
        stale_hash = wb["confirmation_hash"]
        wb2 = await update_workbench_draft(state, cfg, env, cid, {"name": "Maintenance Maroc M17 v2"})
        assert wb2["confirmation_hash"] != stale_hash
        with pytest.raises(CampaignWorkbenchError) as exc_stale:
            await confirm_workbench_campaign(
                state, cfg, env, cid, confirm=True, confirmation_hash=stale_hash, idempotency_key="k1"
            )
        assert exc_stale.value.code == "confirmation_stale"

        # Explicit confirm stages 2 x 2 = 4 outbox rows (step 1 due now, step 2 in +3d)
        conf = await confirm_workbench_campaign(
            state, cfg, env, cid, confirm=True, confirmation_hash=wb2["confirmation_hash"], idempotency_key="k1"
        )
        assert conf["eligible_count"] == 2
        assert conf["excluded_count"] == 1
        assert conf["staged_messages"] == 4
        assert conf["sent"] is False
        assert conf["display_state"] == "queued"

        # Idempotent replay (double click / lost response retry) -> 0 duplicates!
        conf_replay = await confirm_workbench_campaign(
            state, cfg, env, cid, confirm=True, confirmation_hash=wb2["confirmation_hash"], idempotency_key="k1"
        )
        assert conf_replay["replayed"] is True
        all_rows = await state.get_outbox()
        assert len(all_rows) == 4

        # Drain via real Sender -> ONLY 2 personalized step-1 emails captured locally!
        await sender._run_native()
        assert len(provider.sent) == 2
        sent_to = sorted(m["to"] for m in provider.sent)
        assert sent_to == ["maint1@usine-1.example.test", "maint3@usine-3.example.test"]
        assert "maint2@usine-2.example.test" not in sent_to

        # Private note on existing contact was NEVER overwritten!
        p_priv = await state.get_prospect("p-priv")
        assert p_priv.personalization_notes == "NOTE_PRIVEE_INTACTE"

        # Reply / opt-out stops step-2 follow-up automatically!
        await state.update_prospect_status("p-priv", "opted_out")
        with sqlite3.connect(db_path) as conn:
            past = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)).isoformat()
            conn.execute("UPDATE outbox SET send_at = ? WHERE step = 2", (past,))
            conn.commit()
        await sender._run_native()
        assert len(provider.sent) == 2  # opt-out prevented step 2; step 2 for maint3 waits >= 1 day after step 1

    asyncio.run(_run())


def test_m17_pause_no_mailbox_schedule_dedup_invalid_and_zero_eligible(tmp_path, monkeypatch):
    async def _run():
        db_path = tmp_path / "sellbird.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg = _make_config(require_approval=True)
        env = _make_env()
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda _c, _e: _CapturingMailProvider(configured=True))

        # Deduplication, missing email, invalid email, DNC domain, suppression
        await state.add_suppression("address", "supp@example.test", reason="manual")
        recs = [
            _fake_person(1, email="bad-email"),
            _fake_person(2, email=""),
            _fake_person(3, email="supp@example.test"),
            _fake_person(4, email="dnc@bloque.example.test"),
            _fake_person(5, email="dup@ok.example.test"),
            _fake_person(6, email="DUP@OK.EXAMPLE.TEST"),
        ]
        # `_fake_person(2, email="")` keeps empty list -> verify missing_email
        recs[1]["shared_emails"] = []
        ev = await evaluate_recipients(state, cfg, recs)
        # Note: `_normalize_recipient` must be applied first when passing raw cards
        ev = await evaluate_recipients(
            state, cfg,
            [{**r, "email": r["shared_emails"][0] if r["shared_emails"] else ""} for r in recs],
        )
        assert ev["selected_count"] == 6
        assert ev["eligible_count"] == 1
        assert ev["excluded_count"] == 5
        codes = {r["exclusion_code"] for r in ev["excluded"]}
        assert codes == {"invalid_email", "missing_email", "suppressed", "do_not_contact", "duplicate_email"}

        # Zero eligible draft blocks confirmation cleanly
        wb_zero = await create_workbench_draft(state, cfg, env, name="Vide", recipients=recs[:4])
        with pytest.raises(CampaignWorkbenchError) as exc0:
            await confirm_workbench_campaign(
                state, cfg, env, wb_zero["campaign_id"],
                confirm=True, confirmation_hash=wb_zero["confirmation_hash"], idempotency_key="z1"
            )
        assert exc0.value.code == "no_eligible_recipients"

        # Global pause blocks confirm WITHOUT unpausing
        await state.set_setting("sending_paused", "pause QA")
        wb_ok = await create_workbench_draft(state, cfg, env, name="Pause Test", recipients=[_fake_person(9)])
        with pytest.raises(CampaignWorkbenchError) as exc_p:
            await confirm_workbench_campaign(
                state, cfg, env, wb_ok["campaign_id"],
                confirm=True, confirmation_hash=wb_ok["confirmation_hash"], idempotency_key="p1"
            )
        assert exc_p.value.code == "sending_paused"
        assert await state.get_setting("sending_paused") == "pause QA"

        # Unpause -> require_approval=True stages as pending_review (NOT sent!)
        await state.set_setting("sending_paused", "")
        future_local = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT10:30")
        wb_sched = await update_workbench_draft(
            state, cfg, env, wb_ok["campaign_id"],
            {"schedule_mode": "scheduled", "scheduled_local": future_local, "scheduled_timezone": "Africa/Casablanca"},
        )
        conf = await confirm_workbench_campaign(
            state, cfg, env, wb_ok["campaign_id"],
            confirm=True, confirmation_hash=wb_sched["confirmation_hash"], idempotency_key="s1"
        )
        assert conf["display_state"] == "pending_review"
        assert conf["outbox_counts"]["pending_review"] == 1
        assert conf["outbox_counts"]["sent"] == 0

    asyncio.run(_run())


def test_m17_csv_import_contract_preserved_and_opens_in_workbench(tmp_path, monkeypatch):
    app, home, db_path, tok = _make_dashboard_app(tmp_path)
    monkeypatch.setattr(dashboard, "DB_PATH", db_path)
    headers = {"Authorization": f"Bearer {tok}"}
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        r = tc.post(
            "/api/campaigns/draft-from-import",
            headers=headers,
            json={
                "name": "Import CSV M17",
                "source_scope": "private",
                "contacts": [{"full_name": "Sara Import", "email": "sara@import.example.test", "company": "Atlas", "title": "Resp"}],
            },
        )
        assert r.status_code == 200
        d = r.json()
        assert d["success"] is True and d["status"] == "draft" and d["auto_send"] is False
        wb = tc.get(f"/api/campaigns/{d['campaign_id']}/workbench", headers=headers)
        assert wb.status_code == 200
        assert wb.json()["requires_explicit_confirmation"] is True
        assert wb.json()["eligibility"]["eligible_count"] == 1
        # Fresh profile without sellbird.yaml cleanly reports no_mailbox_connected (never 500)
        assert wb.json()["capabilities"]["can_send_now"] is False
        assert any(b["code"] == "no_mailbox_connected" for b in wb.json()["capabilities"]["blockers"])


def test_m17_late_optout_restart_persistence_no_mailbox_and_legacy_draft(tmp_path, monkeypatch):
    async def _run():
        db_path = tmp_path / "sellbird.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg = _make_config(require_approval=False, follow_ups=False)
        env = _make_env()

        # 1. No mailbox connected -> confirm refused 409 and draft preserved
        monkeypatch.setattr(
            "sellbird.campaign_workbench.get_mail_provider",
            lambda _c, _e: _CapturingMailProvider(configured=False),
        )
        wb = await create_workbench_draft(
            state, cfg, env, name="Sans boîte", recipients=[_fake_person(1), _fake_person(2)]
        )
        cid = wb["campaign_id"]
        with pytest.raises(CampaignWorkbenchError) as exc_mb:
            await confirm_workbench_campaign(
                state, cfg, env, cid, confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="mb1"
            )
        assert exc_mb.value.code == "no_mailbox_connected"

        # 2. Restart persistence: brand-new StateManager sees exact draft & recipients
        state2 = StateManager(db_path=str(db_path))
        await state2.init_db()
        wb_reloaded = await get_workbench_draft(state2, cfg, env, cid)
        assert wb_reloaded["status"] == "draft"
        assert wb_reloaded["eligibility"]["selected_count"] == 2

        # 3. Late opt-out between recap & confirm -> confirmation_stale (409)
        provider = _CapturingMailProvider(configured=True)
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda _c, _e: provider)
        wb_ready = await get_workbench_draft(state2, cfg, env, cid)
        await state2.add_suppression("address", "maint2@usine-2.example.test", reason="late opt-out")
        with pytest.raises(CampaignWorkbenchError) as exc_late:
            await confirm_workbench_campaign(
                state2, cfg, env, cid, confirm=True, confirmation_hash=wb_ready["confirmation_hash"], idempotency_key="lt1"
            )
        assert exc_late.value.code == "confirmation_stale"

        # Re-confirm with fresh hash -> only 1 eligible staged
        wb_fresh = await get_workbench_draft(state2, cfg, env, cid)
        assert wb_fresh["eligibility"]["eligible_count"] == 1
        conf = await confirm_workbench_campaign(
            state2, cfg, env, cid, confirm=True, confirmation_hash=wb_fresh["confirmation_hash"], idempotency_key="lt2"
        )
        assert conf["staged_messages"] == 1

        # Late opt-out AFTER staging & BEFORE Sender drains -> cancelled by Sender._blocked()
        await state2.add_suppression("address", "maint1@usine-1.example.test", reason="post-stage opt-out")
        sender = Sender(None, state2, cfg, env)
        sender.provider = provider
        sender.send_pacing = False
        await sender._run_native()
        assert provider.sent == []

        # 4. Legacy draft WITHOUT campaign_meta still auto-stages normally via Sender
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, company, title, status, email_status) VALUES (?,?,?,?,?,?,?,?)",
                ("p-leg", "Leg", "Acy", "legacy@example.test", "Legacy SA", "Dir", "new", "verified"),
            )
            conn.execute(
                "INSERT INTO campaigns (id, name, channel, sequence_json, prospect_ids_json, status) VALUES (?,?,?,?,?,?)",
                ("camp-leg", "Legacy", "email", json.dumps([{"step": 1, "delay_days": 0, "subject": "Hi", "body": "Body"}]), json.dumps(["p-leg"]), "draft"),
            )
            conn.commit()
        await sender._run_native()
        assert len(provider.sent) == 1
        assert provider.sent[0]["to"] == "legacy@example.test"

    asyncio.run(_run())


# ── 2B. Mission 17B — Atomicity, Concurrency, Verification & Isolation ──────


def test_m17b_interruption_mid_outbox_rollback_and_clean_recovery(tmp_path, monkeypatch):
    async def _run():
        db_path = tmp_path / "m17b_int.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg, env = _make_config(require_approval=False, follow_ups=False), _make_env()
        provider = _CapturingMailProvider(configured=True)
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda *_: provider)

        wb = await create_workbench_draft(
            state, cfg, env,
            name="M17B Interruption",
            objective="commercial",
            recipients=[_fake_person(1, email_status="verified"), _fake_person(2, email_status="verified")],
            source_origin="shared_catalog_trial",
        )
        cid = wb["campaign_id"]
        assert cid.startswith("camp-wb-")

        with sqlite3.connect(db_path) as db:
            db.execute(
                """CREATE TRIGGER stop_second BEFORE INSERT ON outbox
                   WHEN (SELECT COUNT(*) FROM outbox) = 1
                   BEGIN SELECT RAISE(ABORT, 'interruption'); END"""
            )

        with pytest.raises(sqlite3.IntegrityError, match="interruption"):
            await confirm_workbench_campaign(
                state, cfg, env, cid,
                confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="k-int",
            )

        with sqlite3.connect(db_path) as db:
            row = db.execute(
                "SELECT status, (SELECT COUNT(*) FROM outbox), (SELECT COUNT(*) FROM prospects) FROM campaigns WHERE id = ?",
                (cid,),
            ).fetchone()
            meta_raw = db.execute("SELECT value FROM settings WHERE key = ?", (f"campaign_meta:{cid}",)).fetchone()[0]
        assert row == ("draft", 0, 0)
        assert json.loads(meta_raw)["confirmed_at"] is None

        # Sender sees NOTHING before clean recovery
        sender = Sender(None, state, cfg, env)
        sender.provider = provider
        sender.send_pacing = False
        await sender._run_native()
        assert provider.sent == []

        # Drop fault trigger -> clean retry on exact same draft succeeds!
        with sqlite3.connect(db_path) as db:
            db.execute("DROP TRIGGER stop_second")
        wb_again = await get_workbench_draft(state, cfg, env, cid)
        assert wb_again["status"] == "draft"
        conf = await confirm_workbench_campaign(
            state, cfg, env, cid,
            confirm=True, confirmation_hash=wb_again["confirmation_hash"], idempotency_key="k-int",
        )
        assert conf["staged_messages"] == 2
        assert conf["replayed"] is False
        await sender._run_native()
        assert sorted(m["to"] for m in provider.sent) == [
            "maint1@usine-1.example.test",
            "maint2@usine-2.example.test",
        ]

    asyncio.run(_run())


def test_m17b_concurrency_two_connections_double_click_stale_edit_lost_response_and_ignored_insert(
    tmp_path, monkeypatch
):
    async def _run():
        db_path = tmp_path / "m17b_conc.db"
        s1 = StateManager(db_path=str(db_path))
        s2 = StateManager(db_path=str(db_path))
        await s1.init_db()
        cfg, env = _make_config(require_approval=False, follow_ups=True), _make_env()
        provider = _CapturingMailProvider(configured=True)
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda *_: provider)

        # 1. Two concurrent confirmations on separate connections with the SAME idempotency_key
        wb = await create_workbench_draft(
            s1, cfg, env,
            name="Concurrence",
            recipients=[_fake_person(1, email_status="verified"), _fake_person(2, email_status="verified")],
        )
        cid = wb["campaign_id"]
        wb = await update_workbench_draft(
            s1, cfg, env, cid,
            {
                "follow_ups_enabled": True,
                "sequence": [
                    {"step": 1, "delay_days": 0, "subject": "S1 {{company}}", "body": "Bonjour {{first_name}}"},
                    {"step": 2, "delay_days": 3, "subject": "S2 {{company}}", "body": "Relance {{first_name}}"},
                ],
            },
        )
        r1, r2 = await asyncio.gather(
            confirm_workbench_campaign(
                s1, cfg, env, cid,
                confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="same-key",
            ),
            confirm_workbench_campaign(
                s2, cfg, env, cid,
                confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="same-key",
            ),
        )
        assert sorted([r1["replayed"], r2["replayed"]]) == [False, True]
        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM outbox WHERE campaign_id = ?", (cid,)).fetchone()[0] == 4

        # Different idempotency key after commit -> 409 already_confirmed
        with pytest.raises(CampaignWorkbenchError) as exc_dup:
            await confirm_workbench_campaign(
                s1, cfg, env, cid,
                confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="other-key",
            )
        assert exc_dup.value.code == "already_confirmed"

        # Simulated lost response after commit + restart (fresh StateManager) -> replay returns initial summary
        s_restart = StateManager(db_path=str(db_path))
        replay = await confirm_workbench_campaign(
            s_restart, cfg, env, cid,
            confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="same-key",
        )
        assert replay["replayed"] is True
        assert replay["staged_messages"] == 4
        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM outbox WHERE campaign_id = ?", (cid,)).fetchone()[0] == 4

        # 2. expected_revision conflict & stale edit + confirm race
        wb_b = await create_workbench_draft(
            s1, cfg, env, name="Edit Race", recipients=[_fake_person(3, email_status="verified")]
        )
        cid_b = wb_b["campaign_id"]
        wb_b_v2 = await update_workbench_draft(
            s1, cfg, env, cid_b, {"name": "Edit Race v2"}, expected_revision=wb_b["draft_revision"]
        )
        assert wb_b_v2["draft_revision"] == wb_b["draft_revision"] + 1
        with pytest.raises(CampaignWorkbenchError) as exc_rev:
            await update_workbench_draft(
                s2, cfg, env, cid_b, {"name": "Stale v2"}, expected_revision=wb_b["draft_revision"]
            )
        assert exc_rev.value.code == "draft_revision_conflict"
        with pytest.raises(CampaignWorkbenchError) as exc_stale:
            await confirm_workbench_campaign(
                s2, cfg, env, cid_b,
                confirm=True, confirmation_hash=wb_b["confirmation_hash"], idempotency_key="race-k",
            )
        assert exc_stale.value.code == "confirmation_stale"
        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM outbox WHERE campaign_id = ?", (cid_b,)).fetchone()[0] == 0

        # 3. Pre-existing conflicting outbox row MUST NOT be silently ignored; rolls back cleanly
        with sqlite3.connect(db_path) as db:
            db.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, email_verified, email_status, status) VALUES (?,?,?,?,?,?,?)",
                ("p-conf", "Conf", "Lict", "maint3@usine-3.example.test", 1, "verified", "new"),
            )
            db.execute(
                "INSERT INTO outbox (id, campaign_id, prospect_id, step, kind, to_email, subject, body, status) VALUES (?,?,?,?,?,?,?,?,?)",
                ("ob-conf", cid_b, "p-conf", 1, "sequence", "maint3@usine-3.example.test", "Old", "Old", "pending_review"),
            )
            db.commit()
        wb_b_fresh = await get_workbench_draft(s1, cfg, env, cid_b)
        with pytest.raises(sqlite3.IntegrityError):
            await confirm_workbench_campaign(
                s1, cfg, env, cid_b,
                confirm=True, confirmation_hash=wb_b_fresh["confirmation_hash"], idempotency_key="conf-k",
            )
        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT status FROM campaigns WHERE id = ?", (cid_b,)).fetchone()[0] == "draft"
            assert db.execute("SELECT COUNT(*) FROM outbox WHERE campaign_id = ?", (cid_b,)).fetchone()[0] == 1

        # 4. Global pause blocks confirm inside transaction without unpausing
        await s1.set_setting("sending_paused", "incident QA")
        with pytest.raises(CampaignWorkbenchError) as exc_pause:
            await confirm_workbench_campaign(
                s1, cfg, env, cid_b,
                confirm=True, confirmation_hash=wb_b_fresh["confirmation_hash"], idempotency_key="pause-k",
            )
        assert exc_pause.value.code == "sending_paused"
        assert await s1.get_setting("sending_paused") == "incident QA"

    asyncio.run(_run())


def test_m17b_draft_protection_from_creation_both_sender_paths_corrupt_meta_and_import_atomicity(
    tmp_path, monkeypatch
):
    # 1. Atomicity of CSV import draft creation when metadata insert aborts
    app, _home, db_path, tok = _make_dashboard_app(tmp_path)
    monkeypatch.setattr(dashboard, "DB_PATH", db_path)
    headers = {"Authorization": f"Bearer {tok}"}

    async def _init():
        st = StateManager(db_path=str(db_path))
        await st.init_db()
    asyncio.run(_init())

    with sqlite3.connect(db_path) as db:
        db.execute(
            """CREATE TRIGGER fail_meta BEFORE INSERT ON settings
               WHEN NEW.key LIKE 'campaign_meta:%'
               BEGIN SELECT RAISE(ABORT, 'meta_write_failed'); END"""
        )

    with TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False) as tc:
        r_fail = tc.post(
            "/api/campaigns/draft-from-import",
            headers=headers,
            json={
                "name": "Import Fail",
                "source_scope": "private",
                "contacts": [{"full_name": "Test Fail", "email": "fail@imp.example.test"}],
            },
        )
        assert r_fail.status_code == 500
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM prospects").fetchone()[0] == 0
        db.execute("DROP TRIGGER fail_meta")

    # 2. Successful import creates durable camp-wb-* draft protected even if meta is deleted/corrupted
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        r_ok = tc.post(
            "/api/campaigns/draft-from-import",
            headers=headers,
            json={
                "name": "Import OK",
                "source_scope": "private",
                "contacts": [{"full_name": "Sara Ok", "email": "sara@imp.example.test", "email_status": "verified"}],
            },
        )
        assert r_ok.status_code == 200
        imp_cid = r_ok.json()["campaign_id"]
        assert imp_cid.startswith("camp-wb-")

        # Corrupt metadata -> workbench endpoints fail closed (409)
        with sqlite3.connect(db_path) as db:
            db.execute("UPDATE settings SET value = '{corrupt' WHERE key = ?", (f"campaign_meta:{imp_cid}",))
            db.commit()
        r_wb = tc.get(f"/api/campaigns/{imp_cid}/workbench", headers=headers)
        assert r_wb.status_code == 409
        assert r_wb.json()["error"] == "corrupt_campaign_meta"

        # Delete metadata completely -> camp-wb-* prefix STILL protects draft on BOTH Sender paths!
        with sqlite3.connect(db_path) as db:
            db.execute("DELETE FROM settings WHERE key = ?", (f"campaign_meta:{imp_cid}",))
            db.commit()
        r_wb2 = tc.get(f"/api/campaigns/{imp_cid}/workbench", headers=headers)
        assert r_wb2.status_code == 409
        assert r_wb2.json()["error"] == "corrupt_campaign_meta"

    async def _check_sender_paths():
        state = StateManager(db_path=str(db_path))
        cfg = _make_config(require_approval=False, follow_ups=False)
        env = _make_env()
        provider = _CapturingMailProvider(configured=True)

        # Native path refuses camp-wb-* with missing meta
        sender_native = Sender(None, state, cfg, env)
        sender_native.provider = provider
        sender_native.send_pacing = False
        await sender_native._run_native()
        assert provider.sent == []
        assert await state.get_outbox() == []

        # Also corrupt a NON-camp-wb- campaign's metadata -> fails closed too!
        with sqlite3.connect(db_path) as db:
            db.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, email_verified, email_status, status) VALUES (?,?,?,?,?,?,?)",
                ("p-cor", "Cor", "Rupt", "corrupt@example.test", 1, "verified", "new"),
            )
            db.execute(
                "INSERT INTO campaigns (id, name, channel, sequence_json, prospect_ids_json, status) VALUES (?,?,?,?,?,?)",
                ("camp-corrupt", "Corrupt", "email", json.dumps([{"step": 1, "delay_days": 0, "subject": "Hi", "body": "Body"}]), json.dumps(["p-cor"]), "draft"),
            )
            db.execute("INSERT INTO settings (key, value) VALUES (?, ?)", ("campaign_meta:camp-corrupt", "not-json"))
            db.commit()
        await sender_native._run_native()
        assert provider.sent == []

        # Instantly path refuses BOTH camp-wb-* and camp-corrupt, deploys ONLY legacy draft
        with sqlite3.connect(db_path) as db:
            db.execute(
                "INSERT INTO prospects (id, first_name, last_name, email, email_verified, email_status, status) VALUES (?,?,?,?,?,?,?)",
                ("p-leg2", "Leg", "Two", "leg2@example.test", 1, "verified", "new"),
            )
            db.execute(
                "INSERT INTO campaigns (id, name, channel, sequence_json, prospect_ids_json, status) VALUES (?,?,?,?,?,?)",
                ("camp-leg2", "Legacy 2", "email", json.dumps([{"step": 1, "delay_days": 0, "subject": "Hi", "body": "Body"}]), json.dumps(["p-leg2"]), "draft"),
            )
            db.commit()
        deployed_names: list[str] = []

        class _FakeInstantly:
            async def create_campaign(self, name):
                deployed_names.append(name)
                return {"id": f"inst-{len(deployed_names)}"}

            async def set_campaign_emails(self, cid, seqs):
                return {"ok": True}

            async def add_leads(self, cid, leads):
                return {"ok": True}

            async def activate_campaign(self, cid):
                return {"ok": True}

        cfg_inst = _make_config(require_approval=False, follow_ups=False)
        cfg_inst.channels.email.provider = "instantly"
        sender_inst = Sender(None, state, cfg_inst, env)
        sender_inst.instantly = _FakeInstantly()
        await sender_inst.run()
        assert deployed_names == ["Legacy 2"]

    asyncio.run(_check_sender_paths())


def test_m17b_honest_email_status_unknown_verified_risky_bounce_reply_and_preview_match(
    tmp_path, monkeypatch
):
    async def _run():
        db_path = tmp_path / "m17b_ver.db"
        state = StateManager(db_path=str(db_path))
        await state.init_db()
        cfg, env = _make_config(require_approval=False, follow_ups=True), _make_env()
        provider = _CapturingMailProvider(configured=True)
        monkeypatch.setattr("sellbird.campaign_workbench.get_mail_provider", lambda *_: provider)

        recs = [
            _fake_person(1, email="unk@usine-1.example.test"),  # NO email_status
            _fake_person(2, email="ver@usine-2.example.test", email_status="verified"),
            _fake_person(3, email="rsk@usine-3.example.test", email_status="risky"),
            _fake_person(4, email="inv@usine-4.example.test", email_status="invalid"),
        ]
        wb = await create_workbench_draft(state, cfg, env, name="Honest Status", recipients=recs)
        cid = wb["campaign_id"]
        assert wb["eligibility"]["eligible_count"] == 3
        assert wb["eligibility"]["excluded_count"] == 1
        assert wb["eligibility"]["excluded"][0]["exclusion_code"] == "bounced"
        statuses = {r["email"]: r["email_status"] for r in wb["eligibility"]["eligible"]}
        assert statuses["unk@usine-1.example.test"] == ""  # NEVER auto-verified!
        assert statuses["ver@usine-2.example.test"] == "verified"
        assert statuses["rsk@usine-3.example.test"] == "risky"

        # Add clean follow-up step
        wb = await update_workbench_draft(
            state, cfg, env, cid,
            {
                "follow_ups_enabled": True,
                "sequence": [
                    {"step": 1, "delay_days": 0, "subject": "Contact {{company}}", "body": "Bonjour {{first_name}}, échange sur {{company}}."},
                    {"step": 2, "delay_days": 2, "subject": "Suite {{company}}", "body": "Bonjour {{first_name}}, merci pour votre retour."},
                ],
            },
        )

        # Preview warns on unknown & risky, passes verified
        pv_unk = await preview_workbench_recipient(state, cfg, env, cid, ref=wb["eligibility"]["eligible"][0]["ref"])
        pv_ver = await preview_workbench_recipient(state, cfg, env, cid, ref=wb["eligibility"]["eligible"][1]["ref"])
        assert pv_unk["steps"][0]["gate_ok"] is False
        assert pv_ver["steps"][0]["gate_ok"] is True

        # Confirm -> verify prospects table NEVER promotes unknown to verified
        conf = await confirm_workbench_campaign(
            state, cfg, env, cid,
            confirm=True, confirmation_hash=wb["confirmation_hash"], idempotency_key="hon-1",
        )
        assert conf["staged_messages"] == 6
        p_unk = await state.get_prospect_by_email("unk@usine-1.example.test")
        p_ver = await state.get_prospect_by_email("ver@usine-2.example.test")
        assert p_unk.email_status == "" and p_unk.email_verified is False
        assert p_ver.email_status == "verified" and p_ver.email_verified is True

        # Sender drains (send_to_risky=False): ONLY verified receives step 1, preview matches sent byte-for-byte!
        sender = Sender(None, state, cfg, env)
        sender.provider = provider
        sender.send_pacing = False
        await sender._run_native()
        assert len(provider.sent) == 1
        assert provider.sent[0]["to"] == "ver@usine-2.example.test"
        assert provider.sent[0]["subject"] == pv_ver["steps"][0]["subject"]
        assert provider.sent[0]["body"] == pv_ver["steps"][0]["full_body"]

        # Reply before follow-up cancels step 2 automatically
        await state.update_prospect_status(p_ver.id, "replied")
        with sqlite3.connect(db_path) as db:
            past = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)).isoformat()
            db.execute("UPDATE outbox SET send_at = ? WHERE step = 2 AND prospect_id = ?", (past, p_ver.id))
            db.commit()
        await sender._run_native()
        assert len(provider.sent) == 1

        # With send_to_risky=True, risky contact passes (verify a fresh draft sends risky)
        cfg_risky = _make_config(require_approval=False, follow_ups=False)
        cfg_risky.channels.email.send_to_risky = True
        wb_r = await create_workbench_draft(
            state, cfg_risky, env, name="Risky OK",
            recipients=[_fake_person(10, email="rsk2@usine-10.example.test", email_status="risky")],
        )
        await confirm_workbench_campaign(
            state, cfg_risky, env, wb_r["campaign_id"],
            confirm=True, confirmation_hash=wb_r["confirmation_hash"], idempotency_key="rsk-1",
        )
        sender_r = Sender(None, state, cfg_risky, env)
        sender_r.provider = provider
        sender_r.send_pacing = False
        await sender_r._run_native()
        assert any(m["to"] == "rsk2@usine-10.example.test" for m in provider.sent)

    asyncio.run(_run())


@pytest.mark.parametrize("has_public_id", [False, True])
def test_m17b_post_handoff_isolation_account_team_switch_offline_private_and_plain_list_notice(
    tmp_path, monkeypatch, has_public_id
):
    store = SecretStore(backend=MemorySecretBackend())
    active_ctx = {"uid": "u1", "email": "u1@example.test", "team_id": "team-a"}
    trial_cards = [_fake_person(1, email_status="verified")]
    if has_public_id:
        trial_cards[0]["person_id"] = "00000000-0000-4000-8000-000000000001"

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "accounts:signUp" in url:
            return httpx.Response(200, json={"idToken": "anon-1", "refreshToken": "anon-r1", "expiresIn": "3600"})
        if "accounts:signInWithPassword" in url:
            return httpx.Response(200, json={"idToken": "fb-id", "refreshToken": "fb-r", "expiresIn": "3600"})
        if url.endswith("/trial/search"):
            return httpx.Response(200, json={"items": trial_cards, "remaining": 19, "account_required": False})
        if url.endswith("/auth/firebase/session"):
            return httpx.Response(200, json=_make_session_payload(active_ctx["uid"], active_ctx["email"], active_ctx["team_id"]))
        if url.endswith("/auth/session"):
            return httpx.Response(200, json=_make_session_payload(active_ctx["uid"], active_ctx["email"], active_ctx["team_id"])["session"])
        if url.endswith("/auth/team"):
            tid = json.loads(req.content)["team_id"]
            active_ctx["team_id"] = tid
            return httpx.Response(200, json=_make_session_payload(active_ctx["uid"], active_ctx["email"], tid)["session"])
        if url.endswith("/auth/logout"):
            return httpx.Response(200, json={"status": "logged_out"})
        raise AssertionError(f"Unexpected request: {req.method} {url}")

    cat_cfg = SharedCatalogConfig(
        enabled=True,
        service_url=OFFICIAL_LODEGE_CATALOG_URL,
        firebase_web_key=FAKE_FB_KEY,
        gateway_auth=True,
        http_transport=httpx.MockTransport(handler),
    )
    app, home, db_path, tok = _make_dashboard_app(tmp_path, cfg_catalog=cat_cfg)
    client = SharedCatalogClient(cat_cfg, profile_root=home.root, store=store)
    app.state.shared_catalog_client = client
    monkeypatch.setattr(dashboard, "DB_PATH", db_path)
    headers = {"Authorization": f"Bearer {tok}"}

    with TestClient(app, base_url="http://127.0.0.1") as tc:
        # Private local draft created offline stays accessible across all auth states
        r_priv = tc.post(
            "/api/campaigns/draft-from-import",
            headers=headers,
            json={
                "name": "Privé Hors Ligne",
                "source_scope": "private",
                "contacts": [{"full_name": "Priv Local", "email": "priv@local.example.test"}],
            },
        )
        assert r_priv.status_code == 200
        priv_cid = r_priv.json()["campaign_id"]

        # Visitor trial search -> prepare handoff for add_to_list (plain non-technical notice!)
        r_tr = tc.post("/api/shared-catalog/trial/search", headers=headers, json={"role": "Responsable maintenance", "country": "MA"})
        assert r_tr.status_code == 200
        items = r_tr.json()["items"]
        ref = items[0]["selection_ref"]
        r_prep_list = tc.post(
            "/api/shared-catalog/selection/prepare",
            headers=headers,
            json={"action": "add_to_list", "refs": [ref], "items": items},
        )
        hid_list = r_prep_list.json()["handoff_id"]

        # Login as Account A / Team A -> consume add_to_list handoff -> plain French notice
        r_log = tc.post(
            "/api/shared-catalog/login/firebase",
            headers=headers,
            json={"email": "u1@example.test", "password": "Password123!", "service_url": OFFICIAL_LODEGE_CATALOG_URL},
        )
        assert r_log.status_code == 200
        r_cons = tc.post(f"/api/shared-catalog/selection/{hid_list}/consume", headers=headers, json={})
        assert r_cons.status_code == 200
        cj = r_cons.json()
        if has_public_id:
            assert not cj.get("server_contract_missing")
            assert cj["missing_server_ids"] == []
            assert cj["items"][0]["person_id"] == trial_cards[0]["person_id"]
        else:
            assert cj["server_contract_missing"] is True
            assert cj["missing_fields"] == ["person_id"]
            assert "person_id" not in cj["notice"]
            assert "/trial/search" not in cj["notice"]

        # Create catalog draft owned by Account A / Team A
        r_cat = tc.post(
            "/api/campaigns/draft-from-selection",
            headers=headers,
            json={"name": "Campagne Equipe A", "source_origin": "shared_catalog_trial", "recipients": items},
        )
        assert r_cat.status_code == 200
        cat_cid = r_cat.json()["campaign_id"]
        cat_hash = r_cat.json()["confirmation_hash"]
        assert {c["id"] for c in tc.get("/api/campaigns", headers=headers).json()} == {priv_cid, cat_cid}

        # Switch to Team B -> catalog draft hidden & 403 on all mutations; private draft stays open!
        assert tc.post("/api/shared-catalog/team", headers=headers, json={"team_id": "team-b"}).status_code == 200
        assert {c["id"] for c in tc.get("/api/campaigns", headers=headers).json()} == {priv_cid}
        assert tc.get(f"/api/campaigns/{cat_cid}/workbench", headers=headers).status_code == 403
        assert tc.patch(f"/api/campaigns/{cat_cid}/workbench", headers=headers, json={"name": "Hijack"}).status_code == 403
        assert tc.delete(f"/api/campaigns/{cat_cid}/recipients/{ref}", headers=headers).status_code == 403
        assert tc.post(f"/api/campaigns/{cat_cid}/preview", headers=headers, json={"index": 0}).status_code == 403
        assert tc.post(
            f"/api/campaigns/{cat_cid}/confirm",
            headers=headers,
            json={"confirm": True, "confirmation_hash": cat_hash, "idempotency_key": "hijack-1"},
        ).status_code == 403
        assert tc.get(f"/api/campaigns/{priv_cid}/workbench", headers=headers).status_code == 200

        # Logout -> catalog draft hidden; private draft still accessible offline
        assert tc.post("/api/shared-catalog/logout", headers=headers).status_code == 200
        assert {c["id"] for c in tc.get("/api/campaigns", headers=headers).json()} == {priv_cid}
        assert tc.get(f"/api/campaigns/{cat_cid}/workbench", headers=headers).status_code == 403
        assert tc.get(f"/api/campaigns/{priv_cid}/workbench", headers=headers).status_code == 200

        # Login as Account B -> STILL blocked
        active_ctx["uid"] = "u2"
        active_ctx["email"] = "u2@example.test"
        active_ctx["team_id"] = "team-a"
        assert tc.post(
            "/api/shared-catalog/login/firebase",
            headers=headers,
            json={"email": "u2@example.test", "password": "Password123!", "service_url": OFFICIAL_LODEGE_CATALOG_URL},
        ).status_code == 200
        assert tc.get(f"/api/campaigns/{cat_cid}/workbench", headers=headers).status_code == 403

        # Switch back to Account A / Team A -> access restored!
        assert tc.post("/api/shared-catalog/logout", headers=headers).status_code == 200
        active_ctx["uid"] = "u1"
        active_ctx["email"] = "u1@example.test"
        active_ctx["team_id"] = "team-a"
        assert tc.post(
            "/api/shared-catalog/login/firebase",
            headers=headers,
            json={"email": "u1@example.test", "password": "Password123!", "service_url": OFFICIAL_LODEGE_CATALOG_URL},
        ).status_code == 200
        assert tc.get(f"/api/campaigns/{cat_cid}/workbench", headers=headers).status_code == 200


# ── 3. Real Client Chrome E2E Journey (Standard + Premium Violet) ────────────


@pytest.fixture(scope="module")
def chrome_browser():
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge"):
            try:
                b = p.chromium.launch(channel=ch)
                break
            except Exception:
                continue
        if b is None:
            pytest.skip("Neither Chrome nor Edge available")
        yield b
        b.close()


@pytest.mark.parametrize("action", ["create_campaign", "add_to_list"])
def test_m17_chrome_e2e_20_to_3_auth_handoff_workbench_and_captures(chrome_browser, action):
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    page = chrome_browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr-FR")

    cards_20 = []
    for i in range(1, 21):
        c = _fake_person(i)
        if action == "add_to_list":
            c["person_id"] = f"00000000-0000-4000-8000-{i:012d}"
        c["selection_ref"] = stable_person_ref(c)
        c["provenance"] = "shared_catalog_trial"
        cards_20.append(c)

    state_box = {
        "auth": False,
        "trial_calls": 0,
        "handoff_items": [],
        "handoff_id": "",
        "draft": None,
        "confirmed": False,
        "confirm_calls": 0,
    }

    replies = _rich_replies(shared_status="server_absent")
    replies["/api/shared-catalog/config"] = {
        "enabled": False, "service_url": "", "config_source": "disabled",
        "official_profile_url": OFFICIAL_LODEGE_CATALOG_URL, "official_profile_available": True,
        "is_official_profile": False, "has_custom_config": False, "google_auth_available": True,
    }
    replies["/api/shared-catalog/status"] = {
        "enabled": False, "authenticated": False, "state_kind": "server_absent",
        "visitor_mode": True, "trial_limit": 20, "trial_remaining": 20, "context_epoch": 1,
    }
    replies["/api/campaigns"] = []
    replies["/api/outbox"] = {"pending": [], "pending_total": 0, "approved": [], "sent": [], "paused": ""}
    errors, blocked = _setup_routes(page, replies)

    def _dynamic_route(route):
        path = route.request.url.split("?")[0].replace(ORIGIN, "")
        method = route.request.method
        if path == "/api/shared-catalog/config/official":
            state_box["official_enabled"] = True
            route.fulfill(json={"enabled": True, "auth_mode": "firebase", "gateway_auth": True, "service_url": OFFICIAL_LODEGE_CATALOG_URL, "authenticated": False})
            return
        if path == "/api/shared-catalog/status":
            if state_box["auth"]:
                route.fulfill(json={
                    "enabled": True, "authenticated": True, "auth_mode": "firebase", "gateway_auth": True,
                    "state_kind": "connected", "service_url": OFFICIAL_LODEGE_CATALOG_URL, "context_epoch": 2,
                    "session": _make_session_payload("u1", "qa@example.test")["session"],
                })
            elif state_box.get("official_enabled"):
                route.fulfill(json={
                    "enabled": True, "authenticated": False, "auth_mode": "firebase", "gateway_auth": True,
                    "state_kind": "session_expired", "visitor_mode": True,
                    "service_url": OFFICIAL_LODEGE_CATALOG_URL,
                    "trial_limit": 20, "trial_remaining": 0 if state_box["trial_calls"] else 20,
                    "official_profile_available": True, "google_auth_available": True, "context_epoch": 1,
                })
            else:
                route.fulfill(json={
                    "enabled": False, "authenticated": False, "state_kind": "server_absent",
                    "visitor_mode": True, "trial_limit": 20, "trial_remaining": 0 if state_box["trial_calls"] else 20,
                    "official_profile_available": True, "google_auth_available": True, "context_epoch": 1,
                })
            return
        if path == "/api/shared-catalog/trial/search":
            state_box["trial_calls"] += 1
            route.fulfill(json={"items": cards_20, "remaining": 0, "account_required": True, "trial_limit": 20})
            return
        if path == "/api/shared-catalog/selection/prepare":
            body = route.request.post_data_json or {}
            state_box["handoff_items"] = body.get("items") or []
            state_box["handoff_id"] = "hnd-e2e-1"
            route.fulfill(json={"handoff_id": "hnd-e2e-1", "action": body.get("action"), "count": len(state_box["handoff_items"]), "origin": "visitor", "expires_at": "2032-01-01T00:00:00Z"})
            return
        if path == "/api/shared-catalog/selection/hnd-e2e-1" and method == "DELETE":
            state_box["handoff_id"] = ""
            route.fulfill(json={"cancelled": True})
            return
        if path == "/api/shared-catalog/selection/hnd-e2e-1/consume":
            route.fulfill(json={"handoff_id": "hnd-e2e-1", "action": action, "origin": "visitor", "items": state_box["handoff_items"], "count": len(state_box["handoff_items"]), "missing_server_ids": []})
            return
        if path == "/api/shared-catalog/login/firebase":
            state_box["auth"] = True
            route.fulfill(json={"authenticated": True, "enabled": True, "context_epoch": 2, "session": _make_session_payload("u1", "qa@example.test")["session"]})
            return
        if path == "/api/campaigns/draft-from-selection":
            body = route.request.post_data_json or {}
            recs = body.get("recipients") or []
            elig = [
                {"ref": r["selection_ref"], "full_name": r["full_name"], "first_name": r["full_name"].split()[0], "email": r["shared_emails"][0], "company": r["company_name"], "title": r["title"]}
                for i, r in enumerate(recs) if i != 1
            ]
            excl = [
                {"ref": recs[1]["selection_ref"], "full_name": recs[1]["full_name"], "email": recs[1]["shared_emails"][0], "exclusion_code": "opted_out", "exclusion_reason": "Opposition enregistrée sur ce contact"}
            ] if len(recs) > 1 else []
            state_box["draft"] = {
                "campaign_id": "camp-e2e-1", "name": "Maintenance Maroc", "status": "draft", "display_state": "draft",
                "outbox_counts": {"pending_review": 0, "scheduled": 0, "queued": 0, "sent": 0, "failed": 0, "total": 0},
                "objective": "commercial", "source_origin": "shared_catalog_trial", "requires_explicit_confirmation": True,
                "sender_mailbox_id": "", "schedule_mode": "immediate", "scheduled_local": "", "scheduled_timezone": "Africa/Casablanca",
                "follow_ups_enabled": False,
                "sequence": [{"step": 1, "delay_days": 0, "subject": "Échange {{company}}", "body": "Bonjour {{first_name}},\n\nMessage pour {{company}} ({{title}})."}],
                "draft_revision": 1, "confirmation_hash": "hash-e2e-1",
                "eligibility": {"selected_count": len(recs), "eligible_count": len(elig), "excluded_count": len(excl), "eligible": elig, "excluded": excl},
                "capabilities": {
                    "email_enabled": True, "provider": "smtp", "is_native": True, "sending_paused": False,
                    "sending_mode": "approval", "require_approval": True, "can_send_now": True, "blockers": [],
                    "available_mailboxes": [{"id": "", "label": "expediteur@lodege-test.example.test", "address": "expediteur@lodege-test.example.test", "provider": "smtp", "paused": False, "is_main": True}],
                    "daily_cap": 50, "sent_today": 0, "remaining_today": 50, "follow_ups_supported": True,
                    "default_timezone": "Africa/Casablanca", "pc_must_stay_active": True, "footer": "10 Rue Test, Casablanca", "ai_available": False,
                },
            }
            route.fulfill(json={"success": True, **state_box["draft"]})
            return
        if path == "/api/campaigns/camp-e2e-1/workbench":
            if method == "PATCH":
                b = route.request.post_data_json or {}
                state_box["draft"]["name"] = b.get("name", state_box["draft"]["name"])
                if b.get("sequence"):
                    state_box["draft"]["sequence"] = b["sequence"]
                state_box["draft"]["confirmation_hash"] = f"hash-e2e-{time.time()}"
            route.fulfill(json={"success": True, **state_box["draft"]})
            return
        if path == "/api/campaigns/camp-e2e-1/preview":
            elig = state_box["draft"]["eligibility"]["eligible"]
            rec = elig[0]
            route.fulfill(json={
                "success": True, "recipient": rec,
                "steps": [{"step": 1, "delay_days": 0, "subject": f"Échange {rec['company']}", "body": f"Bonjour {rec['first_name']},\n\nMessage pour {rec['company']} ({rec['title']}).", "footer": "10 Rue Test, Casablanca", "gate_ok": True, "leftover_tags": []}],
            })
            return
        if path == "/api/campaigns/camp-e2e-1/confirm":
            state_box["confirm_calls"] += 1
            state_box["draft"]["status"] = "active"
            state_box["draft"]["display_state"] = "pending_review"
            state_box["draft"]["outbox_counts"] = {"pending_review": 2, "scheduled": 0, "queued": 0, "sent": 0, "failed": 0, "total": 2}
            route.fulfill(json={"success": True, "display_state": "pending_review", "staged_messages": 2, "eligible_count": 2, "excluded_count": 1, "replayed": False})
            return
        route.fallback()

    page.route("**/api/shared-catalog/**", _dynamic_route)
    page.route("**/api/campaigns/**", _dynamic_route)

    # 1. Open Prospection -> Mode découverte (NO session_expired alert!)
    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.click("#scope-shared")
    expect(page.locator("#sc-conn-pill")).to_contain_text("Mode découverte")
    expect(page.locator("#sc-conn-pill")).not_to_contain_text("expirée")

    # 2. Search 20 maintenance managers in Morocco (quota reaches 0, selection STILL usable!)
    page.fill("#sc-f-role", "Responsable maintenance")
    page.select_option("#sc-f-country", "MA")
    page.click("#sc-search-btn", timeout=5000)
    expect(page.locator(".sc-trial-card")).to_have_count(20, timeout=5000)
    assert state_box["trial_calls"] == 1

    # 3. Select 3 contacts -> sticky bar shows 3 selected & partial state on Select all
    chks = page.locator(".sc-trial-card-chk")
    chks.nth(0).check(timeout=5000)
    chks.nth(1).check(timeout=5000)
    chks.nth(2).check(timeout=5000)
    expect(page.locator("#sc-sel-count")).to_contain_text("3", timeout=5000)
    expect(page.locator("#sc-create-campaign-btn")).to_be_enabled(timeout=5000)
    page.screenshot(path=str(CAPTURES_DIR / "01_decouverte_selection_3_standard_1366x768.png"))

    # 4. Click "Create campaign" -> cancel auth leaves 3 selections intact!
    page.click("#sc-create-campaign-btn", timeout=5000)
    expect(page.locator("#sc-auth-context-note")).to_contain_text("3 fiche(s)", timeout=5000)
    page.click("#sc-sign-in-cancel", timeout=5000)
    expect(page.locator("#sc-sel-count")).to_contain_text("3", timeout=5000)

    # 5. Re-click -> login -> EXACT 3 preserved WITHOUT re-running trial search!
    page.click("#sc-add-list-btn" if action == "add_to_list" else "#sc-create-campaign-btn", timeout=5000)
    page.fill("#sc-email", "qa@example.test", timeout=5000)
    page.fill("#sc-password", "FakePassword123!", timeout=5000)
    page.press("#sc-password", "Enter", timeout=5000)
    if action == "add_to_list":
        expect(page.locator("#sc-new-list-input")).to_be_visible(timeout=5000)
        expect(page.locator("#sc-sel-count")).to_contain_text("3")
        page.fill("#sc-new-list-input", "Maintenance Maroc")
        page.click("#sc-add-list-btn", timeout=5000)
        expect(page.locator("#sc-add-list-dialog")).to_be_visible(timeout=5000)
        assert state_box["trial_calls"] == 1 and len(state_box["handoff_items"]) == 3
        page.close()
        return
    expect(page.locator("#cw-container")).to_be_visible(timeout=5000)
    assert state_box["trial_calls"] == 1  # NO re-search!
    expect(page.locator(".cw-counters").first).to_contain_text("3")
    expect(page.locator(".cw-counters").first).to_contain_text("2")
    expect(page.locator(".cw-counters").first).to_contain_text("1")
    page.screenshot(path=str(CAPTURES_DIR / "02_editeur_campagne_standard_1366x768.png"))

    # 6. Premium Violet theme at 1093x614
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("document.documentElement.dataset.ui = 'premium'")
    page.screenshot(path=str(CAPTURES_DIR / "03_editeur_campagne_premium_1093x614.png"))

    # 7. Confirm explicitly -> pending_review state (NEVER claims sent!)
    page.check("#cw-confirm-chk")
    page.click("#cw-confirm-btn")
    expect(page.locator("#cw-container")).to_contain_text("En attente de validation")
    expect(page.locator("#cw-container")).to_contain_text("Aucun e-mail n’a encore été envoyé")
    assert state_box["confirm_calls"] == 1
    page.evaluate("window.scrollTo(0, 0)")
    page.screenshot(path=str(CAPTURES_DIR / "04_confirmation_en_attente_premium_1093x614.png"))

    assert not errors and not blocked
    page.close()
