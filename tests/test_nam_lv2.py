"""Motor nativo do NAM (plugin neural-amp-modeler-lv2). Pulado se não instalado."""

import json

import numpy as np
import pytest

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset import chain_to_dict, load_preset_dict
from openpedalboard.core.registry import registry
from openpedalboard.pedals.nam_lv2 import native_nam_status

pytestmark = pytest.mark.skipif(not native_nam_status()[0], reason="plugin NAM LV2 ausente")


def write_lstm_model(path, hidden=4, seed=0):
    """Modelo LSTM minúsculo no formato .nam (pesos aleatórios)."""
    rng = np.random.default_rng(seed)
    n = 4 * hidden * (1 + hidden) + 4 * hidden + 2 * hidden + hidden + 1
    path.write_text(json.dumps({
        "version": "0.5.1", "architecture": "LSTM", "sample_rate": 48000,
        "config": {"input_size": 1, "hidden_size": hidden, "num_layers": 1},
        "metadata": {"name": "Teste LSTM"},
        "weights": (rng.normal(0, 0.5, n)).tolist(),
    }))
    return path


def _run(pedal, x, block=256):
    return np.concatenate([pedal.process(x[:, i : i + block])
                           for i in range(0, x.shape[1], block)], axis=1)


def test_native_nam_loads_and_processes(tmp_path):
    pedal = registry.load_file(write_lstm_model(tmp_path / "m.nam"))
    assert type(pedal).__name__ == "NAMNativePedal"
    assert pedal.name == "Teste LSTM"
    pedal.prepare(48000, 256)
    x = (0.3 * np.sin(np.arange(4800) / 48000 * 2 * np.pi * 110)).astype(np.float32)[None]
    y = _run(pedal, x)
    assert y.shape == x.shape and np.all(np.isfinite(y))
    assert not np.allclose(y, x, atol=1e-3)  # o modelo está ativo (não é bypass)

    pedal.set_param("output_db", -20)
    y2 = _run(pedal, x)
    assert np.sqrt(np.mean(y2[:, -1000:] ** 2)) < np.sqrt(np.mean(y[:, -1000:] ** 2))


def test_native_nam_survives_rate_change_and_preset(tmp_path):
    model = write_lstm_model(tmp_path / "m.nam")
    pedal = registry.load_file(model)
    pedal.set_param("input_db", 6)
    pedal.prepare(44100, 512)  # nova instância: o modelo precisa ser recarregado
    x = np.random.default_rng(1).normal(0, 0.1, (2, 2048)).astype(np.float32)
    y = _run(pedal, x, 512)
    assert y.shape == (2, 2048) and np.any(y)

    chain = PedalChain()
    chain.add(pedal)
    data = chain_to_dict(chain)
    assert data["pedals"][0]["type"] == "nam"
    restored = PedalChain()
    assert load_preset_dict(restored, data) == []
    assert type(restored[0]).__name__ == "NAMNativePedal"
    assert restored[0].get_param("input_db") == pytest.approx(6)


def test_bad_model_raises(tmp_path):
    bad = tmp_path / "ruim.nam"
    bad.write_text(json.dumps({"architecture": "Nada", "config": {}, "weights": []}))
    with pytest.raises(RuntimeError, match="não conseguiu carregar"):
        registry.load_file(bad)
