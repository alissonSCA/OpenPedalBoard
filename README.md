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
    para amplificadores e drives (dependência opcional, veja abaixo).
  - **IR de gabinete** (`.wav`, `.flac`, `.aiff`) — convolução com low/high cut.
  - **VST3** — qualquer plugin VST3 de efeito, com knobs automáticos e editor nativo.
  - **LV2** — ponto de extensão preparado (ainda não implementado).
- **Cadeias prontas por instrumento**: Guitarra, Baixo, Violão, Voz e Teclado.
- **Presets** em JSON (`.opb.json`), incluindo caminho dos arquivos NAM/IR/VST3 e o
  estado interno dos plugins VST3.
- Medidores de entrada/saída, ganho de entrada, volume master, latência, uso de CPU e xruns.

## Instalação

Requer Python 3.10+.

### Linux (Debian/Ubuntu/Mint)

```bash
sudo apt install python3-venv libportaudio2 libegl1
git clone https://github.com/alissonSCA/OpenPedalBoard.git
cd OpenPedalBoard
python3 -m venv .venv
source .venv/bin/activate
pip install -e .            # app básico
pip install -e ".[nam]"     # opcional: suporte a modelos NAM (instala PyTorch, ~1 GB)
```

Fedora: `sudo dnf install portaudio`. Arch: `sudo pacman -S portaudio`.

### Windows / macOS

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (macOS: source .venv/bin/activate)
pip install -e .
```

No Windows, para baixa latência use uma interface com driver **ASIO** ou WASAPI.

## Uso

```bash
openpedalboard                 # abre a interface
openpedalboard --list-devices  # lista dispositivos de áudio
openpedalboard --preset meu.opb.json
python -m openpedalboard       # alternativa
```

1. Abra **Áudio → Entrada e saída…** e escolha a interface, o canal onde a guitarra
   está ligada e a saída (fone/monitor).
2. Clique em **⏻ Áudio desligado** (ou `F5`) para ligar.
3. Ajuste o **Ganho** de entrada até o medidor IN ficar no verde/amarelo.
4. Monte o board: escolha o **Instrumento** na barra de ferramentas ou arraste pedais
   da biblioteca.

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
e use **Importar NAM / IR…**. Dicas:

- O NAM em Python usa PyTorch; modelos *standard* podem pesar na CPU. Prefira modelos
  *lite* / *feather* ou buffers maiores.
- Alternativa de alto desempenho: instale o plugin **NeuralAmpModeler VST3** e
  carregue-o com **Importar plugin VST3…**.
- Coloque um **Cab IR** depois do NAM quando o modelo for só do amplificador (sem caixa).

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
│   └── profiles.py       # cadeias iniciais por instrumento
├── audio/
│   ├── devices.py        # listagem de dispositivos/host APIs (sounddevice/PortAudio)
│   └── engine.py         # AudioEngine: stream duplex → cadeia → saída
├── pedals/
│   ├── base.py           # PedalboardPedal: base para efeitos do Spotify pedalboard
│   ├── builtin.py        # pedais embutidos
│   └── external.py       # NAM, IR, VST3 e o stub de LV2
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
Veja `LV2Loader` em `pedals/external.py` com sugestões usando `lilv`.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest
```

## Roadmap

- [ ] Hospedar plugins **LV2** (via `lilv`)
- [ ] Afinador
- [ ] Looper
- [ ] Bancos de presets e troca por MIDI (pedaleira controladora)
- [ ] Processamento estéreo completo (chorus/reverb estéreo para teclado)
- [ ] NAM em C++ (binding) para reduzir uso de CPU
- [ ] Pacotes Flatpak / AppImage

## Licença

[GPL-3.0-or-later](LICENSE). O projeto usa o Spotify pedalboard (GPLv3), PySide6 (LGPLv3)
e sounddevice/PortAudio (MIT).
