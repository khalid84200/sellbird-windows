"""Tests for Windows MSIX identity detection and direct-update channel separation."""

from __future__ import annotations

import asyncio
import sys
from unittest.mock import MagicMock

import pytest

from sellbird import msix_identity as mid
from sellbird import windows_update as updates


def test_native_get_current_package_full_name_on_classic_windows():
    if sys.platform != "win32":
        pytest.skip("Windows-only native API check")
    ident = mid.detect_windows_process_identity()
    assert ident.status == "classic"
    assert ident.error_code == mid.APPMODEL_ERROR_NO_PACKAGE
    assert ident.allows_direct_update is True


def test_detect_identity_states():
    assert mid.detect_windows_process_identity(
        platform="win32", getter=lambda: (mid.APPMODEL_ERROR_NO_PACKAGE, None)
    ).status == "classic"

    pkg = mid.detect_windows_process_identity(
        platform="win32", getter=lambda: (mid.ERROR_SUCCESS, "Lodege.App_1.5.21.0_x64__abc")
    )
    assert pkg.status == "packaged" and pkg.allows_direct_update is False
    assert pkg.package_full_name == "Lodege.App_1.5.21.0_x64__abc"

    buf_err = mid.detect_windows_process_identity(
        platform="win32", getter=lambda: (mid.ERROR_INSUFFICIENT_BUFFER, None)
    )
    assert buf_err.status == "packaged" and buf_err.allows_direct_update is False

    bad = mid.detect_windows_process_identity(platform="win32", getter=lambda: (5, None))
    assert bad.status == "uncertain" and bad.allows_direct_update is False

    def boom():
        raise OSError("boom")

    err = mid.detect_windows_process_identity(platform="win32", getter=boom)
    assert err.status == "uncertain" and err.allows_direct_update is False

    assert mid.detect_windows_process_identity(platform="linux").status == "non_windows"


@pytest.mark.parametrize(
    "status,expected_msg",
    [
        ("packaged", updates.STORE_MANAGED),
        ("uncertain", updates.IDENTITY_UNCERTAIN),
    ],
)
def test_packaged_or_uncertain_blocks_for_desktop_cache_check_and_install(tmp_path, monkeypatch, status, expected_msg):
    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        updates,
        "detect_windows_process_identity",
        lambda: mid.ProcessIdentity(status=status, package_full_name="Lodege.TEST" if status == "packaged" else None),
    )

    # Simulated coexisting Inno cache file must NOT be touched or deleted
    cache = tmp_path / "Sellbird" / "updates"
    cache.mkdir(parents=True)
    cached_setup = cache / "Sellbird-Setup-0.5.20.exe"
    cached_setup.write_bytes(b"old-setup")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert updates.installed_copy() is None
    assert updates.WindowsUpdate.for_desktop() is None
    assert cached_setup.exists()

    # Even if an updater instance was already constructed, init/check/install are blocked
    updater = updates.WindowsUpdate(updates.Installation("0.5.21", tmp_path / "app"), cache)
    assert cached_setup.exists()  # cache NOT cleaned

    client_mock = MagicMock(side_effect=AssertionError("Network must never be called"))
    launch_mock = MagicMock(side_effect=AssertionError("Setup must never be launched"))
    monkeypatch.setattr(updater, "_client", client_mock)
    monkeypatch.setattr(updates, "_launch", launch_mock)

    check_res = asyncio.run(updater.check(refresh=True))
    assert check_res["supported"] is False
    assert check_res["available"] is None
    assert check_res["message"] == expected_msg
    client_mock.assert_not_called()

    install_res = asyncio.run(
        updater.install("0.5.22", "0" * 64, engine_running=lambda: False)
    )
    assert install_res == {"success": False, "message": expected_msg}
    client_mock.assert_not_called()
    launch_mock.assert_not_called()


@pytest.mark.parametrize("new_status, reason", [
    ("packaged", updates.STORE_MANAGED),
    ("uncertain", updates.IDENTITY_UNCERTAIN),
])
@pytest.mark.parametrize("transition", ["after_refresh", "after_download", "before_launch"])
def test_prelaunch_guard_blocks_if_identity_becomes_packaged_or_uncertain(
    tmp_path, monkeypatch, new_status, reason, transition
):
    import hashlib
    import httpx

    payload = b"fake-installer"
    digest = hashlib.sha256(payload).hexdigest()
    release_json = {
        "tag_name": "v0.5.22-windows",
        "draft": False,
        "prerelease": False,
        "assets": [{
            "name": "Lodege-Prospection-Setup-0.5.22.exe",
            "state": "uploaded",
            "size": len(payload),
            "digest": f"sha256:{digest}",
            "browser_download_url": f"https://github.com/{updates.REPOSITORY}/releases/download/v0.5.22-windows/Lodege-Prospection-Setup-0.5.22.exe",
        }],
    }
    state = {"status": "classic"}
    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(
        updates,
        "detect_windows_process_identity",
        lambda: mid.ProcessIdentity(status=state["status"]),
    )
    installed = updates.Installation("0.5.21", tmp_path / "installed")
    monkeypatch.setattr(updates, "installed_copy", lambda: installed)
    def check_installer(path, version):
        if transition == "before_launch":
            state["status"] = new_status
        return True

    monkeypatch.setattr(updates, "_matches_installer_version", check_installer)
    launch = MagicMock()
    monkeypatch.setattr(updates, "_launch", launch)

    updater = updates.WindowsUpdate(installed, tmp_path / "dl")

    def transport(req):
        url = str(req.url)
        if url == updates.LATEST_RELEASE_URL:
            if transition == "after_refresh" and updater.release:
                state["status"] = new_status
            return httpx.Response(200, json=release_json)
        assert transition != "after_refresh", "Must stop before downloading the installer"
        if transition == "after_download":
            state["status"] = new_status
        return httpx.Response(200, content=payload)

    monkeypatch.setattr(updater, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(transport)))
    assert asyncio.run(updater.check(refresh=True))["available"]["version"] == "0.5.22"
    res = asyncio.run(updater.install("0.5.22", digest, engine_running=lambda: False))
    assert res == {"success": False, "message": reason}
    launch.assert_not_called()
