"""Mission 21B — Personal lists, tags, bulk actions, campaign handoff & visual matrix (Playwright/Chrome)."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from playwright.sync_api import expect

from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def _fold(s: str) -> str:
    return " ".join(
        "".join(c for c in unicodedata.normalize("NFKD", str(s or "").casefold()) if not unicodedata.combining(c)).split()
    )


class _FakeDirectoryStore:
    """In-memory stateful simulator for /api/directory/* & /api/campaigns/{id}/workbench."""

    def __init__(self) -> None:
        self.cards = [
            {"id": 1, "name": "Nadia Benali", "title": "Responsable maintenance", "company": "Industrie Med", "city": "Tanger", "country": "MA", "industry": "Automobile", "email": "nadia@indus-med.example.test", "state": "unknown", "unsubscribed": "no", "bounced": "no", "locked": [], "updated": "2026-12-01T10:00:01+00:00", "source": "import.csv", "personal": {"saved": 1, "draft": "Brouillon 1", "revision": 2, "bookmark_revision": 2, "drafts": {"commercial": {"draft": "Brouillon 1", "revision": 2}, "application": {"draft": "", "revision": 0}}}},
            {"id": 2, "name": "Karim Mansouri", "title": "Directeur technique", "company": "Atlas Tech", "city": "Rabat", "country": "MA", "industry": "Aéronautique", "email": "karim@atlas.example.test", "state": "unknown", "unsubscribed": "no", "bounced": "no", "locked": [], "updated": "2026-12-01T10:00:02+00:00", "source": "import.csv", "personal": {"saved": 1, "draft": "", "revision": 1, "bookmark_revision": 1, "drafts": {"commercial": {"draft": "", "revision": 0}, "application": {"draft": "Cand 2", "revision": 1}}}},
            {"id": 3, "name": "Claire Dubois", "title": "Responsable RH", "company": "Lyon Indus", "city": "Lyon", "country": "FR", "industry": "Industrie", "email": "claire@lyon-indus.example.test", "state": "unknown", "unsubscribed": "no", "bounced": "no", "locked": [], "updated": "2026-12-01T10:00:03+00:00", "source": "import.csv", "personal": None},
            {"id": 4, "name": "Driss El Amrani", "title": "Chef de site", "company": "Delta Log", "city": "Casablanca", "country": "MA", "industry": "Logistique", "email": "driss@delta.example.test", "state": "unknown", "unsubscribed": "no", "bounced": "no", "locked": [], "updated": "2026-12-01T10:00:04+00:00", "source": "import.csv", "personal": None},
            {"id": 5, "name": "Elise Stop", "title": "DRH", "company": "Sigma SA", "city": "Tanger", "country": "MA", "industry": "Automobile", "email": "elise@sigma.example.test", "state": "blocked", "unsubscribed": "yes", "bounced": "no", "locked": [], "updated": "2026-12-01T10:00:05+00:00", "source": "import.csv", "personal": None},
            {"id": 6, "name": "Fadi SansEmail", "title": "Achats", "company": "Epsilon", "city": "Paris", "country": "FR", "industry": "Énergie", "email": "", "state": "unknown", "unsubscribed": "no", "bounced": "no", "locked": [], "updated": "2026-12-01T10:00:06+00:00", "source": "import.csv", "personal": None},
        ]
        self.lists: dict[str, dict] = {}
        self.list_members: dict[str, set[int]] = {}
        self.tags: dict[str, dict] = {}
        self.tag_members: dict[str, set[int]] = {}
        self.seq = 0
        self.drafts: dict[str, dict] = {}
        self.external_catalog_calls: list[str] = []

    def _lists_out(self) -> list[dict]:
        return sorted(
            [{**l, "member_count": len(self.list_members.get(l["id"], set()))} for l in self.lists.values()],
            key=lambda x: _fold(x["name"]),
        )

    def _tags_out(self) -> list[dict]:
        return sorted(
            [{**t, "card_count": len(self.tag_members.get(t["id"], set()))} for t in self.tags.values()],
            key=lambda x: _fold(x["name"]),
        )

    def _fav_count(self) -> int:
        return sum(1 for c in self.cards if c.get("personal") and c["personal"].get("saved"))

    def _resolve_ids(self, body: dict) -> list[int]:
        if body.get("scope") == "filtered":
            return [c["id"] for c in self._filter(body.get("filters") or {})]
        return [int(i) for i in (body.get("card_ids") or [])]

    def _filter(self, body: dict) -> list[dict]:
        out = []
        lid = body.get("list_id") or ""
        t_ids = body.get("tag_ids") or []
        t_mode = body.get("tag_mode") or "all"
        for c in self.cards:
            if body.get("saved") and not (c.get("personal") and c["personal"].get("saved")):
                continue
            if lid and c["id"] not in self.list_members.get(lid, set()):
                continue
            if t_ids:
                hits = [c["id"] in self.tag_members.get(tid, set()) for tid in t_ids]
                if t_mode == "any" and not any(hits):
                    continue
                if t_mode != "any" and not all(hits):
                    continue
            if body.get("country") and c["country"] != body["country"]:
                continue
            out.append(c)
        return out

    def handle(self, route) -> None:
        url = route.request.url
        action = url.rsplit("/", 1)[-1].split("?", 1)[0]
        body = route.request.post_data_json or {}
        if action == "search":
            matched = self._filter(body)
            items = []
            for c in matched:
                c_lists = [{"id": l["id"], "name": l["name"], "revision": l["revision"]} for l in self.lists.values() if c["id"] in self.list_members.get(l["id"], set())]
                c_tags = [{"id": t["id"], "name": t["name"], "revision": t["revision"]} for t in self.tags.values() if c["id"] in self.tag_members.get(t["id"], set())]
                items.append({**c, "lists": c_lists, "tags": c_tags})
            route.fulfill(json={
                "total": len(matched),
                "companies": len({c["company"] for c in matched}),
                "replies": 0,
                "missing": 0,
                "cities": len(matched),
                "industries": len(matched),
                "countries": {"MA": 4, "FR": 2},
                "page": 1,
                "page_size": 25,
                "items": items,
                "favorites_count": self._fav_count(),
                "personal_lists": self._lists_out(),
                "personal_tags": self._tags_out(),
                "audit": {},
            })
            return
        if action == "lists":
            route.fulfill(json={"lists": self._lists_out(), "tags": self._tags_out(), "favorites_count": self._fav_count()})
            return
        if action == "list_create":
            name = " ".join(str(body.get("name") or "").split())
            norm = _fold(name)
            if not norm:
                route.fulfill(status=400, json={"success": False, "message": "Indiquez un nom de liste."})
                return
            if norm in {"ma liste", "my list", "favoris", "favorites"}:
                route.fulfill(status=409, json={"success": False, "message": "Ce nom est réservé aux favoris « Ma liste »."})
                return
            if any(_fold(l["name"]) == norm for l in self.lists.values()):
                route.fulfill(status=409, json={"success": False, "message": "Une liste personnelle portant ce nom existe déjà."})
                return
            self.seq += 1
            lid = f"plist-{self.seq}"
            self.lists[lid] = {"id": lid, "name": name, "revision": 1}
            self.list_members[lid] = set()
            route.fulfill(json={"list": {**self.lists[lid], "member_count": 0}})
            return
        if action == "list_rename":
            lid = body.get("id")
            name = " ".join(str(body.get("name") or "").split())
            if lid not in self.lists:
                route.fulfill(status=404, json={"success": False, "message": "Liste introuvable."})
                return
            self.lists[lid]["name"] = name
            self.lists[lid]["revision"] += 1
            route.fulfill(json={"list": {**self.lists[lid], "member_count": len(self.list_members[lid])}})
            return
        if action == "list_merge_preview":
            s, t = body["source_id"], body["target_id"]
            sm, tm = self.list_members[s], self.list_members[t]
            ov = len(sm & tm)
            route.fulfill(json={
                "source": self.lists[s],
                "target": self.lists[t],
                "source_count": len(sm),
                "target_count": len(tm),
                "overlap_count": ov,
                "added_count": len(sm) - ov,
                "final_count": len(sm | tm),
            })
            return
        if action == "list_merge":
            s, t = body["source_id"], body["target_id"]
            ov = len(self.list_members[s] & self.list_members[t])
            self.list_members[t] |= self.list_members[s]
            self.lists[t]["revision"] += 1
            src_info = self.lists.pop(s)
            self.list_members.pop(s)
            route.fulfill(json={
                "source": src_info,
                "target": self.lists[t],
                "overlap_count": ov,
                "final_count": len(self.list_members[t]),
            })
            return
        if action == "list_delete":
            lid = body["id"]
            self.lists.pop(lid, None)
            self.list_members.pop(lid, None)
            route.fulfill(json={"deleted_id": lid})
            return
        if action == "list_members_add":
            lid = body["list_id"]
            ids = self._resolve_ids(body)
            before = len(self.list_members[lid])
            self.list_members[lid].update(ids)
            added = len(self.list_members[lid]) - before
            route.fulfill(json={"list_id": lid, "selected_count": len(ids), "added_count": added, "already_count": len(ids) - added, "member_count": len(self.list_members[lid])})
            return
        if action == "list_members_remove":
            lid = body["list_id"]
            ids = self._resolve_ids(body)
            before = len(self.list_members[lid])
            self.list_members[lid].difference_update(ids)
            removed = before - len(self.list_members[lid])
            route.fulfill(json={"list_id": lid, "selected_count": len(ids), "removed_count": removed, "member_count": len(self.list_members[lid])})
            return
        if action == "tag_create":
            name = " ".join(str(body.get("name") or "").split())
            self.seq += 1
            tid = f"ptag-{self.seq}"
            self.tags[tid] = {"id": tid, "name": name, "revision": 1}
            self.tag_members[tid] = set()
            route.fulfill(json={"tag": {**self.tags[tid], "card_count": 0}})
            return
        if action == "tag_delete":
            tid = body["id"]
            self.tags.pop(tid, None)
            self.tag_members.pop(tid, None)
            route.fulfill(json={"deleted_id": tid})
            return
        if action == "tags_apply":
            ids = self._resolve_ids(body)
            added = 0
            for tid in body["tag_ids"]:
                b = len(self.tag_members[tid])
                self.tag_members[tid].update(ids)
                added += len(self.tag_members[tid]) - b
            route.fulfill(json={"selected_count": len(ids), "added_links": added})
            return
        if action == "tags_remove":
            ids = self._resolve_ids(body)
            removed = 0
            for tid in body["tag_ids"]:
                b = len(self.tag_members[tid])
                self.tag_members[tid].difference_update(ids)
                removed += b - len(self.tag_members[tid])
            route.fulfill(json={"selected_count": len(ids), "removed_links": removed})
            return
        if action == "prepare_campaign":
            ids = self._resolve_ids(body)
            chosen = [c for c in self.cards if c["id"] in ids]
            eligible, excluded = [], []
            for c in chosen:
                if c["unsubscribed"] == "yes":
                    excluded.append({"id": c["id"], "name": c["name"], "exclusion_code": "opted_out", "exclusion_reason": "Opposition enregistrée"})
                elif not c["email"]:
                    excluded.append({"id": c["id"], "name": c["name"], "exclusion_code": "missing_email", "exclusion_reason": "Adresse absente"})
                else:
                    eligible.append(c)
            self.seq += 1
            cid = f"camp-wb-sim-{self.seq}"
            obj = "application" if body.get("objective") == "application" else "commercial"
            self.drafts[cid] = {
                "campaign_id": cid,
                "name": "Candidature spontanée" if obj == "application" else "Campagne commerciale",
                "status": "draft",
                "objective": obj,
                "eligible_count": len(eligible),
                "excluded_count": len(excluded),
                "excluded": excluded,
                "draft_recipients": eligible,
                "sequence": [{"step": 1, "delay_days": 0, "subject": "Objet", "body": "Corps"}],
                "requires_explicit_confirmation": True,
                "available_mailboxes": [],
                "sending_blocked": True,
                "sending_mode": "approval",
                "default_timezone": "UTC",
            }
            route.fulfill(json={"success": True, **self.drafts[cid]})
            return
        route.fulfill(json={"titles": []})


def _capture(page, name: str) -> None:
    d = os.getenv("LODEGE_QA_CAPTURE_DIR")
    if not d:
        return
    out = Path(d)
    out.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=out / f"{name}.png", animations="disabled")


def test_21b_lists_tags_merge_bulk_campaign_and_visual_matrix(browser):
    store = _FakeDirectoryStore()
    replies = _base_replies({
        "enabled": True,
        "authenticated": False,
        "state_kind": "unauthenticated",
        "trial_remaining": 0,
        "trial_limit": 20,
    })
    replies["/api/today"] = {"items": [], "paused": "", "stats": {"prospects": 6, "outbox_pending": 0, "outbox_approved": 0, "needs_human": 0}}
    replies["/api/setup-status"] = {"ai_enabled": False, "checks": []}
    replies["/api/sellbird/status"] = {"running": False, "ai_enabled": False}
    replies["/api/agent/report"] = {"day": {}, "log": [], "engine_running": False}
    replies["/api/campaigns"] = []

    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors, external = _setup_routes(page, replies)
    page.route("**/api/directory/*", store.handle)
    page.route("**/api/campaigns/*/workbench", lambda r: r.fulfill(json={"success": True, **(store.drafts.get(r.request.url.split("/")[-2]) or {})}))
    page.route("**/api/shared-catalog/contributions*", lambda r: (store.external_catalog_calls.append(r.request.url), r.fulfill(status=500, json={})))
    page.route("**/api/shared-catalog/trial/search", lambda r: (store.external_catalog_calls.append(r.request.url), r.fulfill(status=500, json={})))

    page.goto(ORIGIN + "/#directory")
    page.evaluate("window.sellbirdI18n.setLang('fr')")
    page.evaluate("setTheme('light')")

    # Navigate to Contacts > Fiches enregistrées
    page.locator('.navitem[data-place="contacts"]').click()
    expect(page.locator("#dir-list")).to_contain_text("Nadia Benali")
    expect(page.locator("#dir-fav-count")).to_have_text("2")

    # Open "Mes listes", test reserved collision, create A, B, and Arabic list
    page.click("#dir-manage-lists-btn")
    expect(page.locator("#dir-lists-dialog")).to_be_visible()
    page.fill("#dir-list-create-name", "Ma liste")
    page.click("#dir-list-create-submit")
    expect(page.locator("#dir-lists-error")).to_contain_text("réservé")

    page.fill("#dir-list-create-name", "Liste A")
    page.click("#dir-list-create-submit")
    expect(page.locator("#dir-lists-items")).to_contain_text("Liste A")

    page.fill("#dir-list-create-name", "Liste B")
    page.click("#dir-list-create-submit")
    expect(page.locator("#dir-lists-items")).to_contain_text("Liste B")

    page.fill("#dir-list-create-name", "الدار البيضاء")
    page.click("#dir-list-create-submit")
    expect(page.locator("#dir-lists-items")).to_contain_text("الدار البيضاء")
    page.keyboard.press("Escape")
    expect(page.locator("#dir-lists-dialog")).to_be_hidden()

    # Select 1, 2, 3 and add to Liste A
    for cid in (1, 2, 3):
        page.locator(f'input.dir-row-chk[data-chk-id="{cid}"]').check()
    expect(page.locator("#dir-sel-summary")).to_contain_text("3 fiches sélectionnées")
    page.click("#dir-bulk-add-list")
    page.locator("#dir-bulk-list-picker .dir-list-row").filter(has_text="Liste A").locator("button").click()
    expect(page.locator("#dir-bulk-feedback")).to_contain_text("3 ajoutée")

    # Select 3, 4, 5 and add to Liste B
    page.click("#dir-sel-clear")
    for cid in (3, 4, 5):
        page.locator(f'input.dir-row-chk[data-chk-id="{cid}"]').check()
    page.click("#dir-bulk-add-list")
    page.locator("#dir-bulk-list-picker .dir-list-row").filter(has_text="Liste B").locator("button").click()
    expect(page.locator("#dir-bulk-feedback")).to_contain_text("3 ajoutée")

    # Create & apply tags, then filter AND
    page.click("#dir-manage-tags-btn")
    page.fill("#dir-tag-create-name", "Priorité")
    page.click("#dir-tag-create-submit")
    expect(page.locator("#dir-tags-items")).to_contain_text("Priorité")
    page.locator("#dir-tags-items .dir-tag-row").filter(has_text="Priorité").locator('[data-tg-apply]').click()
    page.keyboard.press("Escape")

    # Capture FR / Standard / 1366x768
    _capture(page, "contacts_listes_fr_1366_standard")

    # Merge preview A -> B (1 duplicate, 5 distinct)
    page.click("#dir-manage-lists-btn")
    page.locator("#dir-lists-items .dir-list-row").filter(has_text="Liste A").locator("[data-lst-merge]").click()
    tgt_id = next(l["id"] for l in store.lists.values() if l["name"] == "Liste B")
    # A late preview must not enable a destructive action after clearing the target.
    page.evaluate("""() => {
        const original = window.api;
        window.api = async (...args) => {
            const answer = await original(...args);
            if (args[0] === '/api/directory/list_merge_preview') {
                window.api = original;
                await new Promise(resolve => { window.releasePreview = resolve; });
            }
            return answer;
        };
    }""")
    page.select_option("#dir-merge-target", tgt_id)
    page.wait_for_function("typeof window.releasePreview === 'function'")
    page.select_option("#dir-merge-target", "")
    page.evaluate("() => { window.releasePreview(); return new Promise(requestAnimationFrame); }")
    expect(page.locator("#dir-merge-confirm")).to_be_disabled(timeout=1500)
    expect(page.locator("#dir-merge-target")).to_have_value("")
    page.select_option("#dir-merge-target", tgt_id)
    expect(page.locator("#dir-list-merge-box")).to_contain_text("1 doublon")
    expect(page.locator("#dir-list-merge-box")).to_contain_text("Total final : 5")
    _capture(page, "contacts_dialog_fusion_fr_1366_standard")
    page.click("#dir-merge-confirm")
    expect(page.locator("#dir-lists-status")).to_contain_text("5 membre(s) distincts")
    page.keyboard.press("Escape")

    # Filter by Liste B -> shows 5 cards; selection cleared automatically
    page.select_option("#dir-list-filter", tgt_id)
    expect(page.locator("#dir-stats")).to_contain_text("5 personnes")
    expect(page.locator("#dir-sel-summary")).to_contain_text("0 sélectionnée")

    # Open card 3, remove it from Liste B -> 4 members left, contact preserved
    page.locator('.dir-record[data-card-id="3"]').click()
    expect(page.locator("#dir-editor-memberships")).to_contain_text("Liste B")
    page.locator("#dir-editor-memberships [data-ed-rm-list]").click()
    page.locator('#dir-editor [data-close]').click()
    expect(page.locator("#dir-stats")).to_contain_text("4 personnes")

    # Clear list filter -> still 6 contacts & 2 favorites untouched
    page.select_option("#dir-list-filter", "")
    expect(page.locator("#dir-stats")).to_contain_text("6 personnes")
    expect(page.locator("#dir-fav-count")).to_have_text("2")

    # Campaign draft handoff (with opted-out #5 and missing email #6) -> zero sends
    for cid in (1, 2, 5, 6):
        page.locator(f'input.dir-row-chk[data-chk-id="{cid}"]').check()
    # Capture campaign workbench return or re-open Contacts cleanly between checks
    page.click("#dir-bulk-campaign-commercial")
    expect(page.locator("#dir-bulk-feedback")).to_contain_text("2 destinataire(s)")
    expect(page.locator("#dir-bulk-feedback")).to_contain_text("2 exclue(s)")
    page.evaluate("() => { if (typeof goTab === 'function') goTab('contacts-local'); }")
    expect(page.locator("#dir-list")).to_contain_text("Nadia Benali")
    for cid in (1, 2, 5, 6):
        page.locator(f'input.dir-row-chk[data-chk-id="{cid}"]').check()
    page.click("#dir-bulk-campaign-application")
    expect(page.locator("#dir-bulk-feedback")).to_contain_text("2 destinataire(s)")
    page.evaluate("() => { if (typeof goTab === 'function') goTab('contacts-local'); }")
    expect(page.locator("#dir-list")).to_contain_text("Nadia Benali")

    # Zero catalog transfer or quota debit despite visitor at 20/20
    assert not store.external_catalog_calls

    # Visual matrix: EN / Premium / 1093x614 / 100% and 200% zoom
    page.set_viewport_size({"width": 1093, "height": 614})
    page.evaluate("() => { window.sellbirdI18n.setLang('en'); setTheme('dark'); document.documentElement.style.fontSize='100%'; }")
    _capture(page, "contacts_listes_en_1093_premium_100")

    page.evaluate("() => { document.documentElement.style.fontSize='200%'; }")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 2
    tabs = page.locator("#screen-nav .pills")
    expect(tabs).to_be_visible()
    assert tabs.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    _capture(page, "contacts_listes_en_1093_premium_200")

    assert not errors and not external
    page.close()
