"""Tests for the Google Antigravity brain provider integration."""

from types import SimpleNamespace

import pytest

from sellbird import antigravity_provider, paths
from sellbird.antigravity_provider import AntigravityClient, AntigravityError, AntigravityResult
from sellbird.brain import BRAIN_STATUS_KEY, Brain, parse_brain_status
from sellbird.config import BrainConfig
from sellbird.state import StateManager


def test_brain_config_accepts_antigravity():
    cfg = BrainConfig(provider="antigravity", model="gemini-2.5-pro")
    assert cfg.provider == "antigravity"
    assert cfg.model == "gemini-2.5-pro"


@pytest.mark.asyncio
async def test_antigravity_preflight_succeeds(tmp_path, monkeypatch):
    monkeypatch.setattr(antigravity_provider, "_import_genai", lambda: (object(), object()))
    monkeypatch.setattr(antigravity_provider, "resolve_api_key", lambda: "gemini-test-key")
    state = StateManager(str(tmp_path / "sellbird.db"))
    await state.init_db()
    brain = Brain(state, BrainConfig(provider="antigravity"))
    assert brain.provider_label == "Antigravity"
    problem = await brain.preflight()
    assert problem == ""


@pytest.mark.asyncio
async def test_antigravity_preflight_keeps_the_engine_paused_without_a_key(tmp_path, monkeypatch):
    monkeypatch.setattr(antigravity_provider, "_import_genai", lambda: (object(), object()))
    monkeypatch.setattr(antigravity_provider, "resolve_api_key", lambda: "")
    state = StateManager(str(tmp_path / "sellbird.db"))
    await state.init_db()
    brain = Brain(state, BrainConfig(provider="antigravity"))

    assert "Gemini API key" in await brain.preflight()
    status = parse_brain_status(await state.get_setting(BRAIN_STATUS_KEY))
    assert status["provider"] == "antigravity" and status["status"] == "paused"
    assert status["kind"] == "missing"


@pytest.mark.asyncio
async def test_antigravity_recovers_only_after_testing_the_replacement_key(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-old-key")
    monkeypatch.setattr(antigravity_provider, "_import_genai", lambda: (object(), object()))
    state = StateManager(str(tmp_path / "sellbird.db"))
    await state.init_db()
    brain = Brain(state, BrainConfig(provider="antigravity"))
    probes = []

    async def fake_run(self, prompt, *, timeout):
        raise AntigravityError("Google rejected the Gemini API key.", kind="auth")

    async def verify(self, *, api_key=None):
        probes.append(self._key())
        if self._key() != "gemini-working-key":
            raise AntigravityError("Google rejected the Gemini API key.", kind="auth")

    monkeypatch.setattr(AntigravityClient, "run", fake_run)
    monkeypatch.setattr(AntigravityClient, "test_connection", verify)
    assert await brain.think("Test without customer data", max_retries=0) == ""
    assert await brain.preflight() and probes == []

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-replaced-invalid-key")
    assert await brain.preflight()
    assert parse_brain_status(await state.get_setting(BRAIN_STATUS_KEY))["status"] == "paused"

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-working-key")
    assert await brain.preflight() == ""
    assert not brain.paused_reason
    assert parse_brain_status(await state.get_setting(BRAIN_STATUS_KEY))["status"] == "ok"
    assert probes == ["gemini-replaced-invalid-key", "gemini-working-key"]


@pytest.mark.asyncio
async def test_antigravity_revalidates_a_persisted_pause_after_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(antigravity_provider, "_import_genai", lambda: (object(), object()))
    monkeypatch.setattr(antigravity_provider, "resolve_api_key", lambda: "gemini-test-key")
    state = StateManager(str(tmp_path / "sellbird.db"))
    await state.init_db()
    config = BrainConfig(provider="antigravity")
    await Brain(state, config)._mark_unavailable(
        AntigravityError("Google rejected the Gemini API key.", kind="auth")
    )
    tested = []

    async def reject(self, *, api_key=None):
        tested.append(self.model)
        raise AntigravityError("Google rejected the Gemini API key.", kind="auth")

    monkeypatch.setattr(AntigravityClient, "test_connection", reject)
    brain = Brain(state, config)
    assert await brain.preflight()
    assert tested == [brain.antigravity.model]
    assert parse_brain_status(await state.get_setting(BRAIN_STATUS_KEY))["status"] == "paused"


@pytest.mark.asyncio
@pytest.mark.parametrize(("provider_code", "kind"), [
    (401, "auth"), (403, "auth"), (404, "model"), (429, "usage_limit"), (503, "transient"),
])
async def test_antigravity_connection_probe_classifies_errors_without_disclosing_key(
    monkeypatch, provider_code, kind
):
    candidate = "gemini-private-key-for-tests"

    class FakeProviderError(Exception):
        code = provider_code

    class FakeClient:
        def __init__(self, *, api_key, **kwargs):
            assert api_key == candidate
            self.models = SimpleNamespace(generate_content=self.generate)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def generate(self, *, model, contents, config):
            assert model == "gemini-test-model"
            assert contents == "Reply with OK."
            assert config["max_output_tokens"] == 64
            raise FakeProviderError(f"Internal response for {candidate}")

    monkeypatch.setattr(antigravity_provider, "_import_genai", lambda: (
        SimpleNamespace(Client=FakeClient),
        SimpleNamespace(HttpOptions=dict, GenerateContentConfig=dict),
    ))
    client = AntigravityClient("gemini-test-model")
    with pytest.raises(AntigravityError) as error:
        await client.test_connection(api_key=candidate)
    assert error.value.kind == kind
    assert candidate not in str(error.value)
    assert error.value.__cause__ is None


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
