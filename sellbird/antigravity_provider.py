"""Antigravity adapter — Sellbird's thinking engine powered by Google Gemini / Antigravity.

Runs each Sellbird prompt through the official ``google-genai`` SDK in pure
text-only mode (no tools, no filesystem access, no shell execution). Because
Sellbird prompts contain untrusted text (prospect replies, scraped web pages),
keeping the model strictly text-only matches Sellbird's security boundary.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("sellbird.antigravity")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
GEMINI_CONNECTION_MESSAGES = {
    "missing": "Enter a Gemini API key to continue.",
    "auth": "Google rejected the Gemini API key. Check it in Google AI Studio.",
    "model": "The configured Gemini model is unavailable for this key.",
    "usage_limit": "Gemini quota exceeded. Check your Google AI Studio project.",
    "setup": "The Google GenAI SDK is unavailable.",
    "transient": "Could not reach Gemini. Try again.",
}

_SYSTEM_INSTRUCTIONS = (
    "You are Sellbird's reasoning engine. Follow the user's instructions carefully "
    "and respond with text only. Do not attempt to call tools, read files, or run commands."
)

_AUTH_ERROR_FRAGMENTS = (
    "unauthenticated",
    "unauthorized",
    "invalid api key",
    "api key not valid",
    "api_key_invalid",
    "access_token_type_unsupported",
    "permission_denied",
    "401",
)

_QUOTA_ERROR_FRAGMENTS = (
    "resource_exhausted",
    "quota",
    "rate limit",
    "too many requests",
    "429",
)


class AntigravityError(Exception):
    """Typed error raised by the Antigravity adapter."""

    def __init__(self, message: str, *, kind: str = "transient", retryable: bool = False):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable


@dataclass
class AntigravityResult:
    text: str
    model: str = ""
    duration_ms: int = 0
    session_id: str = ""
    usage: dict = field(default_factory=lambda: {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_creation_tokens": 0,
        "cost_usd": 0.0,
    })


def _import_genai():
    try:
        from google import genai
        from google.genai import types as genai_types
        return genai, genai_types
    except ImportError:
        raise AntigravityError(
            GEMINI_CONNECTION_MESSAGES["setup"],
            kind="setup",
        ) from None


def valid_gemini_api_key(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", value))


def resolve_api_key(env_file: Path | None = None) -> str:
    from dotenv import dotenv_values
    from sellbird.paths import PROJECT_ROOT

    if env_file is None:
        env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        vals = dotenv_values(env_file)
        for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = (vals.get(var) or "").strip()
            if val:
                return val
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = (os.environ.get(var) or "").strip()
        if val:
            return val
    return ""


class AntigravityClient:
    """Isolated text-only client backed by ``google.genai.Client``."""

    def __init__(self, model: str = "", *, api_key: str | None = None):
        self.model = (model or "").strip() or DEFAULT_MODEL
        self._api_key = api_key

    def _key(self) -> str:
        return self._api_key if self._api_key is not None else resolve_api_key()

    @staticmethod
    def _require_key(key: str) -> None:
        if not key:
            raise AntigravityError(GEMINI_CONNECTION_MESSAGES["missing"], kind="missing")

    def fingerprint(self) -> tuple:
        """Changes when the configured key or model changes."""
        return hashlib.sha256(self._key().encode()).digest(), self.model

    async def preflight(self) -> None:
        """Check local dependencies and credentials without contacting Google."""
        _import_genai()
        self._require_key(self._key())

    async def test_connection(self, *, api_key: str | None = None) -> None:
        """Probe the configured model with a fixed prompt and no workspace data."""
        key = self._key() if api_key is None else api_key
        await self._generate("Reply with OK.", key, timeout=15, max_output_tokens=64)

    async def run(self, prompt: str, *, timeout: float = 300.0) -> AntigravityResult:
        """Run a single isolated text-only prompt through Gemini."""
        return await self._generate(prompt, self._key(), timeout=timeout)

    async def _generate(
        self, prompt: str, api_key: str, *, timeout: float, max_output_tokens: int | None = None,
    ) -> AntigravityResult:
        self._require_key(api_key)
        genai, genai_types = _import_genai()

        started = time.monotonic()

        def _sync_call() -> tuple[str, dict]:
            with genai.Client(api_key=api_key, vertexai=False, http_options=genai_types.HttpOptions(
                timeout=int(timeout * 1000),
            )) as client:
                resp = client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=genai_types.GenerateContentConfig(
                        system_instruction=_SYSTEM_INSTRUCTIONS,
                        max_output_tokens=max_output_tokens,
                    ),
                )
            text = (getattr(resp, "text", None) or "").strip()
            usage_dict = {
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_read_tokens": 0,
                "cache_creation_tokens": 0,
                "cost_usd": 0.0,
            }
            meta = getattr(resp, "usage_metadata", None)
            if meta is not None:
                usage_dict["input_tokens"] = int(getattr(meta, "prompt_token_count", 0) or 0)
                usage_dict["output_tokens"] = int(getattr(meta, "candidates_token_count", 0) or 0)
                usage_dict["cache_read_tokens"] = int(
                    getattr(meta, "cached_content_token_count", 0) or 0
                )
            return text, usage_dict

        try:
            text, usage = await asyncio.wait_for(asyncio.to_thread(_sync_call), timeout=timeout)
        except asyncio.TimeoutError:
            raise AntigravityError(GEMINI_CONNECTION_MESSAGES["transient"], retryable=True) from None
        except asyncio.CancelledError:
            raise
        except AntigravityError:
            raise
        except Exception as exc:
            code = getattr(exc, "code", None)
            lower = str(exc).lower()
            if code in (401, 403) or any(frag in lower for frag in _AUTH_ERROR_FRAGMENTS):
                kind = "auth"
            elif code == 404 or "not_found" in lower:
                kind = "model"
            elif code == 429 or any(frag in lower for frag in _QUOTA_ERROR_FRAGMENTS):
                kind = "usage_limit"
            else:
                kind = "transient"
            # SDK errors can contain request URLs or credentials. Keep only
            # the classification in logs, application status and responses.
            raise AntigravityError(GEMINI_CONNECTION_MESSAGES[kind], kind=kind,
                                   retryable=kind == "transient") from None

        duration_ms = int((time.monotonic() - started) * 1000)
        return AntigravityResult(
            text=text,
            model=self.model,
            duration_ms=duration_ms,
            usage=usage,
        )


class AntigravityQuotaClient:
    """Placeholder quota client; Sellbird falls back to daily call counts."""

    async def get_utilization(self) -> dict | None:
        return None
