"""Presets de fábrica que vêm junto com o app (pasta ``presets/fabrica``)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from openpedalboard.core.preset import PRESET_EXTENSION

FACTORY_DIR = Path(__file__).resolve().parent.parent / "presets" / "fabrica"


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


def list_factory_presets(directory: Path = FACTORY_DIR) -> list[FactoryPreset]:
    """Presets na ordem dos arquivos (prefixo numérico define a ordem)."""
    presets = []
    for path in sorted(directory.glob(f"*{PRESET_EXTENSION}")):
        data = json.loads(path.read_text(encoding="utf-8"))
        group = data.get("group", "Outros")
        full = data.get("name", path.stem)
        name = full.split(" – ", 1)[1] if full.startswith(f"{group} – ") else full
        presets.append(FactoryPreset(group, name, path, data.get("description", ""),
                                     data.get("amp_suggestion", "")))
    return presets


def grouped_factory_presets(directory: Path = FACTORY_DIR) -> dict[str, list[FactoryPreset]]:
    groups: dict[str, list[FactoryPreset]] = {}
    for p in list_factory_presets(directory):
        groups.setdefault(p.group, []).append(p)
    return groups


def find_factory_preset(query: str, directory: Path = FACTORY_DIR) -> FactoryPreset | None:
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
