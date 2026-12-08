import numpy as np
import pytest

from openpedalboard.app import main
from openpedalboard.audio.engine import AudioEngine, AudioSettings
from openpedalboard.audio.tuner import Tuner, detect_pitch, note_from_frequency
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.registry import registry

SR = 48000


def tone(freq, n=4096, sr=SR):
    t = np.arange(n) / sr
    return (0.3 * np.sin(2 * np.pi * freq * t) + 0.2 * np.sin(2 * np.pi * 2 * freq * t)
            + 0.1 * np.sin(2 * np.pi * 3 * freq * t + 1)).astype(np.float32)


@pytest.mark.parametrize("freq", [30.87, 41.2, 82.41, 110.0, 196.0, 329.63, 440.0, 987.77])
def test_detect_pitch_accuracy(freq):
    result = detect_pitch(tone(freq), SR)
    assert result is not None
    cents = 1200 * np.log2(result[0] / freq)
    assert abs(cents) < 1.0


def test_detect_pitch_rejects_noise_and_silence():
    rng = np.random.default_rng(0)
    assert detect_pitch(rng.normal(0, 0.1, 4096), SR) is None
    assert Tuner(SR).read() is None


@pytest.mark.parametrize(
    "freq,label,cents",
    [(82.41, "E2", 0), (440.0, "A4", 0), (446.0, "A4", 23.4), (103.83, "G#2", 0)],
)
def test_note_from_frequency(freq, label, cents):
    note, octave, c, _ = note_from_frequency(freq)
    assert f"{note}{octave}" == label
    assert c == pytest.approx(cents, abs=0.2)


def test_tuner_reference_pitch():
    tuner = Tuner(SR)
    tuner.a4 = 432.0
    tuner.feed(tone(432.0, 8192))
    tuner.read()
    reading = tuner.read()
    assert reading.label == "A4" and reading.in_tune


def test_engine_tuner_mutes_output_and_feeds_input():
    chain = PedalChain()
    chain.add(registry.create("boost"))
    engine = AudioEngine(chain, AudioSettings(input_channel=1, block_size=256))
    chain.prepare(SR, 256)
    x = tone(110.0, 8192)
    engine.tuner_active = True
    for i in range(0, x.size, 256):
        block = np.zeros((256, 2), dtype=np.float32)
        block[:, 1] = x[i : i + 256]
        out = engine.process_block(block, 2)
        assert not out.any()
    engine.tuner.read()
    assert engine.tuner.read().label == "A2"

    engine.tuner_mute = False
    assert engine.process_block(block, 2).any()
    engine.tuner_active = False
    assert engine.process_block(block, 2).any()


def test_cli_tune_synth_riff(capsys):
    assert main(["--tune"]) == 0
    out = capsys.readouterr().out
    assert "E2" in out and "A2" in out
