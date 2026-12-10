"""Gera as IRs de gabinete que acompanham o pacote de presets de guitarra.

São IRs **sintéticas**, feitas do zero com filtros (nenhuma gravação de
terceiros): por isso podem ser distribuídas junto com o app, sob a mesma
licença dos presets (CC0). Cada uma aproxima a resposta típica de um tipo de
caixa microfonada de perto: ressonância nos graves, médios-agudos presentes
e o corte forte acima de 5–7 kHz que tira o "zumbido" da distorção.

Para trocar por IRs reais (de um site de IRs ou suas), basta substituir o
arquivo ou apontar o pedal **Cab IR** para outro. Para regerar::

    python tools/gerar_irs.py
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

SR = 48000
LENGTH = 2048  # ~43 ms: cabe toda a resposta e a convolução fica leve
OUT_DIR = (Path(__file__).resolve().parent.parent / "src" / "openpedalboard" / "presets"
           / "guitarra-musicas" / "ir")


# Biquads RBJ (Audio EQ Cookbook) -----------------------------------------
def _coeffs(kind: str, f0: float, q: float = 0.707, gain_db: float = 0.0):
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * f0 / SR
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2 * q)
    if kind == "hp":
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]
        den = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "lp":
        b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]
        den = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "peak":
        b = [1 + alpha * a, -2 * cw, 1 - alpha * a]
        den = [1 + alpha / a, -2 * cw, 1 - alpha / a]
    else:
        raise ValueError(kind)
    return np.array(b) / den[0], np.array(den) / den[0]


def _biquad(x: np.ndarray, b, a) -> np.ndarray:
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, xi in enumerate(x):
        yi = b[0] * xi + b[1] * x1 + b[2] * x2 - a[1] * y1 - a[2] * y2
        x2, x1, y2, y1 = x1, xi, y1, yi
        y[i] = yi
    return y


def make_ir(stages) -> np.ndarray:
    ir = np.zeros(LENGTH)
    ir[0] = 1.0
    for stage in stages:
        ir = _biquad(ir, *_coeffs(*stage))
    fade = 512
    ir[-fade:] *= 0.5 * (1 + np.cos(np.linspace(0, math.pi, fade)))
    # normaliza pelo ganho em 1 kHz: trocar de IR não muda muito o volume
    spectrum = np.abs(np.fft.rfft(ir, 1 << 15))
    freqs = np.fft.rfftfreq(1 << 15, 1 / SR)
    ref = spectrum[(freqs > 800) & (freqs < 1300)].mean()
    return (ir / ref).astype(np.float32)


# (tipo, frequência, Q, ganho dB)
CABS = {
    # Caixa fechada 4x12 com falantes de médios agressivos: grave firme,
    # pico de presença em 2–4 kHz e corte forte a partir de ~5 kHz.
    "caixa-4x12-fechada": [
        ("hp", 72, 1.3), ("peak", 110, 1.0, 2.0), ("peak", 420, 1.0, -3.0),
        ("peak", 1400, 1.2, 1.5), ("peak", 2600, 1.4, 4.0), ("peak", 4200, 2.0, 3.0),
        ("lp", 5200, 0.75), ("lp", 5200, 0.75), ("peak", 6800, 4.0, -6.0), ("lp", 9000, 0.7),
    ],
    # Caixa aberta 2x12 "chime": menos grave, agudos brilhantes, vai mais alto.
    "caixa-2x12-aberta": [
        ("hp", 85, 0.8), ("peak", 180, 1.0, 1.0), ("peak", 600, 0.8, -2.0),
        ("peak", 2200, 1.0, 3.0), ("peak", 3500, 1.5, 3.0),
        ("lp", 6200, 0.8), ("lp", 6200, 0.8), ("peak", 7800, 4.0, -5.0),
    ],
    # Combo 1x12 de limpo: médios cavados em ~450 Hz, agudos suaves até ~7,5 kHz.
    "combo-1x12-limpo": [
        ("hp", 70, 0.9), ("peak", 120, 1.0, 2.0), ("peak", 450, 0.7, -4.0),
        ("peak", 2800, 1.0, 2.0), ("peak", 5000, 2.0, 2.0),
        ("lp", 7500, 0.75), ("lp", 7500, 0.75),
    ],
}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, stages in CABS.items():
        ir = make_ir(stages)
        path = OUT_DIR / f"{name}.wav"
        with AudioFile(str(path), "w", SR, num_channels=1, bit_depth=24) as f:
            f.write(ir[np.newaxis, :])
        print(path.relative_to(OUT_DIR.parents[3]))


if __name__ == "__main__":
    main()
