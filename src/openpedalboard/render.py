"""Processamento offline: passa um arquivo de áudio pela cadeia de pedais.

Útil para testar sem placa de som e sem guitarra::

    openpedalboard --render saida.wav                       # usa um riff sintetizado
    openpedalboard --render saida.wav --input guitarra.wav --profile Baixo
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from openpedalboard.core.chain import PedalChain

BLOCK = 256


def synth_guitar_riff(sample_rate: int = 48000) -> np.ndarray:
    """Riff curto de guitarra limpa (síntese Karplus-Strong), shape (1, n)."""
    rng = np.random.default_rng(7)
    # (frequência, duração em segundos): E2, G2, A2, E2, G2, B♭2, A2 + acorde
    notes = [(82.41, 0.35), (98.0, 0.35), (110.0, 0.6), (82.41, 0.35), (98.0, 0.35),
             (116.54, 0.25), (110.0, 0.9)]
    parts = []
    for freq, dur in notes:
        n = int(dur * sample_rate)
        period = int(sample_rate / freq)
        buf = rng.uniform(-0.5, 0.5, period)
        out = np.empty(n)
        for i in range(n):
            out[i] = buf[i % period]
            buf[i % period] = 0.996 * 0.5 * (buf[i % period] + buf[(i + 1) % period])
        parts.append(out)
    chord = np.zeros(int(1.5 * sample_rate))
    for freq in (82.41, 123.47, 164.81, 207.65, 246.94, 329.63):  # E maior
        period = int(sample_rate / freq)
        buf = rng.uniform(-0.3, 0.3, period)
        for i in range(chord.size):
            chord[i] += buf[i % period]
            buf[i % period] = 0.997 * 0.5 * (buf[i % period] + buf[(i + 1) % period])
    parts.append(chord / 3)
    audio = np.concatenate(parts + [np.zeros(sample_rate)])  # 1 s de cauda
    return (0.5 * audio / np.max(np.abs(audio))).astype(np.float32)[np.newaxis, :]


def _pluck(freq: float, n: int, sample_rate: int, rng, amp: float = 0.5,
           pick: float = 0.18, decay: float = 0.996) -> np.ndarray:
    """Corda dedilhada (Karplus-Strong) com posição da palheta e captador.

    ``pick`` é a posição da palhetada (fração da corda): cria o filtro pente
    que dá o timbre de corda de aço em vez de "sintetizador".
    """
    period = max(2, int(round(sample_rate / freq)))
    buf = rng.uniform(-amp, amp, period)
    shift = max(1, int(pick * period))
    buf = buf - np.roll(buf, shift)  # palheta em ``pick`` da corda
    out = np.empty(n)
    idx = 0
    for i in range(n):
        j = idx + 1 if idx + 1 < period else 0
        out[i] = buf[idx]
        buf[idx] = decay * 0.5 * (buf[idx] + buf[j])
        idx = j
    # captador: leve realce em ~3 kHz e corte acima (como um single/humbucker)
    import pedalboard as pb

    board = pb.Pedalboard([pb.PeakFilter(2800, 4.0, 1.2), pb.LowpassFilter(6000)])
    return board(out.astype(np.float32), sample_rate).astype(np.float64)


def synth_guitar_lead(sample_rate: int = 48000) -> np.ndarray:
    """Frase de solo sintetizada (pentatônica de Lá, regiões médias/agudas), shape (1, n).

    Complementa :func:`synth_guitar_riff` (graves) para ouvir e igualar o
    volume de presets de solo, onde as notas ficam entre A3 e A5.
    """
    rng = np.random.default_rng(5)
    midi = [69, 72, 74, 76, 74, 72, 74, 79, 76, 81, 79, 76, 74, 76]
    durs = [0.25, 0.25, 0.25, 0.5, 0.25, 0.25, 0.5, 0.25, 0.25, 0.75, 0.25, 0.25, 0.25, 1.4]
    parts = [np.zeros(int(0.05 * sample_rate))]
    for note, dur in zip(midi, durs, strict=True):
        n = int(dur * sample_rate)
        freq = 440.0 * 2 ** ((note - 69) / 12)
        tone = _pluck(freq, n, sample_rate, rng, decay=0.9985)
        env = np.ones(n)
        env[-200:] = np.linspace(1, 0, 200)  # abafa ao trocar de nota
        parts.append(tone * env)
    audio = np.concatenate(parts + [np.zeros(sample_rate)])
    return (0.45 * audio / np.max(np.abs(audio))).astype(np.float32)[np.newaxis, :]


def synth_voice(sample_rate: int = 48000) -> np.ndarray:
    """Frase "falada" sintética (~4,5 s + 1 s de silêncio), shape (1, n).

    Pulso glotal com entonação + formantes de vogais (a, e, i, o, u) e um
    pouco de ruído de consoante. Não é inteligível, mas tem a dinâmica,
    as pausas e o espectro de uma voz – serve para testes e para igualar
    volume dos presets de voz sem depender de gravação.
    """
    import pedalboard as pb

    rng = np.random.default_rng(11)
    formants = {"a": (750, 1200, 2600), "e": (450, 1900, 2600), "i": (300, 2300, 3000),
                "o": (500, 900, 2500), "u": (350, 800, 2400)}
    syllables = "a e i o a u e o i a e a o u a i".split()
    parts = []
    for k, vowel in enumerate(syllables):
        dur = 0.17 + 0.06 * rng.random()
        n = int(dur * sample_rate)
        t = np.arange(n) / sample_rate
        f0 = 125 + 25 * math.sin(k * 0.8) - 30 * t / dur * (k % 4 == 3)  # entonação
        phase = np.cumsum(np.full(n, f0) * (1 + 0.01 * np.sin(2 * np.pi * 5 * t))) / sample_rate
        glottal = (phase % 1.0) ** 3 - 0.25  # pulso assimétrico, rico em harmônicos
        board = pb.Pedalboard([pb.PeakFilter(f, 14 - 4 * i, 4.0)
                               for i, f in enumerate(formants[vowel])]
                              + [pb.LowpassFilter(4500), pb.HighpassFilter(90)])
        voiced = board(glottal.astype(np.float32), sample_rate)
        voiced /= np.max(np.abs(voiced)) + 1e-9
        env = np.minimum(1, np.minimum(t / 0.02, (dur - t) / 0.04))
        consonant = rng.normal(0, 0.15, int(0.04 * sample_rate))
        consonant = pb.HighpassFilter(2500)(consonant.astype(np.float32), sample_rate)
        gap = np.zeros(int((0.25 if k in (5, 11) else 0.02) * sample_rate))
        parts += [consonant, voiced * env * (0.6 + 0.4 * rng.random()), gap]
    audio = np.concatenate(parts + [np.zeros(sample_rate)])  # 1 s de cauda
    return (0.5 * audio / np.max(np.abs(audio))).astype(np.float32)[np.newaxis, :]


def render(chain: PedalChain, audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Processa ``audio`` (canais, n) em blocos, como no tempo real."""
    chain.prepare(sample_rate, BLOCK)
    chain.reset()
    blocks = [chain.process(np.ascontiguousarray(audio[:, i : i + BLOCK]))
              for i in range(0, audio.shape[1], BLOCK)]
    width = max(b.shape[0] for b in blocks)
    blocks = [np.repeat(b, width, axis=0) if b.shape[0] < width else b for b in blocks]
    out = np.concatenate(blocks, axis=1)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.99:  # evita clipping no arquivo
        out *= 0.99 / peak
    return out.astype(np.float32)


def render_file(chain: PedalChain, output: str | Path, input_path: str | Path | None = None,
                sample_rate: int = 48000) -> tuple[Path, float]:
    from pedalboard.io import AudioFile

    if input_path:
        with AudioFile(str(input_path)).resampled_to(sample_rate) as f:
            audio = f.read(f.frames)
        audio = audio[:1]  # instrumento costuma ser mono: usa o 1º canal
    else:
        audio = synth_guitar_riff(sample_rate)
    out = render(chain, audio, sample_rate)
    output = Path(output)
    with AudioFile(str(output), "w", sample_rate, num_channels=out.shape[0]) as f:
        f.write(out)
    return output, out.shape[1] / sample_rate
