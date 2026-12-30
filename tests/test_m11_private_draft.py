import pytest

from tests.test_outbox_native import seed_prospect, state  # noqa: F401


@pytest.mark.asyncio
async def test_bulk_approval_leaves_manual_draft_private(state):
    pid = await seed_prospect(state)
    fields = dict(prospect_id=pid, to_email="a@example.invalid", subject="Local", body="Test", send_at="")
    manual = await state.add_outbox_item(**fields, provider="manual_draft", campaign_id="manual:application:1")
    regular = await state.add_outbox_item(**fields, campaign_id="normal")
    assert manual and regular
    assert await state.approve_outbox() == 1
    assert [row["id"] for row in await state.get_outbox(status="approved")] == [regular]
    assert [row["id"] for row in await state.get_outbox(status="pending_review")] == [manual]
