import numpy as np
import pytest

from openpedalboard.core.registry import registry

SR = 48000


def sine(n=SR // 10, freq=220.0, amp=0.3):
    t = np.arange(n) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)[np.newaxis, :]


@pytest.mark.parametrize("cls", registry.builtin_types(), ids=lambda c: c.type_id)
def test_builtin_pedal_processes_blocks(cls):
    pedal = cls()
    pedal.prepare(SR, 128)
    x = sine()
    out = [pedal.process(x[:, i : i + 128]) for i in range(0, x.shape[1], 128)]
    y = np.concatenate(out, axis=1)
    assert y.dtype == np.float32
    assert y.shape[0] == 1
    assert np.all(np.isfinite(y))


@pytest.mark.parametrize("cls", registry.builtin_types(), ids=lambda c: c.type_id)
def test_all_params_settable(cls):
    pedal = cls()
    for key, param in pedal.params.items():
        pedal.set_param(key, param.maximum)
        pedal.set_param(key, param.minimum)
        assert pedal.get_param(key) == param.minimum


def test_bypass_is_identity():
    pedal = registry.create("overdrive")
    pedal.enabled = False
    x = sine()
    assert pedal.process(x) is x


def test_boost_changes_level():
    pedal = registry.create("boost")
    pedal.set_param("gain_db", 6.0)
    pedal.prepare(SR, 256)
    x = sine(amp=0.1)
    y = pedal.process(x)
    assert np.max(np.abs(y)) == pytest.approx(0.1 * 10 ** (6 / 20), rel=0.02)


def test_lv2_loader_is_placeholder():
    loader = next(l for l in registry.loaders() if l.format_name == "Plugin LV2")
    ok, _ = loader.is_available()
    assert not ok
