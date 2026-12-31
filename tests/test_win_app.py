"""Unit tests for Windows desktop launcher (sellbird.desktop.win_app) and build guard."""

from __future__ import annotations

import json
import ssl
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sellbird import dashboard_instance
from sellbird.desktop import win_app

REPO_ROOT = Path(__file__).resolve().parent.parent


def _start_instance_server(instance_id: str, status_code: int = 200):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/api/instance":
                body = json.dumps({"instance": instance_id}).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread


def test_probe_and_wait_ignore_proxies_and_never_touch_ssl(monkeypatch):
    def _boom_ssl(*args, **kwargs):
        raise FileNotFoundError("codex-rejected-cas.pem")

    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    monkeypatch.setattr(ssl, "SSLContext", _boom_ssl)
    monkeypatch.setattr(ssl, "create_default_context", _boom_ssl)

    httpd, thread = _start_instance_server("inst-abc")
    try:
        port = httpd.server_address[1]
        status, payload = win_app._probe_instance("127.0.0.1", port, timeout=2.0)
        assert status == 200
        assert payload == {"instance": "inst-abc"}
        assert win_app._wait_for_server("127.0.0.1", port, timeout=2.0) is True
        ok, err = win_app._wait_for_server_result("127.0.0.1", port, timeout=2.0)
        assert ok is True
        assert err == ""
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2.0)


def test_wait_for_server_result_reports_last_http_error():
    httpd, thread = _start_instance_server("inst-err", status_code=503)
    try:
        port = httpd.server_address[1]
        ok, err = win_app._wait_for_server_result("127.0.0.1", port, timeout=0.35)
        assert ok is False
        assert err == "HTTP 503"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2.0)


def test_existing_dashboard_url_validates_instance_without_ssl_or_httpx(tmp_path, monkeypatch):
    def _boom_ssl(*args, **kwargs):
        raise FileNotFoundError("codex-rejected-cas.pem")

    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setattr(ssl, "SSLContext", _boom_ssl)

    httpd, thread = _start_instance_server("match-id")
    try:
        port = httpd.server_address[1]
        dashboard_instance.write(tmp_path, host="127.0.0.1", port=port, instance="match-id")
        url = win_app._existing_dashboard_url(tmp_path)
        assert url is not None
        assert url.startswith(f"http://127.0.0.1:{port}/")

        dashboard_instance.write(tmp_path, host="127.0.0.1", port=port, instance="wrong-id")
        assert win_app._existing_dashboard_url(tmp_path) is None
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2.0)


def test_launch_desktop_cleans_up_server_and_instance_on_startup_timeout(tmp_path, monkeypatch):
    from sellbird import dashboard, home, paths, windows_update

    events: dict[str, object] = {"joined": False, "should_exit": False, "removed": False}

    class FakeConfig:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

    class FakeServer:
        def __init__(self, config):
            self.config = config
            self._should_exit = False

        @property
        def should_exit(self):
            return self._should_exit

        @should_exit.setter
        def should_exit(self, value: bool):
            self._should_exit = value
            events["should_exit"] = value

        def install_signal_handlers(self):
            return None

        def run(self):
            return None

    class FakeThread:
        def __init__(self, target, name, daemon):
            self.target = target
            self.name = name
            self.daemon = daemon

        def start(self):
            events["started"] = True

        def join(self, timeout=None):
            events["joined"] = True
            events["join_timeout"] = timeout

    fake_uvicorn = types.SimpleNamespace(Config=FakeConfig, Server=FakeServer)
    fake_webview = types.SimpleNamespace(
        settings={},
        create_window=lambda *a, **kw: events.setdefault("window_created", True),
        start=lambda: events.setdefault("webview_started", True),
    )

    monkeypatch.setitem(sys.modules, "uvicorn", fake_uvicorn)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(home, "bundled_defaults", lambda: None)
    monkeypatch.setattr(home, "seed_home", lambda *a, **kw: [])
    monkeypatch.setattr(windows_update.WindowsUpdate, "for_desktop", classmethod(lambda cls: None))
    monkeypatch.setattr(win_app, "_existing_dashboard_url", lambda _d: None)
    monkeypatch.setattr(win_app, "_find_available_port", lambda _h, _p: 54321)
    monkeypatch.setattr(win_app.threading, "Thread", FakeThread)
    monkeypatch.setattr(
        win_app,
        "_wait_for_server_result",
        lambda _h, _p, timeout=20.0: (False, "ConnectionRefusedError: refused"),
    )

    orig_remove = dashboard_instance.remove

    def _tracked_remove(data_dir, *, instance):
        events["removed"] = True
        return orig_remove(data_dir, instance=instance)

    monkeypatch.setattr(dashboard_instance, "remove", _tracked_remove)

    with pytest.raises(RuntimeError) as exc_info:
        win_app.launch_desktop(host="127.0.0.1", port=54321)

    msg = str(exc_info.value)
    assert msg.startswith("Lodége Prospection did not start on http://127.0.0.1:54321")
    assert "ConnectionRefusedError: refused" in msg
    assert events["started"] is True
    assert events["should_exit"] is True
    assert events["joined"] is True
    assert events["removed"] is True
    assert not (tmp_path / "data" / dashboard_instance.INFO_NAME).exists()
    assert "window_created" not in events
    assert "webview_started" not in events
    assert dashboard_instance.read(tmp_path / "data") is None
    assert dashboard.INSTANCE_ID


def test_sellbird_spec_guards_against_patched_codex_ssl():
    spec_text = (REPO_ROOT / "sellbird.spec").read_text(encoding="utf-8")
    assert "codex-rejected-cas.pem" in spec_text
    assert "ssl.create_default_context()" in spec_text
