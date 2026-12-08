"""Registro de tipos de pedal e de formatos de plugin importáveis.

Este é o principal ponto de extensão do OpenPedalBoard:

* ``registry.register(MeuPedal)`` adiciona um pedal embutido à biblioteca.
* ``registry.register_loader(MeuLoader())`` ensina o app a importar um novo
  formato de arquivo (NAM, IR, VST3, e no futuro LV2, CLAP...).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from openpedalboard.core.pedal import Pedal

CATEGORY_LABELS: dict[str, str] = {
    "dynamics": "Dinâmica",
    "drive": "Drive / Distorção",
    "amp": "Amplificador",
    "cab": "Gabinete (IR)",
    "eq": "Equalização / Filtros",
    "modulation": "Modulação",
    "time": "Delay / Reverb",
    "fx": "Especiais (voz / lo-fi)",
    "utility": "Utilitários",
    "plugin": "Plugins externos",
}


class PluginLoader(ABC):
    """Carrega pedais a partir de arquivos externos."""

    #: Nome exibido, ex.: "Modelo NAM"
    format_name: str = ""
    #: Extensões aceitas (minúsculas, com ponto), ex.: (".nam",)
    extensions: tuple[str, ...] = ()
    #: ``type_id`` do pedal criado (usado para recarregar presets)
    pedal_type: str = ""
    #: True se o arquivo é um diretório/bundle (VST3 no Linux/macOS, LV2)
    is_bundle: bool = False

    def is_available(self) -> tuple[bool, str]:
        """Retorna (disponível, motivo). Ex.: dependência opcional ausente."""
        return True, ""

    def can_load(self, path: str | Path) -> bool:
        return Path(path).suffix.lower() in self.extensions

    @abstractmethod
    def load(self, path: str | Path) -> Pedal:
        """Cria um pedal a partir do arquivo."""

    def load_state(self, state: dict[str, Any]) -> Pedal:
        """Recria o pedal a partir do ``state`` salvo no preset."""
        return self.load(state["path"])

    def file_filter(self) -> str:
        patterns = " ".join(f"*{ext}" for ext in self.extensions)
        return f"{self.format_name} ({patterns})"


class PedalRegistry:
    def __init__(self) -> None:
        self._types: dict[str, type[Pedal]] = {}
        self._loaders: list[PluginLoader] = []

    # --- Pedais embutidos ------------------------------------------------
    def register(self, cls: type[Pedal]) -> type[Pedal]:
        """Registra um tipo de pedal. Pode ser usado como decorador."""
        if cls.type_id in self._types and self._types[cls.type_id] is not cls:
            raise ValueError(f"type_id duplicado: {cls.type_id}")
        self._types[cls.type_id] = cls
        return cls

    def pedal_types(self) -> list[type[Pedal]]:
        return list(self._types.values())

    def builtin_types(self) -> list[type[Pedal]]:
        """Pedais que podem ser criados sem arquivo externo."""
        return [cls for cls in self._types.values() if not getattr(cls, "requires_file", False)]

    def get_type(self, type_id: str) -> type[Pedal]:
        try:
            return self._types[type_id]
        except KeyError:
            raise KeyError(f"Tipo de pedal desconhecido: {type_id}") from None

    def create(self, type_id: str) -> Pedal:
        return self.get_type(type_id)()

    # --- Loaders de arquivos --------------------------------------------
    def register_loader(self, loader: PluginLoader) -> PluginLoader:
        self._loaders.append(loader)
        return loader

    def loaders(self) -> list[PluginLoader]:
        return list(self._loaders)

    def loader_for(self, path: str | Path) -> PluginLoader | None:
        for loader in self._loaders:
            if loader.can_load(path):
                return loader
        return None

    def load_file(self, path: str | Path) -> Pedal:
        loader = self.loader_for(path)
        if loader is None:
            raise ValueError(f"Formato não suportado: {Path(path).name}")
        ok, reason = loader.is_available()
        if not ok:
            raise RuntimeError(f"{loader.format_name} indisponível: {reason}")
        return loader.load(path)

    # --- Presets ---------------------------------------------------------
    def pedal_from_dict(self, data: dict[str, Any]) -> Pedal:
        """Recria um pedal salvo em preset (inclusive pedais baseados em arquivo)."""
        type_id = data["type"]
        state = data.get("state", {})
        if state.get("path") or state.get("uri"):
            for loader in self._loaders:
                if loader.pedal_type == type_id:
                    pedal = loader.load_state(state)
                    break
            else:
                raise KeyError(f"Nenhum loader para o tipo {type_id}")
        else:
            pedal = self.create(type_id)
        pedal.apply_dict(data)
        return pedal


registry = PedalRegistry()
