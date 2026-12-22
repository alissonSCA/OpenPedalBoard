"""Pedal de loop: grava, repete e soma camadas, com metrônomo e bateria no mesmo relógio.

Relógio
-------
Tudo é medido em amostras de um relógio que só avança, ``_now``: a amostra que o app está
*enviando* agora. Quem toca ouve essa amostra um pouco depois, e o que toca em cima dela
ainda demora a chegar. Esse atraso de ida e volta (``_round_trip``) é descontado: uma nota
tocada junto com um clique é gravada exatamente no instante do clique.

A entrada passa sempre por um histórico de alguns segundos, e as gravações são copiadas
dele. Por isso uma gravação pode começar *antes* do instante em que o app soube da pisada.

Threads
-------
A interface chama :meth:`Looper.post`; os comandos entram numa fila e são executados pela
thread de áudio no começo do bloco. Só ela mexe no estado. A interface lê :meth:`view`.
"""

from __future__ import annotations

import logging
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from openpedalboard.audio.rhythm import (
    MAX_BPM,
    METRONOME,
    MIN_BPM,
    PATTERNS,
    RhythmPlayer,
    TapTempo,
    metronome,
    pattern_for,
)

log = logging.getLogger(__name__)

BANKS = 4
MAX_SECONDS = 300        # por loop
MIN_SECONDS = 0.3
MAX_LAYERS = 16          # além disso, as camadas mais antigas são fundidas
HISTORY_SECONDS = 3.0

LATE_SECONDS = 0.3       # pisada atrasada que ainda vale para o compasso que passou
ONSET_SECONDS = 0.15     # modo livre: procura a nota até este tempo antes da pisada
SEAM_SECONDS = 0.010     # fusão na emenda do loop
PUNCH_SECONDS = 0.005    # entrada e saída suaves do overdub
FADE_SECONDS = 0.015     # ao parar
EARLY_SECONDS = 0.030    # overdub no compasso: guarda a nota tocada um pouco antes do tempo

# --- Estados -----------------------------------------------------------------
STOPPED = "stopped"
COUNT_IN = "count_in"        # contando, ou esperando o próximo compasso, para gravar
RECORDING = "recording"
PLAYING = "playing"
OVERDUB = "overdub"
CALIBRATING = "calibrating"

# --- Opções ------------------------------------------------------------------
GUIDED, FREE = "guided", "free"
NOW, BAR, LOOP = "now", "bar", "loop"


@dataclass
class LooperSettings:
    mode: str = GUIDED
    bpm: float = 100.0
    beats_per_bar: int = 4
    bars: int = 4              # modo guiado; 0 = fechar com o pé
    count_in: int = 1          # compassos de contagem
    stop_at: str = NOW         # NOW, BAR ou LOOP
    switch_at: str = BAR       # BAR ou LOOP
    overdub_at: str = BAR      # NOW, BAR ou LOOP
    pattern: str = METRONOME
    loop_gain: float = 1.0
    rhythm_gain: float = 0.7
    latency_offset_ms: float = 0.0  # medido na calibração, além do que o driver informa


@dataclass
class Loop:
    length: int
    beats: int                 # batidas no loop inteiro
    beats_per_bar: int
    layers: list[np.ndarray]   # (canais, length); a primeira é a base
    sample_rate: float

    @property
    def bpm(self) -> float:
        return 60.0 * self.sample_rate * self.beats / self.length

    @property
    def beat_len(self) -> float:
        return self.length / self.beats

    def mixdown(self) -> np.ndarray:
        return np.sum(self.layers, axis=0, dtype=np.float32)


@dataclass
class _Bank:
    loop: Loop | None = None
    trash: Loop | None = None  # o último apagado, para o desfazer


@dataclass
class _Take:
    """Uma gravação em andamento. ``start``/``end`` no relógio, já sem a latência."""

    start: int
    end: int | None
    written: int               # próximo instante a copiar do histórico
    buffer: np.ndarray
    lead: int = 0              # base: amostras guardadas antes de ``start``, para a emenda
    loop: Loop | None = None   # overdub: loop que recebe a camada
    origin: int = 0


@dataclass
class _Voice:
    """Um loop soando. ``gain`` caminha até ``target``, sem estalo."""

    loop: Loop
    origin: int
    gain: float = 0.0
    target: float = 1.0


@dataclass
class _Due:
    """O que está marcado para acontecer em ``at``."""

    at: int
    kind: str                  # "record", "close", "stop", "bank" ou "overdub"
    bank: int = 0


@dataclass(frozen=True)
class BankView:
    filled: bool
    layers: int
    seconds: float


@dataclass(frozen=True)
class LooperView:
    """Retrato do looper para a interface."""

    state: str
    bank: int
    banks: tuple[BankView, ...]
    pending: str               # kind do que está marcado, ou ""
    next_bank: int             # banco que entra em seguida, ou -1
    position: float            # 0..1 dentro do loop (ou da gravação de tamanho definido)
    bar: int                   # compasso atual, a partir de 1
    bars: int                  # total de compassos; 0 = ainda não se sabe
    beat: int                  # batida atual, a partir de 1
    beats_per_bar: int
    countdown: int             # batidas que faltam para gravar
    seconds: float             # tempo gravado ou posição no loop
    bpm: float
    tempo_locked: bool         # o andamento vem do loop gravado
    rhythm_on: bool
    can_undo: bool


@dataclass
class _Calibration:
    start: int
    clicks: list[int]
    buffer: np.ndarray
    result: float | None = None
    done: bool = False


class Looper:
    def __init__(self, sample_rate: float = 48000.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.settings = LooperSettings()
        self.live = False  # True com o áudio ligado
        self.clock = clock
        self.notices: deque[str] = deque(maxlen=8)  # avisos para a barra de status
        self._commands: deque[tuple] = deque()
        self._banks = [_Bank() for _ in range(BANKS)]
        self._bank = 0
        self._state = STOPPED
        self._due: _Due | None = None
        self._after_close = PLAYING
        self._closed_alone: int | None = None  # quando o último loop fechou sem o pé
        self._takes: list[_Take] = []
        self._voices: list[_Voice] = []
        self._recording: _Take | None = None  # a base ou a camada sendo gravada agora
        self._origin = 0           # instante em que o loop atual começou
        self._grid = (0.0, 1.0)    # (instante da batida zero, amostras por batida)
        self._grid_bar = 4
        self._counting = False     # contagem com clique, em vez do ritmo
        self._quiet_take = False   # modo livre: sem ritmo ao gravar
        self._rhythm_on = False
        self._resume_rhythm = False
        self._tap = TapTempo()
        self._calibration: _Calibration | None = None
        self._latency = (0.0, 0.0)
        self._now = 0
        self._wall = clock()
        self._configure(sample_rate, 1)

    # ------------------------------------------------------- Preparação
    def _configure(self, sample_rate: float, channels: int) -> None:
        self.sample_rate = float(sample_rate)
        self.channels = channels
        self._history = np.zeros((channels, int(HISTORY_SECONDS * sample_rate)), np.float32)
        self._heard_until = self._now  # fim do que já entrou no histórico
        self._rhythm = RhythmPlayer(sample_rate)

    def prepare(self, sample_rate: float, channels: int) -> None:
        """Antes de ligar o áudio. Mantém os loops, ajustados à nova taxa se ela mudou."""
        self.halt()
        if sample_rate != self.sample_rate:
            for bank in self._banks:
                bank.loop = _resample(bank.loop, sample_rate)
                bank.trash = _resample(bank.trash, sample_rate)
        self._configure(sample_rate, channels)

    def set_latency(self, input_seconds: float, output_seconds: float) -> None:
        """Latência informada pelo driver."""
        self._latency = (max(0.0, input_seconds), max(0.0, output_seconds))

    @property
    def reported_latency(self) -> float:
        return sum(self._latency)

    def halt(self) -> None:
        """Áudio desligado: para tudo e descarta a gravação que não terminou."""
        self.live = False
        while self._commands:
            self._run(self._commands.popleft())
        self._cancel_base()
        self._end_calibration()
        self._finish_takes()
        self._voices.clear()
        self._rhythm.silence()
        self._due = None
        self._state = STOPPED
        self._rhythm_on = False

    @property
    def _round_trip(self) -> int:
        seconds = sum(self._latency) + self.settings.latency_offset_ms / 1000.0
        return int(min(max(seconds, 0.0), 1.0) * self.sample_rate)

    def _moment(self, at: float) -> int:
        """A amostra que quem toca estava ouvindo no instante ``at`` (relógio de parede)."""
        output = self._latency[1] + self.settings.latency_offset_ms / 2000.0
        ago = min(max(self._wall - at, 0.0), HISTORY_SECONDS / 2) + max(output, 0.0)
        return self._now - int(ago * self.sample_rate)

    # ------------------------------------------------------- Comandos
    def post(self, command: str, *args, at: float | None = None) -> None:
        """Pede uma ação. ``at`` é o instante da pisada; sem ele, vale agora."""
        item = (command, self.clock() if at is None else at, args)
        if self.live:
            self._commands.append(item)
        else:
            self._run(item)

    def _run(self, item: tuple) -> None:
        command, at, args = item
        try:
            getattr(self, f"_do_{command}")(at, *args)
        except Exception as exc:  # noqa: BLE001 - nunca derrubar a thread de áudio
            log.exception("Looper: falha em %s", command)
            self.notices.append(f"Looper: {exc}")

    def _do_record(self, at: float) -> None:
        """O botão principal: gravar → tocar → gravar por cima → tocar."""
        if not self.live or self._state == CALIBRATING:
            return
        moment = self._moment(at)
        if self._state == STOPPED:
            if self.current is not None:
                self._play(self._now)
            elif self.settings.mode == FREE:
                self._record_free(moment)
            else:
                self._record_guided(moment)
        elif self._state == COUNT_IN:
            self._cancel_base()
        elif self._state == RECORDING:
            self._close(moment, PLAYING)
        elif self._state == PLAYING:
            closed, self._closed_alone = self._closed_alone, None
            if closed is not None and moment - closed < LATE_SECONDS * self.sample_rate:
                # pisou para fechar, um instante depois de o loop fechar sozinho
                self.notices.append("O loop já fechou sozinho. Pise de novo para gravar por cima.")
                return
            if self._due is not None and self._due.kind == "overdub":
                self._due = None  # desistiu de gravar por cima
                return
            if self._due is not None and self._due.kind == "stop":
                self._due = None  # desistiu de parar
            self._ask_overdub(moment)
        elif self._state == OVERDUB:
            self._end_overdub(moment)

    def _do_stop(self, at: float) -> None:
        if self._state == COUNT_IN:
            self._cancel_base()
            self._rhythm_on = False
        elif self._state == RECORDING:
            self._close(self._moment(at), STOPPED)
        elif self._state in (PLAYING, OVERDUB):
            unit = self.settings.stop_at
            if unit == NOW or (self._due is not None and self._due.kind == "stop"):
                self._stop_playing()
            else:
                self._due = _Due(self._boundary(unit), "stop")
        elif self._state == CALIBRATING:
            self._end_calibration()
        else:
            self._rhythm_on = self._resume_rhythm = False

    def _do_undo(self, at: float) -> None:  # noqa: ARG002
        bank, loop = self._banks[self._bank], self.current
        if self._state in (COUNT_IN, RECORDING):
            self._cancel_base()
        elif self._due is not None and self._due.kind == "overdub":
            self._due = None
        elif loop is None:
            if bank.trash is not None and self._state == STOPPED:
                bank.loop, bank.trash = bank.trash, None
                self.notices.append("Loop recuperado")
        elif len(loop.layers) > 1:
            self._drop_takes(loop)
            loop.layers.pop()
            if self._state == OVERDUB:
                self._state = PLAYING
        else:
            self.notices.append("Só resta a base. Para apagar tudo, use Apagar.")

    def _do_clear(self, at: float) -> None:  # noqa: ARG002
        if self._state == CALIBRATING:
            return
        self._cancel_base()
        bank = self._banks[self._bank]
        if self._state != STOPPED:
            self._stop_playing()
        if bank.loop is not None:
            self._drop_takes(bank.loop)
            bank.loop, bank.trash = None, bank.loop
            self.notices.append("Loop apagado. Desfazer traz de volta.")

    def _do_bank(self, at: float, index: int) -> None:  # noqa: ARG002
        self._go_to_bank(index)

    def _do_next_bank(self, at: float) -> None:  # noqa: ARG002
        """O banco seguinte na ordem, mesmo vazio."""
        self._go_to_bank((self._target_bank + 1) % BANKS)

    def _do_next_loop(self, at: float) -> None:  # noqa: ARG002
        """O próximo banco com loop; se só houver um, o próximo vazio."""
        order = [(self._target_bank + i) % BANKS for i in range(1, BANKS)]
        filled = [i for i in order if self._banks[i].loop is not None]
        self._go_to_bank((filled or order)[0])

    def _do_tap(self, at: float) -> None:
        if self._state not in (STOPPED, PLAYING, OVERDUB):
            return
        if self.current is not None:
            self.notices.append("O andamento vem do loop gravado neste banco")
            return
        bpm = self._tap.tap(at)
        if bpm is None:
            return
        self.settings.bpm = bpm
        if self._rhythm_on:  # o ritmo passa a cair junto com o pé
            origin, old = self._grid
            moment = self._moment(at)
            beat = round((moment - origin) / old)
            self._grid = (moment - beat * self._beat_len, self._beat_len)

    def _do_tap_or_next(self, at: float) -> None:
        if self._state in (PLAYING, OVERDUB):
            self._do_next_loop(at)
        elif self._state == STOPPED:
            self._do_tap(at)

    def _do_bpm(self, at: float, bpm: float) -> None:  # noqa: ARG002
        if self.current is None and self._state == STOPPED:
            self.settings.bpm = min(MAX_BPM, max(MIN_BPM, bpm))
            self._regrid()

    def _do_beats_per_bar(self, at: float, beats: int) -> None:  # noqa: ARG002
        if self.current is None and self._state == STOPPED:
            self.settings.beats_per_bar = beats
            if self._rhythm_on:
                self._grid = (self._now, self._beat_len)
                self._grid_bar = beats

    def _do_rhythm(self, at: float) -> None:  # noqa: ARG002
        """Liga/desliga o ritmo. Com um loop tocando, entra no tempo dele."""
        if self._state in (COUNT_IN, RECORDING, CALIBRATING):
            return
        self._rhythm_on = not self._rhythm_on
        self._resume_rhythm = False
        if self._rhythm_on and self._state == STOPPED:
            self._grid = (self._now, self._beat_len)
            self._grid_bar = self._beats_per_bar

    def _do_calibrate(self, at: float) -> None:  # noqa: ARG002
        if not self.live or self._state != STOPPED:
            return
        self._calibration = None  # a medida anterior não vale mais
        beat = int(0.6 * self.sample_rate)
        self._rhythm_on = False
        self._grid, self._grid_bar = (self._now, beat), 4
        clicks = [self._now + i * beat for i in range(4, 12)]  # 4 de preparação
        frames = clicks[-1] + beat - self._now
        self._calibration = _Calibration(self._now, clicks, np.zeros(frames, np.float32))
        self._state = CALIBRATING

    # ------------------------------------------------------- Gravar a base
    @property
    def current(self) -> Loop | None:
        return self._banks[self._bank].loop

    @property
    def _beats_per_bar(self) -> int:
        loop = self.current
        return loop.beats_per_bar if loop else self.settings.beats_per_bar

    @property
    def _beat_len(self) -> float:
        loop = self.current
        return loop.beat_len if loop else 60.0 * self.sample_rate / self.settings.bpm

    @property
    def _target_bank(self) -> int:
        return self._due.bank if self._due and self._due.kind == "bank" else self._bank

    def _record_guided(self, moment: int) -> None:
        s = self.settings
        self._counting = not self._rhythm_on
        if self._rhythm_on:  # o ritmo já está tocando: entra no compasso
            origin, beat = self._grid
            bar = beat * self._grid_bar
            passed = math.floor((moment - origin) / bar)
            late = moment - origin - passed * bar
            if late > min(LATE_SECONDS * self.sample_rate, beat):
                passed += 1
            start = math.ceil(origin + passed * bar)
        else:
            beat = self._beat_len
            start = math.ceil(self._now + s.count_in * s.beats_per_bar * beat)
            if s.count_in == 0:
                start = moment
        self._grid, self._grid_bar = (float(start), beat), s.beats_per_bar
        self._quiet_take = False
        length = round(s.bars * s.beats_per_bar * beat) if s.bars else 0
        self._start_base(start, min(length, self._max_length))
        self._resume_rhythm = self._rhythm_on or s.pattern in PATTERNS
        self._state = COUNT_IN
        self._due = _Due(start, "record")

    def _record_free(self, moment: int) -> None:
        self._quiet_take = True
        self._after_close = PLAYING
        self._resume_rhythm = self._rhythm_on
        onset = self._onset(moment - int(ONSET_SECONDS * self.sample_rate), moment)
        if onset is not None:  # a nota veio um pouco antes do pé
            moment = onset - int(0.003 * self.sample_rate)
        self._start_base(moment, 0)
        self._grid, self._grid_bar = (float(moment), self._beat_len), self.settings.beats_per_bar
        self._state = RECORDING
        self._due = _Due(moment + self._max_length, "close")

    @property
    def _max_length(self) -> int:
        return int(MAX_SECONDS * self.sample_rate)

    def _start_base(self, start: int, length: int) -> None:
        lead = int(SEAM_SECONDS * self.sample_rate)
        # np.zeros só ocupa memória de verdade conforme a gravação avança
        buffer = np.zeros((self.channels, lead + (length or self._max_length)), np.float32)
        take = _Take(start, start + length if length else None, start - lead, buffer, lead)
        self._takes.append(take)
        self._recording = take

    def _cancel_base(self) -> None:
        if self._state not in (COUNT_IN, RECORDING):
            return
        self._takes = [t for t in self._takes if t is not self._recording]
        self._recording = None
        self._due = None
        self._resume_rhythm = False
        self._state = STOPPED

    def _close(self, moment: int, then: str) -> None:
        """Fecha a base. No modo guiado, no compasso mais próximo; no livre, na pisada."""
        take = self._recording
        self._after_close = then
        self._closed_alone = None
        shortest = int(MIN_SECONDS * self.sample_rate)
        if self._quiet_take:
            end = min(self._free_end(take, moment), take.start + self._max_length)
            if end - take.start < shortest:
                self._cancel_base()
                self.notices.append("Gravação curta demais")
                return
            take.end = end
            self._finish_base(on_the_dot=end == moment)
            return
        origin, beat = self._grid
        bar = beat * self._grid_bar
        bars = math.floor((moment - origin) / bar)
        if moment - origin - bars * bar > min(LATE_SECONDS * self.sample_rate, beat):
            bars += 1
        bars = max(1, bars)
        end = take.start + round(bars * bar)
        if take.end is None or end < take.end:
            take.end = min(end, take.start + take.buffer.shape[1] - take.lead)
        self._due = _Due(take.end, "close")  # se já passou, vale neste bloco

    def _free_end(self, take: _Take, moment: int) -> int:
        """Se a primeira nota do loop já foi repetida, a emenda fica nela, e não no pé."""
        window = int(ONSET_SECONDS * self.sample_rate)
        head = take.buffer[:, : take.lead + window]
        first = find_onset(np.max(np.abs(head), axis=0), self.sample_rate, last=False)
        again = self._onset(moment - int(0.1 * self.sample_rate), moment)
        if first is None or again is None:
            return moment
        return again - (first - take.lead)

    def _onset(self, start: int, end: int) -> int | None:
        """Começo da última nota tocada entre ``start`` e ``end``, se ainda no histórico."""
        available = self._heard_until - self._round_trip
        start = max(start, available - self._history.shape[1])
        # um pouco mais de áudio, para reconhecer uma nota bem no fim do trecho
        end = min(end + int(0.01 * self.sample_rate), available)
        if end - start < int(0.02 * self.sample_rate):
            return None
        found = find_onset(np.max(np.abs(self._from_history(start, end)), axis=0),
                           self.sample_rate)
        return None if found is None else start + found

    def _finish_base(self, on_the_dot: bool = False) -> None:
        """A gravação chegou ao fim: vira o loop do banco e, em geral, começa a tocar."""
        take = self._recording
        self._recording = None
        self._due = None
        length = take.end - take.start
        view = take.buffer[:, take.lead: take.lead + length]
        if self._quiet_take:
            per_bar = self.settings.beats_per_bar
            bars = guess_bars(length / self.sample_rate, per_bar, self.settings.bpm)
        else:
            per_bar = self._grid_bar
            bars = max(1, round(length / (self._grid[1] * per_bar)))
        loop = Loop(length, bars * per_bar, per_bar, [view], self.sample_rate)
        bank = self._banks[self._bank]
        bank.loop, bank.trash = loop, None
        if self._quiet_take:
            self.settings.bpm = min(MAX_BPM, max(MIN_BPM, loop.bpm))
        if self._after_close == STOPPED:
            self._state = STOPPED
            self._rhythm_on = False
            return
        # Pisada no tempo certo, no modo livre: toca desde a primeira amostra, sem comer
        # o ataque. Nos outros casos, entra no ponto em que o loop já deveria estar.
        self._play(self._now if on_the_dot else take.end)

    # ------------------------------------------------------- Tocar
    def _play(self, origin: int) -> None:
        loop = self.current
        self._release_voices()
        # do começo, o ataque fica inteiro; no meio, entra suave
        self._voices.append(_Voice(loop, origin, 1.0 if origin == self._now else 0.0))
        self._origin = origin
        self._grid, self._grid_bar = (float(origin), loop.beat_len), loop.beats_per_bar
        self._rhythm_on = self._rhythm_on or self._resume_rhythm
        self._resume_rhythm = False
        self._state = PLAYING

    def _release_voices(self) -> None:
        for voice in self._voices:
            voice.target = 0.0

    def _stop_playing(self) -> None:
        if self._state == OVERDUB:
            self._end_overdub(self._now)
        self._release_voices()
        self._due = None
        self._resume_rhythm, self._rhythm_on = self._rhythm_on, False
        self._state = STOPPED

    def _boundary(self, unit: str) -> int:
        """Próximo fim de compasso ou de loop."""
        loop = self.current
        size = loop.length if unit == LOOP else loop.beat_len * loop.beats_per_bar
        count = math.floor((self._now - self._origin) / size) + 1
        return self._origin + round(count * size)

    def _go_to_bank(self, index: int) -> None:
        if self._state in (COUNT_IN, RECORDING, CALIBRATING):
            self.notices.append("Termine a gravação antes de trocar de banco")
        elif self._state == STOPPED:
            self._enter_bank(index)
            self._regrid()
        elif index == self._bank:
            if self._due is not None and self._due.kind == "bank":
                self._due = None  # desistiu da troca
        else:
            at = (self._due.at if self._due and self._due.kind == "bank"
                  else self._boundary(self.settings.switch_at))
            self._due = _Due(at, "bank", index)

    def _enter_bank(self, index: int) -> None:
        old = self.current
        self._bank = index
        if old is not None and self.current is None:  # a próxima parte segue o andamento
            self.settings.bpm = min(MAX_BPM, max(MIN_BPM, old.bpm))
            self.settings.beats_per_bar = old.beats_per_bar

    def _regrid(self) -> None:
        """O andamento mudou com o ritmo tocando: continua da mesma batida."""
        origin, old = self._grid
        beat = (self._now - origin) / old
        self._grid = (self._now - beat * self._beat_len, self._beat_len)
        self._grid_bar = self._beats_per_bar

    # ------------------------------------------------------- Overdub
    def _ask_overdub(self, moment: int) -> None:
        """Começa a gravar por cima na hora, ou no início do compasso (ou do loop)."""
        unit, loop = self.settings.overdub_at, self.current
        if unit == NOW or self._due is not None:  # com uma troca de banco marcada, não espera
            self._start_overdub(moment)
            return
        size = loop.length if unit == LOOP else loop.beat_len * loop.beats_per_bar
        passed = math.floor((moment - self._origin) / size)
        late = moment - self._origin - passed * size
        if late > min(LATE_SECONDS * self.sample_rate, loop.beat_len):
            passed += 1
        start = (self._origin + round(passed * size)
                 - int(EARLY_SECONDS * self.sample_rate))
        if start <= self._now:
            self._start_overdub(start)  # o começo vem do histórico
        else:
            self._due = _Due(start, "overdub")

    def _start_overdub(self, moment: int) -> None:
        loop = self.current
        layer = np.zeros((self.channels, loop.length), np.float32)
        take = _Take(moment, None, moment, layer, loop=loop, origin=self._origin)
        loop.layers.append(layer)
        self._takes.append(take)
        self._recording = take
        self._state = OVERDUB

    def _end_overdub(self, moment: int) -> None:
        take = self._recording
        # se o pé demorou a ser reconhecido, parte já foi copiada: termina dali
        take.end = max(moment, take.written) + int(PUNCH_SECONDS * self.sample_rate)
        self._recording = None
        self._state = PLAYING

    def _drop_takes(self, loop: Loop) -> None:
        self._takes = [t for t in self._takes if t.loop is not loop]
        if self._recording is not None and self._recording.loop is loop:
            self._recording = None

    def compact(self) -> None:
        """Funde as camadas mais antigas. Chamado pela interface, de tempos em tempos.

        A soma é feita aqui, fora da thread de áudio; ela só troca as duas pela pronta.
        """
        for bank in self._banks:
            loop = bank.loop
            if loop is not None and len(loop.layers) > MAX_LAYERS:
                pair = loop.layers[:2]
                self.post("merge", loop, pair, _fit(pair[0], self.channels)
                          + _fit(pair[1], self.channels))

    def _do_merge(self, at: float, loop: Loop, pair: list, merged: np.ndarray) -> None:  # noqa: ARG002
        busy = any(t.buffer is layer or t.buffer is layer.base
                   for t in self._takes for layer in pair)
        if (not busy and len(loop.layers) > MAX_LAYERS
                and loop.layers[0] is pair[0] and loop.layers[1] is pair[1]):
            loop.layers[:2] = [merged]

    # ------------------------------------------------------- Áudio
    def process(self, live: np.ndarray) -> np.ndarray:
        """Recebe (canais, amostras) já com efeitos e devolve com o loop e o ritmo somados."""
        frames = live.shape[-1]
        self._wall = self.clock()
        self._remember(live)
        while self._commands:
            self._run(self._commands.popleft())
        out = np.array(live, dtype=np.float32)
        done = 0
        while done < frames:
            if self._due is not None and self._due.at <= self._now:
                self._happen(self._due)
                continue
            count = frames - done
            if self._due is not None:
                count = min(count, self._due.at - self._now)
            self._render(out[:, done: done + count])
            self._now += count
            done += count
        self._write_takes()
        return out

    def _happen(self, due: _Due) -> None:
        self._due = None
        if due.kind == "record":
            take = self._recording
            self._state = RECORDING
            self._counting = False
            self._due = _Due(take.end or take.start + self._max_length, "close")
            self._closed_alone = self._due.at
            self._after_close = PLAYING
        elif due.kind == "close":
            self._recording.end = self._recording.end or due.at
            self._finish_base()
        elif due.kind == "stop":
            self._stop_playing()
        elif due.kind == "overdub":
            self._start_overdub(due.at)
        elif due.kind == "bank":
            if self._state == OVERDUB:
                self._end_overdub(self._now)
            self._release_voices()
            self._enter_bank(due.bank)
            if self.current is not None:
                self._play(self._now)
            else:  # banco vazio: o ritmo, se ligado, continua, pronto para gravar
                self._state = STOPPED

    def _render(self, out: np.ndarray) -> None:
        frames = out.shape[-1]
        for voice in self._voices:
            loop = voice.loop
            x = np.zeros_like(out)
            _add_looped(x, loop, self._now - voice.origin)
            if voice.gain != voice.target:
                step = np.arange(1, frames + 1) / (FADE_SECONDS * self.sample_rate)
                if voice.target:
                    ramp = np.minimum(voice.gain + step * 3, 1.0)  # entra mais rápido que sai
                else:
                    ramp = np.maximum(voice.gain - step, 0.0)
                voice.gain = float(ramp[-1])
                x *= ramp.astype(np.float32)
            out += x * self.settings.loop_gain
        self._voices = [v for v in self._voices if v.gain or v.target]

        pattern = self._current_pattern()
        if pattern is not None:
            self._rhythm.trigger(pattern, self._now, frames, *self._grid)
        beats = self._rhythm.render(frames)
        if beats is not None:
            gain = self.settings.rhythm_gain
            out += beats * (max(gain, 0.7) if self._state == CALIBRATING else gain)

    def _current_pattern(self):
        if self._state == CALIBRATING or (self._state == COUNT_IN and self._counting):
            return metronome(self._grid_bar)
        if self._state == RECORDING:
            sounding = not self._quiet_take
        else:
            sounding = self._rhythm_on
        return pattern_for(self.settings.pattern, self._grid_bar) if sounding else None

    # --- Histórico e gravações ---------------------------------------------------
    def _remember(self, live: np.ndarray) -> None:
        x = _fit(live, self.channels)
        size = self._history.shape[1]
        start = self._now % size
        first = min(x.shape[1], size - start)
        self._history[:, start: start + first] = x[:, :first]
        self._history[:, : x.shape[1] - first] = x[:, first:]
        self._heard_until = self._now + x.shape[1]
        cal = self._calibration
        if cal is not None and not cal.done:
            offset = self._now - cal.start
            count = min(x.shape[1], cal.buffer.size - offset)
            cal.buffer[offset: offset + count] = np.max(np.abs(x[:, :count]), axis=0)
            if offset + count >= cal.buffer.size:
                self._end_calibration()

    def _from_history(self, start: int, end: int) -> np.ndarray:
        """O que foi tocado entre ``start`` e ``end``, já descontada a latência."""
        delay = self._round_trip
        index = np.arange(start + delay, end + delay) % self._history.shape[1]
        return self._history[:, index]

    def _write_takes(self) -> None:
        if not self._takes:
            return
        available = self._heard_until - self._round_trip
        for take in self._takes:
            end = available if take.end is None else min(available, take.end)
            if take.loop is None:  # nunca passa do buffer, mesmo no tamanho máximo
                end = min(end, take.start - take.lead + take.buffer.shape[1])
            if end > take.written:
                chunk = self._from_history(take.written, end)
                if take.loop is None:
                    at = take.written - take.start + take.lead
                    take.buffer[:, at: at + chunk.shape[1]] = chunk
                else:
                    self._add_to_layer(take, chunk)
                take.written = end
        self._finish_takes(available)

    def _finish_takes(self, available: int | None = None) -> None:
        """Encerra as gravações completas (sem ``available``: todas, o áudio parou)."""
        active = []
        for take in self._takes:
            if available is not None and (take.end is None or available < take.end):
                active.append(take)
            elif take.loop is None and take.end is not None:
                _blend_seam(take)
        self._takes = active
        if available is None:
            self._recording = None

    def _add_to_layer(self, take: _Take, chunk: np.ndarray) -> None:
        fade = int(PUNCH_SECONDS * self.sample_rate)
        when = np.arange(take.written, take.written + chunk.shape[1])
        envelope = np.clip((when - take.start) / fade, 0, 1)
        if take.end is not None:
            envelope = np.minimum(envelope, np.clip((take.end - when) / fade, 0, 1))
        chunk = chunk * envelope.astype(np.float32)
        length = take.loop.length
        position = (take.written - take.origin) % length
        while chunk.shape[1]:
            count = min(chunk.shape[1], length - position)
            take.buffer[:, position: position + count] += chunk[:, :count]
            chunk, position = chunk[:, count:], 0

    # ------------------------------------------------------- Calibração
    def _end_calibration(self) -> None:
        if self._state == CALIBRATING:
            self._state = STOPPED
        if self._calibration is not None:
            self._calibration.done = True

    def calibration_result(self) -> tuple[bool, float | None]:
        """``(terminou, latência total em segundos)``. Fora da thread de áudio."""
        cal = self._calibration
        if cal is None or not cal.done:
            return False, None
        clicks = [c - cal.start for c in cal.clicks]
        return True, measure_latency(cal.buffer, clicks, self.sample_rate)

    # ------------------------------------------------------- Interface
    def view(self) -> LooperView:
        state, due, loop, take = self._state, self._due, self.current, self._recording
        now, (origin, beat_len), per_bar = self._now, self._grid, max(1, self._grid_bar)
        beats = max(0, math.floor((now - origin) / beat_len))
        position = seconds = 0.0
        bars = countdown = 0
        if state in (PLAYING, OVERDUB) and loop is not None:
            inside = (now - self._origin) % loop.length
            position, seconds = inside / loop.length, inside / self.sample_rate
            beats = int(inside / loop.beat_len)
            bars = loop.beats // loop.beats_per_bar
        elif state == RECORDING and take is not None:
            seconds = max(0, now - take.start) / self.sample_rate
            if take.end is not None:
                position = min(1.0, max(0, now - take.start) / (take.end - take.start))
                bars = round((take.end - take.start) / (beat_len * per_bar))
        elif state == COUNT_IN and due is not None:
            countdown = max(1, math.ceil((due.at - now) / beat_len))
        elif loop is not None:
            bars = loop.beats // loop.beats_per_bar
        return LooperView(
            state=state,
            bank=self._bank,
            banks=tuple(BankView(b.loop is not None, len(b.loop.layers) if b.loop else 0,
                                 b.loop.length / self.sample_rate if b.loop else 0.0)
                        for b in self._banks),
            pending=due.kind if due is not None else "",
            next_bank=due.bank if due is not None and due.kind == "bank" else -1,
            position=position,
            bar=beats // per_bar + 1,
            bars=bars,
            beat=beats % per_bar + 1,
            beats_per_bar=self._beats_per_bar,
            countdown=countdown,
            seconds=seconds,
            bpm=loop.bpm if loop else self.settings.bpm,
            tempo_locked=loop is not None,
            rhythm_on=self._rhythm_on,
            can_undo=(state in (COUNT_IN, RECORDING)
                      or (due is not None and due.kind == "overdub")
                      or (loop is not None and len(loop.layers) > 1)
                      or (loop is None and self._banks[self._bank].trash is not None)),
        )

    @property
    def has_loops(self) -> bool:
        return any(bank.loop is not None for bank in self._banks)

    def export_wav(self, path: str | Path) -> None:
        """Grava o loop do banco atual, com todas as camadas, em WAV de 24 bits."""
        from pedalboard.io import AudioFile

        loop = self.current
        if loop is None:
            raise ValueError("Este banco está vazio")
        audio = loop.mixdown()
        peak = float(np.max(np.abs(audio)))
        if peak > 1.0:
            audio /= peak
        with AudioFile(str(path), "w", samplerate=loop.sample_rate,
                       num_channels=audio.shape[0], bit_depth=24) as f:
            f.write(audio)


# --- Funções de apoio ------------------------------------------------------------
def _fit(x: np.ndarray, channels: int) -> np.ndarray:
    """Adapta o número de canais."""
    if x.shape[0] == channels:
        return x
    if channels == 1:
        return x.mean(axis=0, keepdims=True)
    return np.repeat(x[:1], channels, axis=0) if x.shape[0] == 1 else x[:channels]


def _add_looped(out: np.ndarray, loop: Loop, offset: int) -> None:
    """Soma em ``out`` todas as camadas, a partir de ``offset`` e dando a volta no fim."""
    frames, done = out.shape[-1], 0
    layers = tuple(loop.layers)
    while done < frames:
        position = (offset + done) % loop.length
        count = min(frames - done, loop.length - position)
        for layer in layers:
            out[:, done: done + count] += _fit(layer[:, position: position + count], out.shape[0])
        done += count


def _blend_seam(take: _Take) -> None:
    """Funde o fim do loop com o que soava logo antes do começo.

    Assim a última amostra emenda na primeira, e o ataque da primeira nota fica intacto.
    """
    end = take.lead + take.end - take.start
    ramp = np.linspace(0, 1, take.lead, dtype=np.float32)
    tail = take.buffer[:, end - take.lead: end]
    tail[:] = tail * (1 - ramp) + take.buffer[:, : take.lead] * ramp


def _resample(loop: Loop | None, sample_rate: float) -> Loop | None:
    if loop is None:
        return None
    length = round(loop.length * sample_rate / loop.sample_rate)
    source = np.arange(loop.length)
    target = np.arange(length) * loop.length / length
    layers = [np.stack([np.interp(target, source, channel, period=loop.length)
                        for channel in layer]).astype(np.float32) for layer in loop.layers]
    return Loop(length, loop.beats, loop.beats_per_bar, layers, sample_rate)


def guess_bars(seconds: float, beats_per_bar: int, bpm: float) -> int:
    """Quantos compassos cabem no loop: 1, 2, 4, 8..., com o andamento mais perto de ``bpm``."""
    return min((2 ** n for n in range(9)),
               key=lambda bars: abs(math.log(60.0 * bars * beats_per_bar / seconds / bpm)))


def find_onset(level: np.ndarray, sample_rate: float, last: bool = True) -> int | None:
    """Começo da última (ou primeira) nota em ``level``, o módulo do sinal.

    Uma nota é um salto sobre o que soava logo antes.
    """
    hop = max(1, int(0.002 * sample_rate))
    count = level.size // hop
    if count < 8:
        return None
    blocks = level[: count * hop].reshape(count, hop).max(axis=1)
    before = 5  # 10 ms
    found = None
    quiet_since = 0
    for i in range(before, count):
        floor = float(blocks[i - before: i].max())
        threshold = max(0.01, 3.0 * floor)
        if blocks[i] > threshold and i >= quiet_since:
            found = i * hop + int(np.argmax(level[i * hop: (i + 1) * hop] > threshold))
            if not last:
                break
            quiet_since = i + 10
    return found


def measure_latency(level: np.ndarray, clicks: list[int], sample_rate: float) -> float | None:
    """Atraso entre os cliques e as notas tocadas com eles. ``None`` se não deu para medir."""
    early, late = int(0.08 * sample_rate), int(0.38 * sample_rate)
    peak = float(level.max()) if level.size else 0.0
    if peak < 0.01:
        return None
    delays = []
    for click in clicks:
        window = level[max(0, click - early): click + late]
        loud = np.flatnonzero(window > 0.25 * peak)
        if loud.size and loud[0] > 0:
            delays.append((loud[0] - min(early, click)) / sample_rate)
    if len(delays) < 5:
        return None
    middle = float(np.median(delays))
    if float(np.median(np.abs(np.array(delays) - middle))) > 0.025:
        return None  # irregular demais
    return max(0.0, middle)


__all__ = [
    "BANKS", "BAR", "CALIBRATING", "COUNT_IN", "FREE", "GUIDED", "LOOP", "NOW", "OVERDUB",
    "PLAYING", "RECORDING", "STOPPED", "Looper", "LooperSettings", "LooperView",
    "find_onset", "guess_bars", "measure_latency",
]
