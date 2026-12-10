"""Funções usadas pelos geradores de pacotes de presets (``tools/gerar_*.py``)."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import openpedalboard.pedals  # noqa: F401  registra os pedais
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset import PRESET_EXTENSION, save_preset
from openpedalboard.core.preset_library import BUNDLED_DIR
from openpedalboard.core.registry import registry


def pack_dir(name: str) -> Path:
    return BUNDLED_DIR / name


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("'", "")).strip("-")


def build(spec) -> PedalChain:
    """``spec``: lista de ``(type_id, nome, {param: valor})``.

    ``type_id`` pode ser um ``Path`` (arquivo de IR/NAM carregado no lugar).
    """
    chain = PedalChain()
    pedals = []
    for type_id, name, params in spec:
        pedal = registry.load_file(type_id) if isinstance(type_id, Path) \
            else registry.create(type_id)
        pedal.name = name
        for key, value in params.items():
            pedal.set_param(key, value)
        pedals.append(pedal)
    chain.replace_all(pedals)
    return chain


def clear_presets(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"*{PRESET_EXTENSION}"):
        old.unlink()


def write_preset(chain: PedalChain, folder: Path, filename: str, name: str,
                 metadata: dict) -> Path:
    path = folder / f"{filename}{PRESET_EXTENSION}"
    save_preset(chain, path, name, metadata)
    return path


def write_pack_info(folder: Path, info: dict) -> None:
    (folder / "pack.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
