"""Pedais embutidos."""

from __future__ import annotations

import math

import numpy as np
import pedalboard as pb

from openpedalboard.core.parameters import Parameter as P
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import registry
from openpedalboard.pedals.base import PedalboardPedal


def db_to_gain(db: float) -> float:
    return 10.0 ** (db / 20.0)


# --------------------------------------------------------------- Dinâmica
@registry.register
class NoiseGatePedal(PedalboardPedal):
    type_id = "noise_gate"
    display_name = "Noise Gate"
    category = "dynamics"
    color = "#2f3b45"
    description = "Corta o chiado quando você não está tocando."

    def define_parameters(self):
        return [
            P("threshold_db", "Threshold", -100, 0, -60, "dB"),
            P("release_ms", "Release", 10, 1000, 120, "ms", "log"),
        ]

    def build(self):
        self.gate = pb.NoiseGate(ratio=10, attack_ms=1.0)
        return [self.gate]

    def apply(self, key, value):
        setattr(self.gate, key, value)


@registry.register
class CompressorPedal(PedalboardPedal):
    type_id = "compressor"
    display_name = "Compressor"
    category = "dynamics"
    color = "#1f6fb2"
    description = "Equilibra o volume e aumenta a sustentação."

    def define_parameters(self):
        return [
            P("threshold_db", "Threshold", -60, 0, -20, "dB"),
            P("ratio", "Ratio", 1, 20, 4, ":1", "log"),
            P("attack_ms", "Attack", 0.1, 100, 5, "ms", "log"),
            P("release_ms", "Release", 10, 1000, 120, "ms", "log"),
            P("makeup_db", "Level", -12, 24, 3, "dB"),
        ]

    def build(self):
        self.comp = pb.Compressor()
        self.makeup = pb.Gain()
        return [self.comp, self.makeup]

    def apply(self, key, value):
        if key == "makeup_db":
            self.makeup.gain_db = value
        else:
            setattr(self.comp, key, value)


@registry.register
class LimiterPedal(PedalboardPedal):
    type_id = "limiter"
    display_name = "Limiter"
    category = "dynamics"
    color = "#3d3d3d"
    description = "Evita picos e clipping na saída."

    def define_parameters(self):
        return [
            P("threshold_db", "Threshold", -30, 0, -3, "dB"),
            P("release_ms", "Release", 10, 1000, 100, "ms", "log"),
        ]

    def build(self):
        self.limiter = pb.Limiter()
        return [self.limiter]

    def apply(self, key, value):
        setattr(self.limiter, key, value)


# ------------------------------------------------------------------ Drive
@registry.register
class BoostPedal(PedalboardPedal):
    type_id = "boost"
    display_name = "Clean Boost"
    category = "drive"
    color = "#c8c8c8"
    description = "Ganho limpo."

    def define_parameters(self):
        return [P("gain_db", "Gain", -24, 24, 6, "dB")]

    def build(self):
        self.gain = pb.Gain()
        return [self.gain]

    def apply(self, key, value):
        self.gain.gain_db = value


@registry.register
class OverdrivePedal(PedalboardPedal):
    type_id = "overdrive"
    display_name = "Overdrive"
    category = "drive"
    color = "#2e9e4f"
    description = "Saturação suave estilo pedal verde."

    def define_parameters(self):
        return [
            P("drive_db", "Drive", 0, 40, 15, "dB"),
            P("tone_hz", "Tone", 500, 12000, 3500, "Hz", "log"),
            P("level_db", "Level", -40, 6, -8, "dB"),
        ]

    def build(self):
        # Corta graves antes de saturar (realce de médios típico de overdrive)
        self.pre = pb.HighpassFilter(cutoff_frequency_hz=300)
        self.dist = pb.Distortion()
        self.tone = pb.LowpassFilter()
        self.level = pb.Gain()
        return [self.pre, self.dist, self.tone, self.level]

    def apply(self, key, value):
        if key == "drive_db":
            self.dist.drive_db = value
        elif key == "tone_hz":
            self.tone.cutoff_frequency_hz = value
        elif key == "level_db":
            self.level.gain_db = value


@registry.register
class FuzzPedal(PedalboardPedal):
    type_id = "fuzz"
    display_name = "Fuzz"
    category = "drive"
    color = "#b5451b"
    description = "Clipping duro e agressivo."

    def define_parameters(self):
        return [
            P("fuzz_db", "Fuzz", 0, 50, 30, "dB"),
            P("tone_hz", "Tone", 400, 10000, 2500, "Hz", "log"),
            P("level_db", "Level", -50, 0, -20, "dB"),
        ]

    def build(self):
        self.gain = pb.Gain()
        self.clip = pb.Clipping(threshold_db=-12)
        self.tone = pb.LowpassFilter()
        self.level = pb.Gain()
        return [self.gain, self.clip, self.tone, self.level]

    def apply(self, key, value):
        if key == "fuzz_db":
            self.gain.gain_db = value
        elif key == "tone_hz":
            self.tone.cutoff_frequency_hz = value
        elif key == "level_db":
            self.level.gain_db = value


# --------------------------------------------------------------------- EQ
@registry.register
class EQ3Pedal(PedalboardPedal):
    type_id = "eq3"
    display_name = "EQ 3 Bandas"
    category = "eq"
    color = "#e0e0e0"
    description = "Graves, médios (frequência ajustável) e agudos."

    def define_parameters(self):
        return [
            P("low_db", "Low", -15, 15, 0, "dB"),
            P("mid_db", "Mid", -15, 15, 0, "dB"),
            P("mid_hz", "Mid Freq", 200, 5000, 800, "Hz", "log"),
            P("high_db", "High", -15, 15, 0, "dB"),
        ]

    def build(self):
        self.low = pb.LowShelfFilter(cutoff_frequency_hz=120)
        self.mid = pb.PeakFilter(q=0.9)
        self.high = pb.HighShelfFilter(cutoff_frequency_hz=4000)
        return [self.low, self.mid, self.high]

    def apply(self, key, value):
        if key == "low_db":
            self.low.gain_db = value
        elif key == "mid_db":
            self.mid.gain_db = value
        elif key == "mid_hz":
            self.mid.cutoff_frequency_hz = value
        elif key == "high_db":
            self.high.gain_db = value


@registry.register
class HighpassPedal(PedalboardPedal):
    type_id = "highpass"
    display_name = "Low Cut"
    category = "eq"
    color = "#9aa5b1"
    description = "Filtro passa-altas para limpar graves indesejados."

    def define_parameters(self):
        return [P("cutoff_hz", "Cutoff", 20, 500, 80, "Hz", "log")]

    def build(self):
        self.hp = pb.HighpassFilter()
        return [self.hp]

    def apply(self, key, value):
        self.hp.cutoff_frequency_hz = value


# --------------------------------------------------------------- Modulação
@registry.register
class ChorusPedal(PedalboardPedal):
    type_id = "chorus"
    display_name = "Chorus"
    category = "modulation"
    color = "#5ab4d6"
    description = "Dobra o sinal com leve desafinação."

    def define_parameters(self):
        return [
            P("rate_hz", "Rate", 0.05, 5, 0.8, "Hz", "log"),
            P("depth", "Depth", 0, 1, 0.3),
            P("mix", "Mix", 0, 1, 0.5),
        ]

    def build(self):
        self.chorus = pb.Chorus()
        return [self.chorus]

    def apply(self, key, value):
        setattr(self.chorus, key, value)


@registry.register
class PhaserPedal(PedalboardPedal):
    type_id = "phaser"
    display_name = "Phaser"
    category = "modulation"
    color = "#e07b22"
    description = "Varredura de fase clássica."

    def define_parameters(self):
        return [
            P("rate_hz", "Rate", 0.05, 5, 0.5, "Hz", "log"),
            P("depth", "Depth", 0, 1, 0.5),
            P("feedback", "Feedback", 0, 0.9, 0.3),
            P("mix", "Mix", 0, 1, 0.5),
        ]

    def build(self):
        self.phaser = pb.Phaser()
        return [self.phaser]

    def apply(self, key, value):
        setattr(self.phaser, key, value)


@registry.register
class TremoloPedal(Pedal):
    """Exemplo de pedal escrito só com NumPy (sem a biblioteca pedalboard)."""

    type_id = "tremolo"
    display_name = "Tremolo"
    category = "modulation"
    color = "#7a4fa3"
    description = "Variação periódica de volume."

    def __init__(self) -> None:
        super().__init__()
        self._phase = 0.0

    def define_parameters(self):
        return [
            P("rate_hz", "Rate", 0.5, 15, 5, "Hz", "log"),
            P("depth", "Depth", 0, 1, 0.5),
        ]

    def reset(self) -> None:
        self._phase = 0.0

    def _process(self, audio: np.ndarray) -> np.ndarray:
        n = audio.shape[-1]
        rate = self.params["rate_hz"].value
        depth = self.params["depth"].value
        step = 2.0 * math.pi * rate / self.sample_rate
        phases = self._phase + step * np.arange(n, dtype=np.float64)
        self._phase = float((self._phase + step * n) % (2.0 * math.pi))
        lfo = 1.0 - depth * 0.5 * (1.0 + np.sin(phases))
        return (audio * lfo.astype(np.float32)).astype(np.float32, copy=False)


# ---------------------------------------------------------- Delay / Reverb
@registry.register
class DelayPedal(PedalboardPedal):
    type_id = "delay"
    display_name = "Delay"
    category = "time"
    color = "#3a5fcd"
    description = "Repetições do sinal."

    def define_parameters(self):
        return [
            P("time_ms", "Time", 20, 2000, 350, "ms", "log"),
            P("feedback", "Feedback", 0, 0.95, 0.35),
            P("mix", "Mix", 0, 1, 0.3),
        ]

    def build(self):
        self.delay = pb.Delay()
        return [self.delay]

    def apply(self, key, value):
        if key == "time_ms":
            self.delay.delay_seconds = value / 1000.0
        else:
            setattr(self.delay, key, value)


@registry.register
class ReverbPedal(PedalboardPedal):
    type_id = "reverb"
    display_name = "Reverb"
    category = "time"
    color = "#1b8a8a"
    description = "Ambiência de sala."

    def define_parameters(self):
        return [
            P("room_size", "Size", 0, 1, 0.5),
            P("damping", "Damping", 0, 1, 0.5),
            P("mix", "Mix", 0, 1, 0.3),
        ]

    def build(self):
        self.reverb = pb.Reverb(width=1.0)
        return [self.reverb]

    def apply(self, key, value):
        if key == "mix":
            self.reverb.wet_level = value
            self.reverb.dry_level = 1.0 - 0.5 * value
        else:
            setattr(self.reverb, key, value)
