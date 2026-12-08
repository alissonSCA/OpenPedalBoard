"""Modelos NAM com o motor nativo em C++ (plugin ``neural-amp-modeler-lv2``).

Hospedamos o plugin LV2 do
NAM (https://github.com/mikeoliphant/neural-amp-modeler-lv2), que usa o motor
NeuralAudio em C++. O modelo ``.nam`` é passado ao plugin como os hosts LV2
fazem: um evento ``patch:Set`` com o caminho do arquivo (``atom:Path``) na porta
de controle. O carregamento acontece na feature ``worker`` do LV2.

Instalação no Linux (compila em alguns minutos)::

    sudo apt install build-essential cmake git
    git clone --recurse-submodules -j4 https://github.com/mikeoliphant/neural-amp-modeler-lv2
    cd neural-amp-modeler-lv2/build
    cmake .. -DCMAKE_BUILD_TYPE=Release -DUSE_NATIVE_ARCH=ON
    make -j4
    mkdir -p ~/.lv2 && cp -r neural_amp_modeler.lv2 ~/.lv2/
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from openpedalboard.core.parameters import Parameter as P
from openpedalboard.core.registry import registry
from openpedalboard.pedals.lv2 import (
    LV2Host,
    LV2Pedal,
    forge_patch_set,
    import_lilv,
    read_patch_paths,
)

NAM_LV2_URI = "http://github.com/mikeoliphant/neural-amp-modeler-lv2"
NAM_MODEL_PROPERTY = NAM_LV2_URI + "#model"

INSTALL_HINT = (
    "compile o plugin neural-amp-modeler-lv2 e copie para ~/.lv2:\n"
    "  sudo apt install build-essential cmake git\n"
    "  git clone --recurse-submodules -j4 "
    "https://github.com/mikeoliphant/neural-amp-modeler-lv2\n"
    "  cd neural-amp-modeler-lv2/build\n"
    "  cmake .. -DCMAKE_BUILD_TYPE=Release -DUSE_NATIVE_ARCH=ON && make -j4\n"
    "  mkdir -p ~/.lv2 && cp -r neural_amp_modeler.lv2 ~/.lv2/"
)


def native_nam_status() -> tuple[bool, str]:
    """(disponível, motivo): lilv instalado e plugin NAM LV2 encontrado."""
    if import_lilv() is None:
        from openpedalboard.pedals import lv2

        return False, lv2._lilv_error
    try:
        host = LV2Host.get()
        ok, reason, _, _ = host.check(host.find(NAM_LV2_URI))
    except KeyError:
        return False, "plugin neural-amp-modeler-lv2 não encontrado; " + INSTALL_HINT
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    return (True, "") if ok else (False, f"plugin NAM LV2 não suportado: {reason}")


@registry.register
class NAMNativePedal(LV2Pedal):
    """Pedal NAM com o motor C++, salvo no preset como ``nam``.

    Fica fora da biblioteca (``requires_file``): é criado pelo loader de ``.nam``.
    """

    type_id = "nam"
    display_name = "NAM"
    category = "amp"
    color = "#202020"
    description = "Modelo neural de amplificador/pedal (Neural Amp Modeler, motor nativo C++)."
    engine = "nativo (C++/LV2)"
    requires_file = True

    # knobs do pedal -> portas do plugin (chaves compatíveis com presets antigos)
    _PORTS = {"input_db": "input_level", "output_db": "output_level"}

    def __init__(self, path: str | Path) -> None:
        self.path = str(Path(path).expanduser().resolve())
        if not Path(self.path).is_file():
            raise FileNotFoundError(self.path)
        with open(self.path, encoding="utf-8") as fp:
            config = json.load(fp)
        self.metadata = config.get("metadata", {}) or {}
        self.model_sample_rate = float(config.get("sample_rate") or 48000)
        super().__init__(NAM_LV2_URI)
        self.name = str(self.metadata.get("name") or Path(self.path).stem)

    def define_parameters(self):
        return [
            P("input_db", "Input", -20, 20, 0, "dB"),
            P("output_db", "Output", -20, 20, 0, "dB"),
        ]

    def on_param_changed(self, key, value):
        super().on_param_changed(self._PORTS.get(key, key), value)

    def _instantiate(self, sample_rate: float, capacity: int) -> None:
        super()._instantiate(sample_rate, capacity)
        for key, port in self._PORTS.items():  # nova instância: reaplica os knobs
            if key in getattr(self, "params", {}):
                super().on_param_changed(port, self.params[key].value)
        self._load_model()

    def _load_model(self) -> None:
        """Envia o ``patch:Set`` e roda o worker de forma síncrona (fora da thread de áudio)."""
        self.send_event("control", forge_patch_set(self.host, NAM_MODEL_PROPERTY, self.path))
        n = min(64, self._capacity)
        for port in self.audio_in:
            port.buffer[:n] = 0.0
        self._run(n, synchronous=True)  # run lê o evento e agenda o carregamento
        self._after_run(synchronous=True)  # entrega a resposta: o modelo entra em uso
        notify = next(p for p in self.ports if p.kind == "atom" and not p.is_input)
        loaded = read_patch_paths(self.host, notify.buffer)
        self._after_run(synchronous=True)  # libera o modelo anterior (se houver)
        if not loaded or not loaded[-1]:
            raise RuntimeError(f"O plugin NAM não conseguiu carregar {Path(self.path).name}")

    def _process(self, audio: np.ndarray) -> np.ndarray:
        out = super()._process(audio[:1])  # plugin é mono
        return np.repeat(out[:1], audio.shape[0], axis=0) if audio.shape[0] > 1 else out

    def extra_state(self) -> dict[str, Any]:
        return {"path": self.path, "engine": "lv2"}
