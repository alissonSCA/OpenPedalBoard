"""Gera o pacote de presets "Timbres de músicas (guitarra)".

Saída: ``src/openpedalboard/presets/guitarra-musicas/`` (arquivos ``.opb.json``
comuns, iguais aos salvos pelo app, mais as IRs de ``tools/gerar_irs.py``).
O app copia esse pacote para a pasta de presets do usuário na primeira vez
que abre; a partir daí cada um mexe nos seus.

Cada preset é um ponto de partida para tocar um trecho de uma música
("Solo de Don't Cry", "Riff de Enter Sandman"). São configurações de pedais
feitas do zero: nada de áudio, partitura ou equipamento de terceiros, e
nenhuma ligação oficial com os artistas.

A cadeia típica é::

    Low Cut → Noise Gate → (compressor / pedais) → Amp → Cab IR → modulação → delay → reverb

Para mudar um preset, edite a tabela e rode::

    python tools/gerar_irs.py            # só se mudar as IRs
    python tools/gerar_presets_guitarra.py
"""

from __future__ import annotations

import numpy as np
from presets_comum import build, clear_presets, pack_dir, slug, write_pack_info, write_preset

from openpedalboard.core.chain import PedalChain
from openpedalboard.render import render, synth_guitar_lead, synth_guitar_riff

SR = 48000
PACK = pack_dir("guitarra-musicas")
IR_DIR = PACK / "ir"
PACK_INFO = {
    "name": "Timbres de músicas (guitarra)",
    "version": 1,
    "author": "OpenPedalBoard",
    "license": "CC0-1.0",
    "description": ("Pontos de partida para tocar trechos de músicas conhecidas. Só pedais "
                    "embutidos + IRs sintéticas próprias; troque o Amp por um modelo NAM e o "
                    "Cab IR por uma IR real para chegar ainda mais perto."),
}
# RMS alvo (dBFS). Partes de solo ~2 dB acima das bases.
TARGET = {"limpo": -21.0, "base": -20.0, "solo": -18.0}


# Blocos ------------------------------------------------------------------
def entrada(gate=-50.0, cut=80.0, release=80.0):
    """Todo preset começa com Low Cut + Noise Gate (zumbido de 60 Hz e chiado)."""
    return [("highpass", "Low Cut", {"cutoff_hz": cut}),
            ("noise_gate", "Noise Gate", {"threshold_db": gate, "release_ms": release})]


def comp(th=-24.0, ratio=3.0, attack=8.0, release=150.0, makeup=3.0):
    return [("compressor", "Compressor", {"threshold_db": th, "ratio": ratio, "attack_ms": attack,
                                          "release_ms": release, "makeup_db": makeup})]


def boost(db, name="Boost"):
    return [("boost", name, {"gain_db": db})]


def od(drive, tone, level=-12.0, name="Overdrive"):
    return [("overdrive", name, {"drive_db": drive, "tone_hz": tone, "level_db": level})]


def fuzz(amount, tone, level=-24.0, name="Fuzz"):
    return [("fuzz", name, {"fuzz_db": amount, "tone_hz": tone, "level_db": level})]


def octave_down(mix=0.8):
    return [("pitch_shifter", "Oitava abaixo", {"semitones": -12, "window_ms": 30, "mix": mix})]


def amp(gain, bass=0.0, mid=0.0, treble=0.0, presence=0.0, tight=100.0):
    return [("amp", "Amp", {"gain_db": gain, "bass_db": bass, "mid_db": mid,
                            "treble_db": treble, "presence_db": presence, "tight_hz": tight,
                            "level_db": 0.0})]


CABS = {"4x12": "caixa-4x12-fechada", "2x12": "caixa-2x12-aberta", "1x12": "combo-1x12-limpo"}


def cab(kind="4x12", low_cut=70.0, high_cut=9000.0):
    path = IR_DIR / f"{CABS[kind]}.wav"
    return [(path, f"Caixa {kind}", {"low_cut_hz": low_cut, "high_cut_hz": high_cut})]


def chorus(rate=0.8, depth=0.3, mix=0.4):
    return [("chorus", "Chorus", {"rate_hz": rate, "depth": depth, "mix": mix})]


def phaser(rate=0.4, depth=0.5, feedback=0.3, mix=0.4):
    return [("phaser", "Phaser", {"rate_hz": rate, "depth": depth, "feedback": feedback,
                                  "mix": mix})]


def eq(low=0.0, mid=0.0, mid_hz=800.0, high=0.0):
    return [("eq3", "EQ", {"low_db": low, "mid_db": mid, "mid_hz": mid_hz, "high_db": high})]


def delay(ms, fb=0.3, mix=0.2):
    return [("delay", "Delay", {"time_ms": ms, "feedback": fb, "mix": mix})]


def reverb(size=0.5, damping=0.5, mix=0.2):
    return [("reverb", "Reverb", {"room_size": size, "damping": damping, "mix": mix})]


def limiter():
    return [("limiter", "Limiter", {"threshold_db": -2, "release_ms": 100})]


# Tabela ------------------------------------------------------------------
# (nome, música, artista, tipo de parte, descrição, dica, cadeia)
GROUPS = {
    "Hard rock": [
        ("Intro de Sweet Child O' Mine", "Sweet Child O' Mine", "Guns N' Roses", "solo",
         "Crunch britânico cantado para o arpejo da introdução: médios na frente, ganho "
         "suficiente para as notas sustentarem sem embolar.",
         "Captador do braço; abaixe o volume da guitarra se embolar.",
         entrada(-52) + amp(30, 1, 3, 0, 1, 110) + cab("4x12") + delay(380, 0.2, 0.12)
         + reverb(0.4, 0.6, 0.15) + limiter()),
        ("Solo de Don't Cry", "Don't Cry", "Guns N' Roses", "solo",
         "Lead saturado e melódico, com boost para sustentar e delay de ~430 ms.",
         "Captador da ponte; vibrato largo nas notas longas.",
         entrada(-50) + boost(6, "Solo Boost") + amp(40, 1, 4, 0, 1, 110) + cab("4x12")
         + delay(430, 0.32, 0.22) + reverb(0.5, 0.55, 0.2) + limiter()),
        ("Base de Welcome to the Jungle", "Welcome to the Jungle", "Guns N' Roses", "base",
         "Crunch alto e rasgado para bases e riffs rápidos.",
         "Captador da ponte, palhetada firme.",
         entrada(-48) + amp(36, 2, 3, 1, 2, 120) + cab("4x12") + reverb(0.3, 0.6, 0.1)
         + limiter()),
        ("Base de Back in Black", "Back in Black", "AC/DC", "base",
         "Pouco ganho e muito volume: acordes abertos e definidos, quase limpo ao tocar leve.",
         "Captador da ponte; o 'drive' vem da força da palhetada.",
         entrada(-52) + amp(22, 0, 3, 2, 2, 130) + cab("4x12") + reverb(0.3, 0.6, 0.08)
         + limiter()),
        ("Riff de Smoke on the Water", "Smoke on the Water", "Deep Purple", "base",
         "Crunch setentista gordo para riffs em quartas.",
         "Toque as duas cordas com os dedos ou palheta, sem pressa.",
         entrada(-50) + amp(30, 2, 2, 0, 0, 90) + cab("4x12") + reverb(0.4, 0.6, 0.12)
         + limiter()),
    ],
    "Rock clássico e blues": [
        ("Riff de Sunshine of Your Love", "Sunshine of Your Love", "Cream", "base",
         "Timbre 'woman tone': muito ganho com os agudos fechados, som redondo e grosso.",
         "Captador do braço com o tone da guitarra no zero.",
         entrada(-48) + amp(38, 3, 4, -7, -5, 90) + cab("4x12", high_cut=4500)
         + reverb(0.4, 0.6, 0.12) + limiter()),
        ("Solo de Comfortably Numb", "Comfortably Numb", "Pink Floyd", "solo",
         "Fuzz macio e sustentado num amp limpo e alto, delay longo e reverb grande.",
         "Captador da ponte, bends lentos.",
         entrada(-48) + fuzz(30, 2200, -8, name="Fuzz (Muff)") + amp(12, 1, 2, 1, 1, 90)
         + cab("2x12") + delay(440, 0.35, 0.25) + reverb(0.7, 0.4, 0.25) + limiter()),
        ("Solo de Hotel California", "Hotel California", "Eagles", "solo",
         "Lead médio, definido o bastante para duas guitarras em harmonia.",
         "Captador da ponte; menos ganho do que parece.",
         entrada(-50) + amp(32, 0, 3, 1, 1, 120) + cab("4x12") + delay(360, 0.25, 0.18)
         + reverb(0.45, 0.55, 0.18) + limiter()),
        ("Base de Johnny B. Goode", "Johnny B. Goode", "Chuck Berry", "base",
         "Amp pequeno no limite: limpo que quebra quando você ataca, com eco curto.",
         "Double stops com palhetada firme.",
         entrada(-54) + amp(16, 1, 2, 2, 1, 90) + cab("2x12") + delay(110, 0.1, 0.18)
         + reverb(0.3, 0.6, 0.12) + limiter()),
        ("Riff de Paranoid", "Paranoid", "Black Sabbath", "base",
         "Booster de agudos num amp no máximo: médio-agudo, áspero e cheio.",
         "Captador da ponte, palm mute leve.",
         entrada(-46) + boost(6, "Treble Booster") + eq(-2, 3, 1500, 3)
         + amp(42, 1, 5, 0, 0, 140) + cab("4x12") + reverb(0.3, 0.6, 0.08) + limiter()),
    ],
    "Metal": [
        ("Intro de Nothing Else Matters", "Nothing Else Matters", "Metallica", "limpo",
         "Limpo de balada para o dedilhado em Mi menor: compressão leve, chorus sutil e sala.",
         "Captador do braço, dedilhado leve.",
         entrada(-64, 70, 200) + comp(-24, 3) + amp(0, 1, -1, 2, 1, 80) + cab("1x12")
         + chorus(0.6, 0.25, 0.25) + reverb(0.55, 0.4, 0.25) + limiter()),
        ("Solo de Nothing Else Matters", "Nothing Else Matters", "Metallica", "solo",
         "Lead de alto ganho com os médios de volta para cantar a melodia.",
         "Captador do braço para o solo do meio, da ponte no final.",
         entrada(-46) + boost(5, "Solo Boost") + amp(44, 2, 2, 1, 2, 140) + cab("4x12")
         + delay(450, 0.3, 0.2) + reverb(0.5, 0.5, 0.18) + limiter()),
        ("Riff de Enter Sandman", "Enter Sandman", "Metallica", "base",
         "Alto ganho apertado e médios cavados, gate firme para o palm mute.",
         "Captador da ponte, palm mute na corda Mi.",
         entrada(-44, 90, 50) + boost(4, "Tight Boost") + amp(50, 4, -6, 3, 3, 170)
         + cab("4x12") + limiter()),
        ("Riff de Nemo", "Nemo", "Nightwish", "base",
         "Metal sinfônico: alto ganho moderno com grave firme e um pouco de ambiência.",
         "Captador da ponte, palhetada alternada.",
         entrada(-44, 90, 50) + boost(4, "Tight Boost") + amp(52, 3, -3, 2, 3, 160)
         + cab("4x12") + reverb(0.5, 0.5, 0.1) + limiter()),
    ],
    "Grunge e alternativo": [
        ("Verso de Smells Like Teen Spirit", "Smells Like Teen Spirit", "Nirvana", "limpo",
         "Limpo com chorus profundo e aquoso para o riff de duas notas do verso.",
         "Captador do braço, só duas cordas.",
         entrada(-62, 70, 200) + comp(-22, 3) + amp(4, 1, 0, 1, 0, 80) + cab("4x12")
         + chorus(0.6, 0.6, 0.55) + reverb(0.35, 0.5, 0.12) + limiter()),
        ("Refrão de Smells Like Teen Spirit", "Smells Like Teen Spirit", "Nirvana", "base",
         "Pedal de distorção na frente de um amp com médios cavados: parede de power chords.",
         "Captador da ponte, power chords abertos.",
         entrada(-44, 90, 60) + od(30, 3000, name="Distorção") + amp(26, 3, -4, 1, 1, 100)
         + cab("4x12") + reverb(0.3, 0.5, 0.08) + limiter()),
        ("Riff de Come as You Are", "Come as You Are", "Nirvana", "limpo",
         "Limpo com chorus lento e bem fundo, o som 'molhado' do riff.",
         "Captador do braço; deixe as notas soarem.",
         entrada(-62, 70, 200) + comp(-22, 3) + amp(6, 2, 0, 0, 0, 80) + cab("4x12")
         + chorus(0.5, 0.75, 0.6) + reverb(0.35, 0.5, 0.12) + limiter()),
        ("Riff de Seven Nation Army", "Seven Nation Army", "The White Stripes", "base",
         "Oitava abaixo + amp saturado: a guitarra faz o papel do baixo.",
         "Uma nota por vez na corda Lá, captador do braço.",
         entrada(-46) + octave_down(0.8) + amp(40, 3, 2, 0, 0, 70) + cab("4x12")
         + reverb(0.3, 0.6, 0.08) + limiter()),
    ],
    "Funk rock": [
        ("Base de Under the Bridge", "Under the Bridge", "Red Hot Chili Peppers", "limpo",
         "Limpo brilhante de Strat com compressão leve e um pouco de chorus.",
         "Captador do meio ou posição 4; acordes com enfeites.",
         entrada(-62, 70, 200) + comp(-24, 3) + amp(4, 0, -1, 2, 2, 80) + cab("1x12")
         + chorus(0.7, 0.2, 0.2) + reverb(0.35, 0.5, 0.15) + limiter()),
        ("Riff de Can't Stop", "Can't Stop", "Red Hot Chili Peppers", "limpo",
         "Funk seco: compressão firme, ataque estalado e quase sem ambiência.",
         "Notas abafadas e palhetada rápida, captador da ponte.",
         entrada(-62, 80, 120) + comp(-28, 5, 3, 100, 6) + amp(8, -1, 1, 3, 2, 110)
         + cab("2x12") + reverb(0.2, 0.6, 0.05) + limiter()),
        ("Solo de Dani California", "Dani California", "Red Hot Chili Peppers", "solo",
         "Fuzz grosso no amp levemente saturado, delay curto para o solo final.",
         "Captador da ponte; bends com vibrato rápido.",
         entrada(-46) + fuzz(32, 2600, -14) + amp(18, 1, 3, 0, 1, 100) + cab("4x12")
         + delay(380, 0.3, 0.2) + reverb(0.45, 0.5, 0.15) + limiter()),
    ],
    "Britpop e pop rock": [
        ("Base de Don't Look Back in Anger", "Don't Look Back in Anger", "Oasis", "base",
         "Crunch gordo e cheio, a 'parede' de guitarra do britpop.",
         "Captador da ponte, acordes abertos.",
         entrada(-48) + amp(32, 2, 3, 1, 1, 100) + cab("4x12") + reverb(0.45, 0.55, 0.15)
         + limiter()),
        ("Solo de Don't Look Back in Anger", "Don't Look Back in Anger", "Oasis", "solo",
         "Lead britânico com mais ganho, médios e delay curto.",
         "Captador da ponte; notas longas.",
         entrada(-48) + boost(5, "Solo Boost") + amp(40, 1, 5, 0, 1, 110) + cab("4x12")
         + delay(380, 0.3, 0.2) + reverb(0.5, 0.5, 0.18) + limiter()),
        ("Riff de Yellow", "Yellow", "Coldplay", "base",
         "Amp classe A no limite do drive, brilhante, com bastante sala.",
         "Acordes com cordas soltas (afinação baixa), captador da ponte.",
         entrada(-50) + amp(24, -1, 2, 3, 2, 100) + cab("2x12") + delay(450, 0.25, 0.15)
         + reverb(0.6, 0.4, 0.22) + limiter()),
        ("Intro de Where the Streets Have No Name", "Where the Streets Have No Name", "U2",
         "limpo",
         "Limpo brilhante com delay pontilhado (~360 ms) que 'preenche' as colcheias.",
         "Palhetada em colcheias, abafando levemente.",
         entrada(-60, 80, 150) + comp(-22, 3) + amp(12, -1, 1, 3, 2, 110) + cab("2x12")
         + delay(357, 0.35, 0.38) + reverb(0.7, 0.4, 0.25) + limiter()),
        ("Dedilhado de Every Breath You Take", "Every Breath You Take", "The Police", "limpo",
         "Limpo comprimido com chorus para arpejos que soam juntos.",
         "Captador do meio, arpejos com abafamento leve.",
         entrada(-62, 70, 200) + comp(-24, 4, 5, 150, 4) + amp(6, 0, 0, 2, 1, 90)
         + cab("1x12") + chorus(0.8, 0.35, 0.35) + reverb(0.45, 0.5, 0.18) + limiter()),
    ],
}


def rms_db(chain: PedalChain, audio: np.ndarray) -> float:
    out = render(chain, audio, SR)[:, : audio.shape[1] - SR]  # sem a cauda
    return float(20 * np.log10(np.sqrt(np.mean(out**2)) + 1e-12))


def level_match(chain: PedalChain, target: float, audio: np.ndarray) -> None:
    pedal = next(p for p in chain if p.type_id == "amp")
    for _ in range(8):  # o limiter no fim deixa a resposta não linear: itera
        diff = target - rms_db(chain, audio)
        if abs(diff) < 0.2:
            break
        pedal.set_param("level_db", pedal.params["level_db"].value + diff)
    pedal.set_param("level_db", round(pedal.params["level_db"].value, 1))


def main() -> None:
    signals = {"riff": synth_guitar_riff(SR), "lead": synth_guitar_lead(SR)}
    clear_presets(PACK)
    write_pack_info(PACK, PACK_INFO)
    for g_index, (group, items) in enumerate(GROUPS.items(), start=1):
        for i_index, (name, song, artist, part, description, tip, spec) in enumerate(items, 1):
            chain = build(spec)
            audio = signals["lead" if part == "solo" else "riff"]
            level_match(chain, TARGET[part], audio)
            metadata = {
                "group": group,
                "description": f"{description} Para “{song}” ({artist}).",
                "notes": (f"Dica: {tip} Preset não oficial, feito do zero como ponto de "
                          "partida; troque o Amp por um modelo NAM e a caixa por uma IR real "
                          "se quiser."),
                "instrument": "guitarra",
                "tags": [part, slug(artist)],
                "author": PACK_INFO["author"],
                "license": PACK_INFO["license"],
            }
            filename = f"{g_index}{i_index:02d}-{slug(name)}"
            path = write_preset(chain, PACK, filename, name, metadata)
            print(f"{path.name:58s} {rms_db(chain, audio):6.1f} dBFS")


if __name__ == "__main__":
    main()
