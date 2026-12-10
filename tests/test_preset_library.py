"""Pasta de presets do usuário: instalação dos pacotes do app, listagem e menu."""

import json
import shutil

import pytest

from openpedalboard.core import preset, preset_library
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset_library import (
    MY_PRESETS,
    STATE_FILE,
    find_preset,
    grouped_presets,
    install_bundled_packs,
    list_presets,
    presets_dir,
)
from openpedalboard.core.registry import registry

SONG = "guitarra-musicas/102-solo-de-dont-cry.opb.json"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENPEDALBOARD_DATA_DIR", str(tmp_path / "data"))
    return presets_dir()


def _write(path, name, group=None, pedals=()):
    data = {"format": preset.FORMAT_ID, "version": 1, "name": name, "pedals": list(pedals)}
    if group:
        data["group"] = group
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_first_run_copies_bundled_packs(root):
    assert not root.exists()
    assert set(install_bundled_packs()) == {"guitarra-musicas", "voz"}
    assert (root / SONG).is_file() and (root / "guitarra-musicas/ir").is_dir()
    assert (root / STATE_FILE).is_file()
    assert install_bundled_packs() == []  # já instalado: não faz nada
    sections = grouped_presets()
    assert list(sections) == ["Timbres de músicas (guitarra)", "Efeitos de voz"]
    entry = find_preset("solo de dont cry")
    assert entry.path == root / SONG and entry.group == "Hard rock"


def test_user_files_are_never_overwritten_or_brought_back(root):
    install_bundled_packs()
    edited = root / SONG
    edited.write_text(edited.read_text(encoding="utf-8").replace("Don't Cry", "Meu solo"),
                      encoding="utf-8")
    deleted = root / "voz/22-03-robo.opb.json"
    deleted.unlink()
    install_bundled_packs(root)
    assert "Meu solo" in edited.read_text(encoding="utf-8")
    assert not deleted.exists()


def test_new_pack_version_updates_only_untouched_files(root, tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    pack = bundle / "teste"
    _write(pack / "a.opb.json", "A v1")
    _write(pack / "b.opb.json", "B v1")
    _write(pack / "velho.opb.json", "Sai na v2")
    (pack / "pack.json").write_text('{"name": "Teste", "version": 1}', encoding="utf-8")
    monkeypatch.setattr(preset_library, "BUNDLED_DIR", bundle)
    install_bundled_packs()
    _write(root / "teste/b.opb.json", "B do usuário")

    (pack / "velho.opb.json").unlink()
    _write(pack / "a.opb.json", "A v2")
    _write(pack / "b.opb.json", "B v2")
    _write(pack / "novo.opb.json", "Novo")
    (pack / "pack.json").write_text('{"name": "Teste", "version": 2}', encoding="utf-8")
    assert install_bundled_packs() == ["teste"]
    names = {e.path.name: e.name for e in list_presets()}
    assert names == {"a.opb.json": "A v2", "b.opb.json": "B do usuário",
                     "novo.opb.json": "Novo"}

    install_bundled_packs(force=True)  # "Restaurar presets que vêm com o app"
    assert {e.name for e in list_presets()} == {"A v2", "B v2", "Novo"}


def test_listing_sections_groups_and_bad_files(root):
    _write(root / "meu-timbre.opb.json", "Meu timbre")
    _write(root / "amigos/joao/solo.opb.json", "Solo do João")
    _write(root / "amigos/riff.opb.json", "Riff", group="Riffs")
    _write(root / ".oculto/x.opb.json", "Oculto")
    (root / "quebrado.opb.json").write_text("{não é json", encoding="utf-8")
    (root / "outro.opb.json").write_text('{"format": "outra-coisa"}', encoding="utf-8")
    sections = grouped_presets()
    assert list(sections) == [MY_PRESETS, "amigos"]
    assert [e.name for e in sections[MY_PRESETS][MY_PRESETS]] == ["Meu timbre"]
    assert set(sections["amigos"]) == {"joao", "Riffs"}


def test_relative_files_make_presets_portable(root, tmp_path):
    install_bundled_packs()
    chain = PedalChain()
    assert preset.load_preset(chain, root / SONG) == []
    cab = next(p for p in chain if p.type_id == "ir")
    assert cab.path == str((root / "guitarra-musicas/ir/caixa-4x12-fechada.wav").resolve())

    # salvo na raiz da pasta de presets: o caminho continua relativo
    mine = root / "meu-solo.opb.json"
    preset.save_preset(chain, mine, metadata={"description": "teste"})
    saved = json.loads(mine.read_text(encoding="utf-8"))
    ir = next(p for p in saved["pedals"] if p["type"] == "ir")
    assert ir["state"]["path"] == "guitarra-musicas/ir/caixa-4x12-fechada.wav"
    assert saved["name"] == "meu-solo" and saved["description"] == "teste"

    # a pasta inteira copiada para outro lugar (outra pessoa) continua funcionando
    other = tmp_path / "copia"
    shutil.copytree(root, other)
    chain2 = PedalChain()
    assert preset.load_preset(chain2, other / "meu-solo.opb.json") == []
    assert next(p for p in chain2 if p.type_id == "ir").path.startswith(str(other.resolve()))


def test_pack_ir_is_not_copied_into_library(root):
    install_bundled_packs()
    chain = PedalChain()
    preset.load_preset(chain, root / SONG)
    assert registry.adopt_into_library(chain, keep_under=[root]) == 0


def test_presets_menu(root, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication = pytest.importorskip("PySide6.QtWidgets").QApplication  # noqa: N806

    from openpedalboard.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()  # instala os pacotes na 1ª vez
    try:
        menu = window.presets_menu
        headers = [a.text() for a in menu.actions() if not a.isEnabled()]
        assert headers == ["Timbres de músicas (guitarra)", "Efeitos de voz"]
        submenus = [a.text() for a in menu.actions() if a.menu()]
        assert "Hard rock" in submenus and "Voz: úteis" in submenus

        window.load_library_preset(find_preset("solo dont cry"))
        assert "Solo de Don't Cry" in window.windowTitle()
        assert window.preset_path == root / SONG  # o arquivo é do usuário: Ctrl+S salva nele
        assert "amp" in [p.type_id for p in window.chain]

        _write(root / "novo.opb.json", "Novo da pasta")
        window.rebuild_presets_menu()
        assert [a.text() for a in menu.actions()][0] == MY_PRESETS
        assert "Novo da pasta" in [a.text() for a in menu.actions()]

        window.chain.remove(window.chain[len(window.chain) - 1])  # tira o limiter
        window.dirty = True
        assert window.save_preset()
        data = json.loads((root / SONG).read_text(encoding="utf-8"))
        assert data["name"] == "Solo de Don't Cry" and data["group"] == "Hard rock"
    finally:
        window.deleteLater()
        app.processEvents()
