import numpy as np
import pytest

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset import chain_to_dict, load_preset, load_preset_dict, save_preset
from openpedalboard.core.profiles import PROFILES, apply_profile
from openpedalboard.core.registry import registry


def make_chain(*types):
    chain = PedalChain()
    for t in types:
        chain.add(registry.create(t))
    return chain


def test_add_move_remove():
    chain = make_chain("boost", "delay", "reverb")
    calls = []
    chain.add_listener(lambda: calls.append(1))
    delay = chain[1]
    chain.move(delay, 0)
    assert [p.type_id for p in chain] == ["delay", "boost", "reverb"]
    chain.remove(delay)
    assert [p.type_id for p in chain] == ["boost", "reverb"]
    assert len(calls) == 2


def test_chain_process_shape():
    chain = make_chain("compressor", "overdrive", "delay")
    chain.prepare(48000, 128)
    y = chain.process(np.zeros((1, 128), dtype=np.float32))
    assert y.shape == (1, 128)


def test_preset_roundtrip(tmp_path):
    chain = make_chain("overdrive", "delay")
    chain[0].set_param("drive_db", 33)
    chain[1].enabled = False
    path = tmp_path / "p.opb.json"
    save_preset(chain, path)

    other = PedalChain()
    assert load_preset(other, path) == []
    assert [p.type_id for p in other] == ["overdrive", "delay"]
    assert other[0].get_param("drive_db") == pytest.approx(33)
    assert other[1].enabled is False


def test_preset_reports_broken_pedals():
    data = chain_to_dict(make_chain("boost"))
    data["pedals"].append({"type": "ir", "state": {"path": "/nao/existe.wav"}})
    chain = PedalChain()
    warnings = load_preset_dict(chain, data)
    assert len(chain) == 1 and len(warnings) == 1


@pytest.mark.parametrize("name", list(PROFILES))
def test_profiles_build(name):
    chain = PedalChain()
    apply_profile(chain, name)
    assert len(chain) == len(PROFILES[name])


def test_suggested_index_places_amp_and_cab_before_time_effects():
    from openpedalboard.core.profiles import apply_profile
    from openpedalboard.pedals.builtin import BoostPedal as Boost

    chain = PedalChain()
    apply_profile(chain, "Guitarra")  # gate, comp, overdrive, delay, reverb
    amp, cab = Boost(), Boost()
    amp.category, cab.category = "amp", "cab"
    chain.add(amp, chain.suggested_index(amp))
    chain.add(cab, chain.suggested_index(cab))
    cats = [p.category for p in chain]
    assert cats.index("amp") == 3 and cats.index("cab") == 4
    assert cats[-2:] == ["time", "time"]
