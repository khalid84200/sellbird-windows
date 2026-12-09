"""Tests for the Google Antigravity brain provider integration."""

import pytest

from sellbird.antigravity_provider import AntigravityClient, AntigravityResult
from sellbird.brain import Brain
from sellbird.config import BrainConfig
from sellbird.state import StateManager


def test_brain_config_accepts_antigravity():
    cfg = BrainConfig(provider="antigravity", model="gemini-2.5-pro")
    assert cfg.provider == "antigravity"
    assert cfg.model == "gemini-2.5-pro"


@pytest.mark.asyncio
async def test_antigravity_preflight_succeeds(tmp_path, monkeypatch):
    import sellbird.antigravity_provider as ag_mod

    monkeypatch.setattr(ag_mod, "_import_genai", lambda: (object(), object()))
    state = StateManager(str(tmp_path / "sellbird.db"))
    await state.init_db()
    brain = Brain(state, BrainConfig(provider="antigravity"))
    assert brain.provider_label == "Antigravity"
    problem = await brain.preflight()
    assert problem == ""


@pytest.mark.asyncio
async def test_antigravity_think_records_usage(tmp_path, monkeypatch):
    state = StateManager(str(tmp_path / "sellbird.db"))
    await state.init_db()
    brain = Brain(state, BrainConfig(provider="antigravity"))

    async def fake_run(self, prompt: str, *, timeout: float = 300.0):
        assert "SELLBIRD_READY" in prompt
        return AntigravityResult(
            text="SELLBIRD_READY",
            model="antigravity-test",
            duration_ms=42,
            usage={
                "input_tokens": 10,
                "output_tokens": 5,
                "cache_read_tokens": 0,
                "cache_creation_tokens": 0,
                "cost_usd": 0.0,
            },
        )

    monkeypatch.setattr(AntigravityClient, "run", fake_run)

    reply = await brain.think("Respond with: SELLBIRD_READY", agent="scout", task="test")
    assert reply == "SELLBIRD_READY"
    assert await state.get_usage_today("antigravity") == 1
    summary = await state.get_state_summary()
    assert summary["usage_today_by_provider"]["antigravity"] == 1


def test_connect_detects_and_installs_antigravity(tmp_path):
    from sellbird import connect, mcp_install

    (tmp_path / ".gemini" / "antigravity").mkdir(parents=True)
    rows = connect.agent_states(home=tmp_path, env={}, which=lambda _: None)
    names = [r["agent"] for r in rows]
    assert "antigravity" in names
    agy_row = next(r for r in rows if r["agent"] == "antigravity")
    assert agy_row["state"] == "not_connected"

    res = connect.apply_one("antigravity", "connect", home=tmp_path, env={}, which=lambda _: None)
    assert res["success"] is True

    cfg_path = mcp_install.antigravity_config_path(home=tmp_path)
    assert cfg_path.is_file()
    rows_after = connect.agent_states(home=tmp_path, env={}, which=lambda _: None)
    agy_after = next(r for r in rows_after if r["agent"] == "antigravity")
    assert agy_after["state"] == "connected"

    rm = connect.apply_one("antigravity", "remove", home=tmp_path, env={}, which=lambda _: None)
    assert rm["success"] is True
    rows_removed = connect.agent_states(home=tmp_path, env={}, which=lambda _: None)
    assert next(r for r in rows_removed if r["agent"] == "antigravity")["state"] == "not_connected"
