"""Entrada MIDI do sistema (ALSA, Core MIDI ou Windows MM), via ``rtmidi2``."""

from __future__ import annotations

import re
import sys


def _api(rtmidi2) -> int:
    # No Linux o RtMidi poderia escolher o JACK; os controladores USB aparecem no ALSA.
    return rtmidi2.API_LINUX_ALSA if sys.platform.startswith("linux") else rtmidi2.API_UNSPECIFIED


def stable_name(raw: str) -> str:
    """Tira do nome da porta o número que muda quando o aparelho é religado.

    ALSA: ``"SINCO:SINCO MIDI 1 44:0"`` → ``"SINCO:SINCO MIDI 1"``. O Windows
    acrescenta o índice da porta: ``"SINCO 1"`` → ``"SINCO"``.
    """
    pattern = r"\s+\d+$" if sys.platform == "win32" else r"\s+\d+:\d+$"
    return re.sub(pattern, "", raw)


class MidiInput:
    """Uma entrada MIDI aberta pelo nome.

    As mensagens são buscadas com :meth:`read` em vez de callback: o callback do
    ``rtmidi2`` precisa do GIL e poderia travar o app se chegasse uma mensagem
    enquanto a porta está sendo fechada.
    """

    def __init__(self) -> None:
        import rtmidi2

        self._rtmidi2 = rtmidi2
        self._scanner = self._new_client()
        self._input = None
        self._raw_name = ""

    def _new_client(self):
        return self._rtmidi2.MidiIn("OpenPedalBoard", api=_api(self._rtmidi2))

    def ports(self) -> list[str]:
        """Nomes das entradas ligadas agora, sem repetição."""
        return list(dict.fromkeys(stable_name(p) for p in self._scanner.ports))

    @property
    def is_open(self) -> bool:
        return self._input is not None

    def sync(self, name: str) -> bool:
        """Abre a entrada ``name``, ou reabre se o aparelho foi religado. True se está aberta."""
        raw = next((p for p in self._scanner.ports if name and stable_name(p) == name), "")
        if self._input is not None and raw == self._raw_name:
            return True
        self.close()
        if not raw:
            return False
        client = self._new_client()
        client.open_port(client.ports.index(raw))
        self._input, self._raw_name = client, raw
        return True

    def read(self) -> list[list[int]]:
        """Mensagens recebidas desde a última leitura."""
        messages = []
        while self._input is not None and (message := self._input.get_message()):
            messages.append(message)
        return messages

    def close(self) -> None:
        if self._input is not None:
            self._input.close_port()
        self._input, self._raw_name = None, ""
