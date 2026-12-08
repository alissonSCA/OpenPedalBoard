"""Pedais carregados de arquivos externos: NAM (via nam_lv2), IR de gabinete e VST3."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pedalboard as pb

from openpedalboard.core import library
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
        state: dict[str, Any] = {"path": self.path}
        rel = library.relative_name(self.path)
        if rel:  # permite achar o arquivo se a pasta de dados mudar de lugar
            state[library.STATE_KEY] = rel
        return state


# ===================================================================== NAM
class NAMLoader(PluginLoader):
    """Carrega ``.nam`` no motor nativo em C++ (plugin neural-amp-modeler-lv2)."""

    format_name = "Modelo NAM"
    extensions = (".nam",)
    pedal_type = "nam"
    library_kind = "nam"

    def is_available(self):
        from openpedalboard.pedals.nam_lv2 import native_nam_status

        return native_nam_status()

    def short_status(self) -> str:
        ok, _ = self.is_available()
        return "motor nativo C++" if ok else "instale neural-amp-modeler-lv2 (veja --check)"

    def load(self, path):
        from openpedalboard.pedals.nam_lv2 import NAMNativePedal

        return NAMNativePedal(path)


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
    library_kind = "ir"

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


for _loader in (NAMLoader(), IRLoader(), VST3Loader()):
    registry.register_loader(_loader)
