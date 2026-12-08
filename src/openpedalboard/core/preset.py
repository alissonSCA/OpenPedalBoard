"""Salvar e abrir presets (JSON)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.registry import PedalRegistry
from openpedalboard.core.registry import registry as default_registry

PRESET_VERSION = 1
PRESET_EXTENSION = ".opb.json"


def chain_to_dict(chain: PedalChain, name: str = "") -> dict[str, Any]:
    return {
        "format": "openpedalboard-preset",
        "version": PRESET_VERSION,
        "name": name,
        "pedals": [pedal.to_dict() for pedal in chain],
    }


def save_preset(chain: PedalChain, path: str | Path, name: str = "") -> None:
    data = chain_to_dict(chain, name or Path(path).stem)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_preset_dict(
    chain: PedalChain, data: dict[str, Any], registry: PedalRegistry = default_registry
) -> list[str]:
    """Substitui a cadeia pelo preset. Retorna avisos de pedais que falharam."""
    if data.get("format") != "openpedalboard-preset":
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
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return load_preset_dict(chain, data, registry)
