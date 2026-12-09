# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Sellbird Windows."""

import hashlib
import json
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "sellbird" / "web"), "sellbird/web"),
    (str(ROOT / "prompts"), "share/sellbird/prompts"),
    (str(ROOT / "skills"), "share/sellbird/skills"),
    (str(ROOT / "sellbird.yaml"), "share/sellbird"),
    (str(ROOT / ".env.example"), "share/sellbird"),
]
# Treat the separately launched Codex executable as data: PyInstaller must
# preserve the bytes of the exact upstream binary verified by Sellbird.
codex_assets = json.loads((ROOT / "scripts" / "windows_codex_assets.json").read_text(encoding="utf-8"))
for name, asset in codex_assets.items():
    source = ROOT / "build" / "codex-windows" / name
    if not source.is_file():
        raise SystemExit(f"Missing bundled Codex asset {name}. Run scripts/prepare_windows_codex.ps1.")
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != asset["sha256"]:
            raise SystemExit(f"Bundled Codex asset {name} differs from the upstream checksum.")
    datas.append((str(source), "sellbird/vendor"))

binaries = []
hiddenimports = [
    "sellbird.antigravity_provider",
    "sellbird.desktop.win_app",
    "sellbird.desktop.tray",
    "sellbird.desktop.login_item",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "aiosqlite",
    "keyring.backends.Windows",
    # PyWin32 loads this when FILETIME values are returned to Python.
    "win32timezone",
]

for pkg in ("google.genai", "google.antigravity", "webview", "pythonnet", "clr_loader", "pystray"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

hiddenimports += collect_submodules("sellbird")

a = Analysis(
    [str(ROOT / "sellbird" / "desktop" / "win_app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "numpy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Sellbird",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Sellbird",
)
