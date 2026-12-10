# Preset format (`.opb.json`)

OpenPedalBoard presets are plain JSON files. They live in the user's **presets folder**
and are read when the app starts (and again with **Presets → Recarregar presets da
pasta**, `Ctrl+R`). Nothing about presets is hard-coded in the app.

The format is described by a JSON Schema:
[`openpedalboard-preset.schema.json`](openpedalboard-preset.schema.json).

## Why not an existing format?

We looked for an open, host-independent format for an *effect chain* and did not find
one that fits:

- **LV2 presets** (`lv2:Preset`) and **VST3 `.vstpreset`** store the state of *one*
  plugin, not a chain.
- **MOD pedalboards** (`.pedalboard` bundles) are open, but they are LV2/Turtle (RDF)
  graphs that reference LV2 plugin URIs, so they only make sense when every pedal is an
  LV2 plugin. Most OpenPedalBoard pedals are built-ins.
- **Carla** (`.carxp`), Guitarix (`.gx`) and DAW projects are tied to their own host.

So the preset stays a small JSON document, versioned (`"version": 1`), documented here
and validated by a standard JSON Schema, so that other tools can read and write it.

## Example

```json
{
  "$schema": "https://raw.githubusercontent.com/alissonSCA/OpenPedalBoard/main/docs/openpedalboard-preset.schema.json",
  "format": "openpedalboard-preset",
  "version": 1,
  "name": "Lead cantado com delay",
  "group": "Solos",
  "description": "Lead saturado e melódico, com boost para sustentar e delay de ~430 ms.",
  "notes": "Dica: captador da ponte.",
  "author": "OpenPedalBoard",
  "license": "CC0-1.0",
  "instrument": "guitarra",
  "tags": ["solo"],
  "pedals": [
    {"type": "noise_gate", "name": "Noise Gate", "enabled": true,
     "params": {"threshold_db": -50, "release_ms": 80}, "state": {}},
    {"type": "amp", "name": "Amp", "enabled": true,
     "params": {"gain_db": 40, "bass_db": 1, "mid_db": 4, "treble_db": 0,
                "presence_db": 1, "tight_hz": 110, "level_db": -1.4}, "state": {}},
    {"type": "ir", "name": "Caixa 4x12", "enabled": true,
     "params": {"mix": 1, "low_cut_hz": 70, "high_cut_hz": 9000, "level_db": 0},
     "state": {"path": "ir/caixa-4x12-fechada.wav"}}
  ]
}
```

| Field | Required | Meaning |
|---|---|---|
| `format` | yes | Always `"openpedalboard-preset"`. |
| `version` | yes | Format version, currently `1`. |
| `pedals` | yes | The chain, in signal order. |
| `name` | no | Name in the menu (defaults to the file name). |
| `group` | no | Submenu inside the pack (defaults to the subfolder). |
| `description`, `notes` | no | Shown in the status bar when the preset is opened. |
| `author`, `license`, `instrument`, `tags` | no | Metadata for sharing. Use an SPDX license id. |

Each pedal has `type`, `name`, `enabled`, `params` (knob values in real units: dB, Hz,
ms, 0–1) and `state`. Unknown params are ignored and values are clamped to the knob
range, so a preset made with a newer version still opens.

### Files used by pedals (IR, NAM)

`state.path` may be **relative to the folder of the preset file**. Keep the IRs/NAM
models next to the presets (for example in an `ir/` subfolder) and the whole folder can
be zipped and shared. When you save a preset, files inside its folder are written with
relative paths automatically.

## Presets folder

| System | Folder |
|---|---|
| Linux | `~/.local/share/OpenPedalBoard/presets` (honors `$XDG_DATA_HOME`) |
| macOS | `~/Library/Application Support/OpenPedalBoard/presets` |
| Windows | `%APPDATA%\OpenPedalBoard\presets` |
| Anywhere | set `OPENPEDALBOARD_DATA_DIR` (presets go in its `presets/` subfolder) |

```
presets/
├── my-tone.opb.json             → Presets › Meus presets
├── guitarra/                    → a "pack": one section in the menu
│   ├── pack.json                  {"name", "version", "author", "license", "description"}
│   ├── ir/caixa-4x12-fechada.wav
│   └── 401-lead-cantado-com-delay.opb.json   ("group" → submenu)
└── friends/john/solo.opb.json   → section "friends", submenu "john"
```

- Files and folders starting with `.` or `_` are ignored.
- Inside a pack, presets are sorted by file name (use a numeric prefix to order them).
- Files that are not valid presets are skipped (and logged).

### Packs that ship with the app

The app ships two packs as data (`src/openpedalboard/presets/`): **Timbres de
guitarra** and **Efeitos de voz**. On first start they are **copied** into the presets
folder; from then on they are your files:

- a preset you edited is never overwritten;
- a preset you deleted is not brought back;
- when a new app version ships a pack with a higher `version`, only the files you did
  not touch are updated.

**Presets → Restaurar presets que vêm com o app…** puts every shipped preset back (your
own presets are not touched).

## Sharing

To share presets, share the files (or a zipped folder with its `ir/`/`nam/` files and a
`pack.json`). Whoever receives them drops them into their presets folder and uses
**Recarregar presets da pasta**. Only share IRs/NAM models whose license allows it.

Presets named after songs or artists are not shipped in this repository; keep and share
those as your own files.
