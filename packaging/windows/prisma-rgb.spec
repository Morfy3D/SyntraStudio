# -*- mode: python ; coding: utf-8 -*-
# Gera dist/PrismaRGB/PrismaRGB.exe (modo pasta: abre mais rápido que onefile
# e não dispara tantos falsos positivos de antivírus).
# Uso: pyinstaller --noconfirm packaging/windows/prisma-rgb.spec
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent.parent

a = Analysis(
    [str(ROOT / "packaging" / "windows" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "prisma_rgb" / "assets"), "prisma_rgb/assets")],
    hiddenimports=["hid"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PrismaRGB",
    console=False,
    icon=str(ROOT / "packaging" / "windows" / "icon.ico"),
    version=str(ROOT / "build" / "version_info.txt") if (ROOT / "build" / "version_info.txt").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PrismaRGB")
