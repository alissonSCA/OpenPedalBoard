"""Afinador cromático: detecção de altura (YIN) e conversão para nota/cents.

A thread de áudio só copia amostras para um buffer circular (:meth:`Tuner.feed`);
a análise, mais pesada, roda na interface (:meth:`Tuner.read`), ~20 vezes
por segundo. Funciona de B0 (baixo de 5 cordas, ~31 Hz) até ~1,5 kHz, o que
cobre guitarra, baixo, violão, voz e a região central do teclado.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

MIN_FREQ = 28.0
MAX_FREQ = 1500.0
SILENCE_DB = -55.0      # abaixo disso o afinador considera que não há sinal
YIN_THRESHOLD = 0.15


@dataclass(frozen=True)
class NoteReading:
    frequency: float    # Hz detectado
    note: str           # ex.: "E"
    octave: int         # ex.: 2  (E2 = mi grave da guitarra)
    cents: float        # -50..+50 em relação à nota mais próxima
    target: float       # frequência exata da nota mais próxima
    clarity: float      # 0..1, confiança da detecção

    @property
    def label(self) -> str:
        return f"{self.note}{self.octave}"

    @property
    def in_tune(self) -> bool:
        return abs(self.cents) <= 3.0


def note_from_frequency(freq: float, a4: float = 440.0) -> tuple[str, int, float, float]:
    """Frequência -> (nome, oitava, cents, frequência alvo)."""
    midi = 69.0 + 12.0 * math.log2(freq / a4)
    nearest = int(round(midi))
    cents = (midi - nearest) * 100.0
    target = a4 * 2.0 ** ((nearest - 69) / 12.0)
    return NOTE_NAMES[nearest % 12], nearest // 12 - 1, cents, target


def detect_pitch(
    x: np.ndarray,
    sample_rate: float,
    min_freq: float = MIN_FREQ,
    max_freq: float = MAX_FREQ,
    threshold: float = YIN_THRESHOLD,
) -> tuple[float, float] | None:
    """Estima a frequência fundamental de ``x`` (mono) com o algoritmo YIN.

    Retorna ``(frequência, clareza)`` ou ``None`` se não houver nota estável.
    ``x`` precisa ter pelo menos ``2 * sample_rate / min_freq`` amostras.
    """
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()
    tau_min = max(2, int(sample_rate / max_freq))
    tau_max = int(sample_rate / min_freq) + 2
    n = x.size - tau_max  # janela de integração
    if n < tau_max // 2 or tau_max <= tau_min + 2:
        return None

    # Função diferença d(tau) = sum (x[j] - x[j+tau])^2, calculada via FFT.
    size = 1 << int(math.ceil(math.log2(x.size + n)))
    fx = np.fft.rfft(x, size)
    fw = np.fft.rfft(x[:n], size)
    corr = np.fft.irfft(fx * np.conj(fw), size)[: tau_max + 1]
    sq = np.concatenate(([0.0], np.cumsum(x * x)))
    energy0 = sq[n]
    energy_tau = sq[np.arange(tau_max + 1) + n] - sq[np.arange(tau_max + 1)]
    d = energy0 + energy_tau - 2.0 * corr
    d[0] = 0.0

    # Diferença normalizada cumulativa (CMND).
    cmnd = np.ones_like(d)
    cum = np.cumsum(d[1:])
    with np.errstate(divide="ignore", invalid="ignore"):
        cmnd[1:] = d[1:] * np.arange(1, tau_max + 1) / np.where(cum > 0, cum, np.inf)

    below = np.nonzero(cmnd[tau_min:tau_max] < threshold)[0]
    if below.size == 0:
        return None
    tau = int(below[0]) + tau_min
    while tau + 1 < tau_max and cmnd[tau + 1] < cmnd[tau]:
        tau += 1

    # Interpolação parabólica para precisão abaixo de uma amostra.
    a, b, c = cmnd[tau - 1], cmnd[tau], cmnd[tau + 1]
    denom = a - 2.0 * b + c
    shift = 0.5 * (a - c) / denom if abs(denom) > 1e-12 else 0.0
    period = tau + max(-1.0, min(1.0, shift))
    freq = sample_rate / period
    if not (min_freq <= freq <= max_freq):
        return None
    return freq, float(max(0.0, min(1.0, 1.0 - b)))


class Tuner:
    """Buffer de entrada + detecção suavizada para a interface."""

    def __init__(self, sample_rate: float = 48000.0, window_s: float = 0.085) -> None:
        self.a4 = 440.0
        self._window_s = window_s
        self._history: list[float] = []
        self.set_sample_rate(sample_rate)

    def set_sample_rate(self, sample_rate: float) -> None:
        self.sample_rate = float(sample_rate)
        size = 1 << int(math.ceil(math.log2(self.sample_rate * self._window_s)))
        self._buffer = np.zeros(size, dtype=np.float32)
        self._pos = 0
        self._history.clear()

    def clear(self) -> None:
        self._buffer.fill(0.0)
        self._history.clear()

    # --- Thread de áudio ------------------------------------------------
    def feed(self, mono: np.ndarray) -> None:
        """Copia um bloco mono para o buffer circular. Barato e sem alocação grande."""
        buf = self._buffer
        size = buf.size
        mono = mono[-size:]
        n = mono.size
        end = self._pos + n
        if end <= size:
            buf[self._pos:end] = mono
        else:
            first = size - self._pos
            buf[self._pos:] = mono[:first]
            buf[: n - first] = mono[first:]
        self._pos = end % size

    # --- Interface ------------------------------------------------------
    def snapshot(self) -> np.ndarray:
        return np.roll(self._buffer, -self._pos)

    def level_db(self) -> float:
        rms = float(np.sqrt(np.mean(np.square(self._buffer, dtype=np.float64))))
        return 20.0 * math.log10(rms) if rms > 1e-9 else -120.0

    def read(self) -> NoteReading | None:
        """Analisa o trecho mais recente. ``None`` quando não há nota."""
        if self.level_db() < SILENCE_DB:
            self._history.clear()
            return None
        result = detect_pitch(self.snapshot(), self.sample_rate)
        if result is None:
            return None
        freq, clarity = result
        # Mediana das últimas leituras: estabiliza a agulha e descarta saltos de oitava.
        if self._history and abs(1200 * math.log2(freq / self._history[-1])) > 80:
            self._history.clear()
        self._history.append(freq)
        del self._history[:-5]
        if len(self._history) < 2:  # nota nova: espera confirmar (evita erro no ataque)
            return None
        freq = float(np.median(self._history))
        note, octave, cents, target = note_from_frequency(freq, self.a4)
        return NoteReading(freq, note, octave, cents, target, clarity)
