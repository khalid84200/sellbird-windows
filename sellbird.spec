# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Sellbird (Windows Antigravity Edition)."""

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
