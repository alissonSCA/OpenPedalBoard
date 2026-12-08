import numpy as np
import pytest

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset import chain_to_dict, load_preset_dict
from openpedalboard.pedals.lv2 import import_lilv

pytestmark = pytest.mark.skipif(import_lilv() is None, reason="lilv não instalado")


def _first_mono_effect():
    from openpedalboard.pedals.lv2 import LV2Host

    plugins = [p for p in LV2Host.get().list_plugins() if p.supported and p.audio_in == 1]
    if not plugins:
        pytest.skip("nenhum plugin LV2 mono instalado")
    preferred = [p for p in plugins if "overdrive" in p.name.lower()]
    return (preferred or plugins)[0]


def test_lv2_pedal_processes_and_roundtrips():
    from openpedalboard.pedals.lv2 import LV2Pedal

    info = _first_mono_effect()
    pedal = LV2Pedal(info.uri)
    chain = PedalChain()
    chain.add(pedal)
    chain.prepare(48000, 128)
    x = (0.3 * np.sin(np.arange(1024) / 48000 * 2 * np.pi * 220)).astype(np.float32)[None]
    out = np.concatenate([chain.process(x[:, i : i + 128]) for i in range(0, 1024, 128)], axis=1)
    assert out.shape[1] == 1024 and np.all(np.isfinite(out))

    if pedal.params:
        key = next(iter(pedal.params))
        pedal.set_param(key, pedal.params[key].maximum)
    restored = PedalChain()
    assert load_preset_dict(restored, chain_to_dict(chain)) == []
    assert restored[0].uri == info.uri
    if pedal.params:
        assert restored[0].get_param(key) == pytest.approx(pedal.params[key].maximum)
