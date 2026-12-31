"""Run the team wizard through the real local routes, replacing only the remote client."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect

from sellbird import shared_catalog_routes as routes
from sellbird.import_parser import apply_mapping_to_rows, build_xlsx_bytes, parse_import_file
from tests.test_card_host import browser  # noqa: F401
from tests.test_mission03_lot_c import ORIGIN, _base_replies, _setup_routes


def test_import_rejects_silent_truncation_and_invalid_exclusion():
    with pytest.raises(ValueError, match="5 000"):
        parse_import_file(file_name="long.csv", raw_bytes=b"Company;Country\n" + b"Atlas;MA\n" * 5001)
    with pytest.raises(ValueError, match="invalide"):
        routes._extract_import_rows_from_body({
            "file_name": "test.csv", "content_base64": "Q29tcGFueTtDb3VudHJ5CkF0bGFzO01BCg==",
            "excluded_row_numbers": [88],
        })


@pytest.mark.parametrize("columns,values,expected", [
    ("Company City;Work City", "Rabat;Tanger", "Tanger"),
    ("City;Company City", "Tanger;Rabat", "Tanger"),
    ("Company City", "Rabat", None),
    ("Ville du siège;Ville de travail", "Rabat;Tanger", "Tanger"),
])
def test_team_import_does_not_infer_workplace_from_hq(columns, values, expected):
    raw = f"Company;{columns}\nAtelier;{values}\n".encode()
    parsed = parse_import_file(file_name="team.csv", raw_bytes=raw)
    row, = apply_mapping_to_rows(parsed, parsed.suggested_mapping)
    assert row.get("work_city") == expected and "Rabat" not in str(row)


def test_team_xlsx_exclusion_on_second_page(browser, monkeypatch, tmp_path):
    from sellbird import dashboard
    monkeypatch.setattr(dashboard, "DB_PATH", tmp_path / "sellbird.db")
    page = browser.new_page(viewport={"width": 1366, "height": 768}, locale="fr")
    page.set_default_timeout(8000)
    sent = []
    session = {"active_team_id": "t1", "active_team_role": "team_admin", "email": "u@test.ma",
               "teams": [{"team_id": "t1", "team_name": "Atlas", "role": "team_admin"}]}
    replies = _base_replies({"enabled": True, "authenticated": True, "context_epoch": 1, "session": session})
    for path in ("lists", "imports/templates", "imports/batches"):
        replies["/api/shared-catalog/" + path] = {"items": []}

    def preview(payload, **kwargs):
        sent.append((payload, kwargs))
        return {"preview_hash": "chosen", "total_rows": len(payload["rows"]), "new_rows": len(payload["rows"]),
                "duplicate_rows": 0, "error_count": 0, "shared_preview": [], "private_preview": [],
                "country_breakdown": {}, "exclusions": []}

    def commit(payload, **kwargs):
        sent.append((payload, kwargs))
        return {"batch_id": "test", "counters": {"created": len(payload["rows"])}, "error_rows": []}

    client = SimpleNamespace(preview_import=preview, commit_import=commit)
    monkeypatch.setattr(routes, "_get_client", lambda request: client)

    def local(route):
        body = route.request.post_data_json

        async def read_body():
            return body

        request = SimpleNamespace(state=SimpleNamespace(principal="user"), json=read_body)
        handler = getattr(routes, "shared_catalog_import_" + route.request.url.rsplit("/", 1)[1])
        with ThreadPoolExecutor(max_workers=1) as executor:
            response = executor.submit(asyncio.run, handler(request)).result(timeout=8)
        route.fulfill(status=response.status_code, content_type="application/json", body=response.body)

    for path in ("parse", "preview", "commit"):
        replies["/api/shared-catalog/imports/" + path] = local
    errors, blocked = _setup_routes(page, replies)
    q = page.locator
    try:
        rows = [["Entreprise", "Email", "Company City", "Work City", "Full Name", "Website", "Notes"], ["", ""]] + [
            [f"Atelier {n}", f"a{n}@atlas.test", "Rabat", "Tanger", f"Test {n}", "atlas.test", "PRIVATE_NOTE"] for n in range(1, 44)]
        page.goto(f"{ORIGIN}/#directory")
        page.evaluate("sellbirdProspection.refreshStatus()")
        q("#sc-import-options").click()
        q("#import-team").click()
        q("#sc-wiz-file").set_input_files({
            "name": "test.xlsx", "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "buffer": build_xlsx_bytes({"Feuille": rows})})
        expect(q("#sc-wiz-raw-preview")).to_contain_text("43")
        forward = q("#sc-wiz-next")
        forward.click()
        expect(q("#sc-wiz-mapping-alerts")).to_contain_text("ville du siège")
        expect(q('[data-map-col="Company City"]')).to_have_value("ignore")
        expect(q('[data-map-col="Work City"]')).to_have_value("work_city")
        q("#sc-rows-next").click()
        q('[data-keep-row="44"]').uncheck()
        q("#sc-rows-prev").click()
        q("#sc-rows-next").click()
        expect(q('[data-keep-row="44"]')).not_to_be_checked()
        for _ in range(3):
            forward.click()
        q("#sc-wiz-confirm-chk").check()
        forward.click()
        expect(q("#sc-wiz-step-6")).to_be_visible()
        # Preview at step 3, recheck the duplicate strategy at step 5, then commit once.
        assert len(sent) == 3
        assert [payload.get("confirmed", False) for payload, _ in sent] == [False, False, True]
        assert sent[0][0]["rows"] == sent[1][0]["rows"] == sent[2][0]["rows"]
        assert sent[-1][0]["expected_preview_hash"] == "chosen"
        for payload, opts in sent:
            assert payload["source_code"] == "user_import_lodege_pro_v1"
            assert "PRIVATE_NOTE" not in str(payload)
            assert opts["expected_team_id"] == "t1"
            assert "content_base64" not in payload and "review_rows" not in payload
            assert [row["row_number"] for row in payload["rows"]] == [*range(3, 44), 45]
            assert "a42@atlas.test" not in str(payload)
            assert "Rabat" not in str(payload)
            assert all(row["work_city"] == "Tanger" for row in payload["rows"])
        assert not blocked and not errors
    finally:
        page.close()
