# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller: genera dist/ArchivoCronologico/ (carpeta con el programa).
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "packaging" / "lanzador.py")],
    pathex=[str(ROOT / "src")],
    binaries=collect_dynamic_libs("pyzbar"),
    datas=[(str(ROOT / "config"), "config")],
    hiddenimports=[
        "hj_archivo.selftest", "pyzbar.pyzbar", "pymupdf", "openpyxl",
        "watchdog.observers.read_directory_changes", "watchdog.observers.winapi", "watchdog.observers.polling",
    ],
    excludes=["tkinter", "matplotlib", "pytest", "IPython", "PySide6.QtWebEngineCore", "PySide6.QtQml",
              "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="ArchivoCronologico",
    console=False,
    icon=str(ROOT / "packaging" / "icono.ico"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ArchivoCronologico", upx=False)
