"""Pedais carregados de arquivos externos: NAM, IR de gabinete, VST3 e (futuro) LV2."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import numpy as np
import pedalboard as pb

from openpedalboard.core.parameters import Parameter as P
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import PluginLoader, registry


class FilePedal(Pedal):
    """Pedal criado a partir de um arquivo; o caminho vai para o preset."""

    requires_file = True

    def __init__(self, path: str | Path) -> None:
        self.path = str(Path(path).expanduser().resolve())
        super().__init__()
        self.name = Path(self.path).stem

    def extra_state(self) -> dict[str, Any]:
        return {"path": self.path}


# ===================================================================== NAM
@registry.register
class NAMPedal(FilePedal):
    """Modelo do Neural Amp Modeler (.nam): amplificadores e pedais de drive.

    Usa o pacote oficial ``neural-amp-modeler`` (PyTorch). Modelos "standard"
    podem pesar na CPU em Python; para os mais pesados prefira os modelos
    "feather"/"lite" ou o plugin VST3 do NAM carregado como plugin externo.

    Streaming: guardamos as últimas ``receptive_field - 1`` amostras e as
    prefixamos a cada bloco, então a WaveNet produz exatamente ``n`` amostras
    sem descontinuidade entre blocos.
    """

    type_id = "nam"
    display_name = "NAM"
    category = "amp"
    color = "#202020"
    description = "Modelo neural de amplificador/pedal (Neural Amp Modeler)."

    def __init__(self, path: str | Path) -> None:
        import torch  # import tardio: dependência opcional
        from nam.models import init_from_nam

        super().__init__(path)
        with open(self.path, encoding="utf-8") as fp:
            config = json.load(fp)
        if config.get("architecture") == "LSTM":
            # LSTM precisa manter o estado entre blocos; ainda não implementado aqui
            raise ValueError("Modelos NAM LSTM ainda não são suportados (use WaveNet ou o VST3)")
        torch.set_num_threads(1)  # menos jitter no callback de áudio
        self._torch = torch
        self.model = init_from_nam(config)
        self.model.eval()
        self.model_sample_rate = float(config.get("sample_rate") or 48000)
        self.metadata = config.get("metadata", {}) or {}
        self.receptive_field = int(getattr(self.model, "receptive_field", 1))
        self._history = np.zeros(max(self.receptive_field - 1, 0), dtype=np.float32)
        if self.metadata.get("name"):
            self.name = str(self.metadata["name"])

    def define_parameters(self):
        return [
            P("input_db", "Input", -24, 24, 0, "dB"),
            P("output_db", "Output", -40, 12, -6, "dB"),
        ]

    def reset(self) -> None:
        with self._lock:
            self._history[:] = 0.0

    def _process(self, audio: np.ndarray) -> np.ndarray:
        torch = self._torch
        n = audio.shape[-1]
        x = audio[0] * np.float32(10 ** (self.params["input_db"].value / 20))
        full = np.concatenate([self._history, x]) if self._history.size else x
        with torch.no_grad():
            y = self.model(torch.from_numpy(full).float(), pad_start=False).numpy()
        if self._history.size:
            self._history = full[-self._history.size :].copy()
        y = y[-n:] * np.float32(10 ** (self.params["output_db"].value / 20))
        return np.repeat(y[np.newaxis, :].astype(np.float32), audio.shape[0], axis=0)


class NAMLoader(PluginLoader):
    format_name = "Modelo NAM"
    extensions = (".nam",)
    pedal_type = "nam"

    def is_available(self):
        try:
            import nam.models  # noqa: F401
            import torch  # noqa: F401
        except ImportError:
            return False, "instale com: pip install 'openpedalboard[nam]'"
        return True, ""

    def load(self, path):
        return NAMPedal(path)


# ====================================================== IR (gabinete/caixa)
@registry.register
class IRPedal(FilePedal):
    type_id = "ir"
    display_name = "Cab IR"
    category = "cab"
    color = "#5a3b22"
    description = "Resposta ao impulso de gabinete/caixa (convolução)."

    def __init__(self, path: str | Path) -> None:
        super().__init__(path)
        self._build()

    def _build(self) -> None:
        self.conv = pb.Convolution(self.path, mix=self.params["mix"].value)
        self.board = pb.Pedalboard(
            [
                pb.HighpassFilter(cutoff_frequency_hz=self.params["low_cut_hz"].value),
                self.conv,
                pb.LowpassFilter(cutoff_frequency_hz=self.params["high_cut_hz"].value),
                pb.Gain(gain_db=self.params["level_db"].value),
            ]
        )

    def define_parameters(self):
        return [
            P("mix", "Mix", 0, 1, 1),
            P("low_cut_hz", "Low Cut", 20, 300, 60, "Hz", "log"),
            P("high_cut_hz", "High Cut", 2000, 20000, 9000, "Hz", "log"),
            P("level_db", "Level", -24, 12, 0, "dB"),
        ]

    def on_param_changed(self, key, value):
        if not hasattr(self, "board"):
            return
        hp, conv, lp, gain = self.board
        if key == "mix":
            conv.mix = value
        elif key == "low_cut_hz":
            hp.cutoff_frequency_hz = value
        elif key == "high_cut_hz":
            lp.cutoff_frequency_hz = value
        elif key == "level_db":
            gain.gain_db = value

    def reset(self) -> None:
        with self._lock:
            self.board.reset()

    def _process(self, audio):
        return self.board.process(
            audio, self.sample_rate, buffer_size=max(self.block_size, audio.shape[-1]), reset=False
        )


class IRLoader(PluginLoader):
    format_name = "IR de gabinete"
    extensions = (".wav", ".flac", ".aiff", ".aif")
    pedal_type = "ir"

    def load(self, path):
        return IRPedal(path)


# =================================================================== VST3
MAX_VST_KNOBS = 12


@registry.register
class VST3Pedal(FilePedal):
    type_id = "vst3"
    display_name = "VST3"
    category = "plugin"
    color = "#4b4b6b"
    description = "Plugin VST3 de terceiros."

    def __init__(self, path: str | Path, plugin_name: str | None = None) -> None:
        self.plugin = pb.load_plugin(str(Path(path).expanduser()), plugin_name=plugin_name)
        super().__init__(path)
        self.name = getattr(self.plugin, "name", None) or self.name

    def define_parameters(self):
        params = []
        for key, info in self.plugin.parameters.items():
            if len(params) >= MAX_VST_KNOBS:
                break
            lo = getattr(info, "min_value", None)
            hi = getattr(info, "max_value", None)
            if not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
                continue
            if isinstance(lo, bool) or hi <= lo:
                continue
            current = float(getattr(self.plugin, key))
            label = getattr(info, "name", key)
            params.append(P(key, str(label)[:12], float(lo), float(hi), current,
                            getattr(info, "label", "") or ""))
        return params

    def on_param_changed(self, key, value):
        setattr(self.plugin, key, value)

    @property
    def has_editor(self) -> bool:
        return hasattr(self.plugin, "show_editor")

    def show_editor(self) -> None:
        """Abre a janela nativa do plugin (bloqueia até ser fechada)."""
        self.plugin.show_editor()
        for key, param in self.params.items():  # sincroniza knobs com o editor
            param.value = param.clamp(float(getattr(self.plugin, key)))

    def reset(self):
        with self._lock:
            self.plugin.reset()

    def _process(self, audio):
        return self.plugin.process(
            audio, self.sample_rate, buffer_size=max(self.block_size, audio.shape[-1]), reset=False
        )

    def extra_state(self):
        state = super().extra_state()
        try:
            state["raw_state"] = base64.b64encode(self.plugin.raw_state).decode("ascii")
        except Exception:  # noqa: BLE001 - nem todo plugin expõe estado
            pass
        return state

    def apply_dict(self, data):
        raw = data.get("state", {}).get("raw_state")
        if raw:
            try:
                self.plugin.raw_state = base64.b64decode(raw)
            except Exception:  # noqa: BLE001
                pass
        super().apply_dict(data)


class VST3Loader(PluginLoader):
    format_name = "Plugin VST3"
    extensions = (".vst3",)
    pedal_type = "vst3"
    is_bundle = True

    def load(self, path):
        return VST3Pedal(path)


# ==================================================================== LV2
class LV2Loader(PluginLoader):
    """Ponto de extensão para LV2 (fase futura).

    A biblioteca ``pedalboard`` não hospeda LV2. Um caminho possível é usar
    ``lilv`` (bindings Python do host de referência LV2) e criar um
    ``LV2Pedal(FilePedal)`` que rode ``instance.run(n)`` dentro de
    ``_process``. Basta implementar :meth:`load` e :meth:`is_available`.
    """

    format_name = "Plugin LV2"
    extensions = (".lv2",)
    pedal_type = "lv2"
    is_bundle = True

    def is_available(self):
        return False, "suporte a LV2 ainda não implementado (planejado)"

    def load(self, path):
        raise NotImplementedError("Suporte a LV2 ainda não implementado")


for _loader in (NAMLoader(), IRLoader(), VST3Loader(), LV2Loader()):
    registry.register_loader(_loader)
