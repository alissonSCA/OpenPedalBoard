"""Presets de fábrica que vêm junto com o app.

* ``presets/fabrica`` – timbres de guitarra (gerados por
  ``tools/gerar_presets_fabrica.py``);
* ``presets/voz`` – efeitos de voz, úteis e engraçados (gerados por
  ``tools/gerar_presets_voz.py``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from openpedalboard.core.preset import PRESET_EXTENSION

PRESETS_ROOT = Path(__file__).resolve().parent.parent / "presets"
FACTORY_DIR = PRESETS_ROOT / "fabrica"
VOICE_DIR = PRESETS_ROOT / "voz"
ALL_DIRS = (FACTORY_DIR, VOICE_DIR)


@dataclass(frozen=True)
class FactoryPreset:
    group: str
    name: str  # variação: "Clean", "Drive base", "Drive solo"
    path: Path
    description: str = ""
    amp_suggestion: str = ""

    @property
    def title(self) -> str:
        return f"{self.group} – {self.name}"


def _paths(directory: Path | None) -> list[Path]:
    dirs = ALL_DIRS if directory is None else (directory,)
    return [p for d in dirs for p in sorted(d.glob(f"*{PRESET_EXTENSION}"))]


def list_factory_presets(directory: Path | None = None) -> list[FactoryPreset]:
    """Presets na ordem dos arquivos (prefixo numérico define a ordem).

    Sem ``directory``, lista guitarra e depois voz.
    """
    presets = []
    for path in _paths(directory):
        data = json.loads(path.read_text(encoding="utf-8"))
        group = data.get("group", "Outros")
        full = data.get("name", path.stem)
        name = full.split(" – ", 1)[1] if full.startswith(f"{group} – ") else full
        presets.append(FactoryPreset(group, name, path, data.get("description", ""),
                                     data.get("amp_suggestion", "")))
    return presets


def grouped_factory_presets(directory: Path | None = None) -> dict[str, list[FactoryPreset]]:
    groups: dict[str, list[FactoryPreset]] = {}
    for p in list_factory_presets(directory):
        groups.setdefault(p.group, []).append(p)
    return groups


def find_factory_preset(query: str, directory: Path | None = None) -> FactoryPreset | None:
    """Procura pelo nome do arquivo ou título, sem diferenciar maiúsculas.

    Ex.: ``"metallica drive solo"`` ou ``"05-3"``.
    """
    words = query.lower().replace("–", " ").replace("/", " ").split()
    if not words:
        return None
    for p in list_factory_presets(directory):
        haystack = f"{p.path.name} {p.title}".lower()
        if all(w in haystack for w in words):
            return p
    return None
