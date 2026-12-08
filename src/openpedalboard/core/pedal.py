"""Classe base de todos os pedais."""

from __future__ import annotations

import threading
import uuid
from typing import Any, ClassVar

import numpy as np

from openpedalboard.core.parameters import Parameter


class Pedal:
    """Um efeito na cadeia.

    Subclasses devem definir os atributos de classe e implementar
    :meth:`_process`. O áudio trafega como ``np.ndarray`` ``float32`` no
    formato ``(canais, amostras)``.

    O método :meth:`process` é chamado pela thread de áudio; alterações de
    parâmetros vêm da interface. Por isso, subclasses que reconstroem objetos
    internos devem fazê-lo dentro de ``self._lock``.
    """

    type_id: ClassVar[str] = "base"
    display_name: ClassVar[str] = "Pedal"
    category: ClassVar[str] = "utility"
    color: ClassVar[str] = "#808080"
    description: ClassVar[str] = ""

    def __init__(self) -> None:
        self.uid = uuid.uuid4().hex[:8]
        self.enabled = True
        self.name = self.display_name
        self.sample_rate = 48000.0
        self.block_size = 256
        self._lock = threading.RLock()
        self.params: dict[str, Parameter] = {p.key: p for p in self.define_parameters()}

    # --- Definição -------------------------------------------------------
    def define_parameters(self) -> list[Parameter]:
        return []

    # --- Parâmetros ------------------------------------------------------
    def get_param(self, key: str) -> float:
        return self.params[key].value

    def set_param(self, key: str, value: float) -> None:
        param = self.params[key]
        param.value = param.clamp(value)
        with self._lock:
            self.on_param_changed(key, param.value)

    def on_param_changed(self, key: str, value: float) -> None:
        """Hook para aplicar o novo valor no DSP interno."""

    # --- Ciclo de vida de áudio -----------------------------------------
    def prepare(self, sample_rate: float, block_size: int) -> None:
        self.sample_rate = float(sample_rate)
        self.block_size = int(block_size)

    def reset(self) -> None:
        """Limpa estados internos (caudas de delay/reverb etc.)."""

    def process(self, audio: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return audio
        with self._lock:
            return self._process(audio)

    def _process(self, audio: np.ndarray) -> np.ndarray:
        return audio

    # --- Serialização ----------------------------------------------------
    def extra_state(self) -> dict[str, Any]:
        """Estado além dos knobs (ex.: caminho de arquivo). Sobrescreva se precisar."""
        return {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type_id,
            "name": self.name,
            "enabled": self.enabled,
            "params": {k: p.value for k, p in self.params.items()},
            "state": self.extra_state(),
        }

    def apply_dict(self, data: dict[str, Any]) -> None:
        self.enabled = bool(data.get("enabled", True))
        self.name = data.get("name", self.name)
        for key, value in data.get("params", {}).items():
            if key in self.params:
                self.set_param(key, value)

    def __repr__(self) -> str:
        state = "on" if self.enabled else "bypass"
        return f"<{type(self).__name__} {self.name!r} {state}>"
