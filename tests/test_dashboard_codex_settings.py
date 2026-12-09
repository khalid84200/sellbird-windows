"""Select the installed Codex engine without signing in or drafting mail."""

from unittest.mock import AsyncMock

import pytest
import yaml

from sellbird import codex, dashboard
from sellbird.config import load_brain_config
from tests.test_dashboard_live_status import client, env  # noqa: F401


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "sellbird.yaml"
    path.write_text(
        "brain:\n  provider: antigravity\n  model: gemini-example\n"
        "channels:\n  email:\n    provider: smtp\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard, "_resolve_config_file", lambda: path)
    monkeypatch.setattr(dashboard, "_active_brain", lambda: load_brain_config(str(path)))
    monkeypatch.setattr(codex, "find_codex", lambda: "official-codex.exe")
    return path


def test_codex_preflight_and_selection_are_separate(client, config_file, monkeypatch):
    preflight = AsyncMock()
    monkeypatch.setattr(codex.CodexClient, "preflight", preflight)
    assert client.get("/api/settings").json()["brain_provider"] == "antigravity"

    assert client.post("/api/settings/test-codex", json={}).json()["success"]
    assert load_brain_config(str(config_file)).provider == "antigravity"

    assert client.post("/api/settings/brain", json={"provider": "codex"}).json()["success"]
    assert preflight.await_count == 2
    assert client.get("/api/settings").json()["brain_provider"] == "codex"
    settings = yaml.safe_load(config_file.read_text(encoding="utf-8"))
    assert settings["channels"]["email"]["provider"] == "smtp"
    assert load_brain_config(str(config_file)).model == ""


def test_failed_preflight_keeps_existing_provider(client, config_file, monkeypatch):
    before = config_file.read_bytes()
    monkeypatch.setattr(codex.CodexClient, "preflight", AsyncMock(
        side_effect=codex.CodexError("No Codex login at auth.json", kind="setup")
    ))
    result = client.post("/api/settings/brain", json={"provider": "codex"}).json()
    assert not result["success"] and result["kind"] == "auth"
    assert config_file.read_bytes() == before


def test_windows_login_uses_chatgpt_in_dedicated_home(tmp_path, monkeypatch):
    if not hasattr(codex.subprocess, "CREATE_NEW_CONSOLE"):
        pytest.skip("Requires Windows process flags")
    monkeypatch.setattr(codex, "_PLATFORM", "win32")
    monkeypatch.setattr(codex, "find_codex", lambda: "official-codex.exe")
    monkeypatch.setattr(codex, "check_cli_version", lambda path: codex.SUPPORTED_CODEX_VERSIONS[0])
    monkeypatch.setattr(codex, "native_codex_home", lambda: tmp_path / "login")
    launched = {}
    monkeypatch.setattr(codex.subprocess, "Popen", lambda args, **kwargs: launched.update(args=args, **kwargs))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-should-not-be-inherited")

    codex.launch_windows_login()

    assert launched["args"][-1] == "login"
    assert 'forced_login_method="chatgpt"' in launched["args"]
    assert 'chatgpt_base_url="https://chatgpt.com/backend-api/"' in launched["args"]
    assert launched["env"]["CODEX_HOME"] == str(tmp_path / "login")
    assert "OPENAI_API_KEY" not in launched["env"]
