"""Cadeia de pedais, segura para uso entre a thread de áudio e a interface."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

import numpy as np

from openpedalboard.core.pedal import Pedal

# Ordem usual num pedalboard de guitarra: dinâmica/drive -> amp -> caixa -> modulação -> tempo
SIGNAL_ORDER = {"dynamics": 0, "utility": 0, "drive": 1, "eq": 1, "amp": 2, "cab": 3,
                "modulation": 4, "time": 5}


class PedalChain:
    """Lista ordenada de pedais.

    A thread de áudio lê um *snapshot* imutável (tupla), trocado
    atomicamente a cada alteração. Assim o callback de áudio nunca espera
    por um lock da interface.
    """

    def __init__(self) -> None:
        self._pedals: list[Pedal] = []
        self._snapshot: tuple[Pedal, ...] = ()
        self._lock = threading.Lock()
        self._listeners: list[Callable[[], None]] = []
        self.sample_rate = 48000.0
        self.block_size = 256

    # --- Observadores ----------------------------------------------------
    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _changed(self) -> None:
        self._snapshot = tuple(self._pedals)
        for callback in list(self._listeners):
            callback()

    # --- Edição ----------------------------------------------------------
    def add(self, pedal: Pedal, index: int | None = None) -> Pedal:
        pedal.prepare(self.sample_rate, self.block_size)
        with self._lock:
            if index is None or index >= len(self._pedals):
                self._pedals.append(pedal)
            else:
                self._pedals.insert(max(0, index), pedal)
        self._changed()
        return pedal

    def suggested_index(self, pedal: Pedal) -> int:
        """Posição natural do pedal: amp antes de modulação/delay/reverb, caixa logo após o amp.

        Categorias sem ordem definida (plugins) vão para o fim.
        """
        rank = SIGNAL_ORDER.get(pedal.category)
        if rank is None:
            return len(self._pedals)
        index = 0
        for i, other in enumerate(self._pedals):
            if SIGNAL_ORDER.get(other.category, -1) <= rank:
                index = i + 1
        return index

    def remove(self, pedal: Pedal) -> None:
        with self._lock:
            self._pedals.remove(pedal)
        self._changed()

    def move(self, pedal: Pedal, new_index: int) -> None:
        with self._lock:
            self._pedals.remove(pedal)
            new_index = max(0, min(new_index, len(self._pedals)))
            self._pedals.insert(new_index, pedal)
        self._changed()

    def clear(self) -> None:
        with self._lock:
            self._pedals.clear()
        self._changed()

    def replace_all(self, pedals: list[Pedal]) -> None:
        for pedal in pedals:
            pedal.prepare(self.sample_rate, self.block_size)
        with self._lock:
            self._pedals = list(pedals)
        self._changed()

    def index_of(self, pedal: Pedal) -> int:
        return self._pedals.index(pedal)

    def __len__(self) -> int:
        return len(self._pedals)

    def __iter__(self) -> Iterator[Pedal]:
        return iter(self._snapshot)

    def __getitem__(self, index: int) -> Pedal:
        return self._pedals[index]

    # --- Áudio -----------------------------------------------------------
    def prepare(self, sample_rate: float, block_size: int) -> None:
        self.sample_rate = float(sample_rate)
        self.block_size = int(block_size)
        for pedal in self._snapshot:
            pedal.prepare(self.sample_rate, self.block_size)

    def reset(self) -> None:
        for pedal in self._snapshot:
            pedal.reset()

    def process(self, audio: np.ndarray) -> np.ndarray:
        """Processa ``audio`` (canais, amostras) por todos os pedais ativos."""
        for pedal in self._snapshot:
            audio = pedal.process(audio)
        return audio
