<p align="center">
  <img src="docs/logo-horizontal.png" alt="OpenPedalBoard" width="460">
</p>

# OpenPedalBoard

Pedalboard virtual **open source** e **multiplataforma** (foco em Linux) escrito em Python.
Ligue a guitarra na interface de áudio, monte sua cadeia arrastando pedais e toque.
Também serve para **baixo, violão, voz e teclado**.

![Tela principal](docs/screenshot.png)

> Status: esqueleto funcional (v0.1). A estrutura está pronta para crescer; veja o
> [roadmap](#roadmap).

## Recursos

- **Pedalboard visual**: pedais com knobs, LED e footswitch, ligados por cabos.
  Arraste para reordenar, arraste da biblioteca (ou dê duplo clique) para adicionar,
  clique com o botão direito para remover ou restaurar padrões.
- **Menu de áudio** (`Áudio → Entrada e saída…`): sistema de áudio (JACK, ALSA,
  PulseAudio, WASAPI, ASIO, Core Audio), dispositivo de entrada e saída, canal do
  instrumento, entrada estéreo, taxa de amostragem e tamanho do buffer.
- **Pedais embutidos** (via [Spotify pedalboard](https://github.com/spotify/pedalboard)):
  Noise Gate, Compressor, Limiter, Clean Boost, Overdrive, Fuzz, EQ 3 bandas, Low Cut,
  Chorus, Phaser, Tremolo, Delay e Reverb.
- **Importação de pedais e plugins abertos**:
  - **NAM** (`.nam`) — modelos do [Neural Amp Modeler](https://www.neuralampmodeler.com/)
    para amplificadores e drives, rodando no motor nativo em C++ do plugin
    [neural-amp-modeler-lv2](https://github.com/mikeoliphant/neural-amp-modeler-lv2)
    (veja abaixo).
  - **IR de gabinete** (`.wav`, `.flac`, `.aiff`) — convolução com low/high cut.
  - **VST3** — qualquer plugin VST3 de efeito, com knobs automáticos e editor nativo.
  - **LV2** — plugins instalados no sistema (Linux), com busca e knobs automáticos
    (via `lilv`).
- **Cadeias prontas por instrumento**: Guitarra, Baixo, Violão, Voz e Teclado.
- **Presets** em JSON (`.opb.json`), incluindo caminho dos arquivos NAM/IR/VST3 e o
  estado interno dos plugins VST3.
- **Presets de fábrica** (menu **Presets**): 24 boards inspirados em estilos de
  artistas (Guns N' Roses, Coldplay, Oasis, Red Hot Chili Peppers, Metallica,
  Nightwish, Nirvana e Pop rock), cada um com *Clean*, *Drive base* e *Drive solo*.
  Usam só pedais embutidos, então funcionam sem nenhum arquivo extra. Veja
  [Presets de fábrica](#presets-de-fábrica).
- **Efeitos de voz** (menu **Presets → Voz: úteis / Voz: engraçados**): podcast,
  reunião limpa, telefone, megafone… e esquilo, monstro, robô, alienígena, demônio e
  outros. Feitos para usar ao vivo, inclusive em chamadas de vídeo. Veja
  [Efeitos de voz](#efeitos-de-voz).
- **Afinador cromático** (`Ctrl+T` ou botão **♪ Afinador**): nota, agulha em cents e
  LEDs, referência A4 ajustável (415–466 Hz). Como um pedal afinador, silencia a saída
  enquanto você afina (opção *Mudo ao afinar*). Detecta de B0 (baixo de 5 cordas) a
  ~1,5 kHz, então serve para guitarra, baixo, violão, voz e teclado.
  Para testar sem guitarra: `openpedalboard --tune` (ou `--tune arquivo.wav`).
- Medidores de entrada/saída, ganho de entrada, volume master, latência, uso de CPU e xruns.

## Instalação

Requer Python 3.10+.

### Linux (Debian/Ubuntu/Mint)

```bash
sudo apt install python3-venv libportaudio2 libegl1
sudo apt install python3-lilv liblilv-dev   # opcional: plugins LV2
git clone https://github.com/alissonSCA/OpenPedalBoard.git
cd OpenPedalBoard
python3 -m venv .venv
source .venv/bin/activate
pip install -e .            # app básico
# opcional: modelos NAM com o motor nativo (C++), veja "Modelos NAM e IRs"
```

Fedora: `sudo dnf install portaudio`. Arch: `sudo pacman -S portaudio`.

Ao abrir a interface pela primeira vez, o OpenPedalBoard se adiciona ao menu de
aplicativos (atalho e ícone em `~/.local/share`, sem sudo). No Wayland isso é o que faz a
dock mostrar a logo em vez de um ícone genérico. Também dá para fazer à mão:

```bash
openpedalboard --install-desktop     # instala/atualiza o atalho
openpedalboard --uninstall-desktop   # remove (use OPENPEDALBOARD_NO_DESKTOP=1 para não recriar)
```

### Windows / macOS

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (macOS: source .venv/bin/activate)
pip install -e .
```

No Windows, para baixa latência use uma interface com driver **ASIO** ou WASAPI.

## Como testar (do mais fácil ao mais completo)

Depois de instalar (seção acima), com o virtualenv ativado:

**1. Conferir a instalação (10 segundos)**

```bash
openpedalboard --check
```

Mostra o que está instalado (efeitos, interface, PortAudio, NAM, LV2) e quantos
dispositivos de áudio foram encontrados.

**2. Ouvir os efeitos sem guitarra e sem placa de som (o mais fácil)**

```bash
openpedalboard --render limpo.wav --profile Vazio     # riff sintetizado, sem efeitos
openpedalboard --render guitarra.wav                  # mesmo riff com a cadeia "Guitarra"
openpedalboard --render baixo.wav --profile Baixo
```

Abra os `.wav` em qualquer player e compare. Para usar uma gravação sua (ex.: uma
guitarra limpa gravada no celular): `--input minha_gravacao.wav`. Também dá para
usar um preset salvo pela interface: `--preset meu.opb.json`.

**3. Abrir a interface (sem tocar ainda)**

```bash
openpedalboard
```

Arraste pedais, gire knobs, ligue/desligue no footswitch, salve e abra presets.

**4. Tocar ao vivo**

Ligue a guitarra na interface de áudio, use fone de ouvido (evita microfonia) e:

```bash
pw-jack openpedalboard
```

Em **Áudio → Entrada e saída…** escolha *JACK Audio Connection Kit*, a interface,
o canal da guitarra e a saída. Clique em **⏻** e ajuste o **Ganho**.

**5. Plugins externos**

- LV2: `sudo apt install swh-lv2 x42-plugins guitarix-lv2` e depois
  **Adicionar plugin LV2…** (`Ctrl+L`).
- NAM: instale o plugin `neural-amp-modeler-lv2` (seção "Modelos NAM e IRs"), baixe um
  `.nam` e use **Importar NAM / IR…** (`Ctrl+I`).
- VST3: **Importar plugin VST3…** e escolha a pasta `.vst3`.

## Uso

```bash
openpedalboard                 # abre a interface
openpedalboard --list-devices  # lista dispositivos de áudio
openpedalboard --check         # verifica dependências
openpedalboard --render saida.wav [--input entrada.wav] [--profile Baixo | --preset x.opb.json]
openpedalboard --preset meu.opb.json
openpedalboard --list-presets  # presets de fábrica (use o nome em --preset)
python -m openpedalboard       # alternativa
```

1. Abra **Áudio → Entrada e saída…** e escolha a interface, o canal onde a guitarra
   está ligada e a saída (fone/monitor).
2. Clique em **⏻ Áudio desligado** (ou `F5`) para ligar.
3. Ajuste o **Ganho** de entrada até o medidor IN ficar no verde/amarelo.
4. Monte o board: escolha o **Instrumento** na barra de ferramentas ou arraste pedais
   da biblioteca.

### Presets de fábrica

Menu **Presets → (estilo) → Clean / Drive base / Drive solo**. A barra de status mostra
a ideia do timbre e qual captura NAM + IR combina com ele, se você quiser trocar o
Overdrive/Fuzz por um amp de verdade. Salvar (`Ctrl+S`) depois de mexer pede um novo
arquivo, então os presets de fábrica nunca são sobrescritos.

Todos começam com **Low Cut + Noise Gate** para segurar zumbido de 60 Hz. Se ainda
ouvir zumbido quando para de tocar, suba o *Threshold* do gate; se o fim das notas
estiver sendo cortado, abaixe. Os volumes foram igualados (o *Drive solo* fica ~2 dB
acima da base). São timbres *inspirados* em estilos, não cópias de equipamentos.

```bash
openpedalboard --list-presets
openpedalboard --preset "metallica drive base"                 # abre já com o preset
openpedalboard --render solo.wav --preset "guns drive solo"    # testa sem placa de som
```

Para ajustar os 24 arquivos de uma vez, edite a tabela em
`tools/gerar_presets_fabrica.py` e rode `python tools/gerar_presets_fabrica.py`.

### Efeitos de voz

Menu **Presets → Voz: úteis** e **Voz: engraçados** (abaixo dos presets de guitarra).

| Voz: úteis | | Voz: engraçados | |
|---|---|---|---|
| Podcast / rádio | voz de locutor | Esquilo (gás hélio) | +9 semitons |
| Reunião limpa | corta ruído nas pausas | Monstro | −8 semitons, rosnado |
| Voz quente (canto) | comp + slapback + sala | Robô | ring mod 55 Hz + bits a menos |
| Locutor de estádio | eco + reverb enorme | Alienígena | pitch + ring mod + phaser |
| Telefone | 400 Hz–3,4 kHz | Demônio | você + você uma oitava abaixo |
| Walkie-talkie | faixa estreita + chiado | Eco no cânion | delay longo |
| Megafone | médios + distorção | Embaixo d'água · Bêbado · Fantasma · Videogame 8-bit | |

Todos começam com **Low Cut + Noise Gate** (ronco e ruído de fundo) e terminam com
**Volume + Limiter**, com volumes igualados: dá para trocar de efeito no meio da
conversa sem susto. Nenhum usa pedal de latência alta: o *Pitch Shifter* atrasa em
média metade da janela (12–25 ms nesses presets) e o resto é praticamente
instantâneo. O *Noise Gate* não é um redutor de ruído "inteligente": ele só fecha
quando você para de falar, então ajuste o *Threshold* ao seu microfone.

Pedais novos (categoria **Especiais**), que também servem na guitarra:
**Pitch Shifter** (−24 a +24 semitons, com *Mix* para harmonia), **Vibrato**,
**Ring Mod**, **Bitcrusher** e **High Cut** (passa-baixas, em *Equalização*).

```bash
openpedalboard --preset "esquilo"                                   # abre já com o efeito
openpedalboard --render robo.wav --input minha-voz.wav --preset robo  # testa sem placa
```

Para mudar os presets de voz, edite a tabela em `tools/gerar_presets_voz.py` e rode
`python tools/gerar_presets_voz.py`.

### Baixa latência no Linux

Com **PipeWire** (padrão nas distros atuais), rode pelo wrapper JACK e escolha
"JACK Audio Connection Kit" no diálogo de áudio:

```bash
pw-jack openpedalboard
```

Para fixar o buffer do PipeWire: `pw-metadata -n settings 0 clock.force-quantum 128`.
Buffers de 64–128 amostras a 48 kHz costumam funcionar bem. Se ouvir estalos (xruns
aumentando na barra de status), aumente o buffer.

### Modelos NAM e IRs

Baixe modelos em [ToneHunt](https://tonehunt.org) / [TONE3000](https://www.tone3000.com)
e use **Importar NAM / IR…** (`Ctrl+I`).

Os modelos rodam no motor nativo em C++ do plugin
[neural-amp-modeler-lv2](https://github.com/mikeoliphant/neural-amp-modeler-lv2),
hospedado pelo app (o `.nam` é passado ao plugin, como fazem Ardour/Carla/Reaper).
Um modelo *standard* usa cerca de 7% de um núcleo a 48 kHz. Para instalar (Linux):

```bash
sudo apt install build-essential cmake git python3-lilv liblilv-dev
git clone --recurse-submodules -j4 https://github.com/mikeoliphant/neural-amp-modeler-lv2
cd neural-amp-modeler-lv2/build
cmake .. -DCMAKE_BUILD_TYPE=Release -DUSE_NATIVE_ARCH=ON
make -j4
mkdir -p ~/.lv2 && cp -r neural_amp_modeler.lv2 ~/.lv2/
openpedalboard --check     # deve mostrar "✔ motor nativo C++ (neural-amp-modeler-lv2)"
```

O plugin não aparece em **Adicionar plugin LV2…** como efeito comum, porque precisa de
um modelo: use sempre o `Ctrl+I`. Suporta modelos WaveNet (standard, lite, feather,
nano, A2) e LSTM.

Dicas:

- Rode o áudio na taxa em que o modelo foi treinado (quase sempre 48 kHz); o plugin
  não faz reamostragem.
- Coloque um **Cab IR** depois do NAM quando o modelo for só do amplificador (sem caixa).
- Ao importar, o `.nam` ou o IR é **copiado para a biblioteca do app**, e o pedal e os
  presets passam a usar a cópia. Pode apagar o original (ex.: da pasta Downloads) sem
  quebrar nada. Reimportar o mesmo arquivo reaproveita a cópia; nomes iguais com
  conteúdo diferente viram `nome-2.wav`. Pastas da biblioteca:
  - Linux: `~/.local/share/OpenPedalBoard/library/{nam,ir}` (respeita `$XDG_DATA_HOME`)
  - macOS: `~/Library/Application Support/OpenPedalBoard/library/{nam,ir}`
  - Windows: `%APPDATA%\OpenPedalBoard\library\{nam,ir}`
  - Outro local: defina `OPENPEDALBOARD_DATA_DIR`.

  **Pedais → Abrir pasta da biblioteca** abre essa pasta. Plugins VST3/LV2 não são
  copiados (ficam onde foram instalados). Presets antigos que apontam para arquivos
  externos continuam abrindo; ao abrir, os arquivos são copiados para a biblioteca e
  basta salvar o preset para ele passar a usar as cópias.

## Arquitetura

```
src/openpedalboard/
├── app.py                # ponto de entrada (CLI + QApplication)
├── core/                 # lógica sem interface (testável)
│   ├── parameters.py     # Parameter: knob com escala linear/log
│   ├── pedal.py          # Pedal: classe base (process, bypass, serialização)
│   ├── chain.py          # PedalChain: cadeia thread-safe (snapshot p/ a thread de áudio)
│   ├── registry.py       # registro de pedais + PluginLoader (ponto de extensão)
│   ├── preset.py         # salvar/abrir presets JSON
│   ├── library.py        # biblioteca do app (cópias de NAM e IR importados)
│   └── profiles.py       # cadeias iniciais por instrumento
├── audio/
│   ├── devices.py        # listagem de dispositivos/host APIs (sounddevice/PortAudio)
│   └── engine.py         # AudioEngine: stream duplex → cadeia → saída
├── pedals/
│   ├── base.py           # PedalboardPedal: base para efeitos do Spotify pedalboard
│   ├── builtin.py        # pedais embutidos
│   ├── special.py        # pitch shifter, vibrato, ring mod, bitcrusher, high cut
│   ├── external.py       # loader de NAM, IR e VST3
│   ├── nam_lv2.py        # NAM nativo: hospeda o neural-amp-modeler-lv2
│   └── lv2.py            # host LV2 (lilv + urid:map, worker e options em ctypes)
├── render.py             # processamento offline (--render)
├── diagnostics.py        # --check
└── gui/                  # PySide6
    ├── main_window.py    # menus, barra de ferramentas, presets, áudio
    ├── board_widget.py   # o board: cabos, drag & drop
    ├── pedal_widget.py   # visual de cada pedal
    ├── knob.py           # knob desenhado à mão
    ├── library_panel.py  # biblioteca de pedais
    └── device_dialog.py  # seleção de entrada/saída
```

Fluxo de áudio: `sounddevice.Stream` (callback) → canal escolhido → ganho de entrada →
`PedalChain.process()` → volume master → limitação a ±1 → todos os canais de saída.
A cadeia é processada em mono (ou estéreo, com entrada estéreo).

### Criando um pedal

```python
import numpy as np
from openpedalboard.core.parameters import Parameter
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import registry

@registry.register
class MeuPedal(Pedal):
    type_id = "meu_pedal"
    display_name = "Meu Pedal"
    category = "drive"
    color = "#aa3355"

    def define_parameters(self):
        return [Parameter("gain", "Gain", 1, 20, 5)]

    def _process(self, audio: np.ndarray) -> np.ndarray:  # (canais, amostras) float32
        return np.tanh(audio * self.params["gain"].value).astype(np.float32)
```

Para um novo **formato de plugin** (ex.: LV2, CLAP), implemente um `PluginLoader`
(`extensions`, `is_available()`, `load(path)`) e chame `registry.register_loader(...)`.
Veja `pedals/lv2.py` como exemplo completo.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest
```

## Roadmap

- [x] Hospedar plugins **LV2** (via `lilv`)
- [ ] LV2: interface nativa do plugin e features `worker`/`options`/`state`
- [ ] Afinador
- [ ] Looper
- [ ] Bancos de presets e troca por MIDI (pedaleira controladora)
- [ ] Processamento estéreo completo (chorus/reverb estéreo para teclado)
- [x] NAM em C++ (via plugin neural-amp-modeler-lv2)
- [ ] Pacotes Flatpak / AppImage

## Licença

[GPL-3.0-or-later](LICENSE). O projeto usa o Spotify pedalboard (GPLv3), PySide6 (LGPLv3)
e sounddevice/PortAudio (MIT).

A logo e as variações (ícone, horizontal, monocromáticas, fundo escuro e vermelho) estão
em [`docs/brand/`](docs/brand/).
