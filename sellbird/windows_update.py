"""User-approved updates for the installed Windows desktop app."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from sellbird.msix_identity import detect_windows_process_identity


logger = logging.getLogger(__name__)
REPOSITORY = "khalid84200/lodege-prospection"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F3D9E2A-6C4B-4D1E-9B8A-2E7F4A1C5D3E}_is1"
VERSION = r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}"
PRODUCT_EXE = "Lodége Prospection.exe"
SETUP_PREFIX = "Lodege-Prospection-Setup-"
LEGACY_PREFIX = "Sellbird-Setup-"
INSTALLER_NAME = re.compile(rf"(?:{SETUP_PREFIX}|{LEGACY_PREFIX})({VERSION})\.exe")
MAX_INSTALLER_SIZE = 1024 * 1024 * 1024
CHECK_INTERVAL = 3600
RETRY_INTERVAL = 900
DOWNLOAD_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
HEADERS = {"User-Agent": "Lodege Prospection Windows updates", "Accept-Encoding": "identity"}
CHECK_FAILED = "Could not check for a Lodége Prospection update. Try again later."
NO_UPDATE = "This update is no longer available. Check for the latest version."
ENGINE_RUNNING = "Stop the Lodége Prospection engine before installing the update."
INSTALLING = "A Lodége Prospection update is already starting."
DOWNLOAD_FAILED = "The installer could not be downloaded or verified. Try again."
LAUNCH_FAILED = "The Windows installer could not be started."
SETUP_FAILED = "The Windows installer did not finish. Try again."
RESTART_REQUIRED = "The update needs a Windows restart."
STARTING = "The Windows installer is starting. Lodége Prospection will reopen after the update."
UNSUPPORTED = "Lodége Prospection updates are available in the installed Windows app."
STORE_MANAGED = "Direct updates are unavailable for this packaged app."
IDENTITY_UNCERTAIN = "Could not confirm the Windows installation channel. Direct updates are disabled."
BAD_VERSION = "The selected version is invalid."


def _direct_update_block_reason() -> str | None:
    """Return a user-facing reason when direct GitHub/Inno updates must not run."""
    if sys.platform != "win32":
        return None
    identity = detect_windows_process_identity()
    if identity.status == "packaged":
        return STORE_MANAGED
    if not identity.allows_direct_update:
        return IDENTITY_UNCERTAIN
    return None


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


@dataclass(frozen=True)
class Installation:
    version: str
    directory: Path


def installed_copy() -> Installation | None:
    """Read the registered per-user installation only if it is this classic executable."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    if _direct_update_block_reason() is not None:
        return None
    import winreg

    try:
        executable = Path(sys.executable).resolve(strict=True)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            version, _ = winreg.QueryValueEx(key, "DisplayVersion")
            folder, _ = winreg.QueryValueEx(key, "InstallLocation")
        if isinstance(version, str) and isinstance(folder, str) and re.fullmatch(VERSION, version):
            directory = Path(folder).resolve(strict=True)
            if executable in (directory / PRODUCT_EXE, directory / "Sellbird.exe"):
                return Installation(version, directory)
    except (OSError, ValueError):
        pass
    return None


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    url: str
    size: int
    sha256: str


def eligible_release(data: dict, current: str) -> Release | None:
    """Accept only a strictly newer stable Windows asset from this repository."""
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        return None
    tag = data.get("tag_name")
    match = re.fullmatch(rf"v({VERSION})-windows", tag) if isinstance(tag, str) else None
    if match is None:
        return None
    version = match[1]
    if _version_key(version) <= _version_key(current):
        return None
    # Only historical releases use the old asset as their primary installer.
    prefix = LEGACY_PREFIX if _version_key(version) < (0, 5, 21) else SETUP_PREFIX
    name = f"{prefix}{version}.exe"
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
    assets = data.get("assets")
    matches = [asset for asset in assets
               if isinstance(asset, dict) and asset.get("name") == name] if isinstance(assets, list) else []
    if len(matches) != 1:
        raise ValueError("Expected one Windows installer")
    asset = matches[0]
    size, digest = asset.get("size"), asset.get("digest")
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != url
            or type(size) is not int or not 0 < size <= MAX_INSTALLER_SIZE
            or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
        raise ValueError("Invalid Windows installer metadata")
    if prefix == SETUP_PREFIX:
        alias = f"{LEGACY_PREFIX}{version}.exe"
        legacy = [a for a in assets if isinstance(a, dict) and a.get("name") == alias]
        if legacy and (len(legacy) != 1 or legacy[0].get("state") != "uploaded"
                       or legacy[0].get("browser_download_url") != url.removesuffix(name) + alias
                       or legacy[0].get("size") != size or legacy[0].get("digest") != digest):
            raise ValueError("The compatibility installer differs from the primary installer")
    return Release(version, name, url, size, digest[7:].lower())


async def _download(client: httpx.AsyncClient, release: Release, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if directory.resolve() != directory:
        raise OSError("The installer staging directory is redirected")
    url = release.url
    for _ in range(4):
        async with client.stream("GET", url) as response:
            if response.is_redirect:
                location = urlsplit(urljoin(url, response.headers.get("location", "")))
                if (location.scheme != "https" or location.hostname not in DOWNLOAD_HOSTS
                        or location.port not in (None, 443) or location.username or location.password):
                    raise ValueError("Unexpected release download redirect")
                url = location.geturl()
                continue
            response.raise_for_status()
            digest = hashlib.sha256()
            size = 0
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as handle:
                partial = Path(handle.name)
                try:
                    async for chunk in response.aiter_bytes(chunk_size=256 * 1024):
                        size += len(chunk)
                        if size > release.size:
                            raise ValueError("Installer is larger than declared")
                        digest.update(chunk)
                        handle.write(chunk)
                    handle.close()
                    if size != release.size or digest.hexdigest() != release.sha256:
                        raise ValueError("Installer checksum or size mismatch")
                    target = directory / release.name
                    os.replace(partial, target)
                    return target
                finally:
                    handle.close()
                    partial.unlink(missing_ok=True)
    raise ValueError("Too many release download redirects")


def _matches_installer_version(installer: Path, version: str) -> bool:
    import pywintypes
    import win32api

    try:
        info = win32api.GetFileVersionInfo(str(installer), "\\")
    except pywintypes.error:
        return False
    major_minor, patch_build = info["ProductVersionMS"], info["ProductVersionLS"]
    return (major_minor >> 16, major_minor & 0xFFFF, patch_build >> 16) == _version_key(version)


def _launch(installer: Path) -> subprocess.Popen:
    import ctypes

    arguments = [
        str(installer), "/CURRENTUSER", "/SP-", "/LANG=french", "/VERYSILENT",
        "/SUPPRESSMSGBOXES", "/NORESTART", "/RESTARTEXITCODE=3010",
        "/NORESTARTAPPLICATIONS", "/CLOSEAPPLICATIONS", "/NOFORCECLOSEAPPLICATIONS",
        "/LOG", "/SELLBIRDUPDATE",
    ]
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("_PYI_")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    # The external installer must use the Windows DLLs, not PyInstaller's copies.
    set_dll_directory = ctypes.windll.kernel32.SetDllDirectoryW
    if not set_dll_directory(None):
        raise OSError("Could not restore normal DLL lookup for Setup")
    try:
        return subprocess.Popen(arguments, cwd=installer.parent, env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    finally:
        set_dll_directory(str(getattr(sys, "_MEIPASS", "")) or None)


class WindowsUpdate:
    """Cache the public check; require a matching version in an owner-approved POST."""

    def __init__(self, installation: Installation, directory: Path):
        self.installation = installation
        self.directory = directory
        self.release: Release | None = None
        self.message = ""
        self.installing = False
        self._process: subprocess.Popen | None = None
        self._setup_message = ""
        self._next_check = 0.0
        self._check_lock = asyncio.Lock()
        if _direct_update_block_reason() is None and directory.resolve() == directory and directory.is_dir():
            for path in directory.glob("*-Setup-*.exe"):
                match = INSTALLER_NAME.fullmatch(path.name)
                if match and _version_key(match[1]) <= _version_key(installation.version):
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        logger.info("A previous update download is still in use.")

    @classmethod
    def for_desktop(cls) -> WindowsUpdate | None:
        if _direct_update_block_reason() is not None:
            return None
        installation = installed_copy()
        appdata = os.environ.get("LOCALAPPDATA")
        if installation and appdata:
            return cls(installation, Path(appdata) / "Sellbird" / "updates")
        return None

    @staticmethod
    def _client() -> httpx.AsyncClient:
        return httpx.AsyncClient(headers=HEADERS, follow_redirects=False, timeout=20.0, trust_env=False)

    async def check(self, *, refresh: bool = False) -> dict:
        block = _direct_update_block_reason()
        if block is not None:
            self.release = None
            return {
                "supported": False,
                "current": self.installation.version,
                "available": None,
                "installing": False,
                "message": block,
            }
        if self._process is not None:
            result = self._process.poll()
            if result is not None:
                self._process = None
                self.installing = False
                if result == 0:
                    current = installed_copy()
                    if current and current.directory == self.installation.directory:
                        self.installation = current
                    self._next_check = 0.0
                else:
                    self._setup_message = RESTART_REQUIRED if result in (8, 3010) else SETUP_FAILED
        async with self._check_lock:
            if refresh or time.monotonic() >= self._next_check:
                try:
                    async with self._client() as client:
                        response = await client.get(LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json"})
                        response.raise_for_status()
                        self.release = eligible_release(response.json(), self.installation.version)
                    self.message = ""
                except (httpx.HTTPError, OSError, ValueError) as error:
                    logger.info("Windows release check failed (%s)", type(error).__name__)
                    self.release = None
                    self.message = CHECK_FAILED
                self._next_check = time.monotonic() + (RETRY_INTERVAL if self.message else CHECK_INTERVAL)

        return {
            "supported": True,
            "current": self.installation.version,
            "available": {"version": self.release.version, "sha256": self.release.sha256} if self.release else None,
            "installing": self.installing,
            "message": self.message or self._setup_message,
        }

    async def install(self, version, sha256, *, engine_running) -> dict:
        block = _direct_update_block_reason()
        if block is not None:
            return {"success": False, "message": block}
        if (not isinstance(version, str) or not re.fullmatch(VERSION, version)
                or not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256)):
            return {"success": False, "message": BAD_VERSION}
        if self.installing:
            return {"success": False, "message": INSTALLING}
        if engine_running():
            return {"success": False, "message": ENGINE_RUNNING}
        if installed_copy() != self.installation:
            return {"success": False, "message": NO_UPDATE}

        self.installing = True
        self._setup_message = ""
        launched = False
        try:
            offered = self.release
            await self.check(refresh=True)
            release = self.release
            if (self.message or not release or release != offered
                    or release.version != version or release.sha256 != sha256):
                return {"success": False, "message": self.message or NO_UPDATE}
            block = _direct_update_block_reason()
            if block is not None:
                return {"success": False, "message": block}
            try:
                async with asyncio.timeout(900):
                    async with self._client() as client:
                        installer = await _download(client, release, self.directory)
            except (httpx.HTTPError, OSError, ValueError) as error:
                logger.warning("Windows update download failed (%s)", type(error).__name__)
                return {"success": False, "message": DOWNLOAD_FAILED}
            if engine_running():
                return {"success": False, "message": ENGINE_RUNNING}
            block = _direct_update_block_reason()
            if block is not None:
                return {"success": False, "message": block}
            if installed_copy() != self.installation:
                return {"success": False, "message": NO_UPDATE}
            if not _matches_installer_version(installer, release.version):
                installer.unlink(missing_ok=True)
                return {"success": False, "message": DOWNLOAD_FAILED}
            block = _direct_update_block_reason()
            if block is not None:
                return {"success": False, "message": block}
            try:
                self._process = _launch(installer)
            except OSError as error:
                logger.warning("Windows update could not launch (%s)", type(error).__name__)
                return {"success": False, "message": LAUNCH_FAILED}
            launched = True
            return {"success": True, "message": STARTING}
        finally:
            if not launched:
                self.installing = False
