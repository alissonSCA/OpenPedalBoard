"""O looper é testado como na vida real: um músico simulado que ouve e toca com atraso."""

import numpy as np
import pytest

from openpedalboard.audio import looper as lp
from openpedalboard.audio.looper import Looper
from openpedalboard.audio.rhythm import PATTERNS, RhythmPlayer, TapTempo, metronome

SR, BLOCK = 48000, 128
LAT_IN, LAT_OUT = 0.006, 0.010
RTL = round((LAT_IN + LAT_OUT) * SR)
BAR = SR * 2  # 4/4 a 120 BPM


class Stage:
    """Relógio, placa de som e músico. Os instantes são os que o músico *ouve*, em amostras."""

    def __init__(self, song=None, channels=1, **settings):
        self.block = 0
        self.looper = Looper(SR, clock=self.time)
        self.looper.prepare(SR, channels)
        self.looper.set_latency(LAT_IN, LAT_OUT)
        self.looper.live = True
        self.looper.settings.bpm = 120.0
        self.looper.settings.overdub_at = lp.NOW
        for key, value in settings.items():
            assert hasattr(self.looper.settings, key)
            setattr(self.looper.settings, key, value)
        self.song = np.zeros(SR * 40, np.float32) if song is None else song
        self.channels = channels
        self.out = []      # o que sai para as caixas
        self.steps = []

    def time(self):
        return self.block * BLOCK / SR

    def press(self, heard, command="record", *args, late=0.0):
        """Pisa quando ouve a amostra ``heard``; o app só fica sabendo ``late`` s depois."""
        at = heard / SR + LAT_OUT
        self.steps.append((at + late, command, args, at))
        self.steps.sort(key=lambda s: s[0])

    def run(self, until):
        while self.block * BLOCK < until:
            while self.steps and self.steps[0][0] <= self.time():
                _, command, args, at = self.steps.pop(0)
                self.looper.post(command, *args, at=at)
            start = self.block * BLOCK - RTL
            index = np.arange(start, start + BLOCK)
            live = np.where(index >= 0, self.song[np.maximum(index, 0)], 0).astype(np.float32)
            live = np.repeat(live[None], self.channels, axis=0)
            self.out.append(self.looper.process(live) - live)
            self.block += 1
        return np.concatenate(self.out, axis=1)[0]

    @property
    def state(self):
        return self.looper.view().state


def tone(freq=200.0, seconds=40, level=0.3):
    return (level * np.sin(2 * np.pi * freq * np.arange(SR * seconds) / SR)).astype(np.float32)


def notes(times, seconds=40, freq=220.0, decay=0.15):
    """Notas pinçadas que começam nas amostras ``times``."""
    song = np.zeros(SR * seconds, np.float32)
    t = np.arange(int(0.4 * SR)) / SR
    pluck = 0.5 * np.cos(2 * np.pi * freq * t) * np.exp(-t / decay)
    for start in times:
        song[start: start + pluck.size] += pluck
    return song


# --- Modo guiado -----------------------------------------------------------------
def test_guided_loop_counts_in_closes_alone_and_compensates_latency():
    rng = np.random.default_rng(1)
    song = rng.normal(0, 0.1, SR * 40).astype(np.float32)
    stage = Stage(song, bars=2, count_in=1, rhythm_gain=0.0)
    stage.press(1000)
    stage.run(SR)
    assert stage.state == lp.COUNT_IN and stage.looper.view().countdown in (2, 3)
    stage.run(BAR * 2)
    assert stage.state == lp.RECORDING and stage.looper.view().bars == 2
    out = stage.run(BAR * 6)
    assert stage.state == lp.PLAYING
    loop = stage.looper.current
    assert loop.length == 2 * BAR and loop.beats == 8
    start = stage.looper._origin - loop.length
    # o loop repete exatamente o que o músico tocou enquanto ouvia aquele compasso
    middle = slice(1000, loop.length - 1000)
    np.testing.assert_allclose(out[start + loop.length:][middle], song[start:][middle], atol=1e-6)


def test_count_in_clicks_then_drums():
    stage = Stage(bars=1, count_in=1, rhythm_gain=1.0, pattern="rock")
    stage.press(0)
    out = stage.run(BAR * 5)
    start = stage.looper._origin - BAR
    for beat in range(-4, 0):
        at = int(start + beat * SR / 2)
        assert abs(out[at: at + 200]).max() > 0.3
        assert abs(out[at + SR // 4: at + SR // 4 + 200]).max() < 1e-3  # só clique
    assert stage.looper.view().rhythm_on  # a bateria continua com o loop
    stage.press(BAR * 5, "stop")
    out = stage.run(BAR * 7)
    assert not out[BAR * 6:].any()


def test_metronome_only_sounds_while_recording():
    stage = Stage(bars=1)
    stage.press(0)
    out = stage.run(BAR * 5)
    assert abs(out[stage.looper._origin + SR // 10:]).max() == 0


@pytest.mark.parametrize("offset, bars", [(0.25, 2), (-0.6, 2), (0.45, 3)])
def test_guided_close_by_foot_snaps_to_the_bar(offset, bars):
    stage = Stage(tone(), bars=0, count_in=0)
    stage.press(1000)
    stage.run(SR)
    stage.press(1000 + 2 * BAR + int(offset * SR))
    stage.run(BAR * 5)
    assert stage.state == lp.PLAYING
    assert stage.looper.current.length == bars * BAR


def test_recording_waits_for_the_bar_when_rhythm_is_playing():
    stage = Stage(tone(), bars=1)
    stage.press(0, "rhythm")
    stage.run(SR // 2)
    origin = stage.looper._grid[0]
    stage.press(int(origin) + BAR + SR // 5)  # 0,2 s atrasada: vale o compasso que passou
    stage.run(BAR + SR)
    assert stage.state == lp.RECORDING
    assert stage.looper._recording.start == origin + BAR
    stage.press(BAR + SR, "undo")
    stage.run(BAR * 2)
    assert stage.state == lp.STOPPED and stage.looper.view().rhythm_on
    stage.press(int(origin) + BAR * 2 + SR)  # no meio: espera o próximo
    stage.run(BAR * 2 + SR + SR // 2)
    assert stage.state == lp.COUNT_IN
    assert stage.looper._recording.start == origin + BAR * 3


# --- Modo livre -----------------------------------------------------------------------
def test_free_loop_fixes_late_presses():
    period = int(1.93 * SR)
    first = SR
    song = notes([first + i * period // 4 for i in range(5)])
    stage = Stage(song, mode=lp.FREE)
    stage.press(first + int(0.06 * SR))           # 60 ms depois da primeira nota
    stage.press(first + period + int(0.05 * SR))  # 50 ms depois de repeti-la
    stage.run(first + 3 * period)
    loop = stage.looper.current
    assert abs(loop.length - period) <= 0.002 * SR
    assert loop.beats == 4 and stage.looper.settings.bpm == pytest.approx(4 * 60 / 1.93, abs=0.2)
    base = loop.layers[0][0]
    assert abs(base[: int(0.008 * SR)]).max() > 0.45  # o ataque está lá
    out = stage.run(first + 6 * period)
    expected = np.zeros_like(out)
    for i in range(8, 20):
        at = first + i * period // 4
        expected[at: at + 100] = 1
    onsets = [i for i in range(first + 2 * period, first + 5 * period)
              if abs(out[i]) > 0.4 and abs(out[i - 400: i]).max() < 0.3]
    drift = [min(abs(i - first - k * period / 4) for k in range(24)) for i in onsets]
    assert len(onsets) >= 11 and max(drift) < 0.003 * SR


def test_free_loop_without_notes_uses_the_press():
    stage = Stage(tone(), mode=lp.FREE)
    stage.press(SR)
    stage.press(SR * 3 + 777, late=0.2)  # o app soube 0,2 s depois
    stage.run(SR * 4)
    assert abs(stage.looper.current.length - 2 * SR - 777) <= 2


def test_free_loop_too_short_is_discarded():
    stage = Stage(mode=lp.FREE)
    stage.press(SR)
    stage.press(SR + SR // 10)
    stage.run(SR * 2)
    assert stage.state == lp.STOPPED and stage.looper.current is None


def test_maximum_length(monkeypatch):
    monkeypatch.setattr(lp, "MAX_SECONDS", 1)
    for mode in (lp.FREE, lp.GUIDED):
        stage = Stage(tone(), mode=mode, bars=0, count_in=0)
        stage.press(SR)
        stage.run(SR * 4)
        assert stage.state == lp.PLAYING and stage.looper.current.length == SR


@pytest.mark.parametrize("mode", [lp.FREE, lp.GUIDED])
def test_seam_does_not_click(mode):
    song = tone(freq=203.7)  # não cabe um número inteiro de ciclos no loop
    stage = Stage(song, mode=mode, bars=1, count_in=0, rhythm_gain=0)
    stage.press(SR)
    if mode == lp.FREE:
        stage.press(SR + BAR)
    out = stage.run(BAR * 6)
    steady = out[stage.looper._origin + SR // 10:]
    biggest_step = abs(np.diff(song)).max()
    assert abs(steady).max() > 0.2
    assert abs(np.diff(steady)).max() < 1.6 * biggest_step


# --- Overdub, desfazer, parar ------------------------------------------------------------
def looping(song=None, **settings):
    """Um palco com um loop (de 1 compasso, se não disserem), tocando."""
    settings = {"bars": 1, "count_in": 0, "rhythm_gain": 0.0, **settings}
    stage = Stage(song, **settings)
    stage.press(1000)
    stage.run(1000 + settings["bars"] * BAR + SR // 2)
    assert stage.state == lp.PLAYING
    return stage


def test_overdub_lands_where_it_was_played_and_undo_removes_it():
    hit = 1000 + 2 * BAR + 30000
    stage = looping(notes([hit]))
    origin = stage.looper._origin
    stage.press(1000 + 2 * BAR)
    stage.press(1000 + 3 * BAR)
    stage.run(4 * BAR)
    loop = stage.looper.current
    assert len(loop.layers) == 2 and not stage.looper._takes
    assert np.argmax(abs(loop.layers[1][0]) > 0.4) == (hit - origin) % BAR
    out = stage.run(6 * BAR)
    again = hit + 2 * BAR
    np.testing.assert_allclose(out[again: again + 5000], stage.song[hit: hit + 5000], atol=1e-6)
    stage.press(6 * BAR, "undo")
    out = stage.run(9 * BAR)
    assert len(loop.layers) == 1 and not out[6 * BAR + 2000:].any()
    stage.press(9 * BAR, "undo")  # a base não sai com o desfazer
    stage.run(10 * BAR)
    assert len(loop.layers) == 1 and stage.looper.notices


@pytest.mark.parametrize("unit, offset, bar", [
    (lp.BAR, 0.8, 1),    # no meio do compasso: espera o próximo
    (lp.BAR, -0.2, 0),   # pouco antes do tempo
    (lp.BAR, 0.2, 0),    # pouco depois: vale o compasso que passou
    (lp.LOOP, 0.8, 2),
])
def test_overdub_starts_with_the_bar(unit, offset, bar):
    stage = looping(tone(level=0.1), bars=2, overdub_at=unit)
    origin = stage.looper._origin + 4 * BAR
    stage.press(origin + int(offset * SR))
    stage.run(origin + int(offset * SR) + 2000)
    if offset != 0.2:
        assert stage.state == lp.PLAYING and stage.looper.view().pending == "overdub"
    stage.run(origin + bar * BAR + BAR // 2)
    assert stage.state == lp.OVERDUB
    early = int(lp.EARLY_SECONDS * SR)
    assert stage.looper._recording.start == origin + bar * BAR - early
    stage.press(origin + bar * BAR + BAR * 3 // 4)
    stage.run(origin + bar * BAR + BAR)
    layer = stage.looper.current.layers[1][0]
    at = bar % 2 * BAR
    np.testing.assert_allclose(layer[at: at + 5000],
                               stage.song[origin + bar * BAR:][:5000], atol=1e-6)


@pytest.mark.parametrize("offset", [-0.2, 0.0, 0.2])
def test_press_to_close_a_loop_that_closes_alone(offset):
    """Quem pisa por hábito no fim do loop não começa a gravar por cima sem querer."""
    stage = Stage(tone(), bars=2, count_in=0, overdub_at=lp.BAR)
    stage.press(1000)
    stage.press(1000 + 2 * BAR + int(offset * SR))
    stage.run(4 * BAR)
    loop = stage.looper.current
    assert loop.beats == 8 and len(loop.layers) == 1 and stage.state == lp.PLAYING
    stage.press(1000 + 4 * BAR + SR // 10)  # daí em diante, A grava por cima
    stage.run(5 * BAR)
    assert stage.state == lp.OVERDUB


def test_waiting_overdub_can_be_cancelled():
    for command in ("record", "undo"):
        stage = looping(tone(), overdub_at=lp.BAR)
        start = stage.looper._origin + 2 * BAR + SR
        stage.press(start)
        stage.press(start + SR // 4, command)
        stage.run(start + 2 * BAR)
        assert stage.state == lp.PLAYING and len(stage.looper.current.layers) == 1


@pytest.mark.parametrize("per_bar", range(2, 8))
def test_bars_are_whole_bars_in_every_meter(per_bar):
    stage = Stage(bars=2, count_in=0, beats_per_bar=per_bar)
    stage.press(1000)
    stage.run(1000 + per_bar * SR + SR)
    loop = stage.looper.current
    assert loop.beats == 2 * per_bar and loop.length == 2 * per_bar * SR // 2


def test_long_overdub_stacks_in_one_layer():
    stage = looping(tone(freq=200, level=0.1))
    stage.press(1000 + 2 * BAR)
    stage.press(1000 + 5 * BAR)
    stage.run(6 * BAR)
    loop = stage.looper.current
    assert len(loop.layers) == 2
    assert abs(loop.layers[1][0][SR // 2: SR]).max() == pytest.approx(0.3, abs=0.02)


def test_many_layers_are_merged_without_changing_the_sound():
    stage = looping()
    loop = stage.looper.current
    rng = np.random.default_rng(0)
    loop.layers += [rng.normal(0, 0.01, (1, loop.length)).astype(np.float32) for _ in range(20)]
    before = loop.mixdown()
    for i in range(10):
        stage.looper.compact()
        stage.run(3 * BAR + i * 1000)
    assert len(loop.layers) == lp.MAX_LAYERS
    np.testing.assert_allclose(loop.mixdown(), before, atol=1e-6)


def test_undo_while_overdubbing_goes_back_to_playing():
    stage = looping(tone())
    stage.press(2 * BAR)
    stage.run(2 * BAR + SR)
    assert stage.state == lp.OVERDUB
    stage.looper.post("undo")
    stage.run(3 * BAR)
    assert stage.state == lp.PLAYING and len(stage.looper.current.layers) == 1


@pytest.mark.parametrize("stop_at, end", [(lp.NOW, None), (lp.BAR, 1), (lp.LOOP, 2)])
def test_stop_modes(stop_at, end):
    stage = looping(tone(), bars=2, stop_at=stop_at)
    stage.run(1000 + 2 * BAR + SR)
    origin, at = stage.looper._origin, 1000 + 4 * BAR + SR // 2
    stage.press(at, "stop")
    out = stage.run(9 * BAR)
    assert stage.state == lp.STOPPED
    last = np.flatnonzero(out)[-1]
    wanted = at if end is None else origin + (2 + end) * BAR
    assert 0 <= last - wanted < 0.035 * SR
    stage.press(9 * BAR + 500)  # toca de novo, do começo
    stage.run(10 * BAR)
    assert stage.state == lp.PLAYING


def test_stop_while_recording_keeps_the_loop():
    stage = Stage(tone(), bars=4, count_in=0)
    stage.press(1000)
    stage.press(1000 + BAR + SR // 10, "stop")
    stage.run(3 * BAR)
    assert stage.state == lp.STOPPED and stage.looper.current.length == BAR


def test_clear_and_recover():
    stage = looping(tone())
    loop = stage.looper.current
    stage.press(2 * BAR, "clear")
    out = stage.run(4 * BAR)
    assert stage.state == lp.STOPPED and stage.looper.current is None
    assert not out[3 * BAR:].any()
    stage.press(4 * BAR, "undo")
    stage.run(5 * BAR)
    assert stage.looper.current is loop


# --- Bancos ----------------------------------------------------------------------------
def test_banks_switch_at_the_end_of_the_bar():
    stage = looping(tone(), bars=2)
    first = stage.looper.current
    origin = stage.looper._origin
    stage.press(origin + SR * 3 // 4, "tap_or_next")  # único loop: vai para o próximo vazio
    stage.run(origin + SR)
    view = stage.looper.view()
    assert view.pending == "bank" and view.next_bank == 1 and view.bank == 0
    out = stage.run(origin + 2 * BAR)
    assert stage.looper.view().bank == 1 and stage.state == lp.STOPPED
    assert not out[origin + BAR + SR // 10:].any()

    stage.press(origin + 2 * BAR + 100)  # grava o segundo, no mesmo andamento
    stage.run(origin + 5 * BAR)
    second = stage.looper.current
    assert second is not first and second.length == first.length
    stage.looper.post("tap_or_next")  # agora alterna entre os dois gravados
    stage.run(origin + 7 * BAR)
    assert stage.looper.view().bank == 0 and stage.state == lp.PLAYING
    stage.looper.post("bank", 2)
    stage.looper.post("bank", 0)  # voltou atrás
    stage.run(origin + 9 * BAR)
    assert stage.looper.view().bank == 0 and stage.state == lp.PLAYING


# --- Andamento ------------------------------------------------------------------------------
def test_tap_tempo():
    tap = TapTempo()
    assert tap.tap(10.0) is None
    assert tap.tap(10.5) == pytest.approx(120)
    assert tap.tap(11.0) == pytest.approx(120)
    assert tap.tap(11.62) == pytest.approx(120)  # uma pisada fora do tempo
    assert tap.tap(20.0) is None                 # pausa: recomeça
    assert tap.tap(20.05) == 240                 # limites
    assert tap.tap(21.0) is not None


def test_tap_moves_the_rhythm_to_the_foot():
    stage = Stage(rhythm_gain=1.0)
    stage.press(0, "rhythm")
    taps = [SR + i * SR * 6 // 10 for i in range(4)]
    for at in taps:
        stage.press(at, "tap_or_next", late=0.15)
    out = stage.run(taps[-1] + 3 * SR)
    assert stage.looper.settings.bpm == pytest.approx(100, abs=0.1)
    clicks = [taps[-1] + i * SR * 6 // 10 for i in range(1, 4)]
    for at in clicks:
        assert abs(out[at - 100: at + 200]).max() > 0.3
        assert abs(out[at - 3000: at - 100]).max() < 1e-3


def test_tempo_is_locked_by_the_loop():
    stage = looping()
    stage.looper.post("stop")
    stage.run(2 * BAR)
    for i in range(3):
        stage.looper.post("tap", at=stage.time() + i * 0.8)
    stage.looper.post("bpm", 90.0)
    stage.run(3 * BAR)
    view = stage.looper.view()
    assert view.tempo_locked and view.bpm == pytest.approx(120) and stage.looper.notices


def test_rhythm_events_play_once_whatever_the_block():
    def play(block):
        player, out = RhythmPlayer(SR), []
        for start in range(0, SR * 5 - SR * 5 % block, block):
            player.trigger(PATTERNS["funk"], start, block, 0.0, SR * 60 / 97.3)
            x = player.render(block)
            out.append(np.zeros(block, np.float32) if x is None else x)
        return np.concatenate(out)

    a, b = play(64), play(1000)
    size = min(a.size, b.size)
    np.testing.assert_allclose(a[:size], b[:size], atol=1e-6)


def test_patterns_are_complete():
    kit = RhythmPlayer(44100).kit
    for pattern in [*PATTERNS.values(), metronome(3)]:
        assert pattern.beats % pattern.beats_per_bar == 0
        assert all(sound in kit and 0 <= beat < pattern.beats
                   for beat, sound, _ in pattern.events)
    assert all(np.isfinite(x).all() and 0.1 < abs(x).max() <= 1.2 for x in kit.values())


# --- Latência ---------------------------------------------------------------------------------
@pytest.mark.parametrize("extra", [0, 40])
def test_calibration_measures_what_the_driver_does_not_say(extra):
    stage = Stage()
    stage.looper.post("calibrate")
    stage.run(BLOCK)
    calibration = stage.looper._calibration
    rng = np.random.default_rng(3)
    wobble = rng.integers(-300, 300, len(calibration.clicks))
    stage.song = notes([c + int(extra * SR / 1000) + w for c, w
                        in zip(calibration.clicks, wobble, strict=True)], decay=0.03)
    stage.run(SR * 8)
    done, seconds = stage.looper.calibration_result()
    assert done and stage.state == lp.STOPPED
    assert seconds == pytest.approx(LAT_IN + LAT_OUT + extra / 1000, abs=0.004)


def test_calibration_without_playing_fails():
    stage = Stage()
    stage.looper.post("calibrate")
    stage.run(SR * 8)
    assert stage.looper.calibration_result() == (True, None)


# --- Áudio ligado/desligado e arquivos --------------------------------------------------------
def test_loops_survive_restarting_audio_at_another_rate(tmp_path):
    from pedalboard.io import AudioFile

    stage = looping(tone())
    stage.press(2 * BAR)
    stage.run(3 * BAR)
    looper = stage.looper
    looper.halt()
    assert looper.view().state == lp.STOPPED and looper.view().banks[0].layers == 2
    looper.post("record")  # áudio desligado: nada acontece
    assert looper.view().state == lp.STOPPED
    looper.prepare(44100, 2)
    assert looper.current.length == 44100 * 2 and looper.current.bpm == pytest.approx(120)
    looper.live = True
    looper.post("record")
    out = looper.process(np.zeros((2, 512), np.float32))
    assert out.shape == (2, 512) and out[0].any() and np.array_equal(out[0], out[1])
    looper.export_wav(tmp_path / "loop.wav")
    with AudioFile(str(tmp_path / "loop.wav")) as f:
        assert f.frames == looper.current.length and f.samplerate == 44100


def test_stereo():
    stage = Stage(tone(), channels=2, bars=1, count_in=0)
    stage.press(1000)
    stage.run(3 * BAR)
    assert stage.looper.current.layers[0].shape == (2, BAR)


def test_engine_keeps_the_loop_when_the_board_changes():
    from openpedalboard.audio.engine import AudioEngine
    from openpedalboard.core.chain import PedalChain
    from openpedalboard.core.registry import registry

    engine = AudioEngine(PedalChain())
    engine.looper.live = True
    engine.looper.settings.mode = lp.FREE
    loud, silent = np.full((4800, 1), 0.2, np.float32), np.zeros((4800, 1), np.float32)
    engine.looper.post("record")
    for _ in range(10):
        engine.process_block(loud, 2)
    engine.looper.post("record")
    engine.process_block(silent, 2)
    engine.chain.add(registry.create("fuzz"))
    engine.tuner_active = True  # o afinador silencia a guitarra, não o loop
    assert engine.process_block(silent, 2).max() == pytest.approx(0.2, abs=1e-3)
