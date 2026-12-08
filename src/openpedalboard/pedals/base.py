"""Base para pedais implementados com a biblioteca ``pedalboard`` (Spotify)."""

from __future__ import annotations

import numpy as np
import pedalboard as pb

from openpedalboard.core.pedal import Pedal


class PedalboardPedal(Pedal):
    """Pedal que encapsula um ou mais plugins do ``pedalboard``.

    Subclasses implementam :meth:`build`, que devolve a lista de plugins, e
    :meth:`apply`, que joga o valor de um knob nos plugins.
    """

    def __init__(self) -> None:
        super().__init__()
        self.board = pb.Pedalboard(self.build())
        for key, param in self.params.items():
            self.apply(key, param.value)

    def build(self) -> list:
        raise NotImplementedError

    def apply(self, key: str, value: float) -> None:
        raise NotImplementedError

    def on_param_changed(self, key: str, value: float) -> None:
        self.apply(key, value)

    def reset(self) -> None:
        with self._lock:
            self.board.reset()

    def _process(self, audio: np.ndarray) -> np.ndarray:
        return self.board.process(
            audio, self.sample_rate, buffer_size=max(self.block_size, audio.shape[-1]), reset=False
        )
