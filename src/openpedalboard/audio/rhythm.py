"""Metrônomo, ritmos de bateria e tap tempo.

Os sons são sintetizados aqui mesmo, na taxa de amostragem em uso: não há samples de
terceiros nem arquivos para carregar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

MIN_BPM, MAX_BPM = 40.0, 240.0

METRONOME = "metronome"

#: Pausa que faz o tap tempo começar de novo. Um pouco mais que uma batida a 40 BPM.
TAP_TIMEOUT = 1.8
TAP_COUNT = 5  # usa só as últimas pisadas, para acompanhar mudanças de andamento


# --- Ritmos --------------------------------------------------------------------
@dataclass(frozen=True)
class Pattern:
    """``events``: (instante em batidas, som, intensidade), em ordem."""

    name: str
    beats_per_bar: int
    beats: int  # duração total; o ritmo pode ter mais de um compasso
    events: tuple[tuple[float, str, float], ...]


_LEVELS = {"X": 1.0, "x": 0.7, "o": 0.35}  # acento, normal, nota fantasma


def _pattern(name: str, steps_per_beat: int, beats_per_bar: int = 4, **lines: str) -> Pattern:
    """Cada linha é um som; cada caractere, um passo (``|`` só separa os compassos)."""
    events = []
    beats = 0
    for sound, line in lines.items():
        steps = line.replace("|", "").replace(" ", "")
        beats = len(steps) // steps_per_beat
        events += [(i / steps_per_beat, sound, _LEVELS[c])
                   for i, c in enumerate(steps) if c != "."]
    return Pattern(name, beats_per_bar, beats, tuple(sorted(events)))


PATTERNS: dict[str, Pattern] = {
    "rock": _pattern(
        "Rock", 4,
        hat="X.x.X.x.X.x.X.x.|X.x.X.x.X.x.X.x.",
        snare="....X.......X...|....X.......X...",
        kick="X.......X.x.....|X.....x.X.x.....",
    ),
    "pop": _pattern(
        "Pop", 4,
        hat="X.x.X.x.X.x.X.x.|X.x.X.x.X.x.X...",
        open_hat="................|..............x.",
        snare="....X.......X...|....X.......X...",
        kick="X.....x...x.....|X.....x...x.....",
    ),
    "ballad": _pattern(
        "Balada", 4,
        ride="X...x...X...x...|X...x...X...x...",
        rim="........X.......|........X.......",
        kick="X.............x.|X.....x.........",
    ),
    "blues": _pattern(  # tercinas
        "Blues (shuffle)", 3,
        ride="X.xX.xX.xX.x|X.xX.xX.xX.x",
        snare="...X.....X..|...X.....X.o",
        kick="X.....X.x...|X....xX.....",
    ),
    "funk": _pattern(
        "Funk", 4,
        hat="XxxxXxxxXxxxXx.x|XxxxXxxxXxxxXx.x",
        open_hat="..............x.|..............x.",
        snare="....X..o.o..X..o|....X..o.o..X..o",
        kick="X.x.......x..x..|X.x....x..x.....",
    ),
    "metal": _pattern(
        "Metal", 4,
        ride="X...X...X...X...|X...X...X...X...",
        snare="....X.......X...|....X.......X.x.",
        kick="XxxxXxxxXxxxXxxx|XxxxXxxxXxxxXxxx",
    ),
    "bossa": _pattern(
        "Bossa nova", 4,
        hat="x.x.x.x.x.x.x.x.|x.x.x.x.x.x.x.x.",
        rim="X..X..X...X..X..|X..X..X...X..X..",
        kick="X..xX..xX..xX..x|X..xX..xX..xX..x",
    ),
}


def metronome(beats_per_bar: int) -> Pattern:
    events = tuple((float(b), "click_high" if b == 0 else "click_low", 1.0)
                   for b in range(beats_per_bar))
    return Pattern("Metrônomo", beats_per_bar, beats_per_bar, events)


def pattern_for(key: str, beats_per_bar: int) -> Pattern:
    """O ritmo escolhido, ou o metrônomo se ele não cabe nesse compasso."""
    pattern = PATTERNS.get(key)
    if pattern is None or pattern.beats_per_bar != beats_per_bar:
        return metronome(beats_per_bar)
    return pattern


# --- Sons ------------------------------------------------------------------------
def build_kit(sample_rate: float) -> dict[str, np.ndarray]:
    """Sintetiza os sons da bateria e os cliques."""
    sr = float(sample_rate)
    rng = np.random.default_rng(7)

    def time(seconds: float) -> np.ndarray:
        return np.arange(int(seconds * sr)) / sr

    def noise(t: np.ndarray, low: float, high: float) -> np.ndarray:
        spectrum = np.fft.rfft(rng.normal(size=t.size))
        freqs = np.fft.rfftfreq(t.size, 1 / sr)
        spectrum *= 1 / (1 + (low / np.maximum(freqs, 1.0)) ** 6) / (1 + (freqs / high) ** 6)
        x = np.fft.irfft(spectrum, t.size)
        return x / np.max(np.abs(x))

    def metallic(t: np.ndarray, base: float) -> np.ndarray:
        """Ondas quadradas desafinadas entre si, como nos pratos das baterias eletrônicas."""
        ratios = (1.0, 1.342, 1.2312, 1.6532, 1.9523, 2.1523)
        return sum(np.sign(np.sin(2 * np.pi * base * r * t)) for r in ratios) / len(ratios)

    def highpass(x: np.ndarray, cutoff: float) -> np.ndarray:
        spectrum = np.fft.rfft(x)
        freqs = np.fft.rfftfreq(x.size, 1 / sr)
        return np.fft.irfft(spectrum / (1 + (cutoff / np.maximum(freqs, 1.0)) ** 6), x.size)

    def click(freq: float) -> np.ndarray:
        t = time(0.05)
        return np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.010)

    kit = {"click_high": click(1760.0) * 0.8, "click_low": click(1175.0) * 0.6}

    t = time(0.35)
    phase = 2 * np.pi * (48 * t + 110 * 0.028 * (1 - np.exp(-t / 0.028)))
    kit["kick"] = (np.sin(phase) * np.exp(-t / 0.11)
                   + 0.25 * noise(t, 1500, 6000) * np.exp(-t / 0.004)) * 0.95

    t = time(0.28)
    body = np.sin(2 * np.pi * 188 * t) + 0.6 * np.sin(2 * np.pi * 331 * t)
    kit["snare"] = (0.42 * body * np.exp(-t / 0.045)
                    + 0.65 * noise(t, 900, 9000) * np.exp(-t / 0.075)) * 0.8

    t = time(0.06)
    kit["rim"] = (np.sin(2 * np.pi * 1720 * t) + 0.5 * np.sin(2 * np.pi * 820 * t)
                  + 0.3 * noise(t, 2000, 9000)) * np.exp(-t / 0.009) * 0.5

    for name, seconds, decay, level in (("hat", 0.10, 0.022, 0.34), ("open_hat", 0.45, 0.13, 0.32)):
        t = time(seconds)
        x = highpass(metallic(t, 540) + 0.8 * noise(t, 6000, 16000), 7000)
        kit[name] = x / np.max(np.abs(x)) * np.exp(-t / decay) * level

    t = time(0.9)
    wash = highpass(metallic(t, 410), 5000)
    bell = np.sin(2 * np.pi * 3150 * t) + 0.6 * np.sin(2 * np.pi * 4730 * t)
    kit["ride"] = (wash / np.max(np.abs(wash)) * np.exp(-t / 0.20)
                   + 0.35 * bell * np.exp(-t / 0.09)) * 0.24

    for name, x in kit.items():
        fade = min(x.size, int(0.005 * sr))
        x[-fade:] *= np.linspace(1, 0, fade)
        kit[name] = x.astype(np.float32)
    return kit


class RhythmPlayer:
    """Toca um :class:`Pattern` sobre uma grade de batidas, amostra a amostra."""

    def __init__(self, sample_rate: float) -> None:
        self.kit = build_kit(sample_rate)
        self._voices: list[list] = []  # [amostras, posição, volume, som]

    def silence(self) -> None:
        self._voices.clear()

    def trigger(self, pattern: Pattern, start: int, frames: int,
                origin: float, beat_len: float) -> None:
        """Dispara os sons que começam em ``[start, start + frames)``."""
        length = pattern.beats * beat_len
        cycle = math.floor((start - origin) / length)
        while origin + cycle * length < start + frames:
            for beat, sound, level in pattern.events:
                # arredondar o instante (e não a diferença) garante que cada nota
                # caia em exatamente um bloco
                at = math.ceil(origin + cycle * length + beat * beat_len - 1e-6)
                if start <= at < start + frames:
                    if sound in ("hat", "open_hat"):  # o chimbal fechado corta o aberto
                        for voice in self._voices:
                            if voice[3] == "open_hat":
                                voice[0] = voice[0][: voice[1] + at - start]
                    self._voices.append([self.kit[sound], start - at, level, sound])
            cycle += 1

    def render(self, frames: int) -> np.ndarray | None:
        """Mistura mono dos sons que estão soando. ``None`` = silêncio."""
        if not self._voices:
            return None
        out = np.zeros(frames, dtype=np.float32)
        alive = []
        for voice in self._voices:
            sound, position, level, _ = voice
            begin = max(0, -position)
            source = sound[position + begin: position + frames]
            out[begin: begin + source.size] += source * level
            voice[1] = position + frames
            if voice[1] < sound.size:
                alive.append(voice)
        self._voices = alive
        return out


# --- Tap tempo ---------------------------------------------------------------------
class TapTempo:
    def __init__(self) -> None:
        self._taps: list[float] = []

    def tap(self, at: float) -> float | None:
        """Registra uma pisada (instante em segundos). Devolve o BPM a partir da segunda."""
        if self._taps and not 0 < at - self._taps[-1] <= TAP_TIMEOUT:
            self._taps.clear()
        self._taps = [*self._taps, at][-TAP_COUNT:]
        if len(self._taps) < 2:
            return None
        # a mediana descarta uma pisada fora do tempo
        bpm = 60.0 / float(np.median(np.diff(self._taps)))
        return min(MAX_BPM, max(MIN_BPM, bpm))
