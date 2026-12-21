"""Comandos MIDI: o que cada botão do controlador faz no app.

Lógica sem interface nem hardware. O fluxo é::

    bytes MIDI → parse() → MidiEvent → MidiConfig.action_for() → MidiAction

As escolhas do usuário ficam em ``midi.json``, na pasta de dados do app, e valem
para todos os presets.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from openpedalboard.core import library
from openpedalboard.core.pedal import Pedal

log = logging.getLogger(__name__)

CONFIG_FILE = "midi.json"

# --- Ações ---------------------------------------------------------------
NEXT_PRESET = "next_preset"
PREVIOUS_PRESET = "previous_preset"
OPEN_PRESET = "open_preset"      # alvo: caminho relativo à pasta de presets
TOGGLE_PEDAL = "toggle_pedal"    # alvo: pedal_target()
TOGGLE_TUNER = "toggle_tuner"

ACTION_LABELS = {
    NEXT_PRESET: "Próximo preset",
    PREVIOUS_PRESET: "Preset anterior",
    OPEN_PRESET: "Abrir um preset",
    TOGGLE_PEDAL: "Ligar/desligar um pedal",
    TOGGLE_TUNER: "Ligar/desligar o afinador",
}
ACTIONS_WITH_TARGET = (OPEN_PRESET, TOGGLE_PEDAL)

#: Tipos em que o ``type_id`` não diz qual é o efeito: o nome do plugin entra no alvo
_PLUGIN_TYPES = ("vst3", "lv2")

_KIND_LABELS = {"cc": "Control change", "note": "Nota", "program": "Program change"}


@dataclass(frozen=True)
class MidiTrigger:
    """O que identifica um botão. ``channel`` vai de 0 a 15, como no protocolo."""

    kind: str  # "cc", "note" ou "program"
    channel: int
    number: int

    @property
    def label(self) -> str:
        return f"{_KIND_LABELS[self.kind]} {self.number} (canal {self.channel + 1})"


@dataclass(frozen=True)
class MidiEvent:
    trigger: MidiTrigger
    pressed: bool  # False ao soltar o botão


@dataclass(frozen=True)
class MidiAction:
    kind: str
    target: str = ""

    @property
    def is_complete(self) -> bool:
        return self.kind in ACTION_LABELS and (
            bool(self.target) or self.kind not in ACTIONS_WITH_TARGET
        )


def parse(message: Sequence[int]) -> MidiEvent | None:
    """Interpreta uma mensagem MIDI. ``None`` para o que não serve como botão."""
    if len(message) < 2:
        return None
    status, channel, number = message[0] & 0xF0, message[0] & 0x0F, message[1]
    if status == 0xC0:  # program change não tem "soltar"
        return MidiEvent(MidiTrigger("program", channel, number), True)
    if len(message) < 3:
        return None
    value = message[2]
    if status == 0xB0:
        return MidiEvent(MidiTrigger("cc", channel, number), value >= 64)
    if status in (0x80, 0x90):  # note on com velocidade 0 é note off
        return MidiEvent(MidiTrigger("note", channel, number), status == 0x90 and value > 0)
    return None


# --- Pedais como alvo ------------------------------------------------------
def pedal_target(pedal: Pedal, pedals: Iterable[Pedal]) -> str:
    """Identifica o pedal de um jeito que funciona em outros presets: ``tipo#ordem``.

    Ex.: ``delay#1`` é o primeiro Delay do board, seja qual for o preset. Plugins
    usam também o nome (``lv2:Plate Reverb#1``).
    """
    key = _pedal_key(pedal)
    order = 0
    for other in pedals:
        if _pedal_key(other) == key:
            order += 1
        if other is pedal:
            break
    return f"{key}#{max(1, order)}"


def find_pedal(target: str, pedals: Iterable[Pedal]) -> Pedal | None:
    key, _, order = target.rpartition("#")
    same = [p for p in pedals if _pedal_key(p) == key]
    index = int(order) - 1 if order.isdigit() else -1
    return same[index] if 0 <= index < len(same) else None


def _pedal_key(pedal: Pedal) -> str:
    return f"{pedal.type_id}:{pedal.name}" if pedal.type_id in _PLUGIN_TYPES else pedal.type_id


# --- Configuração ------------------------------------------------------------
@dataclass
class MidiConfig:
    port: str = ""  # nome da entrada; vazio = MIDI desligado
    mappings: dict[MidiTrigger, MidiAction] = field(default_factory=dict)

    def action_for(self, event: MidiEvent) -> MidiAction | None:
        return self.mappings.get(event.trigger) if event.pressed else None

    def to_dict(self) -> dict:
        return {
            "port": self.port,
            "mappings": [
                {"kind": t.kind, "channel": t.channel, "number": t.number,
                 "action": a.kind, "target": a.target}
                for t, a in self.mappings.items()
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> MidiConfig:
        config = cls(port=str(data.get("port") or ""))
        for item in data.get("mappings", []):
            try:
                trigger = MidiTrigger(item["kind"], int(item["channel"]), int(item["number"]))
                action = MidiAction(item["action"], str(item.get("target") or ""))
            except (KeyError, TypeError, ValueError):
                continue
            if trigger.kind in _KIND_LABELS and action.is_complete:
                config.mappings[trigger] = action
        return config


def config_path() -> Path:
    return library.data_dir() / CONFIG_FILE


def load_config() -> MidiConfig:
    path = config_path()
    try:
        return MidiConfig.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return MidiConfig()
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        log.warning("Configuração MIDI ignorada (%s): %s", path, exc)
        return MidiConfig()


def save_config(config: MidiConfig) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
