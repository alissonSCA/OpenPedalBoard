"""Ponto de entrada do aplicativo."""

from __future__ import annotations

import argparse
import logging
import sys


def _list_devices() -> int:
    from openpedalboard.audio import devices

    for d in devices.list_devices():
        print(f"[{d.index:2d}] {d.label}  in={d.max_input_channels} out={d.max_output_channels}"
              f"  {d.default_samplerate:.0f} Hz")
    return 0


def _resolve_preset(name: str) -> str:
    """Aceita caminho de arquivo ou nome de preset de fábrica ("metallica drive solo")."""
    from pathlib import Path

    from openpedalboard.core.factory import find_factory_preset

    if Path(name).exists():
        return name
    found = find_factory_preset(name)
    if found is None:
        raise SystemExit(f"Preset não encontrado: {name!r} (veja --list-presets)")
    return str(found.path)


def _list_presets() -> int:
    from openpedalboard.core.factory import grouped_factory_presets

    for group, items in grouped_factory_presets().items():
        print(group)
        for item in items:
            print(f"  {item.path.name:62s} {item.name}")
    return 0


def _render(args) -> int:
    import openpedalboard.pedals  # noqa: F401
    from openpedalboard.core import preset
    from openpedalboard.core.chain import PedalChain
    from openpedalboard.core.profiles import apply_profile
    from openpedalboard.render import render_file

    chain = PedalChain()
    if args.preset:
        for warning in preset.load_preset(chain, _resolve_preset(args.preset)):
            print("aviso:", warning)
    else:
        apply_profile(chain, args.profile)
    print("Cadeia:", " → ".join(p.name for p in chain) or "(vazia)")
    path, seconds = render_file(chain, args.render, args.input)
    print(f"Gravado {path} ({seconds:.1f} s)")
    return 0


def _tune(path: str | None) -> int:
    """Mostra as notas detectadas em um arquivo (ou no riff sintetizado)."""
    from openpedalboard.audio.tuner import Tuner
    from openpedalboard.render import BLOCK, synth_guitar_riff

    sr = 48000
    if path:
        from pedalboard.io import AudioFile

        with AudioFile(path).resampled_to(sr) as f:
            audio = f.read(f.frames)[0]
    else:
        audio = synth_guitar_riff(sr)[0]
    tuner = Tuner(sr)
    last = None
    step = int(sr * 0.04)  # uma leitura a cada 40 ms, como na interface
    since = 0
    for i in range(0, audio.size, BLOCK):
        tuner.feed(audio[i : i + BLOCK])
        since += BLOCK
        if since < step:
            continue
        since = 0
        r = tuner.read()
        label = r.label if r else None
        if r and label != last:
            print(f"{i / sr:6.2f} s  {label:<4} {r.frequency:8.2f} Hz  {r.cents:+5.1f} cents")
        last = label
    return 0


def _desktop(install: bool) -> int:
    from openpedalboard import branding

    if install:
        for path in branding.install_desktop():
            print("instalado:", path)
        print("Pronto: procure \"OpenPedalBoard\" no menu de aplicativos.")
    else:
        for path in branding.uninstall_desktop():
            print("removido:", path)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="openpedalboard", description="Pedalboard virtual")
    parser.add_argument("--list-devices", action="store_true", help="lista dispositivos e sai")
    parser.add_argument("--check", action="store_true", help="verifica dependências e sai")
    parser.add_argument("--preset", help="abre um preset ao iniciar (arquivo ou nome de fábrica,"
                        " ex.: \"metallica drive solo\")")
    parser.add_argument("--list-presets", action="store_true",
                        help="lista os presets de fábrica e sai")
    parser.add_argument("--render", metavar="SAIDA.wav",
                        help="processa áudio offline pela cadeia e grava em SAIDA.wav (sem GUI)")
    parser.add_argument("--input", metavar="ENTRADA.wav",
                        help="arquivo de entrada para --render (padrão: riff sintetizado)")
    parser.add_argument("--profile", default="Guitarra",
                        help="cadeia de instrumento para --render quando não há --preset")
    parser.add_argument("--tune", nargs="?", const="", metavar="ARQUIVO.wav",
                        help="testa o afinador num arquivo (ou no riff sintetizado) e sai")
    parser.add_argument("--install-desktop", action="store_true",
                        help="Linux: adiciona o OpenPedalBoard ao menu de aplicativos e sai")
    parser.add_argument("--uninstall-desktop", action="store_true",
                        help="Linux: remove o atalho do menu de aplicativos e sai")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    if args.list_devices:
        return _list_devices()
    if args.list_presets:
        return _list_presets()
    if args.check:
        from openpedalboard.diagnostics import run_checks

        return run_checks()
    if args.install_desktop or args.uninstall_desktop:
        return _desktop(args.install_desktop)
    if args.render:
        return _render(args)
    if args.tune is not None:
        return _tune(args.tune or None)

    from PySide6.QtWidgets import QApplication

    import openpedalboard.pedals  # noqa: F401  registra pedais e loaders
    from openpedalboard import branding
    from openpedalboard.core import preset
    from openpedalboard.gui.icon import app_icon
    from openpedalboard.gui.main_window import MainWindow
    from openpedalboard.gui.style import APP_STYLESHEET

    branding.ensure_desktop_entry()  # antes da janela: a dock casa app_id ↔ .desktop
    app = QApplication(sys.argv[:1])
    app.setApplicationName("OpenPedalBoard")
    app.setDesktopFileName(branding.APP_ID)  # Wayland: associa a janela ao .desktop
    app.setWindowIcon(app_icon())  # janela, barra de tarefas e "Sobre"
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)
    window = MainWindow()
    if args.preset:
        preset.load_preset(window.chain, _resolve_preset(args.preset))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
