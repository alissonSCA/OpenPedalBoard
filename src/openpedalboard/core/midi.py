"""Comandos MIDI: o que cada botão do controlador faz no app.

Lógica sem interface nem hardware. O fluxo é::

    bytes MIDI → parse() → MidiEvent → GestureRecognizer → MidiGesture → MidiAction

As escolhas do usuário ficam em ``midi.json``, na pasta de dados do app, e valem
para todos os presets.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Iterable, Sequence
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
TOGGLE_LOOPER = "toggle_looper"
LOOP_RECORD = "loop_record"
LOOP_STOP = "loop_stop"
LOOP_UNDO = "loop_undo"
LOOP_CLEAR = "loop_clear"
LOOP_TAP_OR_NEXT = "loop_tap_or_next"
LOOP_TAP = "loop_tap"
LOOP_NEXT = "loop_next"
LOOP_NEXT_BANK = "loop_next_bank"
LOOP_RHYTHM = "loop_rhythm"

ACTION_LABELS = {
    NEXT_PRESET: "Próximo preset",
    PREVIOUS_PRESET: "Preset anterior",
    OPEN_PRESET: "Abrir um preset",
    TOGGLE_PEDAL: "Ligar/desligar um pedal",
    TOGGLE_TUNER: "Abrir/fechar o afinador",
    TOGGLE_LOOPER: "Abrir/fechar o looper",
    LOOP_RECORD: "Looper: gravar / tocar / overdub",
    LOOP_STOP: "Looper: parar",
    LOOP_UNDO: "Looper: desfazer a última camada",
    LOOP_CLEAR: "Looper: apagar tudo",
    LOOP_TAP_OR_NEXT: "Looper: tap tempo / próximo loop",
    LOOP_TAP: "Looper: tap tempo",
    LOOP_NEXT: "Looper: próximo loop gravado",
    LOOP_NEXT_BANK: "Looper: banco seguinte",
    LOOP_RHYTHM: "Looper: ligar/desligar o ritmo",
}
ACTIONS_WITH_TARGET = (OPEN_PRESET, TOGGLE_PEDAL)

#: Tipos em que o ``type_id`` não diz qual é o efeito: o nome do plugin entra no alvo
_PLUGIN_TYPES = ("vst3", "lv2")

_KIND_LABELS = {"cc": "Control change", "note": "Nota", "program": "Program change"}


@dataclass(frozen=True, order=True)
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
        if 0 < value < 64:  # meio do curso de um pedal de expressão
            return None
        return MidiEvent(MidiTrigger("cc", channel, number), value > 0)
    if status in (0x80, 0x90):  # note on com velocidade 0 é note off
        return MidiEvent(MidiTrigger("note", channel, number), status == 0x90 and value > 0)
    return None


# --- Gestos --------------------------------------------------------------------
PRESS, HOLD, DOUBLE, CHORD = "press", "hold", "double", "chord"

HOLD_SECONDS = 0.6     # segurar por este tempo
DOUBLE_SECONDS = 0.4   # prazo para a segunda pisada do clique duplo
CHORD_SECONDS = 0.12   # folga entre os dois botões pisados "juntos"


@dataclass(frozen=True)
class MidiGesture:
    """Um jeito de pisar. ``partner`` é o segundo botão, só para ``CHORD``."""

    trigger: MidiTrigger
    how: str = PRESS
    partner: MidiTrigger | None = None

    @classmethod
    def chord(cls, one: MidiTrigger, two: MidiTrigger) -> MidiGesture:
        first, second = sorted((one, two))  # A+B é o mesmo que B+A
        return cls(first, CHORD, second)

    @property
    def label(self) -> str:
        t, p = self.trigger, self.partner
        if p is not None:
            if (t.kind, t.channel) == (p.kind, p.channel):
                return (f"{_KIND_LABELS[t.kind]} {t.number} + {p.number} "
                        f"(canal {t.channel + 1}), juntos")
            return f"{t.label} + {p.label}, juntos"
        return t.label + {HOLD: ", segurar", DOUBLE: ", clique duplo"}.get(self.how, "")


@dataclass
class _Press:
    started: float
    released: bool
    fired: bool = False  # a pisada simples já saiu; falta só saber se vai segurar


class GestureRecognizer:
    """Transforma pisar/soltar em gestos.

    ``wanted`` são os gestos em uso (``None`` = todos, para aprender). Uma pisada
    simples só espera quando o mesmo botão também tem outro gesto; sem isso, sai
    na hora. Chame :meth:`tick` com frequência: é ele que percebe o tempo passar.

    Os gestos em ``eager`` são pisadas simples que não esperam para saber se o botão vai
    ficar seguro: saem na hora, e "segurar" vem depois, se for o caso. ``started`` guarda
    quando cada botão foi pisado, para quem precisa do instante exato.
    """

    def __init__(self) -> None:
        self._pending: dict[MidiTrigger, _Press] = {}
        self._momentary: set[MidiTrigger] = set()  # botões que já enviaram "pisou"
        self.eager: Collection[MidiGesture] = ()
        self.started: dict[MidiTrigger, float] = {}

    def reset(self) -> None:
        self._pending.clear()

    def feed(self, event: MidiEvent, now: float,
             wanted: Collection[MidiGesture] | None) -> list[MidiGesture]:
        trigger = event.trigger
        if event.pressed:
            self._momentary.add(trigger)
        # Alguns comandos chegam só com valor 0, sem o 127 antes: no M-VAVE Chocolate,
        # A+B envia só "CC 24 = 0" e C+D só "CC 25 = 0". Cada um conta como uma pisada.
        only_zero = trigger.kind == "cc" and trigger not in self._momentary
        if not event.pressed and not only_zero:
            # marca antes de olhar o relógio: se o app travou um instante, uma
            # pisada curta não vira "segurar"
            if trigger in self._pending:
                self._pending[trigger].released = True
            return self.tick(now, wanted)

        done = self.tick(now, wanted)
        previous = self._pending.pop(trigger, None)
        if previous is not None:
            double = MidiGesture(trigger, DOUBLE)
            if previous.released and _wants(double, wanted):
                return [*done, double]
            if not previous.fired:
                done.append(MidiGesture(trigger))
        for other, press in self._pending.items():
            chord = MidiGesture.chord(trigger, other)
            if now - press.started < CHORD_SECONDS and _wants(chord, wanted):
                del self._pending[other]
                return [*done, chord]
        self.started[trigger] = now
        # program change não avisa quando o botão é solto
        self._pending[trigger] = _Press(now, only_zero or trigger.kind == "program")
        return done + self.tick(now, wanted)

    def tick(self, now: float, wanted: Collection[MidiGesture] | None) -> list[MidiGesture]:
        done = []
        for trigger, press in list(self._pending.items()):
            elapsed = now - press.started
            hold = MidiGesture(trigger, HOLD)
            holding = not press.released and _wants(hold, wanted)
            maybe_double = (elapsed < DOUBLE_SECONDS
                            and _wants(MidiGesture(trigger, DOUBLE), wanted))
            maybe_chord = elapsed < CHORD_SECONDS and _in_chord(trigger, wanted)
            if holding and elapsed >= HOLD_SECONDS:
                done.append(hold)
            elif holding or maybe_double or maybe_chord:
                if (not press.fired and not maybe_double and not maybe_chord
                        and MidiGesture(trigger) in self.eager):
                    done.append(MidiGesture(trigger))
                    press.fired = True
                continue
            elif not press.fired:
                done.append(MidiGesture(trigger))
            del self._pending[trigger]
        return done


def _wants(gesture: MidiGesture, wanted: Collection[MidiGesture] | None) -> bool:
    return wanted is None or gesture in wanted


def _in_chord(trigger: MidiTrigger, wanted: Collection[MidiGesture] | None) -> bool:
    return wanted is None or any(
        g.how == CHORD and trigger in (g.trigger, g.partner) for g in wanted
    )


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
def looper_defaults() -> dict[MidiGesture, MidiAction]:
    """Botões A, B, C e D do M-VAVE Chocolate (CC 20 a 23) enquanto o looper está aberto."""
    a, b, c, d = (MidiTrigger("cc", 0, number) for number in range(20, 24))
    return {
        MidiGesture(a): MidiAction(LOOP_RECORD),
        MidiGesture(b): MidiAction(LOOP_STOP),
        MidiGesture(b, HOLD): MidiAction(LOOP_CLEAR),
        MidiGesture(c): MidiAction(LOOP_UNDO),
        MidiGesture(d): MidiAction(LOOP_TAP_OR_NEXT),
        MidiGesture(d, HOLD): MidiAction(LOOP_NEXT_BANK),
    }


@dataclass
class MidiConfig:
    """``looper`` são as ações que valem no lugar das normais com o looper aberto."""

    port: str = ""  # nome da entrada; vazio = MIDI desligado
    mappings: dict[MidiGesture, MidiAction] = field(default_factory=dict)
    looper: dict[MidiGesture, MidiAction] = field(default_factory=looper_defaults)

    def active(self, looper_open: bool) -> dict[MidiGesture, MidiAction]:
        """As ações em vigor. Um botão usado pelo looper fica só com ele.

        Assim, por exemplo, um "segurar A" de fora do looper não atrasa o A de gravar.
        """
        if not looper_open:
            return self.mappings
        taken = {t for g in self.looper for t in (g.trigger, g.partner)}
        others = {g: a for g, a in self.mappings.items()
                  if g.trigger not in taken and (g.partner is None or g.partner not in taken)}
        return {**others, **self.looper}

    def to_dict(self) -> dict:
        return {
            "port": self.port,
            "mappings": _mappings_to_list(self.mappings),
            "looper": _mappings_to_list(self.looper),
        }

    @classmethod
    def from_dict(cls, data: dict) -> MidiConfig:
        config = cls(port=str(data.get("port") or ""))
        config.mappings = _mappings_from_list(data.get("mappings", []))
        if "looper" in data:  # arquivo de antes do looper: ficam os botões padrão
            config.looper = _mappings_from_list(data["looper"])
        return config


def _mappings_to_list(mappings: dict[MidiGesture, MidiAction]) -> list[dict]:
    return [
        {**_trigger_dict(g.trigger), "gesture": g.how,
         **({"with": _trigger_dict(g.partner)} if g.partner else {}),
         "action": a.kind, "target": a.target}
        for g, a in mappings.items()
    ]


def _mappings_from_list(items: list) -> dict[MidiGesture, MidiAction]:
    mappings = {}
    for item in items:
        try:
            gesture = _gesture_from(item)
            action = MidiAction(item["action"], str(item.get("target") or ""))
        except (KeyError, TypeError, ValueError):
            continue
        if action.is_complete:
            mappings[gesture] = action
    return mappings


def _trigger_dict(trigger: MidiTrigger) -> dict:
    return {"kind": trigger.kind, "channel": trigger.channel, "number": trigger.number}


def _trigger_from(item: dict) -> MidiTrigger:
    if item["kind"] not in _KIND_LABELS:
        raise ValueError(f"tipo desconhecido: {item['kind']}")
    return MidiTrigger(item["kind"], int(item["channel"]), int(item["number"]))


def _gesture_from(item: dict) -> MidiGesture:
    trigger, how = _trigger_from(item), item.get("gesture", PRESS)
    if how == CHORD:
        return MidiGesture.chord(trigger, _trigger_from(item["with"]))
    if how not in (PRESS, HOLD, DOUBLE):
        raise ValueError(f"gesto desconhecido: {how}")
    return MidiGesture(trigger, how)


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
