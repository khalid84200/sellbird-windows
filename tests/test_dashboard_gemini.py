"""Local Gemini setup and connection checks with a stubbed Google client."""

from unittest.mock import AsyncMock

import pytest

import sellbird.dashboard as dash
from sellbird import antigravity_provider, paths
from sellbird.antigravity_provider import AntigravityClient, AntigravityError
from sellbird.config import BrainConfig
from tests.test_dashboard_live_status import client, env  # noqa: F401 (fixtures)


SAVED_KEY = "gemini-key-for-tests"
CANDIDATE_KEY = "gemini-candidate-for-tests"
MODEL = "gemini-test-model"


@pytest.fixture(autouse=True)
def gemini_home(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(dash, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        dash, "_active_brain", lambda: BrainConfig(provider="antigravity", model=MODEL)
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return tmp_path / ".env"


def _gemini_step(client):
    response = client.get("/api/setup-status")
    assert response.status_code == 200
    return next((step for step in response.json()["checks"] if step["id"] == "gemini_key"), None)


def test_dashboard_saves_the_key_without_echoing_or_overwriting_it_with_blank(client, gemini_home):
    gemini_home.write_text("SMTP_HOST=relay.example.test\n", encoding="utf-8")
    settings = client.get("/api/settings").json()
    assert settings["brain_provider"] == "antigravity"
    assert settings["gemini_configured"] is False

    response = client.post("/api/settings/env", json={"GEMINI_API_KEY": f"  {SAVED_KEY}  "})
    assert response.status_code == 200 and response.json()["success"]
    assert SAVED_KEY not in response.text
    assert "SMTP_HOST=relay.example.test" in gemini_home.read_text(encoding="utf-8")
    assert antigravity_provider.resolve_api_key() == SAVED_KEY

    response = client.get("/api/settings")
    assert response.json()["gemini_configured"] is True
    assert SAVED_KEY not in response.text

    response = client.post("/api/settings/env", json={"GEMINI_API_KEY": "  "})
    assert response.status_code == 200 and response.json()["success"]
    assert antigravity_provider.resolve_api_key() == SAVED_KEY


def test_checklist_requires_a_gemini_key_only_for_antigravity(client, gemini_home, monkeypatch):
    step = _gemini_step(client)
    assert step["required"] is True
    assert step["done"] is False
    assert (step["fix"], step["field"]) == ("settings", "gemini-key")

    gemini_home.write_text(f"GOOGLE_API_KEY={SAVED_KEY}\n", encoding="utf-8")
    assert client.get("/api/settings").json()["gemini_configured"] is True
    assert _gemini_step(client)["done"] is True

    monkeypatch.setattr(dash, "_active_brain", lambda: BrainConfig(provider="claude"))
    non_gemini_step = _gemini_step(client)
    assert not non_gemini_step or not non_gemini_step["required"]


@pytest.mark.parametrize("kind", ["auth", "model", "missing"])
def test_checklist_does_not_mark_a_blocked_gemini_connection_ready(
    client, gemini_home, monkeypatch, kind
):
    gemini_home.write_text(f"GEMINI_API_KEY={SAVED_KEY}\n", encoding="utf-8")
    monkeypatch.setattr(dash, "_brain_status", AsyncMock(return_value={
        "provider": "antigravity",
        "status": "paused",
        "kind": kind,
        "reason": "A prior Gemini call failed.",
    }))
    step = _gemini_step(client)
    assert step["required"] is True and step["done"] is False
    assert (step["fix"], step["field"]) == ("settings", "gemini-key")


def test_test_connection_checks_the_selected_model_and_does_not_save_a_candidate(
    client, gemini_home, monkeypatch
):
    initial = f"GEMINI_API_KEY={SAVED_KEY}\n"
    gemini_home.write_text(initial, encoding="utf-8")
    calls = []

    async def fake_test(self, *, api_key=None):
        calls.append((self.model, api_key if api_key is not None else self._key()))

    monkeypatch.setattr(AntigravityClient, "test_connection", fake_test)
    for payload in ({}, {"api_key": f"  {CANDIDATE_KEY}  "}):
        response = client.post("/api/settings/test-gemini", json=payload)
        assert response.status_code == 200 and response.json()["success"]
        assert SAVED_KEY not in response.text and CANDIDATE_KEY not in response.text

    assert calls == [(MODEL, SAVED_KEY), (MODEL, CANDIDATE_KEY)]
    assert gemini_home.read_text(encoding="utf-8") == initial


@pytest.mark.parametrize("kind", ["missing", "auth", "model", "usage_limit", "transient", "setup"])
def test_connection_failure_returns_a_safe_message(client, gemini_home, monkeypatch, kind):
    async def fake_test(self, *, api_key=None):
        raise AntigravityError(f"SDK error included {CANDIDATE_KEY}", kind=kind)

    monkeypatch.setattr(AntigravityClient, "test_connection", fake_test)
    payload = {} if kind == "missing" else {"api_key": CANDIDATE_KEY}
    response = client.post("/api/settings/test-gemini", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["kind"] == kind
    assert data["message"] and "SDK error included" not in data["message"]
    assert CANDIDATE_KEY not in response.text
    assert not gemini_home.exists()


@pytest.mark.parametrize("payload", [[], {"api_key": 1}, {"api_key": "a\nb"}])
def test_invalid_key_input_does_not_make_a_google_call(client, monkeypatch, payload):
    fake_test = AsyncMock()
    monkeypatch.setattr(AntigravityClient, "test_connection", fake_test)
    response = client.post("/api/settings/test-gemini", json=payload)
    assert response.status_code == 400
    assert response.json()["success"] is False
    fake_test.assert_not_awaited()
