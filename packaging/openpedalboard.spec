# -*- mode: python ; coding: utf-8 -*-
"""Receita do PyInstaller para o OpenPedalBoard.

Gera uma pasta ``dist/OpenPedalBoard`` com o app e tudo o que ele precisa (Python, Qt,
pedalboard, PortAudio). No macOS gera também ``dist/OpenPedalBoard.app``.

Uso (na raiz do repositório):
    python packaging/make_icons.py
    pyinstaller --noconfirm packaging/openpedalboard.spec
"""

import ctypes.util
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

HERE = Path(SPECPATH)
ICONS = HERE / "build-icons"
VERSION = os.environ.get("OPB_VERSION", "0.2.0")

datas = collect_data_files("openpedalboard")
binaries = []
# rtmidi2 é um módulo compilado: o PyInstaller não vê que ele importa inspect e fnmatch
hiddenimports = ["openpedalboard.pedals", "openpedalboard.gui", "rtmidi2", "inspect", "fnmatch"]

pb_datas, pb_bins, pb_hidden = collect_all("pedalboard")
datas += pb_datas
binaries += pb_bins
hiddenimports += pb_hidden

# No Linux o sounddevice usa a libportaudio do sistema (carregada via ctypes, que o
# PyInstaller não enxerga). Levamos a biblioteca junto para o app rodar sem ela instalada.
if sys.platform.startswith("linux"):
    lib = ctypes.util.find_library("portaudio")
    if lib:
        for folder in ("/usr/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu", "/usr/lib64",
                       "/usr/lib"):
            path = Path(folder) / lib
            if path.exists():
                binaries.append((str(path.resolve()), "."))
                break
    else:
        print("AVISO: libportaudio não encontrada; o app vai depender da do sistema.")

# Módulos grandes do Qt que o app não usa.
excludes = [
    "tkinter",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtQuick3D", "PySide6.QtPdf",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
]

a = Analysis(
    [str(HERE / "launcher.py")],
    pathex=[str(HERE.parent / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = None
if sys.platform == "win32":
    icon = str(ICONS / "openpedalboard.ico")
elif sys.platform == "darwin":
    icon = str(ICONS / "openpedalboard.icns")

exes = [
    EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name="OpenPedalBoard" if sys.platform != "linux" else "openpedalboard",
        console=sys.platform.startswith("linux"),  # no Linux o terminal não aparece sozinho
        icon=icon,
        upx=False,
    )
]
if sys.platform == "win32":
    # Versão de terminal para --list-devices, --check, --render etc.
    exes.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="openpedalboard-cli",
                    console=True, icon=icon, upx=False))

coll = COLLECT(*exes, a.binaries, a.datas, name="OpenPedalBoard", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="OpenPedalBoard.app",
        icon=icon,
        bundle_identifier="io.github.alissonsca.OpenPedalBoard",
        version=VERSION,
        info_plist={
            "CFBundleName": "OpenPedalBoard",
            "CFBundleDisplayName": "OpenPedalBoard",
            "CFBundleShortVersionString": VERSION,
            "NSMicrophoneUsageDescription":
                "O OpenPedalBoard precisa da entrada de áudio para processar seu instrumento.",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
