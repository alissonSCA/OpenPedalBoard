"""``openpedalboard --check``: confere se tudo está instalado."""

from __future__ import annotations

import importlib
import platform
import sys


def _try(label: str, func) -> bool:
    try:
        detail = func()
        print(f"  ✔ {label}" + (f": {detail}" if detail else ""))
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"  ✖ {label}: {exc}")
        return False


def _version(module: str) -> str:
    mod = importlib.import_module(module)
    return getattr(mod, "__version__", "") or "ok"


def run_checks() -> int:
    print(f"OpenPedalBoard — Python {sys.version.split()[0]} em {platform.system()}")
    essential = [
        _try("numpy", lambda: _version("numpy")),
        _try("pedalboard (efeitos)", lambda: _version("pedalboard")),
        _try("PySide6 (interface)", lambda: _version("PySide6")),
        _try("sounddevice + PortAudio (áudio)", _portaudio),
    ]
    print("Opcionais:")
    import openpedalboard.pedals  # noqa: F401
    from openpedalboard.core.registry import registry

    for loader in registry.loaders():
        ok, reason = loader.is_available()
        print(f"  {'✔' if ok else '✖'} {loader.format_name}" + ("" if ok else f": {reason}"))
        if hasattr(loader, "engine_status"):
            labels = {"lv2": "motor nativo C++ (neural-amp-modeler-lv2)",
                      "torch": "motor PyTorch (reserva, lento)"}
            for engine, (e_ok, e_reason) in loader.engine_status().items():
                detail = "" if e_ok else ": " + e_reason.split("\n")[0]
                print(f"      {'✔' if e_ok else '✖'} {labels[engine]}{detail}")
    _try("Plugins LV2 instalados", _lv2_count)
    print("Áudio:")
    _try("Dispositivos", _devices)
    ok = all(essential)
    print("\nTudo certo para rodar!" if ok else "\nFaltam dependências essenciais (veja acima).")
    return 0 if ok else 1


def _portaudio() -> str:
    import sounddevice as sd

    return sd.get_portaudio_version()[1]


def _lv2_count() -> str:
    from openpedalboard.pedals.lv2 import LV2Host

    plugins = LV2Host.get().list_plugins()
    return f"{sum(p.supported for p in plugins)} utilizáveis de {len(plugins)}"


def _devices() -> str:
    from openpedalboard.audio import devices

    devs = devices.list_devices()
    apis = sorted({d.host_api for d in devs})
    n_in = sum(d.max_input_channels > 0 for d in devs)
    n_out = sum(d.max_output_channels > 0 for d in devs)
    return f"{n_in} entradas, {n_out} saídas ({', '.join(apis) or 'nenhum sistema'})"
