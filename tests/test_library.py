import json

import numpy as np
import pytest
from test_external_and_engine import write_ir

from openpedalboard.core import library
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset import chain_to_dict, load_preset_dict
from openpedalboard.core.registry import PedalRegistry, PluginLoader, registry


def test_data_dir_override(tmp_path, monkeypatch):
    monkeypatch.setenv(library.ENV_DATA_DIR, str(tmp_path / "dados"))
    assert library.library_dir() == tmp_path / "dados" / "library"


def test_data_dir_platform_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv(library.ENV_DATA_DIR)
    monkeypatch.setattr(library.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert library.data_dir() == tmp_path / "xdg" / "OpenPedalBoard"
    monkeypatch.setattr(library.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert library.data_dir() == tmp_path / "Roaming" / "OpenPedalBoard"
    monkeypatch.setattr(library.sys, "platform", "darwin")
    assert library.data_dir().parts[-3:] == ("Library", "Application Support", "OpenPedalBoard")


def test_import_ir_copies_and_survives_original_deletion(tmp_path):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    original = downloads / "cab.wav"
    write_ir(original)

    pedal = registry.import_file(original)
    assert library.is_in_library(pedal.path)
    assert pedal.path.endswith("ir/cab.wav")
    assert pedal.name == "cab"

    chain = PedalChain()
    chain.add(pedal)
    pedal.set_param("level_db", -3)
    data = json.loads(json.dumps(chain_to_dict(chain)))
    assert data["pedals"][0]["state"]["library"] == "ir/cab.wav"

    original.unlink()  # usuário limpa a pasta Downloads
    restored = PedalChain()
    assert load_preset_dict(restored, data) == []
    assert restored[0].get_param("level_db") == pytest.approx(-3)
    y = restored[0].process(np.zeros((1, 64), dtype=np.float32))
    assert y.shape == (1, 64)


def test_reimport_same_file_reuses_copy(tmp_path):
    a = tmp_path / "a" / "cab.wav"
    b = tmp_path / "b" / "outro-nome.wav"
    a.parent.mkdir()
    b.parent.mkdir()
    write_ir(a)
    write_ir(b)  # mesmo conteúdo, nome diferente
    first, created1 = library.import_file(a, "ir")
    second, created2 = library.import_file(a, "ir")
    third, created3 = library.import_file(b, "ir")
    assert created1 and not created2 and not created3
    assert first == second == third
    assert len(list(library.kind_dir("ir").iterdir())) == 1


def test_same_name_different_content_gets_suffix(tmp_path):
    a = tmp_path / "a" / "cab.wav"
    b = tmp_path / "b" / "cab.wav"
    a.parent.mkdir()
    b.parent.mkdir()
    write_ir(a)
    write_ir(b, sr=44100)  # conteúdo diferente
    first, _ = library.import_file(a, "ir")
    second, created = library.import_file(b, "ir")
    assert created and first != second
    assert second.name == "cab-2.wav"
    pedal = registry.import_file(b)
    assert pedal.path == str(second)
    assert pedal.name == "cab"  # nome exibido continua o original


def test_import_from_library_does_not_duplicate(tmp_path):
    src = tmp_path / "cab.wav"
    write_ir(src)
    copy, _ = library.import_file(src, "ir")
    again, created = library.import_file(copy, "ir")
    assert again == copy and not created


def test_invalid_file_leaves_no_copy(tmp_path):
    class BrokenLoader(PluginLoader):
        extensions = (".nam",)
        pedal_type = "nam"
        library_kind = "nam"

        def load(self, path):
            raise ValueError("modelo inválido")

    reg = PedalRegistry()
    reg.register_loader(BrokenLoader())
    bad = tmp_path / "quebrado.nam"
    bad.write_text("{}")
    with pytest.raises(ValueError):
        reg.import_file(bad)
    assert not (library.kind_dir("nam") / "quebrado.nam").exists()


def test_old_preset_with_external_path_still_loads(tmp_path):
    ir = tmp_path / "Downloads" / "cab.wav"
    ir.parent.mkdir()
    write_ir(ir)
    old = {
        "format": "openpedalboard-preset",
        "version": 1,
        "pedals": [{"type": "ir", "name": "cab", "enabled": True, "params": {},
                    "state": {"path": str(ir)}}],
    }
    chain = PedalChain()
    assert load_preset_dict(chain, old) == []
    assert chain[0].path == str(ir.resolve())
    assert not library.kind_dir("ir").exists()  # abrir preset não copia nada sozinho

    # a janela adota os arquivos na biblioteca ao abrir o preset
    assert registry.adopt_into_library(chain) == 1
    assert library.is_in_library(chain[0].path)
    assert registry.adopt_into_library(chain) == 0
    ir.unlink()
    restored = PedalChain()
    assert load_preset_dict(restored, chain_to_dict(chain)) == []


def test_preset_falls_back_to_library_when_path_moved(tmp_path):
    src = tmp_path / "cab.wav"
    write_ir(src)
    library.import_file(src, "ir")
    # preset salvo em outra máquina (caminho absoluto inexistente aqui)
    state = {"path": "C:\\Users\\fulano\\AppData\\Roaming\\OpenPedalBoard\\library\\ir\\cab.wav"}
    assert library.resolve_state_path(state, "ir") == str(library.kind_dir("ir") / "cab.wav")
    state = {"path": "/nao/existe/x.wav", "library": "ir/cab.wav"}
    assert library.resolve_state_path(state, "ir") == str(library.library_dir() / "ir/cab.wav")
    assert library.resolve_state_path({"path": "/nao/existe/y.wav"}, "ir") == "/nao/existe/y.wav"


def test_vst3_loader_is_not_copied():
    loader = next(l for l in registry.loaders() if l.pedal_type == "vst3")
    assert loader.library_kind is None
