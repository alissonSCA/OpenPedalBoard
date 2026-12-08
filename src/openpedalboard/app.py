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


def _render(args) -> int:
    import openpedalboard.pedals  # noqa: F401
    from openpedalboard.core import preset
    from openpedalboard.core.chain import PedalChain
    from openpedalboard.core.profiles import apply_profile
    from openpedalboard.render import render_file

    chain = PedalChain()
    if args.preset:
        for warning in preset.load_preset(chain, args.preset):
            print("aviso:", warning)
    else:
        apply_profile(chain, args.profile)
    print("Cadeia:", " → ".join(p.name for p in chain) or "(vazia)")
    path, seconds = render_file(chain, args.render, args.input)
    print(f"Gravado {path} ({seconds:.1f} s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="openpedalboard", description="Pedalboard virtual")
    parser.add_argument("--list-devices", action="store_true", help="lista dispositivos e sai")
    parser.add_argument("--check", action="store_true", help="verifica dependências e sai")
    parser.add_argument("--preset", help="abre um preset ao iniciar")
    parser.add_argument("--render", metavar="SAIDA.wav",
                        help="processa áudio offline pela cadeia e grava em SAIDA.wav (sem GUI)")
    parser.add_argument("--input", metavar="ENTRADA.wav",
                        help="arquivo de entrada para --render (padrão: riff sintetizado)")
    parser.add_argument("--profile", default="Guitarra",
                        help="cadeia de instrumento para --render quando não há --preset")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    if args.list_devices:
        return _list_devices()
    if args.check:
        from openpedalboard.diagnostics import run_checks

        return run_checks()
    if args.render:
        return _render(args)

    from PySide6.QtWidgets import QApplication

    import openpedalboard.pedals  # noqa: F401  registra pedais e loaders
    from openpedalboard.core import preset
    from openpedalboard.gui.main_window import MainWindow
    from openpedalboard.gui.style import APP_STYLESHEET

    app = QApplication(sys.argv[:1])
    app.setApplicationName("OpenPedalBoard")
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)
    window = MainWindow()
    if args.preset:
        preset.load_preset(window.chain, args.preset)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
