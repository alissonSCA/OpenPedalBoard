"""Ícone do aplicativo (Qt)."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon

from openpedalboard.branding import icon_files


def app_icon() -> QIcon:
    """QIcon com todos os tamanhos, para o Qt escolher o mais nítido em cada lugar."""
    icon = QIcon()
    for size, path in icon_files().items():
        icon.addFile(str(path), QSize(size, size))
    return icon
