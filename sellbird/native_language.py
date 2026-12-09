"""Choose the language used outside the web dashboard."""

from __future__ import annotations

import locale
import os
import sys


def native_language() -> str:
    """Respect an explicit language, then use the operating-system locale."""
    override = os.environ.get("SELLBIRD_LANG", "").strip().lower()
    if override in ("en", "fr"):
        return override

    if sys.platform == "win32":
        import ctypes

        # The UI language can differ from the date/number format in Windows.
        language_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "fr" if language_id & 0x03FF == 0x0C else "en"

    language = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
                or os.environ.get("LANG") or locale.getlocale()[0] or "en")
    return "fr" if language.lower().split("_", 1)[0].split("-", 1)[0].split(".", 1)[0] == "fr" else "en"
