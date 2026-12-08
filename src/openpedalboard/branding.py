"""Identidade visual: ícone do app e atalho no menu do Linux (.desktop).

Este módulo não importa Qt, então ``--install-desktop`` funciona sem abrir a interface.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

APP_ID = "io.github.alissonsca.OpenPedalBoard"
ICON_NAME = "openpedalboard"
ICON_DIR = Path(__file__).resolve().parent / "gui" / "icons"
# 16–24 px usam a versão simplificada (só a onda); o pedal completo fica ilegível ali.
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)


def icon_files() -> dict[int, Path]:
    """Tamanho → PNG do ícone empacotado com o app."""
    return {s: ICON_DIR / f"{ICON_NAME}-{s}.png" for s in ICON_SIZES}


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _exec_command() -> str:
    """Comando que abre a interface, de preferência o script do ambiente atual."""
    bindir = Path(sys.executable).parent
    for name in ("openpedalboard-gui", "openpedalboard"):
        script = bindir / name
        if script.exists():
            return _quote(str(script))
        found = shutil.which(name)
        if found:
            return _quote(found)
    return f"{_quote(sys.executable)} -m openpedalboard"


def _quote(arg: str) -> str:
    # Regras de aspas da especificação Desktop Entry.
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in arg)
    return f'"{escaped}"'


def desktop_entry(exec_cmd: str | None = None) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=OpenPedalBoard\n"
        "GenericName=Virtual Pedalboard\n"
        "GenericName[pt_BR]=Pedaleira virtual\n"
        "Comment=Open source pedalboard for guitar, bass, voice and keys\n"
        "Comment[pt_BR]=Pedalboard virtual open source para guitarra, baixo, voz e teclado\n"
        f"Exec={exec_cmd or _exec_command()}\n"
        f"Icon={ICON_NAME}\n"
        "Terminal=false\n"
        "Categories=AudioVideo;Audio;Music;\n"
        "Keywords=guitar;bass;pedal;effects;amp;nam;lv2;vst3;guitarra;pedaleira;\n"
        "StartupNotify=true\n"
        "StartupWMClass=OpenPedalBoard\n"
    )


def install_desktop(data_home: Path | None = None) -> list[Path]:
    """Instala ícones (hicolor) e o atalho .desktop para o usuário atual."""
    base = data_home or _data_home()
    written: list[Path] = []
    for size, src in icon_files().items():
        dest = base / "icons" / "hicolor" / f"{size}x{size}" / "apps" / f"{ICON_NAME}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        written.append(dest)
    entry = base / "applications" / f"{APP_ID}.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry(), encoding="utf-8")
    written.append(entry)
    _refresh_caches(base)
    return written


def _refresh_caches(base: Path) -> None:
    """Atualiza caches de ícones/atalhos quando as ferramentas existem (opcional)."""
    for cmd in (["gtk-update-icon-cache", "-q", "-t", str(base / "icons" / "hicolor")],
                ["update-desktop-database", "-q", str(base / "applications")]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False, capture_output=True)


def uninstall_desktop(data_home: Path | None = None) -> list[Path]:
    base = data_home or _data_home()
    removed: list[Path] = []
    paths = [base / "applications" / f"{APP_ID}.desktop"]
    paths += [base / "icons" / "hicolor" / f"{s}x{s}" / "apps" / f"{ICON_NAME}.png"
              for s in ICON_SIZES]
    for p in paths:
        if p.exists():
            p.unlink()
            removed.append(p)
    return removed
