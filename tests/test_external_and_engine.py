import wave

import numpy as np
import pytest

from openpedalboard.audio.engine import AudioEngine, AudioSettings
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset import chain_to_dict, load_preset_dict
from openpedalboard.core.registry import registry


def write_ir(path, sr=48000):
    ir = np.zeros(512, dtype=np.float32)
    ir[0] = 0.8
    ir[10:200] = np.exp(-np.arange(190) / 30.0) * 0.1
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((ir * 32767).astype("<i2").tobytes())


def test_ir_loader_and_preset(tmp_path):
    ir_path = tmp_path / "cab.wav"
    write_ir(ir_path)
    pedal = registry.load_file(ir_path)
    assert pedal.type_id == "ir"
    pedal.prepare(48000, 128)
    y = pedal.process(np.random.default_rng(0).normal(0, 0.1, (1, 128)).astype(np.float32))
    assert y.shape == (1, 128) and np.all(np.isfinite(y))

    chain = PedalChain()
    chain.add(pedal)
    pedal.set_param("level_db", -3)
    restored = PedalChain()
    assert load_preset_dict(restored, chain_to_dict(chain)) == []
    assert restored[0].get_param("level_db") == pytest.approx(-3)


def test_unknown_format_rejected(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("oi")
    with pytest.raises(ValueError):
        registry.load_file(f)


def test_engine_block_mono_to_stereo():
    chain = PedalChain()
    chain.add(registry.create("boost"))
    chain[0].set_param("gain_db", 0)
    engine = AudioEngine(chain, AudioSettings(input_channel=1, block_size=64))
    chain.prepare(48000, 64)
    indata = np.zeros((64, 2), dtype=np.float32)
    indata[:, 1] = 0.5  # instrumento no canal 2
    out = engine.process_block(indata, 2)
    assert out.shape == (64, 2)
    assert np.allclose(out[:, 0], 0.5, atol=1e-3)
    assert np.allclose(out[:, 0], out[:, 1])
    assert engine.input_peak > 0.4


def test_engine_mute_and_clip():
    engine = AudioEngine(PedalChain())
    engine.master_gain = 10.0
    out = engine.process_block(np.full((32, 1), 0.5, dtype=np.float32), 2)
    assert np.max(out) <= 1.0
    engine.muted = True
    assert not engine.process_block(np.full((32, 1), 0.5, dtype=np.float32), 2).any()
