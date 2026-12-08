"""Pedais especiais, pensados principalmente para voz (mas funcionam na guitarra).

Todos são de baixa latência, para poder usar ao vivo numa chamada de vídeo:

* **Pitch Shifter** – muda a altura (esquilo, monstro, harmonia). Latência
  média de metade da janela (20 ms no padrão).
* **Vibrato** – oscila a altura (voz "bêbada", embaixo d'água).
* **Ring Mod** – multiplica o sinal por um seno (robô, alienígena).
* **Bitcrusher** – reduz bits e taxa de amostragem (rádio velho, videogame).
* **High Cut** – filtro passa-baixas (telefone, megafone, abafado).

Pitch Shifter, Vibrato, Ring Mod e Bitcrusher são escritos só com NumPy e
processam o bloco inteiro de uma vez (sem laço por amostra).
"""

from __future__ import annotations

import math

import numpy as np
import pedalboard as pb

from openpedalboard.core.parameters import Parameter as P
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import registry
from openpedalboard.pedals.base import PedalboardPedal

TWO_PI = 2.0 * math.pi


class DelayLine:
    """Linha de atraso circular com leitura fracionária (interpolação linear).

    Guarda um buffer por canal. ``process`` grava o bloco e lê cada amostra
    com o atraso (em amostras) pedido em ``delays`` – um array do tamanho do
    bloco, o que permite modular o atraso amostra a amostra.
    """

    def __init__(self, size: int = 1 << 16) -> None:
        self.size = size
        self.buf = np.zeros((1, size), dtype=np.float32)
        self.pos = 0

    def reset(self) -> None:
        self.buf[:] = 0.0
        self.pos = 0

    def write(self, audio: np.ndarray) -> None:
        """Grava um bloco (no máximo metade do buffer)."""
        channels, n = audio.shape
        if self.buf.shape[0] != channels:
            self.buf = np.zeros((channels, self.size), dtype=np.float32)
            self.pos = 0
        self.buf[:, (self.pos + np.arange(n)) % self.size] = audio
        self.pos = (self.pos + n) % self.size

    def read(self, n: int, delays: np.ndarray) -> np.ndarray:
        """Lê as últimas ``n`` amostras gravadas, cada uma atrasada ``delays[i]``."""
        start = self.pos - n
        read = (start + np.arange(n)).astype(np.float64) - delays
        i0 = np.floor(read)
        frac = (read - i0).astype(np.float32)
        i0 = i0.astype(np.int64) % self.size
        return self.buf[:, i0] * (1.0 - frac) + self.buf[:, (i0 + 1) % self.size] * frac

    def process(self, audio: np.ndarray, delays: np.ndarray) -> np.ndarray:
        self.write(audio)
        return self.read(audio.shape[-1], delays)


def blockwise(func, audio: np.ndarray, limit: int = 8192) -> np.ndarray:
    """Divide blocos muito grandes (render offline) para caber na linha de atraso."""
    if audio.shape[-1] <= limit:
        return func(audio)
    return np.concatenate([func(audio[:, i : i + limit])
                           for i in range(0, audio.shape[-1], limit)], axis=1)


def _mix(dry: np.ndarray, wet: np.ndarray, mix: float) -> np.ndarray:
    if mix >= 1.0:
        return wet.astype(np.float32, copy=False)
    return (dry * (1.0 - mix) + wet * mix).astype(np.float32, copy=False)


@registry.register
class PitchShifterPedal(Pedal):
    """Pitch shifter de linha de atraso com duas "cabeças" que se cruzam.

    É a técnica dos pitch shifters/harmonizers digitais clássicos: lê o
    buffer mais rápido (sobe) ou mais devagar (desce) que a gravação, e
    alterna entre duas leituras defasadas com crossfade para esconder o
    salto. Não preserva formantes – é justamente isso que dá o efeito
    "esquilo" (para cima) e "monstro" (para baixo).
    """

    type_id = "pitch_shifter"
    display_name = "Pitch Shifter"
    category = "fx"
    color = "#d9488f"
    description = "Muda a altura da voz: esquilo (+), monstro (−) ou harmonia (Mix)."

    def __init__(self) -> None:
        super().__init__()
        self.line = DelayLine()
        self._phase = 0.0

    def define_parameters(self):
        return [
            P("semitones", "Pitch", -24, 24, 7, "st"),
            P("window_ms", "Window", 10, 100, 40, "ms", "log"),
            P("mix", "Mix", 0, 1, 1),
        ]

    def reset(self) -> None:
        self.line.reset()
        self._phase = 0.0

    def _process(self, audio: np.ndarray) -> np.ndarray:
        return blockwise(self._process_block, audio)

    def _process_block(self, audio: np.ndarray) -> np.ndarray:
        n = audio.shape[-1]
        ratio = 2.0 ** (self.params["semitones"].value / 12.0)
        window = self.params["window_ms"].value * self.sample_rate / 1000.0
        step = (1.0 - ratio) / window  # quanto a fase anda por amostra
        phases = (self._phase + step * np.arange(1, n + 1)) % 1.0
        if n:
            self._phase = float(phases[-1])
        other = (phases + 0.5) % 1.0
        self.line.write(audio)
        # Ganhos seno/cosseno: potência constante no crossfade
        wet = (self.line.read(n, 1.0 + phases * window) * np.sin(np.pi * phases)
               + self.line.read(n, 1.0 + other * window) * np.sin(np.pi * other))
        return _mix(audio, wet.astype(np.float32), self.params["mix"].value)


@registry.register
class VibratoPedal(Pedal):
    type_id = "vibrato"
    display_name = "Vibrato"
    category = "fx"
    color = "#4fa37a"
    description = "Faz a altura ondular: voz bêbada, embaixo d'água, fita velha."

    def __init__(self) -> None:
        super().__init__()
        self.line = DelayLine()
        self._phase = 0.0

    def define_parameters(self):
        return [
            P("rate_hz", "Rate", 0.1, 12, 5, "Hz", "log"),
            P("depth_ms", "Depth", 0.1, 15, 2, "ms", "log"),
            P("mix", "Mix", 0, 1, 1),
        ]

    def reset(self) -> None:
        self.line.reset()
        self._phase = 0.0

    def _process(self, audio: np.ndarray) -> np.ndarray:
        return blockwise(self._process_block, audio)

    def _process_block(self, audio: np.ndarray) -> np.ndarray:
        n = audio.shape[-1]
        step = TWO_PI * self.params["rate_hz"].value / self.sample_rate
        phases = self._phase + step * np.arange(n)
        self._phase = float((self._phase + step * n) % TWO_PI)
        depth = self.params["depth_ms"].value * self.sample_rate / 1000.0
        delays = 1.0 + depth * 0.5 * (1.0 - np.cos(phases))
        wet = self.line.process(audio, delays)
        return _mix(audio, wet, self.params["mix"].value)


@registry.register
class RingModPedal(Pedal):
    type_id = "ring_mod"
    display_name = "Ring Mod"
    category = "fx"
    color = "#8a8f98"
    description = "Voz metálica: robô (30–80 Hz), alienígena (300+ Hz)."

    def __init__(self) -> None:
        super().__init__()
        self._phase = 0.0

    def define_parameters(self):
        return [
            P("freq_hz", "Freq", 10, 2000, 50, "Hz", "log"),
            P("mix", "Mix", 0, 1, 1),
        ]

    def reset(self) -> None:
        self._phase = 0.0

    def _process(self, audio: np.ndarray) -> np.ndarray:
        n = audio.shape[-1]
        step = TWO_PI * self.params["freq_hz"].value / self.sample_rate
        phases = self._phase + step * np.arange(n)
        self._phase = float((self._phase + step * n) % TWO_PI)
        wet = audio * np.sin(phases).astype(np.float32)
        return _mix(audio, wet, self.params["mix"].value)


@registry.register
class BitcrusherPedal(Pedal):
    type_id = "bitcrusher"
    display_name = "Bitcrusher"
    category = "fx"
    color = "#c4b416"
    description = "Menos bits e menos amostras: som de videogame e rádio velho."

    def __init__(self) -> None:
        super().__init__()
        self._counter = 0
        self._held: np.ndarray | None = None

    def define_parameters(self):
        return [
            P("bits", "Bits", 2, 16, 8, "bit"),
            P("downsample", "Crush", 1, 40, 4, "x", "log"),
            P("mix", "Mix", 0, 1, 1),
        ]

    def reset(self) -> None:
        self._counter = 0
        self._held = None

    def _process(self, audio: np.ndarray) -> np.ndarray:
        channels, n = audio.shape
        factor = max(1, int(round(self.params["downsample"].value)))
        if self._held is None or self._held.shape[0] != channels:
            self._held = np.zeros(channels, dtype=np.float32)
        # Sample-and-hold: segura a amostra a cada `factor` amostras
        t = self._counter + np.arange(n)
        is_new = (t % factor) == 0
        idx = np.where(is_new, np.arange(n), -1)
        idx = np.maximum.accumulate(idx)
        held = np.where(idx >= 0, audio[:, np.maximum(idx, 0)], self._held[:, np.newaxis])
        if n:
            self._held = held[:, -1].copy()
        self._counter = int((self._counter + n) % factor)
        # Quantização em `bits` bits
        levels = 2.0 ** (self.params["bits"].value - 1)
        wet = np.round(held * levels) / levels
        return _mix(audio, wet.astype(np.float32), self.params["mix"].value)


@registry.register
class HighCutPedal(PedalboardPedal):
    type_id = "lowpass"
    display_name = "High Cut"
    category = "eq"
    color = "#7d8b99"
    description = "Filtro passa-baixas: tira agudos (telefone, abafado, embaixo d'água)."

    def define_parameters(self):
        return [P("cutoff_hz", "Cutoff", 200, 20000, 8000, "Hz", "log")]

    def build(self):
        # Dois filtros de 1ª ordem em série: 12 dB/oitava, sem latência
        self.filters = [pb.LowpassFilter(), pb.LowpassFilter()]
        return list(self.filters)

    def apply(self, key, value):
        for lp in self.filters:
            lp.cutoff_frequency_hz = value
