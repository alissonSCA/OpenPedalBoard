import sys

import pytest

from openpedalboard.audio import midi_input
from openpedalboard.core import midi, preset, preset_library
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.midi import (
    DOUBLE,
    HOLD,
    GestureRecognizer,
    MidiAction,
    MidiConfig,
    MidiEvent,
    MidiGesture,
    MidiTrigger,
)
from openpedalboard.core.registry import registry

SINCO = "SINCO:SINCO MIDI 1"
BUTTON_A, BUTTON_B = MidiTrigger("cc", 0, 20), MidiTrigger("cc", 0, 21)
A, B = MidiGesture(BUTTON_A), MidiGesture(BUTTON_B)
A_HOLD, A_DOUBLE = MidiGesture(BUTTON_A, HOLD), MidiGesture(BUTTON_A, DOUBLE)
A_AND_B = MidiGesture.chord(BUTTON_A, BUTTON_B)
PRESS_A, RELEASE_A = [0xB0, 20, 127], [0xB0, 20, 0]
PRESS_B, RELEASE_B = [0xB0, 21, 127], [0xB0, 21, 0]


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


@pytest.mark.parametrize("message", [[], [0xF8], [0xE0, 0, 64], [0xF0, 1, 2, 0xF7], [0xB0, 20],
                                     [0xB0, 11, 40]])
def test_parse_ignores_other_messages(message):
    assert midi.parse(message) is None


def _play(wanted, *steps):
    """``steps``: (instante em ms, botão, pisou). Devolve [(ms, gesto)], olhando a cada 10 ms."""
    recognizer, out, steps = GestureRecognizer(), [], list(steps)
    for ms in range(0, 2000, 10):
        found = []
        while steps and steps[0][0] <= ms:
            _, trigger, pressed = steps.pop(0)
            found += recognizer.feed(MidiEvent(trigger, pressed), ms / 1000, wanted)
        found += recognizer.tick(ms / 1000, wanted)
        out += [(ms, gesture) for gesture in found]
    return out


TAP = [(0, BUTTON_A, True), (100, BUTTON_A, False)]
TWO_TAPS = [*TAP, (250, BUTTON_A, True), (350, BUTTON_A, False)]
LONG = [(0, BUTTON_A, True), (900, BUTTON_A, False)]
TOGETHER = [(0, BUTTON_B, True), (50, BUTTON_A, True), (200, BUTTON_A, False),
            (210, BUTTON_B, False)]


@pytest.mark.parametrize("wanted, steps, expected", [
    # só a pisada simples em uso: sai na hora, mesmo segurando ou repetindo
    ({A}, TAP, [(0, A)]),
    ({A}, LONG, [(0, A)]),
    ({A}, TWO_TAPS, [(0, A), (250, A)]),
    ({A, B}, TOGETHER, [(0, B), (50, A)]),
    # com outro gesto no mesmo botão, espera só o necessário
    ({A, A_HOLD}, TAP, [(100, A)]),
    ({A, A_HOLD}, LONG, [(600, A_HOLD)]),
    ({A, A_DOUBLE}, TAP, [(400, A)]),
    ({A, A_DOUBLE}, TWO_TAPS, [(250, A_DOUBLE)]),
    ({A, B, A_AND_B}, TAP, [(120, A)]),
    ({A, B, A_AND_B}, TOGETHER, [(50, A_AND_B)]),
    # aprendendo: reconhece tudo
    (None, TAP, [(400, A)]),
    (None, LONG, [(600, A_HOLD)]),
    (None, TWO_TAPS, [(250, A_DOUBLE)]),
    (None, TOGETHER, [(50, A_AND_B)]),
])
def test_gestures(wanted, steps, expected):
    assert _play(wanted, *steps) == expected


def test_program_change_is_never_held():
    button = MidiTrigger("program", 0, 5)
    assert _play(None, (0, button, True)) == [(400, MidiGesture(button))]


def test_button_that_only_sends_zero():
    # Chocolate, A+B: cada pisada é um único "CC 24, valor 0"
    button = MidiTrigger("cc", 0, 24)
    gesture = MidiGesture(button)
    assert _play({gesture}, (0, button, False), (900, button, False)) == [
        (0, gesture), (900, gesture)]
    assert _play(None, (0, button, False)) == [(400, gesture)]


def test_short_press_is_not_held_after_a_stall():
    recognizer, wanted = GestureRecognizer(), {A, A_HOLD}
    assert recognizer.feed(MidiEvent(BUTTON_A, True), 0.0, wanted) == []
    # o app travou carregando um preset: o "soltou" só é lido 1 s depois
    assert recognizer.feed(MidiEvent(BUTTON_A, False), 1.0, wanted) == [A]


def test_config_from_before_gestures():
    old = {"port": SINCO, "mappings": [{"kind": "cc", "channel": 0, "number": 20,
                                        "action": "next_preset", "target": ""}]}
    assert MidiConfig.from_dict(old).mappings == {A: MidiAction(midi.NEXT_PRESET)}


def test_eager_press_comes_before_the_hold():
    recognizer, wanted = GestureRecognizer(), {A, A_HOLD}
    recognizer.eager = [A]
    assert recognizer.feed(MidiEvent(BUTTON_A, True), 0.0, wanted) == [A]
    assert recognizer.tick(0.3, wanted) == []
    assert recognizer.tick(0.7, wanted) == [A_HOLD]
    assert recognizer.feed(MidiEvent(BUTTON_A, False), 0.9, wanted) == []
    # pisada curta: sai uma vez só
    assert recognizer.feed(MidiEvent(BUTTON_A, True), 2.0, wanted) == [A]
    assert recognizer.feed(MidiEvent(BUTTON_A, False), 2.1, wanted) == []
    assert recognizer.started[BUTTON_A] == 2.0
    # duas pisadas em que o "soltou" da primeira se perdeu
    assert recognizer.feed(MidiEvent(BUTTON_A, True), 3.0, wanted) == [A]
    assert recognizer.feed(MidiEvent(BUTTON_A, True), 3.2, wanted) == [A]


def test_looper_takes_over_its_buttons_only():
    chord = MidiGesture(MidiTrigger("cc", 0, 25))
    config = MidiConfig(SINCO, {A: MidiAction(midi.NEXT_PRESET), A_HOLD: MidiAction("toggle_tuner"),
                                chord: MidiAction(midi.TOGGLE_LOOPER)})
    assert config.active(False) is config.mappings
    active = config.active(True)
    assert active[A] == MidiAction(midi.LOOP_RECORD) and A_HOLD not in active
    assert active[chord] == MidiAction(midi.TOGGLE_LOOPER)
    # arquivo de antes do looper: botões padrão; quem apagou todos continua sem
    data = config.to_dict()
    assert MidiConfig.from_dict({**data, "looper": []}).looper == {}
    del data["looper"]
    assert MidiConfig.from_dict(data) == config


def test_config_roundtrip_and_bad_files():
    assert midi.load_config() == MidiConfig()
    config = MidiConfig(SINCO, {A: MidiAction(midi.NEXT_PRESET),
                                B: MidiAction(midi.TOGGLE_PEDAL, "delay#1"),
                                A_HOLD: MidiAction(midi.TOGGLE_TUNER),
                                A_DOUBLE: MidiAction(midi.PREVIOUS_PRESET),
                                A_AND_B: MidiAction(midi.OPEN_PRESET, "x.opb.json")})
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
        A: MidiAction(midi.NEXT_PRESET),
        B: MidiAction(midi.OPEN_PRESET, "1.opb.json"),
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
        A: MidiAction(midi.TOGGLE_PEDAL, "delay#1"),
        B: MidiAction(midi.TOGGLE_TUNER),
    })
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert not pedal.enabled and not window.dirty
    assert not window.board.canvas.widgets[pedal.uid].footswitch.isChecked()
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert pedal.enabled
    _step(window, rtmidi, PRESS_B)
    assert window.engine.tuner_active and not window.tuner_panel.isHidden()
    window.chain.clear()
    _step(window, rtmidi, PRESS_A)  # board sem delay: só avisa
    assert "não tem" in window.statusBar().currentMessage()


def test_window_drives_the_looper(window, rtmidi, monkeypatch):
    import numpy as np

    clock = [100.0]
    monkeypatch.setattr("openpedalboard.gui.midi_controller.time.monotonic", lambda: clock[0])
    looper = window.engine.looper
    looper.clock = lambda: clock[0]
    looper.settings = type(looper.settings)(mode="free")

    def play(seconds):
        for _ in range(int(seconds * 100)):
            clock[0] += 0.01
            looper.process(np.full((1, 480), 0.1, np.float32))
            window.midi._read()
        window._refresh_meters()

    window.midi.set_port(SINCO)
    window.midi.config.mappings = {A: MidiAction(midi.TOGGLE_LOOPER)}
    _step(window, rtmidi, PRESS_A, RELEASE_A)  # abre; daí em diante, A grava
    assert not window.looper_bar.isHidden()
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    assert "Ligue o áudio" in window.statusBar().currentMessage()

    looper.live = True
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    play(1)
    assert looper.view().state == "recording"
    _step(window, rtmidi, PRESS_A, RELEASE_A)
    play(1)
    assert looper.view().state == "playing" and looper.current.length == pytest.approx(48000, 1e-2)
    window._load_preset_file(_write_preset("x.opb.json", "delay"), quiet=True)
    window.set_looper(False)
    play(0.1)
    assert looper.view().state == "playing" and window.looper_button.styleSheet()

    window.set_looper(True)
    _step(window, rtmidi, PRESS_B)  # para na hora e, segurando, apaga
    play(0.1)
    assert looper.view().state == "stopped" and looper.current is not None
    play(0.8)
    assert looper.current is None
    _step(window, rtmidi, RELEASE_B)
    window.engine.looper.halt()


def test_looper_settings_are_kept(window, tmp_path):
    from PySide6.QtCore import QSettings

    from openpedalboard.audio.looper import Looper
    from openpedalboard.gui.looper_widget import LooperBar

    store = QSettings(str(tmp_path / "opb.ini"), QSettings.Format.IniFormat)
    bar = LooperBar(Looper(), store)
    bar.bpm.setValue(87)
    bar._set("bars", 8)
    bar.pattern.setCurrentIndex(bar.pattern.findData("blues"))
    bar._choose_pattern()
    bar.save_settings()
    store.sync()
    again = LooperBar(Looper(), QSettings(str(tmp_path / "opb.ini"), QSettings.Format.IniFormat))
    assert again.looper.settings == bar.looper.settings and again.bars.currentData() == 8
    assert again.looper.settings.bpm == 87
    store.setValue("looper/bpm", "xyz")
    assert LooperBar(Looper(), store).looper.settings.bpm == 100


def test_learn_dialog(window, rtmidi, monkeypatch):
    from openpedalboard.gui.midi_dialog import MidiDialog

    window.chain.clear()
    pedal = window.chain.add(registry.create("delay"))
    pending = MidiAction(midi.TOGGLE_PEDAL, midi.pedal_target(pedal, window.chain))
    window.midi.config.looper = {B: MidiAction(midi.LOOP_STOP)}
    dialog = MidiDialog(window.midi, window.chain, pending)
    assert window.midi.port == SINCO and window.midi.connected  # sugeriu o Chocolate
    clock = [100.0]
    monkeypatch.setattr("openpedalboard.gui.midi_controller.time.monotonic", lambda: clock[0])
    for press, release in ((PRESS_A, RELEASE_A), (PRESS_B, RELEASE_B), (PRESS_A, RELEASE_A)):
        _step(window, rtmidi, press, release)
        clock[0] += 1
        _step(window, rtmidi)
    assert dialog.table.rowCount() == 2
    # B ficou sem ação fora do looper: só entra na configuração dele
    looper = {B: MidiAction(midi.LOOP_STOP)}
    assert dialog.result_config() == MidiConfig(SINCO, {A: pending}, looper)

    row_b = dialog._gestures.index(B)
    kind = dialog.table.cellWidget(row_b, 1)
    kind.setCurrentIndex(kind.findData(midi.NEXT_PRESET))
    assert dialog.result_config().mappings[B] == MidiAction(midi.NEXT_PRESET)
    dialog._remove(A)
    assert list(dialog.result_config().mappings) == [B]
    _step(window, rtmidi, PRESS_A, PRESS_B, RELEASE_A, RELEASE_B)
    assert dialog.table.item(1, 0).text() == "Control change 20 + 21 (canal 1), juntos"
    dialog.reject()  # cancelar volta à entrada de antes
    assert window.midi.port == ""


def test_missing_targets_survive_the_dialog(window):
    from openpedalboard.gui.midi_dialog import MidiDialog

    config = MidiConfig(SINCO, {A: MidiAction(midi.OPEN_PRESET, "apagado.opb.json"),
                                B: MidiAction(midi.TOGGLE_PEDAL, "lv2:Outro#1")})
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
