"""Offline mode must not bootstrap a model or erase preferences."""
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sellbird import dashboard, main
from sellbird.brain import Brain
from sellbird.config import BrainConfig, load_brain_config
from sellbird.trainer import brain_section
from tests.test_dashboard_live_status import client, env  # noqa: F401


def test_new_profile_opt_in_and_legacy_unchanged():
    template = Path(__file__).resolve().parents[1] / "sellbird.yaml"
    assert not load_brain_config(str(template)).enabled
    assert BrainConfig(provider="codex").enabled


@pytest.mark.parametrize("provider", ["codex", "antigravity", "claude"])
def test_no_provider_quota_or_transport_when_off(provider):
    cfg = BrainConfig(provider=provider, enabled=False)
    transport = AsyncMock()
    brain = Brain(None, cfg, transport=transport)
    assert brain.quota is brain.codex is brain.antigravity is None
    assert asyncio.run(brain.preflight())
    assert not asyncio.run(brain.is_within_budget(2))
    assert asyncio.run(brain.think("test")) == ""
    transport.assert_not_called()
    assert not BrainConfig(**brain_section(cfg)).enabled


def test_no_agent_loop(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(main, "load_config", lambda: SimpleNamespace(brain=BrainConfig(enabled=False)))
    monkeypatch.setattr(main, "Brain", lambda *a: pytest.fail("unexpected agent"))
    asyncio.run(main.heartbeat())


def test_switch_preserves_engine_and_refuses_running_agent(client, tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    path.write_text("brain:\n  provider: codex\n  model: gpt-5\n", encoding="utf-8")
    def read():
        return load_brain_config(str(path))
    monkeypatch.setattr(dashboard, "_resolve_config_file", lambda: path)
    monkeypatch.setattr(dashboard, "_active_brain", read)
    monkeypatch.setattr(dashboard, "_check_sellbird_pid", lambda: 55)
    def select(provider):
        return client.post("/api/settings/brain", json={"provider": provider}).json()["success"]
    assert not select("off")
    assert read().enabled
    monkeypatch.setattr(dashboard, "_check_sellbird_pid", lambda: None)
    assert select("off")
    assert dashboard._active_provider() == "off"
    for action in ("suggest", "preview"):
        assert client.post("/api/offer/" + action, json={}).status_code == 409
    assert not read().enabled and read().model == "gpt-5"
    assert not asyncio.run(dashboard.start_sellbird())["success"]
    monkeypatch.setattr(dashboard, "_check_codex_connection", AsyncMock(return_value={"success": True}))
    assert select("codex")
    assert read().enabled and read().model == "gpt-5"
