# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build definition for Shelby Recovery Tool 2.2.

Build with::

    python -m PyInstaller --clean --noconfirm Shelby_Recovery_Tool.spec

``tools`` and ``assets`` are embedded in the single-file executable.  No
Windows driver packages ship with the build; install the vendor USB driver on
the target machine separately.
"""

from pathlib import Path

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "tools"), "tools"),
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "config"), "config"),
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=["PySide6.QtSvg"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Shelby_Recovery_Tool_v2.2",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icons" / "app.ico"),
    version=str(ROOT / "version_info.txt"),
)
