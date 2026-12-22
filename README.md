<p align="center">
  <img src="docs/logo-horizontal.png" alt="OpenPedalBoard" width="460">
</p>

# OpenPedalBoard

An **open source**, **cross-platform** (Linux first) virtual pedalboard written in Python.
Plug your guitar into your audio interface, build your chain by dragging pedals around, and play.
It also works for **bass, acoustic guitar, voice and keys**.

![Main window](docs/screenshot.png)

> Status: working skeleton (v0.1). The structure is ready to grow; see the
> [roadmap](#roadmap).
>
> The user interface is currently in Brazilian Portuguese. Menu and button names below are
> shown as they appear in the app, with a translation in parentheses.

## Features

- **Visual pedalboard**: pedals with knobs, LED and footswitch, connected by cables.
  Drag to reorder, drag from the library (or double-click) to add, right-click to
  remove or restore defaults.
- **Audio menu** (`Áudio → Entrada e saída…`, *Audio → Input and output*): audio system
  (JACK, ALSA, PulseAudio, WASAPI, ASIO, Core Audio), input and output device, instrument
  channel, stereo input, sample rate and buffer size.
- **Built-in pedals** (via [Spotify pedalboard](https://github.com/spotify/pedalboard)):
  Noise Gate, Compressor, Limiter, Clean Boost, Overdrive, Fuzz, **Amp** (preamp with
  4x oversampling and tone stack), 3-band EQ, Low Cut, Chorus, Phaser, Tremolo, Delay and
  Reverb.
- **Import open pedals and plugins**:
  - **NAM** (`.nam`): [Neural Amp Modeler](https://www.neuralampmodeler.com/) models
    for amps and drives, running on the native C++ engine of the
    [neural-amp-modeler-lv2](https://github.com/mikeoliphant/neural-amp-modeler-lv2)
    plugin (see below).
  - **Cabinet IR** (`.wav`, `.flac`, `.aiff`): convolution with low/high cut.
  - **VST3**: any VST3 effect plugin, with automatic knobs and the native editor.
  - **LV2**: plugins installed on the system (Linux), with search and automatic knobs
    (via `lilv`).
- **Ready-made chains per instrument**: Guitarra (guitar), Baixo (bass), Violão
  (acoustic guitar), Voz (voice) and Teclado (keys).
- **Presets are files in your presets folder**, loaded when the app starts: each user
  has their own, can organize them in subfolders and share them. Open, documented JSON
  format (`.opb.json`, with a JSON Schema), including NAM/IR/VST3 files (relative paths,
  so a folder of presets + IRs is portable). See [Presets](#presets) and
  [docs/preset-format.md](docs/preset-format.md).
- **Guitar tones** (**Presets → Timbres de guitarra**): 26 ready-made tones from clean to
  high gain (*Limpo de balada*, *Crunch britânico*, *Alto ganho apertado*, *Lead cantado
  com delay*…). Built with the Amp pedal + cabinet IRs made from scratch for the project,
  so they work without downloading anything.
- **Voice effects** (**Presets → Voz: úteis / Voz: engraçados**, *useful / funny voice*):
  podcast, clean meeting, telephone, megaphone… plus chipmunk, monster, robot, alien,
  demon and more. Made for live use, including video calls. See
  [Voice effects](#voice-effects).
- **Chromatic tuner** (`Ctrl+T` or the **♪ Afinador** button): note, needle in cents and
  LEDs, adjustable A4 reference (415–466 Hz). Like a tuner pedal, it mutes the output
  while you tune (*Mudo ao afinar* option). Detects from B0 (5-string bass) up to
  ~1.5 kHz, so it works for guitar, bass, acoustic guitar, voice and keys.
  To try it without a guitar: `openpedalboard --tune` (or `--tune file.wav`).
- **MIDI foot controller** (`Áudio → Pedal MIDI…`, *Audio → MIDI pedal*, `Ctrl+M`): switch
  presets and turn pedals on and off with your foot. See [MIDI foot controller](#midi-foot-controller).
- **Looper** with metronome, drum patterns and tap tempo (`Ctrl+K`): record a part, play over
  it, stack layers. It keeps playing while you change presets. See [Looper](#looper).
- Input/output meters, input gain, master volume, latency, CPU usage and xruns.

## Installation

### Ready-made installers (no Python needed)

Download the file for your system from the
[Releases page](https://github.com/alissonSCA/OpenPedalBoard/releases/latest):

| System | File | How to install |
|---|---|---|
| Linux (any distro) | `OpenPedalBoard-<version>-x86_64.AppImage` | `chmod +x OpenPedalBoard-*.AppImage` and double-click it (or run it from a terminal) |
| Ubuntu / Mint / Debian | `openpedalboard_<version>_amd64.deb` | `sudo apt install ./openpedalboard_*_amd64.deb`, then open it from the menu |
| Linux (folder) | `OpenPedalBoard-<version>-linux-x86_64.tar.gz` | extract it and run `OpenPedalBoard-<version>/openpedalboard` |
| Windows 10/11 (64-bit) | `OpenPedalBoard-<version>-windows-x64-setup.exe` | run the installer; it adds a Start menu shortcut |
| macOS (Apple Silicon) | `OpenPedalBoard-<version>-macos-arm64.dmg` | open it and drag OpenPedalBoard into Applications |

Notes:
- The Linux packages need glibc 2.35 or newer (Ubuntu 22.04+, Mint 21+, Debian 12+,
  Fedora 36+). PortAudio comes inside the package. For low latency, run it through
  PipeWire's JACK (`pw-jack openpedalboard`), see "Low latency on Linux".
- LV2 plugins (and NAM through the native LV2 engine) use the system's `lilv`:
  `sudo apt install python3-lilv liblilv-dev`. Everything else works without it.
- The Windows and macOS builds are not signed yet. Windows SmartScreen may say
  "Windows protected your PC": click **More info → Run anyway**. On macOS, the first time,
  right-click the app → **Open** (or run `xattr -dr com.apple.quarantine /Applications/OpenPedalBoard.app`).
- On Windows the installer also adds `openpedalboard-cli.exe` (same app, with a console)
  for options like `--check`, `--list-devices` and `--render`.

To build the installers yourself, see [packaging/README.md](packaging/README.md).

### From source

Requires Python 3.10+.

#### Linux (Debian/Ubuntu/Mint)

```bash
sudo apt install python3-venv libportaudio2 libegl1
sudo apt install python3-lilv liblilv-dev   # optional: LV2 plugins
git clone https://github.com/alissonSCA/OpenPedalBoard.git
cd OpenPedalBoard
python3 -m venv .venv
source .venv/bin/activate
pip install -e .            # basic app
# optional: NAM models with the native (C++) engine, see "NAM models and IRs"
```

Fedora: `sudo dnf install portaudio`. Arch: `sudo pacman -S portaudio`.

The first time you open the GUI, OpenPedalBoard adds itself to the applications menu
(launcher and icon in `~/.local/share`, no sudo). On Wayland this is what makes the dock
show the logo instead of a generic icon. You can also do it by hand:

```bash
openpedalboard --install-desktop     # install/update the launcher
openpedalboard --uninstall-desktop   # remove it (set OPENPEDALBOARD_NO_DESKTOP=1 to keep it from coming back)
```

#### Windows / macOS

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (macOS: source .venv/bin/activate)
pip install -e .
```

On Windows, use an interface with an **ASIO** or WASAPI driver for low latency.

## How to try it (from easiest to most complete)

After installing (section above), with the virtualenv activated:

**1. Check the installation (10 seconds)**

```bash
openpedalboard --check
```

Shows what is installed (effects, GUI, PortAudio, NAM, LV2) and how many audio
devices were found.

**2. Hear the effects without a guitar or sound card (the easiest)**

```bash
openpedalboard --render clean.wav --profile Vazio     # synthesized riff, no effects
openpedalboard --render guitar.wav                    # same riff through the "Guitarra" chain
openpedalboard --render bass.wav --profile Baixo
```

Open the `.wav` files in any player and compare. To use your own recording (e.g. a
clean guitar recorded on your phone): `--input my_recording.wav`. You can also use a
preset saved from the GUI: `--preset mine.opb.json`.

**3. Open the GUI (without playing yet)**

```bash
openpedalboard
```

Drag pedals, turn knobs, toggle the footswitch, save and open presets.

**4. Play live**

Plug the guitar into your audio interface, use headphones (avoids feedback) and run:

```bash
pw-jack openpedalboard
```

In **Áudio → Entrada e saída…** pick *JACK Audio Connection Kit*, your interface,
the guitar channel and the output. Click **⏻** and adjust **Ganho** (gain).

**5. External plugins**

- LV2: `sudo apt install swh-lv2 x42-plugins guitarix-lv2`, then
  **Adicionar plugin LV2…** (*Add LV2 plugin*, `Ctrl+L`).
- NAM: install the `neural-amp-modeler-lv2` plugin (see "NAM models and IRs"), download a
  `.nam` and use **Importar NAM / IR…** (*Import NAM / IR*, `Ctrl+I`).
- VST3: **Importar plugin VST3…** (*Import VST3 plugin*) and pick the `.vst3` folder.

## Usage

```bash
openpedalboard                 # open the GUI
openpedalboard --list-devices  # list audio devices
openpedalboard --check         # check dependencies
openpedalboard --render out.wav [--input in.wav] [--profile Baixo | --preset x.opb.json]
openpedalboard --preset mine.opb.json
openpedalboard --list-presets  # presets in your presets folder (use the name with --preset)
python -m openpedalboard       # alternative
```

1. Open **Áudio → Entrada e saída…** and pick your interface, the channel the guitar
   is plugged into and the output (headphones/monitors).
2. Click **⏻ Áudio desligado** (*audio off*, or press `F5`) to turn audio on.
3. Adjust the input **Ganho** (gain) until the IN meter sits in the green/yellow.
4. Build the board: pick the **Instrumento** (instrument) in the toolbar or drag pedals
   from the library.

### Presets

Presets are `.opb.json` files in your **presets folder**; the **Presets** menu is built
from it every time the app starts (or with **Presets → Recarregar presets da pasta**,
`Ctrl+R`). **Presets → Abrir pasta de presets** opens it:

- Linux: `~/.local/share/OpenPedalBoard/presets`
- macOS: `~/Library/Application Support/OpenPedalBoard/presets`
- Windows: `%APPDATA%\OpenPedalBoard\presets`

Files at the top of the folder show up under *Meus presets*; each subfolder is a
section of the menu (a "pack"). `Ctrl+S` saves to the preset you opened; *Salvar preset
como…* starts in the presets folder. To share, send the files (or a zipped folder with its
`ir/` files). The format is documented in [docs/preset-format.md](docs/preset-format.md).

The packs that come with the app (**Timbres de guitarra** and **Efeitos de
voz**) are copied into that folder the first time the app starts. After that they are
yours: edits are never overwritten and deleted presets don't come back
(**Presets → Restaurar presets que vêm com o app…** puts them back).

#### Guitar tones

| Group | Presets |
|---|---|
| Limpos | Limpo brilhante · Limpo de balada · Limpo com chorus fundo · Limpo com chorus anos 90 · Arpejos com chorus · Funk seco · Delay pontilhado |
| Crunch | Crunch de pouco ganho · Crunch britânico · Crunch setentista · Parede de guitarra · Crunch classe A · Amp pequeno no limite · Woman tone · Treble booster |
| Alto ganho | Alto ganho apertado · Alto ganho moderno · Distorção grunge · Oitava abaixo + drive |
| Solos | Lead cantado com delay · Lead de arpejo · Lead médio · Lead britânico · Lead de alto ganho · Fuzz macio espacial · Fuzz grosso de solo |

Every preset follows `Low Cut → Noise Gate → (pedals) → Amp → Cab IR → modulation →
delay → reverb → Limiter`, with matched levels (solos ~2 dB above rhythm parts). The
status bar shows what the tone is for and a playing tip. They are made from scratch (no
audio, tabs or gear captures from anyone): for an even more realistic tone, swap the
**Amp** for a NAM capture and the cabinet for a real IR. Presets named after songs or
artists are not shipped with the app; save your own in the presets folder.

The three cabinet IRs (`caixa-4x12-fechada`, `caixa-2x12-aberta`, `combo-1x12-limpo`)
are synthetic, generated by `tools/gerar_irs.py`, and released as CC0 like the presets.

```bash
openpedalboard --list-presets
openpedalboard --preset "lead britanico"                       # open with the preset loaded
openpedalboard --render solo.wav --preset "alto ganho apertado" # try it without a sound card
```

To change the shipped pack, edit the table in `tools/gerar_presets_guitarra.py`, run it,
and bump `version` in `pack.json` so existing users get the update.

### Voice effects

**Presets → Voz: úteis** (*useful*) and **Voz: engraçados** (*funny*) menus, below the
guitar presets.

| Useful (Voz: úteis) | | Funny (Voz: engraçados) | |
|---|---|---|---|
| Podcast / rádio | broadcast voice | Esquilo (gás hélio) — chipmunk | +9 semitones |
| Reunião limpa — clean meeting | cuts noise in pauses | Monstro — monster | −8 semitones, growl |
| Voz quente (canto) — warm vocals | comp + slapback + room | Robô — robot | 55 Hz ring mod + fewer bits |
| Locutor de estádio — stadium announcer | echo + huge reverb | Alienígena — alien | pitch + ring mod + phaser |
| Telefone — telephone | 400 Hz–3.4 kHz | Demônio — demon | you + you an octave below |
| Walkie-talkie | narrow band + hiss | Eco no cânion — canyon echo | long delay |
| Megafone — megaphone | mids + distortion | Embaixo d'água (underwater) · Bêbado (drunk) · Fantasma (ghost) · Videogame 8-bit | |

All of them start with **Low Cut + Noise Gate** (rumble and background noise) and end
with **Volume + Limiter**, with matched levels, so you can switch effects mid-call
without a jump in volume. None uses a high-latency pedal: the *Pitch Shifter* adds on
average half its window (12–25 ms in these presets) and everything else is practically
instant. The *Noise Gate* is not a "smart" noise reducer: it only closes when you stop
talking, so adjust its *Threshold* to your microphone.

New pedals (**Especiais** / *special* category) that also work on guitar:
**Pitch Shifter** (−24 to +24 semitones, with *Mix* for harmonies), **Vibrato**,
**Ring Mod**, **Bitcrusher** and **High Cut** (low-pass, under *Equalização*).

```bash
openpedalboard --preset "esquilo"                                   # open with the effect loaded
openpedalboard --render robot.wav --input my-voice.wav --preset robo  # try it without a sound card
```

To change the voice presets, edit the table in `tools/gerar_presets_voz.py` and run
`python tools/gerar_presets_voz.py`.

### MIDI foot controller

1. Plug the controller in and open **Áudio → Pedal MIDI…** (`Ctrl+M`). Pick it under
   *Entrada MIDI* (MIDI input).
2. Step on a switch: it shows up in the list. Choose what it does: next/previous preset,
   open a given preset, turn a pedal on/off, or open/close the tuner.
   **Holding** a switch, **double-pressing** it and pressing **two switches together** are
   learned the same way, each with its own action.
3. Click **Salvar** (*save*). The choices are kept in `midi.json` in the app's data folder.

Shortcut: right-click a pedal → **Controlar com pedal MIDI…** and step on the switch.

- Works with any controller that sends *Control change*, *Program change* or notes. The best
  setup is one *Control change* per switch, momentary: 127 when pressed, 0 when released. On
  the M-VAVE Chocolate (listed as `SINCO`), that is the *Manufacturer control* mode.
- A plain press acts at once, unless the same switch also has another gesture. Then the app
  has to wait to tell them apart: until you release the switch (hold, 0.6 s), up to 0.4 s
  (double press) or 0.12 s (two together).
- *Program change* has no "release", so those switches cannot be held.
- On the Chocolate, A+B and C+D are recognized by the device itself, which sends its own
  commands (24 and 25). They show up in the list as one more switch.
- "Delay" means the first Delay of whatever board is open, so a switch keeps working when
  the preset changes.
- Next/previous stays inside the current pack (section of the **Presets** menu).
- If the board has unsaved changes, the first press only warns in the status bar; press
  again within 4 seconds to switch without saving. Turning pedals on and off by foot does not
  count as a change.
- If the controller is unplugged, the app reconnects when it comes back.
- MIDI uses [rtmidi2](https://github.com/gesellkammer/rtmidi2), installed with the app where
  there is a ready-made package for it (Python 3.10 to 3.14; on Linux and Windows, 64-bit x86).

### Looper

Open it with **↻ Looper** in the toolbar (`Ctrl+K`). It records the sound *after* the pedals,
so you can record a clean part, switch to a lead preset and solo over it.

![Looper](docs/looper.png)

| Action | Keyboard | Chocolate |
|---|---|---|
| Record → play → overdub → play | `F6` | A |
| Stop | `F7` | B |
| Clear the loop (undo brings it back) | `Shift+F7` | hold B |
| Undo the last layer | `F8` | C |
| Tap tempo (stopped) / next recorded loop (playing) | `F9` | D |
| Next bank, even if empty | `Ctrl+1` to `Ctrl+4` pick one | hold D |
| Rhythm on/off | `F10` | |

- **Guided mode** (*Guiado*, the default): choose tempo and number of bars, listen to the
  count-in and play. The loop closes by itself. With *Com o pé*, you close it with your foot and
  the app snaps to the bar; a press up to 0.3 s late still counts for the bar that just ended.
- **Free mode** (*Livre*): no metronome. The loop starts and ends when you press. If the note came
  slightly before your foot, the app uses the note. It then works out the tempo, so that drums
  can join later.
- **Overdubs start with the bar**: press at any point and recording waits for the next one (a
  slightly late press still counts). *Opções* also has "right away" and "start of the loop".
  Overdubs end when you press.
- **4 banks**, one playing at a time (verse, chorus...). Switching waits for the end of the bar.
- **Rhythms**: metronome, rock, pop, ballad, blues shuffle, funk, metal and bossa nova,
  synthesized by the app. They are never recorded into the loop.
- **Opções** (*options*): count-in, when to stop, when to switch banks, export to WAV, and
  **latency calibration**. Calibrate once per audio interface if overdubs sound late or early.
- While the looper is open, a MIDI switch it uses stops doing its usual job; the others keep
  theirs. Both sets are edited in **Áudio → Pedal MIDI…**, where a switch can also open the looper.
- Loops last up to 5 minutes each and live in memory: they are lost when you close the app.

### Low latency on Linux

With **PipeWire** (the default on current distros), run through the JACK wrapper and pick
"JACK Audio Connection Kit" in the audio dialog:

```bash
pw-jack openpedalboard
```

To pin the PipeWire buffer size: `pw-metadata -n settings 0 clock.force-quantum 128`.
Buffers of 64–128 samples at 48 kHz usually work well. If you hear clicks (xruns
going up in the status bar), increase the buffer.

### NAM models and IRs

Download models from [ToneHunt](https://tonehunt.org) / [TONE3000](https://www.tone3000.com)
and use **Importar NAM / IR…** (`Ctrl+I`).

Models run on the native C++ engine of the
[neural-amp-modeler-lv2](https://github.com/mikeoliphant/neural-amp-modeler-lv2) plugin,
hosted by the app (the `.nam` is passed to the plugin, as Ardour/Carla/Reaper do).
A *standard* model uses about 7% of one core at 48 kHz. To install it (Linux):

```bash
sudo apt install build-essential cmake git python3-lilv liblilv-dev
git clone --recurse-submodules -j4 https://github.com/mikeoliphant/neural-amp-modeler-lv2
cd neural-amp-modeler-lv2/build
cmake .. -DCMAKE_BUILD_TYPE=Release -DUSE_NATIVE_ARCH=ON
make -j4
mkdir -p ~/.lv2 && cp -r neural_amp_modeler.lv2 ~/.lv2/
openpedalboard --check     # should show "✔ motor nativo C++ (neural-amp-modeler-lv2)"
```

The plugin does not show up in **Adicionar plugin LV2…** as a regular effect, because it
needs a model: always use `Ctrl+I`. It supports WaveNet models (standard, lite, feather,
nano, A2) and LSTM.

Tips:

- Run audio at the sample rate the model was trained at (almost always 48 kHz); the
  plugin does not resample.
- Put a **Cab IR** after the NAM when the model is amp-only (no cabinet).
- On import, the `.nam` or IR is **copied into the app's library**, and the pedal and
  presets use the copy from then on. You can delete the original (e.g. from Downloads)
  without breaking anything. Re-importing the same file reuses the copy; same names with
  different content become `name-2.wav`. Library folders:
  - Linux: `~/.local/share/OpenPedalBoard/library/{nam,ir}` (honors `$XDG_DATA_HOME`)
  - macOS: `~/Library/Application Support/OpenPedalBoard/library/{nam,ir}`
  - Windows: `%APPDATA%\OpenPedalBoard\library\{nam,ir}`
  - Somewhere else: set `OPENPEDALBOARD_DATA_DIR`.

  **Pedais → Abrir pasta da biblioteca** (*Pedals → Open library folder*) opens that
  folder. VST3/LV2 plugins are not copied (they stay where they were installed). Old
  presets that point to external files still open; when opened, the files are copied
  into the library, and saving the preset makes it use the copies.

## Architecture

```
src/openpedalboard/
├── app.py                # entry point (CLI + QApplication)
├── branding.py           # app icon and Linux .desktop launcher
├── core/                 # GUI-free logic (testable)
│   ├── parameters.py     # Parameter: knob with linear/log scale
│   ├── pedal.py          # Pedal: base class (process, bypass, serialization)
│   ├── chain.py          # PedalChain: thread-safe chain (snapshot for the audio thread)
│   ├── registry.py       # pedal registry + PluginLoader (extension point)
│   ├── preset.py         # save/open JSON presets (.opb.json)
│   ├── preset_library.py # user presets folder: shipped packs, listing, search
│   ├── midi.py           # MIDI: what each controller switch does (midi.json)
│   ├── library.py        # app library (copies of imported NAM and IR files)
│   └── profiles.py       # starting chains per instrument
├── audio/
│   ├── devices.py        # device/host API listing (sounddevice/PortAudio)
│   ├── engine.py         # AudioEngine: duplex stream → chain → output
│   ├── looper.py         # Looper: recording, layers, banks, latency compensation
│   ├── rhythm.py         # metronome, drum patterns and sounds, tap tempo
│   └── midi_input.py     # system MIDI input (rtmidi2)
├── pedals/
│   ├── base.py           # PedalboardPedal: base for Spotify pedalboard effects
│   ├── builtin.py        # built-in pedals
│   ├── amp.py            # Amp: preamp with 4x oversampling + tone stack
│   ├── special.py        # pitch shifter, vibrato, ring mod, bitcrusher, high cut
│   ├── external.py       # NAM, IR and VST3 loader
│   ├── nam_lv2.py        # native NAM: hosts neural-amp-modeler-lv2
│   └── lv2.py            # LV2 host (lilv + urid:map, worker and options via ctypes)
├── presets/              # preset packs shipped with the app (data, copied to the user folder)
├── render.py             # offline processing (--render)
├── diagnostics.py        # --check
└── gui/                  # PySide6
    ├── main_window.py    # menus, toolbar, presets, audio
    ├── board_widget.py   # the board: cables, drag & drop
    ├── pedal_widget.py   # how each pedal looks
    ├── knob.py           # hand-drawn knob
    ├── library_panel.py  # pedal library
    ├── looper_widget.py  # looper bar and latency calibration
    ├── midi_controller.py # reads MIDI and reconnects the controller
    ├── midi_dialog.py    # MIDI input selection and MIDI learn
    └── device_dialog.py  # input/output selection
```

Audio flow: `sounddevice.Stream` (callback) → selected channel → input gain →
`PedalChain.process()` → `Looper.process()` → master volume → clip to ±1 → every output channel.
The chain is processed in mono (or stereo, with stereo input).

### Writing a pedal

```python
import numpy as np
from openpedalboard.core.parameters import Parameter
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import registry

@registry.register
class MyPedal(Pedal):
    type_id = "my_pedal"
    display_name = "My Pedal"
    category = "drive"
    color = "#aa3355"

    def define_parameters(self):
        return [Parameter("gain", "Gain", 1, 20, 5)]

    def _process(self, audio: np.ndarray) -> np.ndarray:  # (channels, samples) float32
        return np.tanh(audio * self.params["gain"].value).astype(np.float32)
```

For a new **plugin format** (e.g. LV2, CLAP), implement a `PluginLoader`
(`extensions`, `is_available()`, `load(path)`) and call `registry.register_loader(...)`.
See `pedals/lv2.py` for a complete example.

## Development

```bash
pip install -e ".[dev]"
pytest
```

## Roadmap

- [x] Host **LV2** plugins (via `lilv`)
- [ ] LV2: native plugin UI and `worker`/`options`/`state` features
- [x] Tuner
- [x] Looper with metronome, rhythms and tap tempo
- [ ] Looper: drums from MusicXML, simultaneous tracks, saving loops
- [x] MIDI foot controller: switch presets, turn pedals on and off
- [ ] Preset banks
- [ ] Full stereo processing (stereo chorus/reverb for keys)
- [x] NAM in C++ (via the neural-amp-modeler-lv2 plugin)
- [ ] Flatpak / AppImage packages

## License

[GPL-3.0-or-later](LICENSE). The project uses Spotify pedalboard (GPLv3), PySide6 (LGPLv3),
sounddevice/PortAudio (MIT) and rtmidi2 (MIT).

The logo and its variants (icon, horizontal, monochrome, dark and red backgrounds) are
in [`docs/brand/`](docs/brand/).
