"""Simulador de amplificador (pré + tone stack), sem arquivos externos.

Um pedal "Amp" genérico, pensado para ir antes de um **Cab IR**. A ideia não é
copiar um amplificador específico, e sim ter o comportamento que faz a
distorção soar como amplificador e não como "zumbido de pedal":

* corte de graves antes de saturar (``Tight``) e um leve realce de médios;
* dois estágios de saturação em série (o primeiro assimétrico, como uma
  válvula, gera harmônicos pares), com filtros entre eles;
* tudo isso **com sobreamostragem 4x**: a saturação gera harmônicos acima de
  24 kHz que, sem isso, voltariam rebatidos como chiado metálico (aliasing);
* tone stack (Bass/Mid/Treble) e Presence depois da saturação, como num amp.

Sozinho ele ainda soa áspero: os agudos acima de ~6 kHz são cortados pelo
falante. Coloque um **Cab IR** depois (ou use um modelo NAM no lugar dele).
"""

from __future__ import annotations

import math

import numpy as np
import pedalboard as pb

from openpedalboard.core.parameters import Parameter as P
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import registry

OVERSAMPLE = 4
FIR_TAPS = 64
GAIN_COMPENSATION = 0.35  # dB de volume tirados por dB de Gain


def _lowpass_fir(cutoff: float, taps: int) -> np.ndarray:
    """FIR passa-baixas por janela de Kaiser; ``cutoff`` em fração da taxa (0..0.5)."""
    n = np.arange(taps) - (taps - 1) / 2
    h = 2 * cutoff * np.sinc(2 * cutoff * n) * np.kaiser(taps, 8.0)
    return (h / h.sum()).astype(np.float64)


class _FIR:
    """FIR com memória entre blocos (um histórico por canal)."""

    def __init__(self, h: np.ndarray) -> None:
        self.h = h
        self.hist = np.zeros((1, len(h) - 1))

    def reset(self) -> None:
        self.hist[:] = 0.0

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.hist.shape[0] != x.shape[0]:
            self.hist = np.zeros((x.shape[0], len(self.h) - 1))
        xx = np.concatenate([self.hist, x], axis=1)
        self.hist = xx[:, -(len(self.h) - 1):]
        return np.stack([np.convolve(row, self.h, mode="valid") for row in xx])


class Oversampler:
    """Sobe a taxa ``factor`` vezes (zeros + FIR) e desce de volta (FIR + dizimação)."""

    def __init__(self, factor: int = OVERSAMPLE, taps: int = FIR_TAPS) -> None:
        self.factor = factor
        h = _lowpass_fir(0.45 / factor, taps)
        self.up_fir = _FIR(h * factor)
        self.down_fir = _FIR(h)

    def reset(self) -> None:
        self.up_fir.reset()
        self.down_fir.reset()

    def up(self, x: np.ndarray) -> np.ndarray:
        z = np.zeros((x.shape[0], x.shape[1] * self.factor))
        z[:, :: self.factor] = x
        return self.up_fir(z)

    def down(self, x: np.ndarray) -> np.ndarray:
        return self.down_fir(x)[:, :: self.factor]


def _tube(x: np.ndarray, bias: float) -> np.ndarray:
    """Saturação suave assimétrica (bias desloca o ponto de operação)."""
    return np.tanh(x + bias) - math.tanh(bias)


@registry.register
class AmpPedal(Pedal):
    type_id = "amp"
    display_name = "Amp"
    category = "amp"
    color = "#2b2b2b"
    description = ("Pré de amplificador genérico (limpo a alto ganho). "
                   "Use um Cab IR depois dele.")

    def __init__(self) -> None:
        self.os = Oversampler()
        self.pre = pb.Pedalboard([pb.HighpassFilter(100.0), pb.PeakFilter(800.0, 0.0, 0.7)])
        # filtros dentro da sobreamostragem (taxa x4): tiram DC e amaciam entre estágios
        self.inter1 = pb.Pedalboard([pb.HighpassFilter(25.0), pb.LowpassFilter(9000.0)])
        self.inter2 = pb.Pedalboard([pb.HighpassFilter(25.0), pb.LowpassFilter(7000.0)])
        self.post = pb.Pedalboard([
            pb.LowShelfFilter(110.0, 0.0, 0.7),
            pb.PeakFilter(650.0, 0.0, 0.8),
            pb.HighShelfFilter(2800.0, 0.0, 0.7),
            pb.PeakFilter(4000.0, 0.0, 0.8),
            pb.Gain(0.0),
        ])
        self.g1 = self.g2 = 1.0
        super().__init__()
        for key, param in self.params.items():
            self.on_param_changed(key, param.value)

    def define_parameters(self):
        return [
            P("gain_db", "Gain", -12, 60, 20, "dB"),
            P("bass_db", "Bass", -12, 12, 0, "dB"),
            P("mid_db", "Mid", -12, 12, 0, "dB"),
            P("treble_db", "Treble", -12, 12, 0, "dB"),
            P("presence_db", "Presence", -12, 12, 0, "dB"),
            P("tight_hz", "Tight", 40, 400, 100, "Hz", "log"),
            P("level_db", "Level", -30, 20, 0, "dB"),
        ]

    def on_param_changed(self, key, value):
        if key == "gain_db":
            # o ganho é dividido entre os dois estágios; o realce de médios
            # antes da saturação cresce com o ganho (como num amp de alto ganho)
            first = value if value <= 0 else 0.6 * value
            self.g1 = 10 ** (first / 20)
            self.g2 = 10 ** (max(0.0, 0.4 * value) / 20)
            self.pre[1].gain_db = min(6.0, max(0.0, value / 8))
            self._update_output()
        elif key == "tight_hz":
            self.pre[0].cutoff_frequency_hz = value
        elif key == "bass_db":
            self.post[0].gain_db = value
        elif key == "mid_db":
            self.post[1].gain_db = value
        elif key == "treble_db":
            self.post[2].gain_db = value
        elif key == "presence_db":
            self.post[3].gain_db = value
        elif key == "level_db":
            self._update_output()

    def _update_output(self) -> None:
        # compensa parte do ganho: subir o Gain satura mais sem estourar o volume
        gain = self.params["gain_db"].value
        self.post[4].gain_db = self.params["level_db"].value - GAIN_COMPENSATION * max(0.0, gain)

    def reset(self) -> None:
        with self._lock:
            self.os.reset()
            for board in (self.pre, self.inter1, self.inter2, self.post):
                board.reset()

    def _process(self, audio: np.ndarray) -> np.ndarray:
        sr = self.sample_rate
        n = audio.shape[-1]
        bs = max(self.block_size, n)
        x = self.pre.process(audio, sr, buffer_size=bs, reset=False)
        up = self.os.up(x.astype(np.float64))
        y = _tube(up * self.g1, 0.25).astype(np.float32)
        y = self.inter1.process(y, sr * OVERSAMPLE, buffer_size=bs * OVERSAMPLE, reset=False)
        y = np.tanh(y.astype(np.float64) * self.g2).astype(np.float32)
        y = self.inter2.process(y, sr * OVERSAMPLE, buffer_size=bs * OVERSAMPLE, reset=False)
        down = self.os.down(y.astype(np.float64)).astype(np.float32)
        return self.post.process(down, sr, buffer_size=bs, reset=False)
