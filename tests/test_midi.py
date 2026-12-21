import sys

import pytest

from openpedalboard.audio import midi_input
from openpedalboard.core import midi, preset, preset_library
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.midi import MidiAction, MidiConfig, MidiTrigger
from openpedalboard.core.registry import registry

SINCO = "SINCO:SINCO MIDI 1"
BUTTON_A, BUTTON_B = MidiTrigger("cc", 0, 20), MidiTrigger("cc", 0, 21)
PRESS_A, RELEASE_A, PRESS_B = [0xB0, 20, 127], [0xB0, 20, 0], [0xB0, 21, 127]


# --- Lógica -------------------------------------------------------------------
@pytest.mark.parametrize("message, trigger, pressed", [
    (PRESS_A, BUTTON_A, True),
    (RELEASE_A, BUTTON_A, False),
    ([0xC2, 5], MidiTrigger("program", 2, 5), True),
    ([0x90, 60, 100], MidiTrigger("note", 0, 60), True),
    ([0x90, 60, 0], MidiTrigger("note", 0, 60), False),
    ([0x80, 60, 64], MidiTrigger("note", 0, 60), False),
])
def test_parse(message, trigger, pressed):
    event = midi.parse(message)
    assert (event.trigger, event.pressed) == (trigger, pressed)


@pytest.mark.parametrize("message", [[], [0xF8], [0xE0, 0, 64], [0xF0, 1, 2, 0xF7], [0xB0, 20]])
def test_parse_ignores_other_messages(message):
    assert midi.parse(message) is None


def test_action_only_on_press():
    config = MidiConfig(SINCO, {BUTTON_A: MidiAction(midi.NEXT_PRESET)})
    assert config.action_for(midi.parse(PRESS_A)) == MidiAction(midi.NEXT_PRESET)
    assert config.action_for(midi.parse(RELEASE_A)) is None
    assert config.action_for(midi.parse(PRESS_B)) is None


def test_config_roundtrip_and_bad_files():
    assert midi.load_config() == MidiConfig()
    config = MidiConfig(SINCO, {BUTTON_A: MidiAction(midi.NEXT_PRESET),
                                BUTTON_B: MidiAction(midi.TOGGLE_PEDAL, "delay#1")})
    midi.save_config(config)
    assert midi.load_config() == config
    for text in ("{quebrado", "[]", '{"mappings": 3}',
                 '{"mappings": [{"kind": "cc"}, {"kind": "cc", "channel": 0, "number": 1,'
                 ' "action": "toggle_pedal"}]}'):
        midi.config_path().write_text(text, encoding="utf-8")
        assert midi.load_config() == MidiConfig()


def test_pedal_target_works_across_boards():
    one, two = PedalChain(), PedalChain()
    for type_id in ("delay", "chorus", "delay"):
        one.add(registry.create(type_id))
    two.add(registry.create("delay"))
    assert [midi.pedal_target(p, one) for p in one] == ["delay#1", "chorus#1", "delay#2"]
    assert midi.find_pedal("delay#2", one) is one[2]
    assert midi.find_pedal("delay#1", two) is two[0]
    assert midi.find_pedal("delay#2", two) is None
    assert midi.find_pedal("", two) is None


def test_plugin_target_uses_the_plugin_name():
    chain = PedalChain()
    for name in ("Reverb X", "Fuzz Y"):
        pedal = registry.create("delay")
        pedal.type_id, pedal.name = "lv2", name
        chain.add(pedal)
    assert midi.pedal_target(chain[1], chain) == "lv2:Fuzz Y#1"
    assert midi.find_pedal("lv2:Fuzz Y#1", chain) is chain[1]


def _write_preset(name, *types):
    path = preset_library.presets_dir() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    chain = PedalChain()
    for type_id in types:
        chain.add(registry.create(type_id))
    preset.save_preset(chain, path)
    return path


def test_neighbor_stays_in_the_pack_and_wraps():
    assert preset_library.neighbor(None, 1) is None
    a, b = _write_preset("p/1.opb.json"), _write_preset("p/2.opb.json")
    other = _write_preset("q/1.opb.json")
    assert preset_library.neighbor(None, 1).path == a
    assert preset_library.neighbor(None, -1).path == b
    assert preset_library.neighbor(a, 1).path == b
    assert preset_library.neighbor(b, 1).path == a
    assert preset_library.neighbor(a, -1).path == b
    assert preset_library.neighbor(other, 1).path == other


# --- Entrada, com um rtmidi2 falso ------------------------------------------------
class FakeRtMidi:
    """Imita o módulo ``rtmidi2``: ``plugged`` são as portas, ``queue`` as mensagens."""

    API_LINUX_ALSA = API_UNSPECIFIED = 0

    def __init__(self):
        self.plugged, self.queue, self.opened = [], [], []
        fake = self

        class MidiIn:
            def __init__(self, _name, api):
                pass

            @property
            def ports(self):
                return list(fake.plugged)

            def open_port(self, index):
                fake.opened.append(fake.plugged[index])

            def close_port(self):
                pass

            def get_message(self):
                return fake.queue.pop(0) if fake.queue else None

        self.MidiIn = MidiIn


@pytest.fixture
def rtmidi(monkeypatch):
    fake = FakeRtMidi()
    monkeypatch.setitem(sys.modules, "rtmidi2", fake)
    monkeypatch.setattr(sys, "platform", "linux")
    return fake


def test_input_reconnects_when_the_client_number_changes(rtmidi):
    source = midi_input.MidiInput()
    assert not source.sync(SINCO)
    rtmidi.plugged = ["CASIO USB-MIDI:CASIO USB-MIDI MIDI 1 28:0", f"{SINCO} 44:0"]
    assert source.ports() == ["CASIO USB-MIDI:CASIO USB-MIDI MIDI 1", SINCO]
    assert source.sync(SINCO) and source.sync(SINCO)
    assert rtmidi.opened == [f"{SINCO} 44:0"]  # não reabre à toa
    rtmidi.queue = [PRESS_A, RELEASE_A]
    assert source.read() == [PRESS_A, RELEASE_A]
    rtmidi.plugged = []
    assert not source.sync(SINCO) and not source.is_open
    rtmidi.plugged = [f"{SINCO} 36:0"]
    assert source.sync(SINCO) and rtmidi.opened[-1] == f"{SINCO} 36:0"


# --- Interface ---------------------------------------------------------------------
@pytest.fixture
def window(rtmidi, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from openpedalboard.gui import main_window

    monkeypatch.setattr(preset_library, "BUNDLED_DIR", preset_library.presets_dir() / "nada")
    app = widgets.QApplication.instance() or widgets.QApplication([])
    rtmidi.plugged = [f"{SINCO} 44:0"]
    win = main_window.MainWindow()
    yield win
    win.midi.close()
    win.deleteLater()
    app.processEvents()


def _step(window, rtmidi, *messages):
    rtmidi.queue.extend(messages)
    window.midi._read()


def test_window_switches_presets(window, rtmidi):
    a, b = _write_preset("1.opb.json", "delay"), _write_preset("2.opb.json", "chorus")
    window.midi.set_port(SINCO)
    window.midi.config = MidiConfig(SINCO, {
        BUTTON_A: MidiAction(midi.NEXT_PRESET),
        BUTTON_B: MidiAction(midi.OPEN_PRESET, "1.opb.json"),
    })
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert window.preset_path == a  # soltar o botão não avança outra vez
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert window.preset_path == b and window.chain[0].type_id == "chorus"

    window._mark_dirty()  # alterações não salvas: só troca na segunda pisada
    _step(window, rtmidi, PRESS_B)
    assert window.preset_path == b and window.dirty
    _step(window, rtmidi, PRESS_B)
    assert window.preset_path == a and not window.dirty

    window._mark_dirty()  # depois do prazo, volta a pedir
    _step(window, rtmidi, PRESS_A)
    path, when = window._midi_confirm
    window._midi_confirm = (path, when - 60)
    _step(window, rtmidi, PRESS_A)
    assert window.preset_path == a


def test_window_toggles_pedal_and_tuner(window, rtmidi):
    window.chain.clear()
    pedal = window.chain.add(registry.create("delay"))
    window.dirty = False
    window.midi.set_port(SINCO)
    window.midi.config = MidiConfig(SINCO, {
        BUTTON_A: MidiAction(midi.TOGGLE_PEDAL, "delay#1"),
        BUTTON_B: MidiAction(midi.TOGGLE_TUNER),
    })
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert not pedal.enabled and not window.dirty
    assert not window.board.canvas.widgets[pedal.uid].footswitch.isChecked()
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert pedal.enabled
    _step(window, rtmidi, PRESS_B)
    assert window.engine.tuner_active
    window.chain.clear()
    _step(window, rtmidi, PRESS_A)  # board sem delay: só avisa
    assert "não tem" in window.statusBar().currentMessage()


def test_learn_dialog(window, rtmidi):
    from openpedalboard.gui.midi_dialog import MidiDialog

    window.chain.clear()
    pedal = window.chain.add(registry.create("delay"))
    pending = MidiAction(midi.TOGGLE_PEDAL, midi.pedal_target(pedal, window.chain))
    dialog = MidiDialog(window.midi, window.chain, pending)
    assert window.midi.port == SINCO and window.midi.connected  # sugeriu o Chocolate
    _step(window, rtmidi, PRESS_A, RELEASE_A, PRESS_B, PRESS_A)
    assert dialog.table.rowCount() == 2
    # B ficou sem ação: não entra na configuração
    assert dialog.result_config() == MidiConfig(SINCO, {BUTTON_A: pending})

    kind = dialog.table.cellWidget(1, 1)
    kind.setCurrentIndex(kind.findData(midi.NEXT_PRESET))
    assert dialog.result_config().mappings[BUTTON_B] == MidiAction(midi.NEXT_PRESET)
    dialog._remove(BUTTON_A)
    assert list(dialog.result_config().mappings) == [BUTTON_B]
    dialog.reject()  # cancelar volta à entrada de antes
    assert window.midi.port == ""


def test_missing_targets_survive_the_dialog(window):
    from openpedalboard.gui.midi_dialog import MidiDialog

    config = MidiConfig(SINCO, {BUTTON_A: MidiAction(midi.OPEN_PRESET, "apagado.opb.json"),
                                BUTTON_B: MidiAction(midi.TOGGLE_PEDAL, "lv2:Outro#1")})
    window.midi.config = config
    window.midi.set_port(SINCO)
    dialog = MidiDialog(window.midi, window.chain)
    assert dialog.result_config() == config
    dialog.reject()


def test_app_works_without_rtmidi(window, monkeypatch):
    from openpedalboard.gui.midi_controller import MidiController

    monkeypatch.setitem(sys.modules, "rtmidi2", None)  # import falha
    midi.save_config(MidiConfig(SINCO))
    controller = MidiController()
    assert not controller.connected and controller.error and controller.ports() == []
    controller.close()
