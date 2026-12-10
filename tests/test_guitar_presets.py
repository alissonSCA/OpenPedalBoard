"""Pacote "Timbres de músicas (guitarra)" que vem com o app."""

import json

import numpy as np
import pytest

from openpedalboard.app import main
from openpedalboard.core import preset
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset_library import BUNDLED_DIR, grouped_presets, list_presets
from openpedalboard.core.registry import registry
from openpedalboard.render import render, synth_guitar_lead, synth_guitar_riff

SR = 48000
PACK = BUNDLED_DIR / "guitarra-musicas"
PRESETS = [e for e in list_presets(BUNDLED_DIR) if e.path.parent == PACK]
RIFF = synth_guitar_riff(SR)
LEAD = synth_guitar_lead(SR)


def test_pack_info_and_names():
    info = json.loads((PACK / "pack.json").read_text(encoding="utf-8"))
    assert info["license"] == "CC0-1.0" and info["version"] >= 1
    assert len(PRESETS) >= 24
    groups = grouped_presets(BUNDLED_DIR)[info["name"]]
    assert len(groups) == 6 and "Metal" in groups
    names = {e.name for e in PRESETS}
    assert "Solo de Don't Cry" in names and "Riff de Enter Sandman" in names
    # nome = parte + música: "Solo de ...", "Base de ...", "Riff de ..."
    starts = ("Intro de", "Solo de", "Base de", "Riff de", "Verso de", "Refrão de",
              "Dedilhado de")
    assert all(n.startswith(starts) for n in names)


@pytest.mark.parametrize("item", PRESETS, ids=lambda e: e.path.name.split(".")[0])
def test_preset_loads_and_renders(item):
    data = json.loads(item.path.read_text(encoding="utf-8"))
    types = [p["type"] for p in data["pedals"]]
    builtin = {c.type_id for c in registry.builtin_types()}
    assert set(types) - {"ir"} <= builtin  # só pedais embutidos + IR do próprio pacote
    assert not {"nam", "vst3", "lv2"} & set(types)
    assert types[:2] == ["highpass", "noise_gate"]  # zumbido tratado logo na entrada
    assert types.index("amp") < types.index("ir")  # caixa depois do amp
    for p in data["pedals"]:
        if p["type"] == "ir":
            assert p["state"]["path"].startswith("ir/")  # relativo: pacote é portátil
    assert item.description and item.notes and "não oficial" in item.notes

    chain = PedalChain()
    assert preset.load_preset(chain, item.path) == []
    solo = "solo" in data["tags"]
    audio = LEAD if solo else RIFF
    out = render(chain, audio, SR)
    assert np.all(np.isfinite(out))
    rms_db = 20 * np.log10(np.sqrt(np.mean(out[:, : audio.shape[1] - SR] ** 2)))
    assert -22.5 < rms_db < -16.5  # volumes parecidos entre presets


@pytest.mark.parametrize("item", [e for e in PRESETS if "limpo" not in
                                  json.loads(e.path.read_text(encoding="utf-8"))["tags"]],
                         ids=lambda e: e.path.name.split(".")[0])
def test_noise_gate_kills_60hz_hum(item):
    t = np.arange(2 * SR) / SR
    hum = (0.0016 * np.sin(2 * np.pi * 60 * t) + 0.0005 * np.sin(2 * np.pi * 180 * t))
    hum = hum.astype(np.float32)[np.newaxis, :]  # zumbido ~-55 dBFS, sem tocar

    chain = PedalChain()
    preset.load_preset(chain, item.path)
    gated = render(chain, hum, SR)[:, SR:]
    next(p for p in chain if p.type_id == "noise_gate").enabled = False
    open_ = render(chain, hum, SR)[:, SR:]
    reduction = 20 * np.log10((np.abs(open_).max() + 1e-12) / (np.abs(gated).max() + 1e-12))
    assert reduction > 20


def test_cab_tames_fizz():
    """Com Amp + caixa, quase não sobra energia acima de 6 kHz num timbre saturado."""
    item = next(e for e in PRESETS if e.name == "Riff de Enter Sandman")
    chain = PedalChain()
    preset.load_preset(chain, item.path)
    out = render(chain, RIFF, SR)[0]
    spectrum = np.abs(np.fft.rfft(out)) ** 2
    freqs = np.fft.rfftfreq(out.size, 1 / SR)
    assert 10 * np.log10(spectrum[freqs > 6000].sum() / spectrum.sum()) < -25


def test_cli_render_song_preset(tmp_path, capsys):
    out = tmp_path / "solo.wav"
    assert main(["--render", str(out), "--preset", "solo dont cry"]) == 0
    text = capsys.readouterr().out
    assert out.exists() and "Amp" in text and "Caixa 4x12" in text


def test_cli_list_presets(capsys):
    assert main(["--list-presets"]) == 0
    text = capsys.readouterr().out
    assert "Timbres de músicas (guitarra)" in text and "Solo de Don't Cry" in text
    assert "Robô" in text
