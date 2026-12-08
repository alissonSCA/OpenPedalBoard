"""Cadeias iniciais sugeridas por instrumento."""

from __future__ import annotations

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.registry import PedalRegistry
from openpedalboard.core.registry import registry as default_registry

# Cada item: (type_id, {param: valor})
PROFILES: dict[str, list[tuple[str, dict[str, float]]]] = {
    "Guitarra": [
        ("noise_gate", {"threshold_db": -60}),
        ("compressor", {"threshold_db": -20, "ratio": 3}),
        ("overdrive", {"drive_db": 18, "tone_hz": 3500, "level_db": -6}),
        ("delay", {"time_ms": 380, "feedback": 0.3, "mix": 0.25}),
        ("reverb", {"room_size": 0.45, "mix": 0.25}),
    ],
    "Baixo": [
        ("compressor", {"threshold_db": -18, "ratio": 4}),
        ("eq3", {"low_db": 3, "mid_db": -2, "high_db": 1}),
        ("boost", {"gain_db": 0}),
    ],
    "Violão": [
        ("highpass", {"cutoff_hz": 80}),
        ("compressor", {"threshold_db": -18, "ratio": 2.5}),
        ("eq3", {"low_db": -2, "mid_db": -1, "high_db": 2}),
        ("chorus", {"mix": 0.2}),
        ("reverb", {"room_size": 0.5, "mix": 0.3}),
    ],
    "Voz": [
        ("highpass", {"cutoff_hz": 100}),
        ("noise_gate", {"threshold_db": -50}),
        ("compressor", {"threshold_db": -22, "ratio": 3}),
        ("eq3", {"low_db": -1, "mid_db": 1, "high_db": 2}),
        ("reverb", {"room_size": 0.4, "mix": 0.2}),
    ],
    "Teclado": [
        ("chorus", {"mix": 0.3}),
        ("delay", {"time_ms": 300, "feedback": 0.25, "mix": 0.15}),
        ("reverb", {"room_size": 0.6, "mix": 0.3}),
        ("limiter", {}),
    ],
    "Vazio": [],
}


def apply_profile(
    chain: PedalChain, name: str, registry: PedalRegistry = default_registry
) -> None:
    pedals = []
    for type_id, params in PROFILES[name]:
        pedal = registry.create(type_id)
        for key, value in params.items():
            pedal.set_param(key, value)
        pedals.append(pedal)
    chain.replace_all(pedals)
