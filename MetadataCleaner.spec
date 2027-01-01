# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir --windowed spec for Metadata Cleaner (Windows x64 portable)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve()
SRC = ROOT / "src"

datas = [
    (str(SRC / "metadata_cleaner" / "assets"), "metadata_cleaner/assets"),
]
binaries = []
hiddenimports = [
    "metadata_cleaner.cli",
    "metadata_cleaner.ui.main_window",
    "metadata_cleaner.ui.queue_model",
    "metadata_cleaner.ui.detail_panel",
    "metadata_cleaner.ui.settings_dialog",
    "metadata_cleaner.ui.workers",
    "metadata_cleaner.ui.themes",
]

for pkg in ("pikepdf", "PIL", "mutagen", "defusedxml", "lxml"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Ensure Qt SVG icon support & Windows platform plugin are collected
hiddenimports += collect_submodules("PySide6.QtSvg")

a = Analysis(
    [str(SRC / "metadata_cleaner" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "unittest",
        "pytest",
        "pytestqt",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MetadataCleaner",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MetadataCleaner",
)
