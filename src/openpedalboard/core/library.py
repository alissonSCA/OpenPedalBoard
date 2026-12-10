"""Biblioteca de arquivos do app: cópias dos modelos NAM e IRs importados.

Ao importar um ``.nam`` ou um IR, o arquivo é copiado para uma pasta gerenciada
pelo OpenPedalBoard e o pedal (e o preset) passa a apontar para a cópia. Assim,
apagar o original (ex.: da pasta Downloads) não quebra pedais nem presets.

Local padrão (pode ser trocado com a variável ``OPENPEDALBOARD_DATA_DIR``):

* Linux:   ``$XDG_DATA_HOME/OpenPedalBoard`` (``~/.local/share/OpenPedalBoard``)
* macOS:   ``~/Library/Application Support/OpenPedalBoard``
* Windows: ``%APPDATA%\\OpenPedalBoard``

Dentro dela: ``library/nam/`` e ``library/ir/``.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
from pathlib import Path
from typing import Any

APP_DIR_NAME = "OpenPedalBoard"
ENV_DATA_DIR = "OPENPEDALBOARD_DATA_DIR"
#: Chave do ``state`` do preset com o caminho relativo à biblioteca (ex.: "nam/x.nam")
STATE_KEY = "library"


def data_dir() -> Path:
    """Pasta de dados do usuário para o OpenPedalBoard (multiplataforma)."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_DIR_NAME


def library_dir() -> Path:
    return data_dir() / "library"


def kind_dir(kind: str) -> Path:
    return library_dir() / kind


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_inside(path: str | Path, folder: str | Path) -> bool:
    try:
        Path(path).expanduser().resolve().relative_to(Path(folder).expanduser().resolve())
    except ValueError:
        return False
    return True


def is_in_library(path: str | Path) -> bool:
    return is_inside(path, library_dir())


def relative_name(path: str | Path) -> str | None:
    """Caminho relativo à biblioteca (com ``/``), ou None se estiver fora dela."""
    try:
        rel = Path(path).expanduser().resolve().relative_to(library_dir().resolve())
    except ValueError:
        return None
    return rel.as_posix()


def _find_duplicate(src: Path, folder: Path) -> Path | None:
    """Procura na pasta um arquivo com o mesmo conteúdo de ``src``."""
    if not folder.is_dir():
        return None
    size = src.stat().st_size
    candidates = [
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() == src.suffix.lower() and p.stat().st_size == size
    ]
    if not candidates:
        return None
    # o arquivo com o mesmo nome primeiro: caso mais comum (reimportar o mesmo arquivo)
    candidates.sort(key=lambda p: p.name != src.name)
    src_hash = _sha256(src)
    for candidate in candidates:
        if _sha256(candidate) == src_hash:
            return candidate
    return None


def _free_name(folder: Path, name: str) -> Path:
    """``nome.ext``, ``nome-2.ext``, ``nome-3.ext``... o primeiro que não existir."""
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while target.exists():
        target = folder / f"{stem}-{n}{suffix}"
        n += 1
    return target


def import_file(path: str | Path, kind: str) -> tuple[Path, bool]:
    """Copia ``path`` para ``library/<kind>/`` e retorna (caminho da cópia, copiou?).

    * Arquivo já dentro da biblioteca: retorna o próprio caminho.
    * Mesmo conteúdo já importado antes: reaproveita a cópia existente.
    * Nome repetido com conteúdo diferente: salva como ``nome-2.ext`` etc.
    """
    src = Path(path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {src}")
    if is_in_library(src):
        return src, False
    folder = kind_dir(kind)
    existing = _find_duplicate(src, folder)
    if existing is not None:
        return existing.resolve(), False
    folder.mkdir(parents=True, exist_ok=True)
    target = _free_name(folder, src.name)
    tmp = target.with_name(target.name + ".part")
    shutil.copy2(src, tmp)
    os.replace(tmp, target)
    return target.resolve(), True


def resolve_state_path(state: dict[str, Any], kind: str | None = None) -> str:
    """Escolhe o arquivo de um pedal salvo em preset.

    Ordem: caminho salvo (presets antigos com caminho externo continuam
    funcionando) → caminho relativo à biblioteca (preset levado para outra
    máquina/usuário) → arquivo com o mesmo nome em ``library/<kind>/``.
    Se nada existir, devolve o caminho salvo para o erro citar o original.
    """
    saved = state.get("path") or ""
    if saved and Path(saved).expanduser().exists():
        return saved
    rel = state.get(STATE_KEY)
    if rel:
        candidate = library_dir() / rel
        if candidate.exists():
            return str(candidate)
    if kind and saved:
        name = saved.replace("\\", "/").rsplit("/", 1)[-1]  # aceita preset do Windows
        candidate = kind_dir(kind) / name
        if candidate.exists():
            return str(candidate)
    return saved
