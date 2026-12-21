"""Pasta de presets do usuário.

Os presets **não ficam no código**: são arquivos ``.opb.json`` numa pasta do
usuário, lidos quando o app abre (e de novo em *Presets → Recarregar*).
Cada usuário tem os seus, pode editar, apagar, criar subpastas e trocar
arquivos com outras pessoas.

Local (dentro da pasta de dados do app, veja :mod:`openpedalboard.core.library`):

* Linux:   ``~/.local/share/OpenPedalBoard/presets``
* macOS:   ``~/Library/Application Support/OpenPedalBoard/presets``
* Windows: ``%APPDATA%\\OpenPedalBoard\\presets``

Organização::

    presets/
    ├── meu-timbre.opb.json          → Presets › Meus presets
    ├── guitarra/                    → um "pacote" (seção no menu)
    │   ├── pack.json                  nome, autor, licença, versão (opcional)
    │   ├── ir/caixa-4x12.wav          arquivos usados pelos presets
    │   └── lead-britanico.opb.json    "group" no JSON vira submenu
    └── voz/ ...

Pacotes que vêm com o app (``openpedalboard/presets/<pacote>``) são
**copiados** para essa pasta na primeira vez que o app abre. Depois disso os
arquivos são do usuário: o app nunca sobrescreve um preset que ele mudou e
não recoloca um que ele apagou. Quando uma versão nova do app traz um pacote
com ``version`` maior, só os arquivos que o usuário não mexeu são atualizados.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from openpedalboard.core import library
from openpedalboard.core.preset import FORMAT_ID, PRESET_EXTENSION

log = logging.getLogger(__name__)

#: Pacotes que acompanham o app (dados, não código)
BUNDLED_DIR = Path(__file__).resolve().parent.parent / "presets"
PACK_FILE = "pack.json"
#: Registro dos pacotes já instalados (na raiz da pasta de presets)
STATE_FILE = ".pacotes-instalados.json"
MY_PRESETS = "Meus presets"


def presets_dir() -> Path:
    return library.data_dir() / "presets"


# ------------------------------------------------------------ Pacotes do app
def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pack_info(folder: Path) -> dict:
    try:
        return json.loads((folder / PACK_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def bundled_packs() -> list[Path]:
    if not BUNDLED_DIR.is_dir():
        return []
    return sorted(p for p in BUNDLED_DIR.iterdir() if (p / PACK_FILE).is_file())


def _files(folder: Path) -> dict[str, Path]:
    return {p.relative_to(folder).as_posix(): p for p in sorted(folder.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def install_bundled_packs(root: Path | None = None, force: bool = False) -> list[str]:
    """Copia os pacotes do app para a pasta do usuário. Retorna os pacotes alterados.

    ``force=True`` (menu *Restaurar presets do app*) recoloca todos os arquivos
    dos pacotes, sobrescrevendo os que o usuário mudou. Arquivos criados pelo
    usuário nunca são apagados.
    """
    root = presets_dir() if root is None else root
    root.mkdir(parents=True, exist_ok=True)
    state_path = root / STATE_FILE
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    changed = []
    for pack in bundled_packs():
        version = int(read_pack_info(pack).get("version", 1))
        record = state.get(pack.name)
        if record and record.get("version", 0) >= version and not force:
            continue
        old_hashes: dict[str, str] = (record or {}).get("files", {})
        new_hashes: dict[str, str] = {}
        target_dir = root / pack.name
        bundled = _files(pack)
        for rel, src in bundled.items():
            target = target_dir / rel
            digest = _sha256(src)
            if target.exists():
                untouched = old_hashes.get(rel) == _sha256(target)
                if not (force or untouched):  # o usuário mudou: fica como está
                    continue
            elif record and rel in old_hashes and not force:
                continue  # o usuário apagou: respeita
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
            new_hashes[rel] = digest
        # arquivos de uma versão antiga do pacote que saíram dele e não foram mexidos
        for rel, digest in old_hashes.items():
            target = target_dir / rel
            if rel not in bundled and target.is_file() and _sha256(target) == digest:
                target.unlink()
        files = {rel: h for rel, h in old_hashes.items() if rel in bundled}
        files.update(new_hashes)
        state[pack.name] = {"version": version, "files": files}
        changed.append(pack.name)
    if changed:
        state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")
    return changed


# ---------------------------------------------------------------- Listagem
@dataclass(frozen=True)
class PresetEntry:
    section: str  # pacote (pasta de 1º nível) ou "Meus presets"
    group: str    # submenu
    name: str
    path: Path
    description: str = ""
    notes: str = ""

    @property
    def title(self) -> str:
        return self.name


def _entry(path: Path, root: Path) -> PresetEntry | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("Preset ignorado (%s): %s", path, exc)
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT_ID:
        return None
    parts = path.relative_to(root).parts
    if len(parts) == 1:
        section = MY_PRESETS
        default_group = MY_PRESETS
    else:
        info = read_pack_info(root / parts[0])
        section = info.get("name") or parts[0]
        default_group = " / ".join(parts[1:-1]) or section
    group = data.get("group") or default_group
    name = data.get("name") or path.name[: -len(PRESET_EXTENSION)]
    return PresetEntry(section, group, name, path, data.get("description", ""),
                       data.get("notes") or data.get("amp_suggestion", ""))


def list_presets(root: Path | None = None) -> list[PresetEntry]:
    """Todos os presets da pasta: "Meus presets" (raiz) primeiro, depois cada pacote.

    Dentro de um pacote a ordem é a dos nomes de arquivo (use prefixo numérico).
    Pastas e arquivos que começam com ``.`` ou ``_`` são ignorados.
    """
    root = presets_dir() if root is None else root
    if not root.is_dir():
        return []
    paths = [p for p in root.rglob(f"*{PRESET_EXTENSION}")
             if not any(part.startswith((".", "_")) for part in p.relative_to(root).parts)]
    paths.sort(key=lambda p: (len(p.relative_to(root).parts) > 1, p.relative_to(root).as_posix()))
    entries = (_entry(p, root) for p in paths)
    return [e for e in entries if e is not None]


def neighbor(current: Path | None, step: int, root: Path | None = None) -> PresetEntry | None:
    """Preset seguinte (``step=1``) ou anterior (``-1``) no mesmo pacote, dando a volta no fim.

    Se ``current`` não está na pasta de presets, começa pelo primeiro pacote.
    """
    entries = list_presets(root)
    if not entries:
        return None
    here = current.resolve() if current is not None else None
    section = next((e.section for e in entries if e.path.resolve() == here), None)
    if section is None:
        pack = [e for e in entries if e.section == entries[0].section]
        return pack[0 if step > 0 else -1]
    pack = [e for e in entries if e.section == section]
    index = next(i for i, e in enumerate(pack) if e.path.resolve() == here)
    return pack[(index + step) % len(pack)]


def grouped_presets(root: Path | None = None) -> dict[str, dict[str, list[PresetEntry]]]:
    """``{seção: {grupo: [presets]}}`` na ordem de :func:`list_presets`."""
    sections: dict[str, dict[str, list[PresetEntry]]] = {}
    for entry in list_presets(root):
        sections.setdefault(entry.section, {}).setdefault(entry.group, []).append(entry)
    return sections


def _normalize(text: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    for ch in "–-/'’()":
        text = text.replace(ch, " " if ch not in "'’" else "")
    return text


def find_preset(query: str, root: Path | None = None) -> PresetEntry | None:
    """Procura pelo nome do arquivo ou do preset, sem acentos nem maiúsculas.

    Ex.: ``"lead britanico"`` acha "Lead britânico".
    """
    words = _normalize(query).split()
    if not words:
        return None
    for entry in list_presets(root):
        haystack = _normalize(f"{entry.path.name} {entry.group} {entry.name}")
        if all(w in haystack for w in words):
            return entry
    return None
