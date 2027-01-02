import hashlib
from unittest.mock import MagicMock

import httpx
import pytest

from sellbird import dashboard, windows_update as updates
from tests.test_dashboard_live_status import client, env  # noqa: F401


INSTALLER = b"sample installer"
DIGEST = hashlib.sha256(INSTALLER).hexdigest()
OFFER = {"version": "0.5.8", "sha256": DIGEST}


def published_release():
    name = "Sellbird-Setup-0.5.8.exe"
    return {
        "tag_name": "v0.5.8-windows", "draft": False, "prerelease": False,
        "assets": [{
            "name": name, "state": "uploaded", "size": len(INSTALLER), "digest": f"sha256:{DIGEST}",
            "browser_download_url": f"https://github.com/{updates.REPOSITORY}/releases/download/v0.5.8-windows/{name}",
        }],
    }


@pytest.fixture
def channel(tmp_path, monkeypatch):
    installed = updates.Installation("0.5.7", tmp_path / "installed")
    updater = updates.WindowsUpdate(installed, tmp_path / "downloads")
    release = published_release()
    expected_url = release["assets"][0]["browser_download_url"]
    cdn = "https://release-assets.githubusercontent.com/fixture"
    events = []
    config = {"redirect": cdn, "content": INSTALLER, "engine": False, "start_engine": False}

    def request(req):
        url = str(req.url)
        events.append(url)
        if url == updates.LATEST_RELEASE_URL:
            return httpx.Response(200, json=release)
        if url == expected_url:
            return httpx.Response(302, headers={"Location": config["redirect"]})
        assert url == cdn
        config["engine"] = config["start_engine"]
        return httpx.Response(200, content=config["content"])

    monkeypatch.setattr(updater, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(request)))
    monkeypatch.setattr(updates, "installed_copy", lambda: installed)
    monkeypatch.setattr(updates, "_matches_installer_version", lambda path, version: version == OFFER["version"])
    launch = MagicMock()
    launch.return_value.poll.return_value = None
    monkeypatch.setattr(updates, "_launch", launch)
    monkeypatch.setattr(dashboard.app.state, "windows_update", updater, raising=False)
    monkeypatch.setattr(dashboard, "_check_sellbird_pid", lambda: 123 if config["engine"] else None)
    return updater, release, config, events, launch


def branded_release():
    tag = "v0.5.21-windows"
    base = f"https://github.com/{updates.REPOSITORY}/releases/download/{tag}/"
    assets = []
    for prefix in ("Lodege-Prospection", "Sellbird"):
        name = f"{prefix}-Setup-0.5.21.exe"
        assets.append(dict(published_release()["assets"][0], name=name, browser_download_url=base + name))
    return dict(published_release(), tag_name=tag, assets=assets)


def test_renamed_repository_only():
    assert updates.LATEST_RELEASE_URL == "https://api.github.com/repos/khalid84200/lodege-prospection/releases/latest"
    data = branded_release()
    for asset in data["assets"]:
        asset["browser_download_url"] = asset["browser_download_url"].replace(
            "/lodege-prospection/", "/unrelated-repository/"
        )
    with pytest.raises(ValueError):
        updates.eligible_release(data, "0.5.20")


def test_new_installer_is_canonical_even_with_identical_compatibility_copy():
    data = branded_release()
    for current in ("0.5.8", "0.5.20"):
        release = updates.eligible_release(data, current)
        assert release.name == "Lodege-Prospection-Setup-0.5.21.exe"
        assert release.sha256 == DIGEST
    assert updates.eligible_release(data, "0.5.21") is None
    data["assets"].pop()
    assert updates.eligible_release(data, "0.5.20").name.startswith("Lodege-")


@pytest.mark.parametrize("change", ["legacy_only", "other_hash", "url", "duplicate"])
def test_rejects_missing_or_conflicting_compatibility_release(change):
    data = branded_release()
    assets = data["assets"]
    if change == "legacy_only":
        del assets[0]
    elif change == "other_hash":
        assets[1]["digest"] = "sha256:" + "0" * 64
    elif change == "url":
        assets[0]["browser_download_url"] = assets[1]["browser_download_url"]
    else:
        assets.append(assets[1])
    with pytest.raises(ValueError):
        updates.eligible_release(data, "0.5.20")


def test_update_cache_only_cleans_known_obsolete_installers(tmp_path):
    old = tmp_path / "Sellbird-Setup-0.5.20.exe"
    current = tmp_path / "Lodege-Prospection-Setup-0.5.21.exe"
    unrelated = tmp_path / "Other-Setup-0.5.20.exe"
    newer = tmp_path / "Lodege-Prospection-Setup-0.5.22.exe"
    for path in (old, current, unrelated, newer):
        path.touch()
    updates.WindowsUpdate(updates.Installation("0.5.21", tmp_path), tmp_path)
    assert set(tmp_path.iterdir()) == {unrelated, newer}


def test_ignores_older_equal_or_prerelease():
    release = published_release()
    assert updates.eligible_release(release, "0.5.8") is None
    assert updates.eligible_release(release, "0.6.0") is None
    release["prerelease"] = True
    assert updates.eligible_release(release, "0.5.7") is None


def test_check_only_then_owner_confirmation_installs_the_verified_file(client, channel):
    updater, _, _, events, launch = channel
    assert client.get("/api/windows-update").json()["available"] == OFFER
    assert client.get("/api/windows-update").json()["current"] == "0.5.7"
    assert events == [updates.LATEST_RELEASE_URL]
    assert not updater.directory.exists()
    launch.assert_not_called()

    assert client.post("/api/windows-update/install", json=OFFER).json()["success"]
    launch.assert_called_once()
    assert launch.call_args.args[0].read_bytes() == INSTALLER
    assert client.post("/api/windows-update/install", json=OFFER).json()["message"] == updates.INSTALLING
    assert not client.post("/api/sellbird/start").json()["success"]

    launch.return_value.poll.return_value = 7
    status = client.get("/api/windows-update").json()
    assert not status["installing"] and status["message"] == updates.SETUP_FAILED


def test_requires_an_observed_unchanged_release(client, channel):
    _, release, _, events, launch = channel
    assert not client.post("/api/windows-update/install", json=OFFER).json()["success"]
    client.get("/api/windows-update")
    release["assets"][0]["digest"] = "sha256:" + "1" * 64
    assert not client.post("/api/windows-update/install", json=OFFER).json()["success"]
    assert set(events) == {updates.LATEST_RELEASE_URL}
    launch.assert_not_called()


def test_completed_setup_refreshes_the_registered_version(client, channel, monkeypatch):
    updater, _, _, _, launch = channel
    client.get("/api/windows-update")
    assert client.post("/api/windows-update/install", json=OFFER).json()["success"]
    upgraded = updates.Installation(OFFER["version"], updater.installation.directory)
    monkeypatch.setattr(updates, "installed_copy", lambda: upgraded)
    launch.return_value.poll.return_value = 0

    status = client.get("/api/windows-update").json()
    assert not status["installing"] and not status["message"]
    assert status["current"] == upgraded.version
    assert status["available"] is None


@pytest.mark.parametrize("change", ["redirect", "hash", "truncated", "running"])
def test_invalid_download_or_newly_active_engine_cannot_start_setup(client, channel, change):
    updater, _, config, events, launch = channel
    client.get("/api/windows-update")
    if change == "redirect":
        config["redirect"] = "https://example.invalid/installer"
    if change == "hash":
        config["content"] = b"x" * len(INSTALLER)
    if change == "truncated":
        config["content"] = INSTALLER[:-1]
    if change == "running":
        config["start_engine"] = True
    response = client.post("/api/windows-update/install", json=OFFER).json()
    assert not response["success"]
    assert response["message"] == (updates.ENGINE_RUNNING if change == "running" else updates.DOWNLOAD_FAILED)
    assert "https://example.invalid/installer" not in events
    assert not updater.installing
    assert not list(updater.directory.glob("*.part"))
    launch.assert_not_called()


def test_engine_already_running_defers_without_a_download(client, channel):
    _, _, config, events, launch = channel
    client.get("/api/windows-update")
    config["engine"] = True
    assert client.post("/api/windows-update/install", json=OFFER).json()["message"] == updates.ENGINE_RUNNING
    assert events == [updates.LATEST_RELEASE_URL]
    launch.assert_not_called()


def test_install_is_not_available_via_agent_or_an_unauthenticated_request(client, channel, monkeypatch, tmp_path):
    _, _, _, events, launch = channel
    monkeypatch.setattr(dashboard.agent_token_store, "path", tmp_path / "agent-token")
    dashboard.agent_token_store.configure(tmp_path / "agent-token")
    agent = dashboard.agent_token_store.get()
    assert client.post("/api/windows-update/install", json=OFFER,
                       headers={"Authorization": f"Bearer {agent}"}).status_code == 403
    assert client.post("/api/windows-update/install", json=OFFER,
                       headers={"Authorization": ""}).status_code == 401
    assert not events
    launch.assert_not_called()
