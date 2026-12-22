"""Liga a entrada MIDI à interface: lê os eventos e reconecta quando o aparelho volta."""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QTimer, Signal

from openpedalboard.audio.midi_input import MidiInput
from openpedalboard.core import midi

log = logging.getLogger(__name__)

READ_INTERVAL_MS = 10
SCAN_INTERVAL_MS = 1000


class MidiController(QObject):
    gestureReceived = Signal(object)  # MidiGesture
    statusChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.config = midi.load_config()
        self.port = ""
        self.connected = False
        self.error = ""
        self.looper_open = False  # com o looper aberto, alguns botões mudam de função
        self._learning = False
        self._gestures = midi.GestureRecognizer()
        self._input: MidiInput | None = None  # criada só quando o MIDI é usado
        self._read_timer = QTimer(self)
        self._read_timer.timeout.connect(self._read)
        self._scan_timer = QTimer(self)
        self._scan_timer.timeout.connect(self._sync)
        self.set_port(self.config.port)

    def ports(self) -> list[str]:
        """Entradas ligadas agora. Se o MIDI não funciona, fica vazia e ``error`` diz por quê."""
        try:
            return self._backend().ports()
        except Exception as exc:  # noqa: BLE001 - rtmidi2 ausente, sistema sem MIDI...
            self.error = str(exc)
            return []

    def set_port(self, port: str) -> None:
        """Escolhe a entrada (vazio = nenhuma). Se ela não está ligada, espera aparecer."""
        self.port = port
        if port:
            self._scan_timer.start(SCAN_INTERVAL_MS)
        else:
            self._scan_timer.stop()
        self._sync()
        self.statusChanged.emit()

    def set_learning(self, on: bool) -> None:
        """Aprendendo, reconhece todos os gestos, e não só os que já têm ação."""
        self._learning = on
        self._gestures.reset()

    @property
    def actions(self) -> dict[midi.MidiGesture, midi.MidiAction]:
        """O que cada gesto faz agora."""
        return self.config.active(self.looper_open)

    def pressed_at(self, gesture: midi.MidiGesture) -> float:
        """Quando o botão foi pisado (``time.monotonic``), mesmo que o gesto só saia depois."""
        now = time.monotonic()
        return now if gesture.how == midi.HOLD else self._gestures.started.get(gesture.trigger, now)

    def close(self) -> None:
        self._read_timer.stop()
        self._scan_timer.stop()
        if self._input is not None:
            self._input.close()

    def _backend(self) -> MidiInput:
        if self._input is None:
            self._input = MidiInput()
        self.error = ""
        return self._input

    def _sync(self) -> None:
        if not self.port and self._input is None:
            return
        before = (self.connected, self.error)
        try:
            self.connected = self._backend().sync(self.port)
        except Exception as exc:  # noqa: BLE001 - tenta de novo na próxima varredura
            self.connected = False
            self.error = str(exc)
        if self.connected:
            self._read_timer.start(READ_INTERVAL_MS)
        else:
            self._read_timer.stop()
            self._gestures.reset()
        if (self.connected, self.error) != before:
            if self.error:
                log.warning("MIDI indisponível: %s", self.error)
            self.statusChanged.emit()

    def _read(self) -> None:
        # Parar não espera para saber se o botão vai ficar seguro para apagar tudo: a
        # segunda ação já inclui a primeira.
        actions = {} if self._learning else self.actions
        self._gestures.eager = [
            g for g, a in actions.items() if g.how == midi.PRESS and a.kind == midi.LOOP_STOP
            and actions.get(midi.MidiGesture(g.trigger, midi.HOLD)) == midi.MidiAction(
                midi.LOOP_CLEAR)
        ]
        for message in self._input.read():
            event = midi.parse(message)
            if event is not None:
                self._emit(self._gestures.feed(event, time.monotonic(), self._wanted()))
        self._emit(self._gestures.tick(time.monotonic(), self._wanted()))

    def _wanted(self):
        return None if self._learning else self.actions

    def _emit(self, gestures: list[midi.MidiGesture]) -> None:
        for gesture in gestures:
            self.gestureReceived.emit(gesture)
