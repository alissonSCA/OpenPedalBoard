"""Parâmetros de pedal (os "knobs")."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Parameter:
    """Um parâmetro contínuo de um pedal, exibido como knob.

    ``scale="log"`` faz o knob andar em escala logarítmica (útil para
    frequências e tempos). O valor guardado é sempre o valor real.
    """

    key: str
    label: str
    minimum: float
    maximum: float
    default: float
    unit: str = ""
    scale: str = "linear"  # "linear" ou "log"
    value: float = field(default=math.nan)

    def __post_init__(self) -> None:
        if self.maximum <= self.minimum:
            raise ValueError(f"Parâmetro {self.key}: máximo deve ser maior que o mínimo")
        if self.scale == "log" and self.minimum <= 0:
            raise ValueError(f"Parâmetro {self.key}: escala log exige mínimo > 0")
        if math.isnan(self.value):
            self.value = self.default
        self.value = self.clamp(self.value)

    def clamp(self, value: float) -> float:
        return min(self.maximum, max(self.minimum, float(value)))

    # Conversão entre valor real e posição normalizada do knob (0..1)
    def to_normalized(self, value: float | None = None) -> float:
        v = self.value if value is None else self.clamp(value)
        if self.scale == "log":
            lo, hi = math.log(self.minimum), math.log(self.maximum)
            return (math.log(v) - lo) / (hi - lo)
        return (v - self.minimum) / (self.maximum - self.minimum)

    def from_normalized(self, position: float) -> float:
        p = min(1.0, max(0.0, float(position)))
        if self.scale == "log":
            lo, hi = math.log(self.minimum), math.log(self.maximum)
            return math.exp(lo + p * (hi - lo))
        return self.minimum + p * (self.maximum - self.minimum)

    def display(self, value: float | None = None) -> str:
        v = self.value if value is None else value
        if abs(v) >= 1000:
            text = f"{v / 1000:.1f}k"
        elif abs(v) >= 100:
            text = f"{v:.0f}"
        elif abs(v) >= 10:
            text = f"{v:.1f}"
        else:
            text = f"{v:.2f}"
        return f"{text} {self.unit}".strip()
