"""Liga a entrada MIDI à interface: lê os eventos e reconecta quando o aparelho volta."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal

from openpedalboard.audio.midi_input import MidiInput
from openpedalboard.core import midi

log = logging.getLogger(__name__)

READ_INTERVAL_MS = 10
SCAN_INTERVAL_MS = 1000


class MidiController(QObject):
    eventReceived = Signal(object)  # MidiEvent
    statusChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.config = midi.load_config()
        self.port = ""
        self.connected = False
        self.error = ""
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
        if (self.connected, self.error) != before:
            if self.error:
                log.warning("MIDI indisponível: %s", self.error)
            self.statusChanged.emit()

    def _read(self) -> None:
        for message in self._input.read():
            event = midi.parse(message)
            if event is not None:
                self.eventReceived.emit(event)
