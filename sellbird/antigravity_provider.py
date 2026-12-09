"""Antigravity adapter — Sellbird's thinking engine powered by Google Gemini / Antigravity.

Runs each Sellbird prompt through the official ``google-genai`` SDK in pure
text-only mode (no tools, no filesystem access, no shell execution). Because
Sellbird prompts contain untrusted text (prospect replies, scraped web pages),
keeping the model strictly text-only matches Sellbird's security boundary.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field

logger = logging.getLogger("sellbird.antigravity")

DEFAULT_MODEL = "gemini-3.5-flash-lite"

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
    except ImportError as exc:
        raise AntigravityError(
            "Google GenAI SDK is not installed. Run: pip install google-genai",
            kind="setup",
            retryable=False,
        ) from exc


def _resolve_api_key() -> str:
    from dotenv import dotenv_values
    from sellbird.paths import PROJECT_ROOT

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

    def __init__(self, model: str = ""):
        self.model = (model or "").strip() or DEFAULT_MODEL

    def fingerprint(self) -> tuple:
        """Changes when the configured key or model changes."""
        key = _resolve_api_key()
        key_tag = f"len:{len(key)}:{key[-4:]}" if key else "missing"
        return (key_tag, self.model)

    async def preflight(self) -> None:
        """Verify the SDK is installed (no prompt sent)."""
        _import_genai()

    async def run(self, prompt: str, *, timeout: float = 300.0) -> AntigravityResult:
        """Run a single isolated text-only prompt through Gemini."""
        genai, genai_types = _import_genai()
        api_key = _resolve_api_key()
        if not api_key:
            raise AntigravityError(
                "GEMINI_API_KEY is not set. Add GEMINI_API_KEY=... to your .env file "
                "(free key at https://aistudio.google.com/apikey).",
                kind="auth",
                retryable=False,
            )

        started = time.monotonic()

        def _sync_call() -> tuple[str, dict]:
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=_SYSTEM_INSTRUCTIONS,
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
        except asyncio.TimeoutError as exc:
            raise AntigravityError(
                f"Antigravity call timed out after {timeout:.0f}s.",
                kind="transient",
                retryable=True,
            ) from exc
        except asyncio.CancelledError:
            raise
        except AntigravityError:
            raise
        except Exception as exc:
            msg = str(exc) or type(exc).__name__
            lower = msg.lower()
            if any(frag in lower for frag in _AUTH_ERROR_FRAGMENTS):
                raise AntigravityError(
                    f"Antigravity authentication failed: {msg[:300]}",
                    kind="auth",
                    retryable=False,
                ) from exc
            if any(frag in lower for frag in _QUOTA_ERROR_FRAGMENTS):
                raise AntigravityError(
                    f"Antigravity usage limit reached: {msg[:300]}",
                    kind="usage_limit",
                    retryable=False,
                ) from exc
            raise AntigravityError(
                f"Antigravity call failed: {msg[:300]}",
                kind="transient",
                retryable=True,
            ) from exc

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
