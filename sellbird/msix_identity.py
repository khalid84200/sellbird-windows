"""Windows MSIX package identity detection, version mapping, and Store/Test guards.

Uses ``GetCurrentPackageFullName`` on Windows rather than path or registry
heuristics so packaged (Microsoft Store / MSIX), classic (Inno / direct), and
uncertain detections stay strictly separated.
"""

from __future__ import annotations

import ctypes
import re
import sys
from dataclasses import dataclass
from typing import Callable

ERROR_SUCCESS = 0
ERROR_INSUFFICIENT_BUFFER = 122
APPMODEL_ERROR_NO_PACKAGE = 15700

PRODUCT_VERSION_RE = re.compile(r"^(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})$")
MSIX_VERSION_RE = re.compile(r"^(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})$")
PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{2,49}$")

TEST_PACKAGE_NAME = "Lodege.LodegeProspection.TEST"
TEST_PUBLISHER = "CN=Lodege-Test-Unsigned"
TEST_PUBLISHER_DISPLAY_NAME = "Lodége (TEST non signé)"
TEST_DISPLAY_NAME = "Lodége Prospection (TEST)"

_FORBIDDEN_STORE_TOKENS = ("test", "unsigned", "placeholder", "todo", "changeme", "example", "dummy")


@dataclass(frozen=True)
class ProcessIdentity:
    """Observed Windows packaging identity of the running process."""

    status: str  # "packaged" | "classic" | "uncertain" | "non_windows"
    package_full_name: str | None = None
    error_code: int | None = None
    detail: str = ""

    @property
    def allows_direct_update(self) -> bool:
        """Direct GitHub/Inno updates are allowed only for confirmed classic processes."""
        return self.status == "classic"


def _native_get_current_package_full_name() -> tuple[int, str | None]:
    kernel32 = getattr(getattr(ctypes, "windll", None), "kernel32", None)
    fn = getattr(kernel32, "GetCurrentPackageFullName", None)
    if fn is None:
        raise OSError("GetCurrentPackageFullName is unavailable")
    fn.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p]
    fn.restype = ctypes.c_int32

    length = ctypes.c_uint32(0)
    code = int(fn(ctypes.byref(length), None))
    if code == ERROR_INSUFFICIENT_BUFFER:
        if length.value <= 0 or length.value > 1024:
            return code, None
        buf = ctypes.create_unicode_buffer(length.value)
        code = int(fn(ctypes.byref(length), buf))
        if code == ERROR_SUCCESS:
            return code, buf.value
        return code, None
    if code == ERROR_SUCCESS:
        return code, ""
    return code, None


def detect_windows_process_identity(
    *,
    platform: str | None = None,
    getter: Callable[[], tuple[int, str | None]] | None = None,
) -> ProcessIdentity:
    """Detect whether the current process runs inside a Windows MSIX package."""
    active_platform = sys.platform if platform is None else platform
    if active_platform != "win32":
        return ProcessIdentity("non_windows", detail=f"platform={active_platform}")

    query = _native_get_current_package_full_name if getter is None else getter
    try:
        code, full_name = query()
    except (OSError, AttributeError, ValueError, TypeError) as exc:
        return ProcessIdentity("uncertain", detail=f"{type(exc).__name__}: {exc}")

    if code == APPMODEL_ERROR_NO_PACKAGE:
        return ProcessIdentity("classic", error_code=code, detail="APPMODEL_ERROR_NO_PACKAGE")
    if code == ERROR_SUCCESS:
        name = (full_name or "").strip() or None
        return ProcessIdentity("packaged", package_full_name=name, error_code=code, detail="ERROR_SUCCESS")
    if code == ERROR_INSUFFICIENT_BUFFER:
        return ProcessIdentity(
            "packaged",
            package_full_name=None,
            error_code=code,
            detail="ERROR_INSUFFICIENT_BUFFER (package detected, name unreadable)",
        )
    return ProcessIdentity("uncertain", error_code=code, detail=f"unexpected Win32 error {code}")


def product_version_to_msix_version(version: str) -> str:
    """Convert ``X.Y.Z`` to Store-compliant ``(X+1).Y.Z.0``.

    Microsoft Store reserves the 4th component for Store servicing (must be 0)
    and rejects a first component of 0 when submitting a package. Adding 1 to
    the major component guarantees a positive first component, a trailing zero,
    and strict monotonicity across ``0.5.21 -> 0.5.22`` and future versions.
    """
    if not isinstance(version, str):
        raise ValueError("Product version must be a string")
    match = PRODUCT_VERSION_RE.fullmatch(version.strip())
    if not match:
        raise ValueError(f"Invalid product version {version!r}; expected X.Y.Z")
    major, minor, patch = (int(part) for part in match.groups())
    if not (0 <= major <= 65534 and 0 <= minor <= 65535 and 0 <= patch <= 65535):
        raise ValueError(f"Product version {version!r} is out of MSIX bounds")
    return f"{major + 1}.{minor}.{patch}.0"


def parse_msix_version(msix_version: str) -> tuple[int, int, int, int]:
    if not isinstance(msix_version, str):
        raise ValueError("MSIX version must be a string")
    match = MSIX_VERSION_RE.fullmatch(msix_version.strip())
    if not match:
        raise ValueError(f"Invalid MSIX version {msix_version!r}; expected A.B.C.D")
    parts = tuple(int(part) for part in match.groups())
    if any(part > 65535 for part in parts):
        raise ValueError(f"MSIX version {msix_version!r} exceeds uint16 bounds")
    if parts[0] < 1:
        raise ValueError(f"MSIX version {msix_version!r} must have a positive first component")
    if parts[3] != 0:
        raise ValueError(f"MSIX version {msix_version!r} must reserve the fourth component as 0 for the Store")
    return parts  # type: ignore[return-value]


def ensure_monotonic_msix_version(previous_msix: str, next_msix: str) -> None:
    prev = parse_msix_version(previous_msix)
    nxt = parse_msix_version(next_msix)
    if nxt <= prev:
        raise ValueError(f"MSIX version must strictly increase ({previous_msix} -> {next_msix})")


@dataclass(frozen=True)
class MsixIdentity:
    mode: str  # "test" | "store"
    package_name: str
    publisher: str
    publisher_display_name: str
    display_name: str
    short_name: str


def _contains_forbidden_token(value: str) -> bool:
    low = value.lower()
    return any(tok in low for tok in _FORBIDDEN_STORE_TOKENS)


def resolve_msix_identity(
    mode: str,
    *,
    package_name: str = "",
    publisher: str = "",
    publisher_display_name: str = "",
    display_name: str = "",
) -> MsixIdentity:
    """Return validated MSIX identity fields for ``test`` or ``store`` mode."""
    normalized = (mode or "").strip().lower()
    if normalized == "test":
        return MsixIdentity(
            mode="test",
            package_name=TEST_PACKAGE_NAME,
            publisher=TEST_PUBLISHER,
            publisher_display_name=TEST_PUBLISHER_DISPLAY_NAME,
            display_name=TEST_DISPLAY_NAME,
            short_name="Lodége TEST",
        )
    if normalized != "store":
        raise ValueError(f"Unsupported MSIX mode {mode!r}; expected 'test' or 'store'")

    pkg = (package_name or "").strip()
    pub = (publisher or "").strip()
    pub_disp = (publisher_display_name or "").strip()
    disp = (display_name or "").strip()

    if not pkg or not pub or not pub_disp or not disp:
        raise ValueError("Store mode requires PackageName, Publisher, PublisherDisplayName, and DisplayName from Partner Center")
    if pkg == TEST_PACKAGE_NAME or pub == TEST_PUBLISHER or pub_disp == TEST_PUBLISHER_DISPLAY_NAME or disp == TEST_DISPLAY_NAME:
        raise ValueError("Store mode rejects TEST identity values")
    if not PACKAGE_NAME_RE.fullmatch(pkg):
        raise ValueError(f"Invalid Store PackageName {pkg!r}")
    if not pub.startswith("CN=") or len(pub) <= 3:
        raise ValueError(f"Invalid Store Publisher {pub!r}; expected exact Partner Center CN=...")
    for label, value in (
        ("PackageName", pkg),
        ("Publisher", pub),
        ("PublisherDisplayName", pub_disp),
        ("DisplayName", disp),
    ):
        if _contains_forbidden_token(value):
            raise ValueError(f"Store {label} cannot contain test or placeholder values: {value!r}")
    if disp != "Lodége Prospection":
        raise ValueError(f"Store DisplayName must be 'Lodége Prospection', got {disp!r}")

    return MsixIdentity(
        mode="store",
        package_name=pkg,
        publisher=pub,
        publisher_display_name=pub_disp,
        display_name=disp,
        short_name="Lodége Prospection",
    )
