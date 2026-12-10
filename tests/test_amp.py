import numpy as np

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.registry import registry
from openpedalboard.render import render

SR = 48000


def _amp_chain(gain):
    amp = registry.create("amp")
    amp.set_param("gain_db", gain)
    chain = PedalChain()
    chain.replace_all([amp])
    return chain


def test_amp_oversampling_keeps_aliasing_low():
    t = np.arange(SR) / SR
    x = (0.4 * np.sin(2 * np.pi * 1760 * t)).astype(np.float32)[np.newaxis, :]
    y = render(_amp_chain(45), x, SR)[0, SR // 2:]
    spectrum = np.abs(np.fft.rfft(y * np.hanning(y.size))) ** 2
    freqs = np.fft.rfftfreq(y.size, 1 / SR)
    harmonic = np.zeros(freqs.size, bool)
    for k in range(1, 14):
        harmonic |= np.abs(freqs - 1760 * k) < 15
    alias = spectrum[~harmonic & (freqs > 100)].sum() / spectrum[harmonic].sum()
    assert 10 * np.log10(alias) < -40


def test_amp_gain_saturates_without_huge_volume_jump():
    t = np.arange(SR) / SR
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)[np.newaxis, :]
    clean, dirty = (render(_amp_chain(g), x, SR)[0, SR // 2:] for g in (0, 50))
    crest = lambda y: np.abs(y).max() / np.sqrt(np.mean(y**2))  # noqa: E731
    assert crest(dirty) < crest(clean)  # mais "quadrado" = saturado
    jump = 20 * np.log10(np.sqrt(np.mean(dirty**2)) / np.sqrt(np.mean(clean**2)))
    assert abs(jump) < 12


def test_amp_is_cheap_enough_for_realtime():
    import time

    x = np.zeros((1, SR), np.float32)
    start = time.perf_counter()
    render(_amp_chain(40), x, SR)
    assert time.perf_counter() - start < 0.5  # 1 s de áudio em bem menos de 1 s
