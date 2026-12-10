"""Gera o pacote de presets de voz em ``src/openpedalboard/presets/voz``.

Mesma ideia de ``gerar_presets_guitarra.py``: monta cada cadeia com pedais
embutidos, iguala o volume (renderizando a voz sintetizada de
``openpedalboard.render.synth_voice``) e grava o JSON. Para mudar um preset,
edite a tabela abaixo e rode::

    python tools/gerar_presets_voz.py

Pensados para uso ao vivo (ex.: chamada de vídeo com microfone virtual):
nenhum preset usa pedal com latência alta. O Pitch Shifter acrescenta em
média metade da janela (12–25 ms aqui); o resto é praticamente instantâneo.
"""

from __future__ import annotations

import numpy as np
from presets_comum import build, clear_presets, pack_dir, slug, write_pack_info, write_preset

from openpedalboard.core.chain import PedalChain
from openpedalboard.render import render, synth_voice

SR = 48000
VOICE_DIR = pack_dir("voz")
PACK_INFO = {
    "name": "Efeitos de voz",
    "version": 1,
    "author": "OpenPedalBoard",
    "license": "CC0-1.0",
    "description": "Voz útil (podcast, reunião, telefone...) e engraçada (esquilo, robô...).",
}
TARGET_DB = -20.0  # RMS alvo na voz sintetizada (parecido com a voz sem efeito)
SPOKEN = int(4.5 * SR)  # trecho com fala (o resto é cauda)


# Blocos --------------------------------------------------------------------
def entrada(cut=90.0, gate=-50.0):
    """Todo preset começa limpando ronco e ruído de fundo do microfone."""
    return [("highpass", "Low Cut", {"cutoff_hz": cut}),
            ("noise_gate", "Noise Gate", {"threshold_db": gate, "release_ms": 150})]


def comp(th=-24.0, ratio=3.0, attack=5.0, release=120.0):
    return [("compressor", "Compressor", {"threshold_db": th, "ratio": ratio,
                                          "attack_ms": attack, "release_ms": release,
                                          "makeup_db": 0})]


def eq(low=0.0, mid=0.0, mid_hz=800.0, high=0.0):
    return [("eq3", "EQ 3 Bandas", {"low_db": low, "mid_db": mid, "mid_hz": mid_hz,
                                    "high_db": high})]


def high_cut(hz):
    return [("lowpass", "High Cut", {"cutoff_hz": hz})]


def drive(db, tone, level=-6.0):
    return [("overdrive", "Overdrive", {"drive_db": db, "tone_hz": tone, "level_db": level})]


def pitch(st, window=40.0, mix=1.0):
    return [("pitch_shifter", "Pitch Shifter", {"semitones": st, "window_ms": window,
                                                "mix": mix})]


def vibrato(rate, depth, mix=1.0):
    return [("vibrato", "Vibrato", {"rate_hz": rate, "depth_ms": depth, "mix": mix})]


def ring(freq, mix=1.0):
    return [("ring_mod", "Ring Mod", {"freq_hz": freq, "mix": mix})]


def crush(bits, down, mix=1.0):
    return [("bitcrusher", "Bitcrusher", {"bits": bits, "downsample": down, "mix": mix})]


def chorus(rate=0.8, depth=0.3, mix=0.4):
    return [("chorus", "Chorus", {"rate_hz": rate, "depth": depth, "mix": mix})]


def phaser(rate=0.4, depth=0.6, feedback=0.4, mix=0.5):
    return [("phaser", "Phaser", {"rate_hz": rate, "depth": depth, "feedback": feedback,
                                  "mix": mix})]


def delay(ms, fb=0.3, mix=0.25, name="Delay"):
    return [("delay", name, {"time_ms": ms, "feedback": fb, "mix": mix})]


def reverb(size=0.5, damping=0.5, mix=0.25):
    return [("reverb", "Reverb", {"room_size": size, "damping": damping, "mix": mix})]


def saida():
    """Volume (ajustado automaticamente) + limiter para não estourar na chamada."""
    return [("boost", "Volume", {"gain_db": 0}),
            ("limiter", "Limiter", {"threshold_db": -2, "release_ms": 100})]


# Tabela --------------------------------------------------------------------
# grupo -> [(nome, descrição, cadeia)]
GROUPS = {
    "Voz: úteis": [
        ("Podcast / rádio",
         "Voz de locutor: corpo nos graves, compressão firme e presença nos agudos.",
         entrada(90, -50) + comp(-26, 4, 5, 120) + eq(3, -2, 400, 3) + saida()),
        ("Reunião limpa",
         "Para chamadas: corta ronco e ruído de fundo nas pausas e deixa a fala clara. "
         "Latência zero. Se o ruído ainda passar, suba o Threshold do Noise Gate.",
         entrada(110, -45) + comp(-26, 3, 5, 150) + eq(-1, -1, 300, 2) + saida()),
        ("Voz quente (canto)",
         "Para cantar: compressão suave, brilho, slapback curto e sala média.",
         entrada(90, -55) + comp(-22, 3, 8, 150) + eq(2, -1, 500, 2)
         + delay(110, 0.1, 0.12, "Slapback") + reverb(0.55, 0.5, 0.22) + saida()),
        ("Locutor de estádio",
         "Anúncio no ginásio: médios na frente, eco curto e reverb enorme.",
         entrada(150, -50) + comp(-24, 4) + eq(-3, 4, 1500, 1)
         + delay(140, 0.35, 0.25) + reverb(0.92, 0.3, 0.35) + saida()),
        ("Telefone",
         "Faixa de 400 Hz a 3,4 kHz com leve saturação, como ligação antiga.",
         entrada(400, -50) + high_cut(3400) + drive(8, 3400) + eq(0, 5, 1500, 0) + saida()),
        ("Walkie-talkie",
         "Rádio comunicador: faixa estreita, chiado digital e distorção.",
         entrada(500, -42) + high_cut(2800) + drive(22, 2800) + crush(6, 3, 0.6) + saida()),
        ("Megafone",
         "Corneta de passeata: só médios, distorção e um pouco de rua.",
         entrada(500, -48) + high_cut(4000) + drive(20, 3800) + eq(0, 6, 1800, 0)
         + reverb(0.3, 0.6, 0.12) + saida()),
    ],
    "Voz: engraçados": [
        ("Esquilo (gás hélio)",
         "Voz aguda de desenho animado (+9 semitons).",
         entrada() + pitch(9, 25) + eq(-2, 0, 800, 2) + saida()),
        ("Monstro",
         "Voz grossa e cavernosa (−8 semitons) com um pouco de rosnado.",
         entrada() + pitch(-8, 50) + eq(5, -2, 600, -2) + drive(6, 3000, -4)
         + reverb(0.6, 0.4, 0.2) + saida()),
        ("Robô",
         "Ring mod em 55 Hz + phaser ressonante (metálico) + bits a menos.",
         entrada() + ring(55, 1.0) + phaser(1.2, 0.4, 0.85, 0.5) + crush(10, 2, 1.0)
         + saida()),
        ("Alienígena",
         "Voz mais aguda, modulada em anel a 380 Hz, com phaser e eco.",
         entrada() + pitch(4, 30) + ring(380, 0.55) + phaser(0.6, 0.7, 0.5, 0.5)
         + delay(220, 0.35, 0.25) + saida()),
        ("Demônio",
         "Sua voz junto com ela mesma uma oitava abaixo, distorcida, num salão.",
         entrada() + pitch(-12, 50, 0.6) + drive(10, 2500, -4) + eq(4, 0, 800, -3)
         + reverb(0.8, 0.4, 0.3) + saida()),
        ("Eco no cânion",
         "Grite do alto da montanha: repetições longas que somem aos poucos.",
         entrada() + eq(-2, 1, 1200, 0) + delay(450, 0.55, 0.4) + reverb(0.9, 0.5, 0.3)
         + saida()),
        ("Embaixo d'água",
         "Abafado, ondulando e borbulhando.",
         entrada() + high_cut(600) + vibrato(2.5, 3.0) + chorus(1.5, 0.7, 0.5)
         + reverb(0.7, 0.7, 0.3) + saida()),
        ("Bêbado",
         "Afinação que balança devagar, como quem passou da conta.",
         entrada() + vibrato(0.6, 14.0) + chorus(0.3, 0.4, 0.3) + saida()),
        ("Fantasma",
         "Sussurro do além: abafado, flutuando e com reverb gigante.",
         entrada() + high_cut(3000) + vibrato(0.4, 4.0) + delay(380, 0.45, 0.3)
         + reverb(0.97, 0.2, 0.6) + saida()),
        ("Videogame 8-bit",
         "Personagem de jogo antigo: 4 bits, taxa de amostragem baixa e um tom acima.",
         entrada() + pitch(5, 25) + crush(4, 8, 1.0) + high_cut(6000) + saida()),
    ],
}


def rms_db(chain: PedalChain, audio: np.ndarray) -> float:
    out = render(chain, audio, SR)[:, :SPOKEN]
    return 20 * np.log10(np.sqrt(np.mean(out**2)) + 1e-12)


def level_match(chain: PedalChain, audio: np.ndarray) -> None:
    volume = next(p for p in chain if p.name == "Volume")
    for _ in range(8):  # o limiter deixa a resposta não linear: itera
        diff = TARGET_DB - float(rms_db(chain, audio))
        if abs(diff) < 0.2:
            break
        volume.set_param("gain_db", round(volume.params["gain_db"].value + diff, 1))


def main() -> None:
    audio = synth_voice(SR)
    clear_presets(VOICE_DIR)
    write_pack_info(VOICE_DIR, PACK_INFO)
    for g_index, (group, items) in enumerate(GROUPS.items(), start=21):
        for i_index, (name, description, spec) in enumerate(items, start=1):
            chain = build(spec)
            level_match(chain, audio)
            metadata = {"group": group, "description": description, "instrument": "voz",
                        "author": PACK_INFO["author"], "license": PACK_INFO["license"]}
            filename = f"{g_index:02d}-{i_index:02d}-{slug(name)}"
            path = write_preset(chain, VOICE_DIR, filename, name, metadata)
            print(f"{path.name:45s} {rms_db(chain, audio):6.1f} dBFS")


if __name__ == "__main__":
    main()
