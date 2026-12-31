"""Windows desktop application entry point for Sellbird (Antigravity edition).

Double-clicking ``Lodége Prospection.exe`` (no CLI arguments) seeds the per-user home
folder (``%APPDATA%\\sellbird``), starts the local FastAPI dashboard on
loopback, and opens it inside a native Windows WebView2 window via PyWebView.

If CLI arguments are supplied (e.g. ``Lodége Prospection.exe status --check`` or
``Lodége Prospection.exe train https://example.com``), execution delegates directly to
``sellbird.cli.main()`` so the same executable works for both GUI and CLI.
"""

from __future__ import annotations

import http.client
import json
import logging
import multiprocessing
import socket
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger("sellbird.win_app")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5555


def _probe_instance(host: str, port: int, timeout: float = 1.0) -> tuple[int, dict | None]:
    """Query ``GET /api/instance`` directly over loopback HTTP (no TLS, no proxies)."""
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request(
            "GET",
            "/api/instance",
            headers={"Host": f"{host}:{port}", "Connection": "close"},
        )
        resp = conn.getresponse()
        body = resp.read()
        payload: dict | None = None
        if resp.status == 200:
            decoded = json.loads(body.decode("utf-8"))
            if isinstance(decoded, dict):
                payload = decoded
        return resp.status, payload
    finally:
        conn.close()


def _find_available_port(host: str = DEFAULT_HOST, preferred: int = DEFAULT_PORT) -> int:
    """Return ``preferred`` if free, otherwise ask the OS for an ephemeral port."""
    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, candidate))
                return int(s.getsockname()[1])
            except OSError:
                continue
    return preferred


def _existing_dashboard_url(data_dir: Path) -> str | None:
    """If a Sellbird dashboard is already running for this home, return its unlock URL."""
    from sellbird import dashboard_instance
    from sellbird.dashboard import dashboard_url

    info = dashboard_instance.read(data_dir)
    if info is None:
        return None
    try:
        status, payload = _probe_instance(info.host, info.port, timeout=2.0)
        if status == 200 and isinstance(payload, dict) and payload.get("instance") == info.instance:
            return dashboard_url(info.host, info.port)
    except Exception:
        return None
    return None


def _wait_for_server_result(host: str, port: int, timeout: float = 20.0) -> tuple[bool, str]:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            status, _payload = _probe_instance(host, port, timeout=1.0)
            if status == 200:
                return True, ""
            last_error = f"HTTP {status}"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(0.15)
    return False, last_error


def _wait_for_server(host: str, port: int, timeout: float = 20.0) -> bool:
    ok, _last_error = _wait_for_server_result(host, port, timeout=timeout)
    return ok


def launch_desktop(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> int:
    """Seed home, ensure dashboard is running, and open the native window."""
    import uvicorn
    import webview

    from sellbird import dashboard, dashboard_instance
    from sellbird.home import bundled_defaults, seed_home
    from sellbird.paths import PROJECT_ROOT
    from sellbird.windows_update import WindowsUpdate

    seed_home(PROJECT_ROOT, bundled_defaults())
    data_dir = PROJECT_ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # Reuse an already running dashboard for this home if present.
    existing_url = _existing_dashboard_url(data_dir)
    server: uvicorn.Server | None = None
    server_thread: threading.Thread | None = None
    owns_instance = False

    try:
        if existing_url is not None:
            url = existing_url
        else:
            dashboard.app.state.windows_update = WindowsUpdate.for_desktop()
            dashboard.app.state.directory_watch = True
            chosen_port = _find_available_port(host, port)
            url = dashboard.dashboard_url(host, chosen_port)
            dashboard_instance.write(
                data_dir, host=host, port=chosen_port, instance=dashboard.INSTANCE_ID
            )
            owns_instance = True

            config = uvicorn.Config(
                dashboard.app,
                host=host,
                port=chosen_port,
                log_level="warning",
                use_colors=False,
                proxy_headers=False,
                server_header=False,
                date_header=False,
            )
            server = uvicorn.Server(config)
            # Prevent uvicorn from installing signal handlers in a non-main thread.
            server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

            server_thread = threading.Thread(target=server.run, name="sellbird-dashboard", daemon=True)
            server_thread.start()

            ready, last_error = _wait_for_server_result(host, chosen_port, timeout=20.0)
            if not ready:
                detail = f" ({last_error})" if last_error else ""
                raise RuntimeError(f"Lodége Prospection did not start on http://{host}:{chosen_port}{detail}")

        # WebView2 otherwise silently cancels CSV downloads. Show its Save As dialog.
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window(
            "Lodége Prospection",
            url,
            width=1280,
            height=840,
            min_size=(960, 640),
        )
        webview.start()
    finally:
        if server is not None:
            server.should_exit = True
        if server_thread is not None:
            server_thread.join(timeout=5.0)
        if owns_instance:
            dashboard_instance.remove(data_dir, instance=dashboard.INSTANCE_ID)
    return 0


def main(argv: list[str] | None = None) -> None:
    multiprocessing.freeze_support()
    args = list(sys.argv[1:] if argv is None else argv)
    # Normalize python-style invocations like `Lodége Prospection.exe -P -m sellbird run`
    while args and args[0] == "-P":
        args.pop(0)
    if len(args) >= 2 and args[0] == "-m" and args[1] == "sellbird":
        args = args[2:]
    if args:
        sys.argv = [sys.argv[0], *args]
        from sellbird.cli import main as cli_main
        cli_main()
        return
    raise SystemExit(launch_desktop())


if __name__ == "__main__":
    main()
