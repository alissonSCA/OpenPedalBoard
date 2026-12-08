import numpy as np
import pytest

from openpedalboard.core.registry import registry

SR = 48000


def run(pedal, x, block=256):
    pedal.prepare(SR, block)
    return np.concatenate([pedal.process(x[:, i : i + block])
                           for i in range(0, x.shape[1], block)], axis=1)


def sine(freq, seconds=1.0, amp=0.3):
    t = np.arange(int(seconds * SR)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)[np.newaxis, :]


def dominant_freq(y):
    y = y[0] * np.hanning(y.shape[1])
    return np.fft.rfftfreq(y.size, 1 / SR)[np.argmax(np.abs(np.fft.rfft(y)))]


def zero_cross_freq(y):
    s = np.signbit(y[0])
    return np.count_nonzero(s[1:] != s[:-1]) / 2 / (y.shape[1] / SR)


@pytest.mark.parametrize("semitones", [12, 7, -7, -12])
def test_pitch_shifter_changes_pitch(semitones):
    pedal = registry.create("pitch_shifter")
    pedal.set_param("semitones", semitones)
    y = run(pedal, sine(220, 2.0))[:, SR // 2 :]
    ratio = 2 ** (semitones / 12)
    # O crossfade entre as duas leituras cria bandas laterais na "taxa de grão"
    # (|1 - ratio| / janela). Num seno puro a medida cai dentro dessa margem;
    # em voz/guitarra (ricas em harmônicos) o ouvido percebe a altura certa.
    grain_hz = abs(1 - ratio) / (pedal.get_param("window_ms") / 1000)
    assert abs(zero_cross_freq(y) - 220 * ratio) <= grain_hz + 2


def test_pitch_shifter_zero_is_transparent_and_low_latency():
    pedal = registry.create("pitch_shifter")
    pedal.set_param("semitones", 0)
    pedal.set_param("window_ms", 40)
    x = np.zeros((1, SR // 2), np.float32)
    x[0, 4800:] = sine(300, 0.4)[0]  # silêncio e depois um tom
    y = run(pedal, x)
    onset = np.argmax(np.abs(y[0]) > 0.05)
    assert 0 <= (onset - 4800) / SR * 1000 < 41  # latência no máximo a janela
    assert np.sqrt(np.mean(y[0, 12000:] ** 2)) == pytest.approx(0.3 / np.sqrt(2), rel=0.1)


def test_pitch_shifter_block_size_independent():
    x = sine(220)
    outs = []
    for block in (64, 256, 1000, SR):
        pedal = registry.create("pitch_shifter")
        pedal.set_param("semitones", 5)
        outs.append(run(pedal, x, block))
    for y in outs[1:]:
        np.testing.assert_allclose(y, outs[0], atol=1e-5)


def test_ring_mod_sidebands():
    pedal = registry.create("ring_mod")
    pedal.set_param("freq_hz", 100)
    y = run(pedal, sine(1000))
    spec = np.abs(np.fft.rfft(y[0]))
    freqs = np.fft.rfftfreq(y.shape[1], 1 / SR)
    top = sorted(freqs[np.argsort(spec)[-2:]])
    assert top == pytest.approx([900, 1100], abs=2)
    assert spec[np.argmin(np.abs(freqs - 1000))] < 0.01 * spec.max()  # portadora some


def test_bitcrusher_holds_and_quantizes_across_blocks():
    pedal = registry.create("bitcrusher")
    pedal.set_param("downsample", 4)
    pedal.set_param("bits", 4)
    x = sine(110)
    y = run(pedal, x, block=100)  # bloco não múltiplo de 4
    runs = y[0].reshape(-1, 4)
    assert np.all(runs == runs[:, :1])  # segura 4 amostras
    assert len(np.unique(y)) <= 2**4 + 1  # poucos níveis
    np.testing.assert_array_equal(runs[:, 0], np.round(x[0, ::4] * 8) / 8)  # sem atraso


def test_bitcrusher_max_quality_is_nearly_transparent():
    pedal = registry.create("bitcrusher")
    pedal.set_param("downsample", 1)
    pedal.set_param("bits", 16)
    x = sine(440)
    assert np.abs(run(pedal, x) - x).max() < 1e-4


def test_vibrato_wobbles_pitch():
    pedal = registry.create("vibrato")
    pedal.set_param("rate_hz", 2)
    pedal.set_param("depth_ms", 10)
    y = run(pedal, sine(500, 2.0))
    # mede a frequência em janelas de 50 ms: tem que variar alguns %
    freqs = [zero_cross_freq(y[:, i : i + 2400]) for i in range(4800, y.shape[1] - 2400, 2400)]
    assert max(freqs) / min(freqs) > 1.08


def test_high_cut_attenuates_highs():
    pedal = registry.create("lowpass")
    pedal.set_param("cutoff_hz", 1000)
    low = run(pedal, sine(200))[:, 4800:]
    pedal.reset()
    high = run(pedal, sine(8000))[:, 4800:]
    assert np.abs(low).max() > 0.25
    assert np.abs(high).max() < 0.02
