"""Search-intention helpers for the Sellbird Shared Catalog Windows client (Mission 11).

Strict production rules:
- ZERO hardcoded fictitious/demo companies or decision-makers in client production code.
- The Windows PC submits ONLY a sanitized search intention to the server; the server owns
  external connectors, multi-page collection jobs, atomic mutualization, and checkpoints.
- Reads, suggestions, sorting, and pagination NEVER trigger external collection.
- `search_criteria` is NEVER promoted as an observed entity fact.
"""

from __future__ import annotations

from typing import Any

_PUBLIC_CRITERIA_KEYS = ("country", "city", "role", "industry", "query")


def sanitize_public_criteria(criteria: dict[str, Any] | None) -> dict[str, str]:
    """Keep strictly public search filters (strip blank values and any private metadata)."""
    if not isinstance(criteria, dict):
        return {}
    cleaned: dict[str, str] = {}
    for key in _PUBLIC_CRITERIA_KEYS:
        raw = criteria.get(key)
        if isinstance(raw, str) and raw.strip():
            cleaned[key] = raw.strip()
    if "country" in cleaned:
        cleaned["country"] = cleaned["country"].upper()[:2]
    return cleaned
