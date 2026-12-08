import json

import numpy as np
import pytest

from openpedalboard.app import main
from openpedalboard.core import preset
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.factory import (
    FACTORY_DIR,
    find_factory_preset,
    grouped_factory_presets,
    list_factory_presets,
)
from openpedalboard.core.registry import registry
from openpedalboard.render import render, synth_guitar_riff

SR = 48000
PRESETS = list_factory_presets(FACTORY_DIR)  # guitarra (voz: test_voice_presets.py)
EXTERNAL = {"nam", "ir", "vst3", "lv2"}


def test_24_presets_in_8_groups():
    groups = grouped_factory_presets(FACTORY_DIR)
    assert len(PRESETS) == 24 and len(groups) == 8
    for items in groups.values():
        assert [p.name for p in items] == ["Clean", "Drive base", "Drive solo"]
    assert "Inspirado em Metallica" in groups and "Pop rock" in groups


@pytest.mark.parametrize("item", PRESETS, ids=lambda p: p.path.stem)
def test_preset_loads_and_renders(item):
    data = json.loads(item.path.read_text(encoding="utf-8"))
    assert {p["type"] for p in data["pedals"]} <= {c.type_id for c in registry.builtin_types()}
    assert not {p["type"] for p in data["pedals"]} & EXTERNAL
    assert item.description and item.amp_suggestion

    chain = PedalChain()
    assert preset.load_preset(chain, item.path) == []
    types = [p.type_id for p in chain]
    assert types[:2] == ["highpass", "noise_gate"]  # zumbido tratado logo na entrada

    audio = synth_guitar_riff(SR)
    out = render(chain, audio, SR)
    assert np.all(np.isfinite(out))
    played = out[:, : int(4.3 * SR)]
    rms_db = 20 * np.log10(np.sqrt(np.mean(played**2)))
    assert -24 < rms_db < -15  # volumes parecidos entre presets


@pytest.mark.parametrize("item", [p for p in PRESETS if p.name != "Clean"],
                         ids=lambda p: p.path.stem)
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


def test_find_factory_preset():
    assert find_factory_preset("metallica drive solo").title == (
        "Inspirado em Metallica – Drive solo")
    assert find_factory_preset("pop rock clean").name == "Clean"
    assert find_factory_preset("não existe") is None


def test_cli_render_factory_preset(tmp_path, capsys):
    out = tmp_path / "solo.wav"
    assert main(["--render", str(out), "--preset", "nirvana drive solo"]) == 0
    assert out.exists() and "Fuzz" in capsys.readouterr().out


def test_cli_list_presets(capsys):
    assert main(["--list-presets"]) == 0
    text = capsys.readouterr().out
    assert "Inspirado em Coldplay" in text and "Drive solo" in text


def test_factory_menu_loads_preset(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication = pytest.importorskip("PySide6.QtWidgets").QApplication  # noqa: N806

    from openpedalboard.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        menu = next(a.menu() for a in window.menuBar().actions() if a.text() == "P&resets")
        groups = [a.text() for a in menu.actions() if not a.isSeparator()]
        assert len(groups) == 8 + 2  # 8 de guitarra + 2 de voz
        assert sum(a.isSeparator() for a in menu.actions()) == 1
        item = find_factory_preset("oasis drive base")
        window.load_factory_preset(item)
        assert window.factory_title in window.windowTitle()
        assert window.preset_path is None  # Ctrl+S pede novo arquivo
        assert [p.type_id for p in window.chain][:2] == ["highpass", "noise_gate"]
    finally:
        window.deleteLater()
        app.processEvents()
