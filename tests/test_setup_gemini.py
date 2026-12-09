"""The interactive wizard verifies Gemini credentials before saving them."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from sellbird import antigravity_provider, setup
from sellbird.config import BrainConfig


@pytest.fixture
def wizard(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(setup, "CONFIG_FILE", tmp_path / "sellbird.yaml")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("SELLBIRD_LANG", "en")
    wizard = setup.SetupWizard()
    wizard.brain_config = BrainConfig(provider="antigravity")
    monkeypatch.setattr(wizard, "_check_python_packages", Mock())
    return wizard


@pytest.mark.asyncio
async def test_setup_keeps_a_working_key_without_prompting(wizard, monkeypatch):
    setup.ENV_FILE.write_text("GOOGLE_API_KEY=fixture_existing\n", encoding="utf-8")
    probe = AsyncMock()
    ask = Mock(side_effect=AssertionError("The existing key already works"))
    monkeypatch.setattr(antigravity_provider.AntigravityClient, "test_connection", probe)
    monkeypatch.setattr(setup, "_ask", ask)

    await wizard._check_antigravity()

    assert wizard.antigravity_ready
    assert wizard.env_vars == {}
    probe.assert_awaited_once_with(api_key="fixture_existing")
    ask.assert_not_called()


@pytest.mark.asyncio
async def test_setup_masks_replacement_and_saves_only_after_a_successful_check(wizard, monkeypatch, capsys):
    original = "GEMINI_API_KEY=fixture_old\nSMTP_HOST=mail.example.test\n"
    setup.ENV_FILE.write_text(original, encoding="utf-8")
    probe = AsyncMock(side_effect=[
        antigravity_provider.AntigravityError("unsafe provider error fixture_old", kind="auth"),
        None,
    ])
    ask = Mock(side_effect=["contains whitespace", "fixture_new"])
    monkeypatch.setattr(antigravity_provider.AntigravityClient, "test_connection", probe)
    monkeypatch.setattr(setup, "_ask", ask)

    await wizard._check_antigravity()

    assert wizard.antigravity_ready
    assert wizard.env_vars == {"GEMINI_API_KEY": "fixture_new"}
    assert [call.kwargs["api_key"] for call in probe.await_args_list] == ["fixture_old", "fixture_new"]
    assert all(call.kwargs["secret"] for call in ask.call_args_list)
    assert setup.ENV_FILE.read_text(encoding="utf-8") == original
    output = capsys.readouterr().out
    assert "Google rejected the Gemini API key." in output
    assert "fixture_old" not in output and "fixture_new" not in output

    wizard._write_env()
    assert setup.ENV_FILE.read_text(encoding="utf-8") == (
        "GEMINI_API_KEY=fixture_new\nSMTP_HOST=mail.example.test\n"
    )


@pytest.mark.asyncio
async def test_setup_can_continue_explicitly_without_claiming_gemini_is_ready(wizard, monkeypatch, capsys):
    probe = AsyncMock()
    monkeypatch.setattr(antigravity_provider.AntigravityClient, "test_connection", probe)
    monkeypatch.setattr(setup, "_ask", Mock(return_value=""))
    proceed = Mock(return_value=True)
    monkeypatch.setattr(setup, "_ask_yes_no", proceed)
    monkeypatch.setattr(setup, "_offer_connect", Mock())

    await wizard._check_antigravity()
    await wizard._print_summary()

    assert not wizard.antigravity_ready
    assert wizard.env_vars == {}
    assert not setup.ENV_FILE.exists()
    probe.assert_not_awaited()
    proceed.assert_called_once_with("Continue anyway?", default=False)
    output = capsys.readouterr().out
    assert "Gemini is not connected." in output
    assert "– Gemini connection" in output
    assert "I'm ready." not in output


@pytest.mark.asyncio
async def test_website_training_can_use_key_held_in_memory(wizard, monkeypatch):
    class Trainer:
        def __init__(self, brain_config):
            self.brain = SimpleNamespace(antigravity=None)

        async def train(self, url, config_file):
            assert url == "https://example.test"
            assert self.brain.antigravity._key() == "fixture_staged"
            assert not setup.ENV_FILE.exists()
            return {"persona": {}}

    monkeypatch.setattr("sellbird.trainer.Trainer", Trainer)
    monkeypatch.setattr(setup, "_ask", Mock(side_effect=["url", "https://example.test"]))
    wizard.antigravity_ready = True
    wizard.env_vars["GEMINI_API_KEY"] = "fixture_staged"

    await wizard._setup_product()

    assert wizard.config == {"persona": {}}
