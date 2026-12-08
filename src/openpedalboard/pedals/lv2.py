"""Hospedagem de plugins LV2 via ``lilv`` (host de referência do LV2).

No Linux, instale os bindings e alguns plugins, por exemplo::

    sudo apt install python3-lilv liblilv-dev swh-lv2 x42-plugins guitarix-lv2

O módulo ``lilv`` do sistema é usado mesmo dentro de um virtualenv.

Limitações atuais: sem interface gráfica nativa do plugin (os knobs são
gerados a partir das portas de controle) e sem suporte às features
``worker``/``options``/``state``. Portas MIDI/atom recebem buffers vazios.
"""

from __future__ import annotations

import ctypes
import glob
import importlib.util
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from openpedalboard.core.parameters import Parameter as P
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import PluginLoader, registry

MAX_LV2_KNOBS = 12
ATOM_CAPACITY = 8192

LV2_CORE = "http://lv2plug.in/ns/lv2core#"
URID_MAP = "http://lv2plug.in/ns/ext/urid#map"
BOUNDED_BLOCK = "http://lv2plug.in/ns/ext/buf-size#boundedBlockLength"
ATOM_SEQUENCE = "http://lv2plug.in/ns/ext/atom#Sequence"
ATOM_CHUNK = "http://lv2plug.in/ns/ext/atom#Chunk"
PORT_LOG = "http://lv2plug.in/ns/ext/port-props#logarithmic"
PORT_NOT_ON_GUI = "http://lv2plug.in/ns/ext/port-props#notOnGUI"

# Features que sabemos fornecer (sem dados ou com dados próprios)
SUPPORTED_FEATURES = {URID_MAP, BOUNDED_BLOCK, LV2_CORE + "isLive", LV2_CORE + "inPlaceBroken",
                      LV2_CORE + "hardRTCapable"}

_lilv_module = None
_lilv_error = ""


def import_lilv():
    """Importa ``lilv``; se não estiver no ambiente, procura o módulo do sistema."""
    global _lilv_module, _lilv_error
    if _lilv_module is not None:
        return _lilv_module
    try:
        import lilv  # type: ignore

        _lilv_module = lilv
        return lilv
    except ImportError:
        pass
    except OSError as exc:  # lilv.py encontrado, mas falta a biblioteca C
        _lilv_error = f"{exc} (instale liblilv-dev)"
        return None
    candidates = (
        glob.glob("/usr/lib/python3/dist-packages/lilv.py")
        + glob.glob("/usr/lib/python3*/site-packages/lilv.py")
        + glob.glob("/usr/lib64/python3*/site-packages/lilv.py")
        + glob.glob("/usr/local/lib/python3*/site-packages/lilv.py")
    )
    for path in candidates:
        try:
            spec = importlib.util.spec_from_file_location("lilv", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except OSError as exc:
            _lilv_error = f"{exc} (instale liblilv-dev)"
            return None
        except Exception as exc:  # noqa: BLE001
            _lilv_error = str(exc)
            continue
        sys.modules["lilv"] = module
        _lilv_module = module
        return module
    _lilv_error = "bindings lilv não encontrados (sudo apt install python3-lilv liblilv-dev)"
    return None


def _nodes(collection) -> list:
    # O iterador do lilv.py quebra em algumas versões do Python; usamos índice.
    return [collection[i] for i in range(len(collection))]


def _float(node, fallback: float | None) -> float | None:
    if node is None:
        return fallback
    try:
        if node.is_float() or node.is_int():
            return float(node.__float__() if node.is_float() else node.__int__())
    except Exception:  # noqa: BLE001
        pass
    return fallback


@dataclass(frozen=True)
class LV2PluginInfo:
    uri: str
    name: str
    bundle: str
    audio_in: int
    audio_out: int
    supported: bool
    reason: str = ""


class LV2Host:
    """Mundo lilv compartilhado + feature ``urid:map`` implementada em Python."""

    _instance: LV2Host | None = None
    _lock = threading.Lock()

    @classmethod
    def get(cls) -> LV2Host:
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self) -> None:
        lilv = import_lilv()
        if lilv is None:
            raise RuntimeError(_lilv_error)
        self.lilv = lilv
        self.world = lilv.World()
        self.world.load_all()
        self.ns = self.world.ns
        self._urids: dict[str, int] = {}
        self._build_features()

    # --- urid:map --------------------------------------------------------
    def map_uri(self, uri: str) -> int:
        if uri not in self._urids:
            self._urids[uri] = len(self._urids) + 1
        return self._urids[uri]

    def _build_features(self) -> None:
        lilv = self.lilv

        def _map(_handle, uri):
            return self.map_uri(uri.decode("utf-8"))

        map_type = lilv.LV2_URID_Map._fields_[1][1]
        self._map_cb = map_type(_map)  # referência mantida: o callback não pode ser coletado
        self._map_struct = lilv.LV2_URID_Map(None, self._map_cb)
        self._feature_structs = [
            lilv.LV2_Feature(URID_MAP.encode(), ctypes.cast(ctypes.pointer(self._map_struct),
                                                             ctypes.c_void_p)),
            lilv.LV2_Feature(BOUNDED_BLOCK.encode(), None),
        ]
        arr_type = ctypes.POINTER(lilv.LV2_Feature) * (len(self._feature_structs) + 1)
        self.features = arr_type(*[ctypes.pointer(f) for f in self._feature_structs], None)

    # --- Descoberta -------------------------------------------------------
    def find(self, uri: str):
        plugin = self.world.get_all_plugins().get_by_uri(self.world.new_uri(uri))
        if plugin is None:
            raise KeyError(f"Plugin LV2 não encontrado: {uri}")
        return plugin

    def check(self, plugin) -> tuple[bool, str, int, int]:
        """Retorna (suportado, motivo, entradas de áudio, saídas de áudio)."""
        ns = self.ns
        missing = [str(f) for f in _nodes(plugin.get_required_features())
                   if str(f) not in SUPPORTED_FEATURES]
        a_in = a_out = 0
        for i in range(plugin.get_num_ports()):
            port = plugin.get_port_by_index(i)
            if port.is_a(ns.lv2.AudioPort):
                if port.is_a(ns.lv2.InputPort):
                    a_in += 1
                else:
                    a_out += 1
            elif port.is_a(ns.lv2.CVPort):
                missing.append("porta CV")
        if missing:
            return False, "requer: " + ", ".join(m.rsplit("#", 1)[-1] for m in missing), a_in, a_out
        if a_out == 0:
            return False, "não tem saída de áudio", a_in, a_out
        if a_in == 0:
            return False, "é um instrumento/gerador (sem entrada de áudio)", a_in, a_out
        return True, "", a_in, a_out

    def list_plugins(self) -> list[LV2PluginInfo]:
        result = []
        for plugin in self.world.get_all_plugins():
            ok, reason, a_in, a_out = self.check(plugin)
            bundle = str(plugin.get_bundle_uri())
            result.append(LV2PluginInfo(str(plugin.get_uri()), str(plugin.get_name()),
                                        bundle.removeprefix("file://"), a_in, a_out, ok, reason))
        return sorted(result, key=lambda p: p.name.lower())

    def plugins_in_bundle(self, path: str | Path) -> list[LV2PluginInfo]:
        target = str(Path(path).resolve()).rstrip("/")
        return [p for p in self.list_plugins() if p.bundle.rstrip("/") == target]


class _Port:
    __slots__ = ("index", "symbol", "name", "kind", "is_input", "buffer")

    def __init__(self, index, symbol, name, kind, is_input):
        self.index, self.symbol, self.name = index, symbol, name
        self.kind, self.is_input = kind, is_input
        self.buffer: np.ndarray | None = None


@registry.register
class LV2Pedal(Pedal):
    type_id = "lv2"
    display_name = "LV2"
    category = "plugin"
    color = "#3b5b3b"
    description = "Plugin LV2 instalado no sistema."
    requires_file = True

    def __init__(self, uri: str) -> None:
        self.host = LV2Host.get()
        self.uri = uri
        self.plugin = self.host.find(uri)
        ok, reason, _, _ = self.host.check(self.plugin)
        if not ok:
            raise RuntimeError(f"Plugin LV2 não suportado: {reason}")
        self._scan_ports()
        self.instance = None
        self._capacity = 0
        super().__init__()
        self.name = str(self.plugin.get_name())
        self._instantiate(self.sample_rate, 1024)

    # --- Portas e parâmetros ------------------------------------------------
    def _scan_ports(self) -> None:
        ns = self.host.ns
        self.ports: list[_Port] = []
        self._ranges: dict[str, tuple[float, float, float, bool]] = {}
        for i in range(self.plugin.get_num_ports()):
            port = self.plugin.get_port_by_index(i)
            is_input = bool(port.is_a(ns.lv2.InputPort))
            if port.is_a(ns.lv2.AudioPort):
                kind = "audio"
            elif port.is_a(ns.lv2.ControlPort):
                kind = "control"
            elif port.is_a(ns.atom.AtomPort):
                kind = "atom"
            else:
                kind = "other"
            entry = _Port(i, str(port.get_symbol()), str(port.get_name()), kind, is_input)
            self.ports.append(entry)
            if kind == "control" and is_input:
                default, lo, hi = port.get_range()
                lo_v = _float(lo, 0.0)
                hi_v = _float(hi, 1.0)
                def_v = _float(default, lo_v)
                log = bool(port.has_property(self.host.world.new_uri(PORT_LOG)))
                hidden = bool(port.has_property(self.host.world.new_uri(PORT_NOT_ON_GUI)))
                self._ranges[entry.symbol] = (lo_v, hi_v, def_v, log and lo_v > 0 and not hidden)
                entry.buffer = np.array([def_v], dtype=np.float32)
            elif kind == "control":
                entry.buffer = np.zeros(1, dtype=np.float32)
        self.audio_in = [p for p in self.ports if p.kind == "audio" and p.is_input]
        self.audio_out = [p for p in self.ports if p.kind == "audio" and not p.is_input]

    def define_parameters(self):
        params = []
        for port in self.ports:
            if port.kind != "control" or not port.is_input or len(params) >= MAX_LV2_KNOBS:
                continue
            lo, hi, default, log = self._ranges[port.symbol]
            if hi <= lo:
                continue
            default = min(hi, max(lo, default))
            params.append(P(port.symbol, port.name[:12], lo, hi, default, "",
                            "log" if log else "linear"))
        return params

    def on_param_changed(self, key, value):
        for port in self.ports:
            if port.symbol == key and port.buffer is not None:
                port.buffer[0] = value
                return

    # --- Instância ------------------------------------------------------------
    def _instantiate(self, sample_rate: float, capacity: int) -> None:
        if self.instance is not None:
            self.instance.deactivate()
        instance = self.host.lilv.Instance(self.plugin, float(sample_rate), self.host.features)
        if not instance.instance:
            raise RuntimeError(f"Falha ao instanciar {self.uri}")
        self.instance = instance
        self._instance_rate = float(sample_rate)
        self._allocate(capacity)
        instance.activate()

    def _allocate(self, capacity: int) -> None:
        self._capacity = capacity
        seq_type = self.host.map_uri(ATOM_SEQUENCE)
        chunk_type = self.host.map_uri(ATOM_CHUNK)
        for port in self.ports:
            if port.kind == "audio":
                port.buffer = np.zeros(capacity, dtype=np.float32)
            elif port.kind == "atom":
                port.buffer = np.zeros(ATOM_CAPACITY // 4, dtype=np.uint32)
                if port.is_input:  # sequência vazia: size=8 (corpo), type=Sequence
                    port.buffer[0], port.buffer[1] = 8, seq_type
                else:
                    port.buffer[0], port.buffer[1] = ATOM_CAPACITY - 8, chunk_type
            if port.buffer is not None:
                self.instance.connect_port(port.index, port.buffer)
            else:
                self.instance.connect_port(port.index, None)

    def prepare(self, sample_rate, block_size):
        super().prepare(sample_rate, block_size)
        with self._lock:
            if self._instance_rate != float(sample_rate) or self._capacity < block_size:
                self._instantiate(sample_rate, max(block_size, self._capacity))

    def reset(self):
        with self._lock:
            self.instance.deactivate()
            self.instance.activate()

    def _process(self, audio: np.ndarray) -> np.ndarray:
        n = audio.shape[-1]
        if n > self._capacity:
            self._allocate(n)
        channels = audio.shape[0]
        for i, port in enumerate(self.audio_in):
            port.buffer[:n] = audio[i % channels]
        seq_type = self.host.map_uri(ATOM_SEQUENCE)
        chunk_type = self.host.map_uri(ATOM_CHUNK)
        for port in self.ports:
            if port.kind == "atom":
                if port.is_input:
                    port.buffer[0], port.buffer[1] = 8, seq_type
                else:
                    port.buffer[0], port.buffer[1] = ATOM_CAPACITY - 8, chunk_type
        self.instance.run(n)
        return np.stack([p.buffer[:n].copy() for p in self.audio_out])

    # --- Serialização ---------------------------------------------------------
    def extra_state(self) -> dict[str, Any]:
        return {"uri": self.uri}


class LV2Loader(PluginLoader):
    format_name = "Plugin LV2"
    extensions = (".lv2",)
    pedal_type = "lv2"
    is_bundle = True

    def is_available(self):
        if import_lilv() is None:
            return False, _lilv_error
        return True, ""

    def load(self, path):
        """Carrega o primeiro plugin suportado de um bundle ``.lv2``."""
        host = LV2Host.get()
        infos = host.plugins_in_bundle(path)
        usable = [p for p in infos if p.supported]
        if not usable:
            reason = infos[0].reason if infos else "nenhum plugin encontrado no bundle"
            raise RuntimeError(f"Nenhum plugin LV2 utilizável em {Path(path).name}: {reason}")
        return LV2Pedal(usable[0].uri)

    def load_uri(self, uri: str) -> LV2Pedal:
        return LV2Pedal(uri)

    def load_state(self, state):
        return LV2Pedal(state["uri"])


lv2_loader = registry.register_loader(LV2Loader())
