"""Gera os presets de fábrica em ``src/openpedalboard/presets/fabrica``.

Os presets são JSON comuns (.opb.json), iguais aos salvos pelo app com Ctrl+S.
Este script existe só para manter os 24 arquivos consistentes: ele monta cada
cadeia com os pedais embutidos, iguala o volume entre presets (renderizando o
riff sintetizado) e grava o JSON. Para mudar um preset, edite a tabela abaixo
e rode::

    python tools/gerar_presets_fabrica.py

São timbres "inspirados em" estilos conhecidos, feitos só com pedais
embutidos (funcionam sem nenhum arquivo externo). Não são cópias de
equipamentos nem usam marcas registradas.
"""

from __future__ import annotations

import json
import re
import unicodedata

import numpy as np

import openpedalboard.pedals  # noqa: F401  registra os pedais
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.factory import FACTORY_DIR
from openpedalboard.core.preset import PRESET_EXTENSION, chain_to_dict
from openpedalboard.core.registry import registry
from openpedalboard.render import render, synth_guitar_riff

SR = 48000
# RMS alvo (dBFS) no riff sintetizado. O solo fica ~2 dB acima da base.
TARGET = {"Clean": -21.0, "Drive base": -20.0, "Drive solo": -18.0}

# Blocos reutilizados ------------------------------------------------------
# Entradas com zumbido de 60 Hz são comuns: todo preset começa com Low Cut
# (atenua o 60 Hz ~5 dB antes do gate decidir) + Noise Gate. Thresholds:
# alto ganho -44 dB, drive médio -48 dB, drive leve -52 dB, limpo -62 dB.
# Se o zumbido ainda passar quando você para de tocar, suba o Threshold.
def gate_hi(th=-48.0, rel=70.0):
    return [("highpass", "Low Cut", {"cutoff_hz": 90}),
            ("noise_gate", "Noise Gate", {"threshold_db": th, "release_ms": rel})]


def gate_clean(th=-62.0):
    return [("highpass", "Low Cut", {"cutoff_hz": 70}),
            ("noise_gate", "Noise Gate", {"threshold_db": th, "release_ms": 200})]


def comp(th=-22.0, ratio=3.0, attack=8.0, release=150.0, makeup=3.0):
    return [("compressor", "Compressor", {"threshold_db": th, "ratio": ratio, "attack_ms": attack,
                                          "release_ms": release, "makeup_db": makeup})]


def od(drive, tone, level=-10.0, name="Overdrive"):
    return [("overdrive", name, {"drive_db": drive, "tone_hz": tone, "level_db": level})]


def fuzz(amount, tone, level=-22.0):
    return [("fuzz", "Fuzz", {"fuzz_db": amount, "tone_hz": tone, "level_db": level})]


def eq(low=0.0, mid=0.0, mid_hz=800.0, high=0.0, name="EQ 3 Bandas"):
    return [("eq3", name, {"low_db": low, "mid_db": mid, "mid_hz": mid_hz, "high_db": high})]


def boost(db, name="Clean Boost"):
    return [("boost", name, {"gain_db": db})]


def chorus(rate=0.8, depth=0.3, mix=0.4):
    return [("chorus", "Chorus", {"rate_hz": rate, "depth": depth, "mix": mix})]


def phaser(rate=0.4, depth=0.5, feedback=0.3, mix=0.4):
    return [("phaser", "Phaser", {"rate_hz": rate, "depth": depth, "feedback": feedback,
                                  "mix": mix})]


def delay(ms, fb=0.3, mix=0.25):
    return [("delay", "Delay", {"time_ms": ms, "feedback": fb, "mix": mix})]


def reverb(size=0.5, damping=0.5, mix=0.25):
    return [("reverb", "Reverb", {"room_size": size, "damping": damping, "mix": mix})]


def limiter():
    return [("limiter", "Limiter", {"threshold_db": -2, "release_ms": 100})]


# Tabela dos presets -------------------------------------------------------
# (grupo, sugestão de amp NAM/IR, {variação: (descrição, cadeia)})
GROUPS = [
    ("Inspirado em Guns N' Roses",
     "Captura NAM de Marshall JCM800/“hot-rodded” + IR 4x12 com falantes Greenback.",
     {
         "Clean": ("Limpo quente de captador do braço, com chorus discreto e sala média.",
                   gate_clean() + comp(-24, 3) + eq(2, 1, 600, -1)
                   + chorus(0.6, 0.2, 0.25) + reverb(0.45, 0.6, 0.22) + limiter()),
         "Drive base": ("Crunch britânico de Les Paul: médios na frente, sem excesso de ganho.",
                        gate_hi(-48) + od(24, 3200) + eq(3, 3, 750, -1)
                        + reverb(0.35, 0.6, 0.15) + limiter()),
         "Drive solo": ("Lead saturado e cantado com delay ~420 ms para solos melódicos.",
                        gate_hi(-48) + boost(6, "Solo Boost") + od(30, 3000)
                        + eq(2, 4, 900, -1) + delay(420, 0.3, 0.22)
                        + reverb(0.45, 0.6, 0.2) + limiter()),
     }),
    ("Inspirado em Coldplay",
     "Captura NAM de Vox AC30 (canal Top Boost) + IR 2x12 com falantes Alnico Blue.",
     {
         "Clean": ("Limpo brilhante com delay pontilhado (~450 ms) e reverb grande, ambiente.",
                   gate_clean() + comp(-24, 3.5, 10, 200, 3) + eq(-1, 0, 800, 3)
                   + delay(450, 0.45, 0.32) + reverb(0.8, 0.35, 0.35) + limiter()),
         "Drive base": ("Edge-of-breakup de amp classe A, médios agudos e muita ambiência.",
                        gate_hi(-52) + comp(-20, 2.5) + od(12, 5000) + eq(-1, 2, 1500, 2)
                        + delay(450, 0.4, 0.28) + reverb(0.75, 0.4, 0.3) + limiter()),
         "Drive solo": ("Lead com sustain longo, delay com mais repetições e reverb enorme.",
                        gate_hi(-52) + comp(-22, 3) + od(20, 4500) + eq(-1, 3, 1500, 1)
                        + delay(540, 0.55, 0.32) + reverb(0.9, 0.3, 0.38) + limiter()),
     }),
    ("Inspirado em Oasis",
     "Captura NAM de Marshall JCM800 ou Orange de canal único + IR 4x12 V30.",
     {
         "Clean": ("Limpo cheio para acordes abertos, brilho leve e reverb de sala.",
                   gate_clean() + comp(-24, 3) + eq(1, 0, 800, 3)
                   + chorus(0.5, 0.15, 0.2) + reverb(0.5, 0.5, 0.25) + limiter()),
         "Drive base": ("“Parede” de guitarra base: crunch gordo, médios e graves cheios.",
                        gate_hi(-48) + od(26, 3400) + eq(3, 4, 650, 0)
                        + reverb(0.5, 0.6, 0.18) + limiter()),
         "Drive solo": ("Lead britânico com phaser lento, mais ganho e delay curto.",
                        gate_hi(-48) + boost(5, "Solo Boost") + od(32, 3200) + eq(2, 5, 800, 0)
                        + phaser(0.3, 0.5, 0.3, 0.3) + delay(380, 0.3, 0.22)
                        + reverb(0.55, 0.55, 0.2) + limiter()),
     }),
    ("Inspirado em Red Hot Chili Peppers",
     "Captura NAM de Marshall Major/Super Lead limpo + IR 4x12 G12M; Strat no captador do meio.",
     {
         "Clean": ("Funk limpo e seco: compressão firme, ataque brilhante e quase sem reverb.",
                   gate_clean(-62) + comp(-26, 5, 3, 100, 6) + eq(-2, -2, 500, 4)
                   + reverb(0.25, 0.6, 0.1) + limiter()),
         "Drive base": ("Crunch leve para riffs funk-rock: dinâmico, limpa ao tocar suave.",
                        gate_hi(-52) + comp(-22, 2.5) + od(14, 4200) + eq(0, 2, 1200, 2)
                        + reverb(0.3, 0.6, 0.12) + limiter()),
         "Drive solo": ("Fuzz grosso de solo com chorus leve e delay, estilo anos 2000.",
                        gate_hi(-44, 60) + fuzz(34, 2600) + eq(2, 3, 900, -1)
                        + chorus(0.4, 0.25, 0.2) + delay(400, 0.35, 0.25)
                        + reverb(0.45, 0.5, 0.2) + limiter()),
     }),
    ("Inspirado em Metallica",
     "Captura NAM de Mesa Boogie Mark IIC+/Rectifier + IR 4x12 V30.",
     {
         "Clean": ("Limpo de balada: chorus largo, reverb e um eco sutil.",
                   gate_clean(-62) + comp(-22, 3) + eq(1, -2, 700, 2)
                   + chorus(0.7, 0.45, 0.45) + delay(380, 0.2, 0.12)
                   + reverb(0.6, 0.5, 0.3) + limiter()),
         "Drive base": ("Thrash apertado: muito ganho, médios cavados, gate firme para palm mute.",
                        gate_hi(-44, 50) + boost(4, "Tight Boost") + od(38, 3000)
                        + eq(5, -7, 750, 3) + limiter()),
         "Drive solo": ("Lead de alto ganho com médios de volta para cortar a mistura.",
                        gate_hi(-44, 70) + boost(6, "Solo Boost") + od(40, 3200)
                        + eq(3, 0, 800, 2) + delay(460, 0.35, 0.22)
                        + reverb(0.5, 0.5, 0.2) + limiter()),
     }),
    ("Inspirado em Nightwish",
     "Captura NAM de amp moderno de alto ganho (ex.: 5150/Rectifier) + IR 4x12 V30.",
     {
         "Clean": ("Limpo sinfônico: chorus, delay longo e reverb de catedral.",
                   gate_clean(-62) + comp(-22, 3) + eq(0, -1, 800, 2)
                   + chorus(0.5, 0.3, 0.35) + delay(500, 0.45, 0.25)
                   + reverb(0.9, 0.3, 0.4) + limiter()),
         "Drive base": ("Metal sinfônico: alto ganho, grave firme e gate bem fechado.",
                        gate_hi(-44, 50) + boost(5, "Tight Boost") + od(40, 3400)
                        + eq(4, -4, 700, 3) + reverb(0.5, 0.5, 0.12) + limiter()),
         "Drive solo": ("Lead épico: médios presentes, delay longo e reverb grande.",
                        gate_hi(-44, 80) + boost(6, "Solo Boost") + od(40, 3600)
                        + eq(2, 3, 1000, 1) + delay(500, 0.45, 0.28)
                        + reverb(0.85, 0.35, 0.32) + limiter()),
     }),
    ("Inspirado em Nirvana",
     "Captura NAM de Fender Twin (limpo) ou Mesa Studio .22 + IR 4x12; "
     "pedal de distorção na frente.",
     {
         "Clean": ("Limpo grunge com chorus profundo e aquoso.",
                   gate_clean(-62) + comp(-22, 3) + eq(1, 0, 800, 1)
                   + chorus(0.6, 0.6, 0.6) + reverb(0.35, 0.5, 0.15) + limiter()),
         "Drive base": ("Distorção grunge crua: fuzz com médios cavados para refrões pesados.",
                        gate_hi(-44, 60) + fuzz(36, 3000) + eq(4, -4, 700, 1)
                        + reverb(0.3, 0.5, 0.1) + limiter()),
         "Drive solo": ("Mais sujeira e médios para o solo seguir a melodia.",
                        gate_hi(-44, 70) + boost(4, "Solo Boost") + fuzz(42, 3200)
                        + eq(3, 2, 900, 0) + reverb(0.35, 0.5, 0.14) + limiter()),
     }),
    ("Pop rock",
     "Captura NAM de Fender Deluxe/AC30 limpo ou Plexi leve + IR 2x12 ou 4x12.",
     {
         "Clean": ("Limpo versátil: compressão leve, chorus sutil, delay e reverb discretos.",
                   gate_clean() + comp(-22, 3) + eq(0, 0, 800, 2)
                   + chorus(0.7, 0.2, 0.2) + delay(360, 0.25, 0.15)
                   + reverb(0.5, 0.5, 0.22) + limiter()),
         "Drive base": ("Crunch moderno de pop rock para bases com pegada.",
                        gate_hi(-52) + od(18, 3800) + eq(2, 2, 800, 1)
                        + reverb(0.4, 0.5, 0.15) + limiter()),
         "Drive solo": ("Lead cantado com boost, delay e reverb.",
                        gate_hi(-48) + boost(5, "Solo Boost") + od(26, 3600)
                        + eq(1, 3, 1000, 1) + delay(420, 0.35, 0.25)
                        + reverb(0.5, 0.5, 0.22) + limiter()),
     }),
]


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("'", "")).strip("-")


def build(spec) -> PedalChain:
    chain = PedalChain()
    pedals = []
    for type_id, name, params in spec:
        pedal = registry.create(type_id)
        pedal.name = name
        for key, value in params.items():
            pedal.set_param(key, value)
        pedals.append(pedal)
    chain.replace_all(pedals)
    return chain


def volume_param(chain: PedalChain):
    """Parâmetro usado para igualar volume: Level do drive ou do compressor."""
    for pedal in chain:
        if pedal.type_id in ("overdrive", "fuzz"):
            return pedal, "level_db"
    for pedal in chain:
        if pedal.type_id == "compressor":
            return pedal, "makeup_db"
    raise ValueError("preset sem pedal de volume")


def rms_db(chain: PedalChain, audio: np.ndarray) -> float:
    out = render(chain, audio, SR)[:, : int(4.3 * SR)]  # só o trecho tocado
    return 20 * np.log10(np.sqrt(np.mean(out**2)) + 1e-12)


def level_match(chain: PedalChain, target: float, audio: np.ndarray) -> None:
    pedal, key = volume_param(chain)
    for _ in range(6):  # o limiter no fim deixa a resposta não linear: itera
        diff = target - rms_db(chain, audio)
        if abs(diff) < 0.2:
            break
        pedal.set_param(key, round(pedal.params[key].value + diff, 1))
    pedal.set_param(key, round(pedal.params[key].value, 1))


def main() -> None:
    audio = synth_guitar_riff(SR)
    for old in FACTORY_DIR.glob(f"*{PRESET_EXTENSION}"):
        old.unlink()
    for g_index, (group, amp, variants) in enumerate(GROUPS, start=1):
        for v_index, (variant, (description, spec)) in enumerate(variants.items(), start=1):
            chain = build(spec)
            level_match(chain, TARGET[variant], audio)
            data = chain_to_dict(chain, f"{group} – {variant}")
            data["group"] = group
            data["description"] = description
            data["amp_suggestion"] = amp
            name = f"{g_index:02d}-{v_index}-{slug(group)}-{slug(variant)}{PRESET_EXTENSION}"
            text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            (FACTORY_DIR / name).write_text(text, encoding="utf-8")
            print(f"{name:65s} {rms_db(chain, audio):6.1f} dBFS")


if __name__ == "__main__":
    main()
