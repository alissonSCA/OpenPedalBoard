import json

import numpy as np
import pytest

from openpedalboard.app import main
from openpedalboard.core import preset
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset_library import BUNDLED_DIR, find_preset, grouped_presets
from openpedalboard.core.registry import registry
from openpedalboard.render import render, synth_voice

SR = 48000
GROUPS = grouped_presets(BUNDLED_DIR)["Efeitos de voz"]
PRESETS = [p for items in GROUPS.values() for p in items]
VOICE = synth_voice(SR)
# Pedais com latência perceptível não entram em preset de voz (uso ao vivo em chamada)
LOW_LATENCY_TYPES = {"highpass", "lowpass", "noise_gate", "compressor", "limiter", "eq3",
                     "boost", "overdrive", "pitch_shifter", "vibrato", "ring_mod", "bitcrusher",
                     "chorus", "phaser", "delay", "reverb"}


def test_voice_groups():
    assert list(GROUPS) == ["Voz: úteis", "Voz: engraçados"]
    assert len(GROUPS["Voz: úteis"]) == 7 and len(GROUPS["Voz: engraçados"]) == 10
    names = [p.name for p in PRESETS]
    for expected in ("Podcast / rádio", "Reunião limpa", "Esquilo (gás hélio)", "Monstro",
                     "Robô", "Alienígena"):
        assert expected in names


@pytest.mark.parametrize("item", PRESETS, ids=lambda p: p.path.stem)
def test_voice_preset_loads_and_renders(item):
    data = json.loads(item.path.read_text(encoding="utf-8"))
    assert {p["type"] for p in data["pedals"]} <= LOW_LATENCY_TYPES
    assert item.description

    chain = PedalChain()
    assert preset.load_preset(chain, item.path) == []
    types = [p.type_id for p in chain]
    assert types[:2] == ["highpass", "noise_gate"]  # limpa ruído do microfone
    assert types[-2:] == ["boost", "limiter"]  # volume + proteção contra estouro

    out = render(chain, VOICE, SR)
    assert np.all(np.isfinite(out))
    rms_db = 20 * np.log10(np.sqrt(np.mean(out[:, : int(4.5 * SR)] ** 2)))
    assert -22 < rms_db < -18  # volumes iguais: trocar de efeito não dá susto


def test_meeting_preset_gates_background_noise():
    rng = np.random.default_rng(1)
    t = np.arange(2 * SR) / SR
    noise = 0.001 * rng.normal(size=t.size) + 0.001 * np.sin(2 * np.pi * 60 * t)
    noise = noise.astype(np.float32)[np.newaxis, :]  # ~-57 dBFS de chiado + zumbido
    chain = PedalChain()
    preset.load_preset(chain, find_preset("reunião limpa", BUNDLED_DIR).path)
    gated = render(chain, noise, SR)[:, SR:]
    next(p for p in chain if p.type_id == "noise_gate").enabled = False
    open_ = render(chain, noise, SR)[:, SR:]
    reduction = 20 * np.log10(np.sqrt(np.mean(open_**2)) / (np.sqrt(np.mean(gated**2)) + 1e-12))
    assert reduction > 20


def test_find_voice_preset():
    assert find_preset("robo", BUNDLED_DIR).name == "Robô"
    assert find_preset("esquilo", BUNDLED_DIR).name == "Esquilo (gás hélio)"


def test_cli_render_voice_preset(tmp_path, capsys):
    out = tmp_path / "esquilo.wav"
    assert main(["--render", str(out), "--preset", "esquilo"]) == 0
    assert out.exists() and "Pitch Shifter" in capsys.readouterr().out


def test_voice_presets_only_use_registered_types():
    builtin = {c.type_id for c in registry.builtin_types()}
    assert LOW_LATENCY_TYPES <= builtin
