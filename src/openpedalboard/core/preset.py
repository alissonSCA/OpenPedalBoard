"""Salvar e abrir presets (``.opb.json``).

O formato está documentado em ``docs/preset-format.md`` e descrito por um
JSON Schema (``docs/openpedalboard-preset.schema.json``), para que outras
ferramentas possam ler e gerar presets.

Arquivos usados por pedais (IR, NAM...) podem ter caminho **relativo à pasta
do preset**: assim uma pasta com o preset e seus arquivos pode ser copiada
para outra máquina ou compartilhada sem quebrar.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.registry import PedalRegistry
from openpedalboard.core.registry import registry as default_registry

FORMAT_ID = "openpedalboard-preset"
PRESET_VERSION = 1
PRESET_EXTENSION = ".opb.json"
SCHEMA_URL = ("https://raw.githubusercontent.com/alissonSCA/OpenPedalBoard/main/docs/"
              "openpedalboard-preset.schema.json")
#: Campos descritivos opcionais que são preservados ao salvar de novo
METADATA_KEYS = ("group", "description", "notes", "author", "license", "instrument", "tags")


def chain_to_dict(chain: PedalChain, name: str = "",
                  metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "$schema": SCHEMA_URL,
        "format": FORMAT_ID,
        "version": PRESET_VERSION,
        "name": name,
    }
    for key in METADATA_KEYS:
        if metadata and metadata.get(key):
            data[key] = metadata[key]
    data["pedals"] = [pedal.to_dict() for pedal in chain]
    return data


def _relativize(data: dict[str, Any], base: Path) -> None:
    """Arquivos dentro da pasta do preset (ou abaixo dela) viram caminho relativo."""
    base = base.resolve()
    for item in data.get("pedals", []):
        state = item.get("state") or {}
        path = state.get("path")
        if not path or "://" in path:
            continue
        try:
            rel = Path(path).resolve().relative_to(base)
        except (ValueError, OSError):
            continue
        state["path"] = rel.as_posix()


def _absolutize(data: dict[str, Any], base: Path) -> None:
    for item in data.get("pedals", []):
        state = item.get("state") or {}
        path = state.get("path")
        if path and "://" not in path and not os.path.isabs(path) and not path.startswith("~"):
            state["path"] = str((base / path).resolve())


def save_preset(chain: PedalChain, path: str | Path, name: str = "",
                metadata: dict[str, Any] | None = None) -> None:
    path = Path(path)
    default = path.name[: -len(PRESET_EXTENSION)] if path.name.endswith(PRESET_EXTENSION) \
        else path.stem
    data = chain_to_dict(chain, name or default, metadata)
    _relativize(data, path.parent)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_preset(path: str | Path) -> dict[str, Any]:
    """Lê o JSON do preset com os caminhos de arquivo já resolvidos."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        _absolutize(data, path.parent)
    return data


def metadata_of(data: dict[str, Any]) -> dict[str, Any]:
    return {k: data[k] for k in METADATA_KEYS if data.get(k)}


def load_preset_dict(
    chain: PedalChain, data: dict[str, Any], registry: PedalRegistry = default_registry
) -> list[str]:
    """Substitui a cadeia pelo preset. Retorna avisos de pedais que falharam."""
    if not isinstance(data, dict) or data.get("format") != FORMAT_ID:
        raise ValueError("Arquivo não é um preset do OpenPedalBoard")
    pedals, warnings = [], []
    for item in data.get("pedals", []):
        try:
            pedals.append(registry.pedal_from_dict(item))
        except Exception as exc:  # noqa: BLE001 - preset continua mesmo se um pedal falhar
            warnings.append(f"{item.get('name', item.get('type'))}: {exc}")
    chain.replace_all(pedals)
    return warnings


def load_preset(
    chain: PedalChain, path: str | Path, registry: PedalRegistry = default_registry
) -> list[str]:
    return load_preset_dict(chain, read_preset(path), registry)
