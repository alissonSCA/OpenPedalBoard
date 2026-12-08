"""Navegador dos plugins LV2 instalados no sistema."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from openpedalboard.pedals.lv2 import LV2Host, LV2PluginInfo
from openpedalboard.pedals.nam_lv2 import NAM_LV2_URI

URI_ROLE = Qt.ItemDataRole.UserRole + 1


class LV2Dialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Adicionar plugin LV2")
        self.resize(560, 520)
        self.plugins: list[LV2PluginInfo] = LV2Host.get().list_plugins()

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar (ex.: reverb, overdrive, gate)…")
        self.show_all = QCheckBox("Mostrar também os não suportados")
        self.list = QListWidget()
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #8a8f96;")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Adicionar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.show_all)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.info)
        layout.addWidget(buttons)

        self.search.textChanged.connect(self._fill)
        self.show_all.toggled.connect(self._fill)
        self.list.currentItemChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        self._fill()

    def _fill(self) -> None:
        text = self.search.text().strip().lower()
        self.list.clear()
        shown = 0
        for info in self.plugins:
            if not info.supported and not self.show_all.isChecked():
                continue
            if text and text not in info.name.lower() and text not in info.uri.lower():
                continue
            item = QListWidgetItem(f"{info.name}   ({info.audio_in}→{info.audio_out})")
            item.setData(URI_ROLE, info.uri)
            item.setToolTip(info.uri)
            if not info.supported:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setText(f"{info.name} — {info.reason}")
            elif info.uri == NAM_LV2_URI:  # precisa de um modelo: entra pelo Ctrl+I
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setText(f"{info.name} — instalado ✔ (use Importar NAM / IR…, Ctrl+I)")
            self.list.addItem(item)
            shown += 1
        total = sum(p.supported for p in self.plugins)
        self.info.setText(
            f"{total} plugins utilizáveis de {len(self.plugins)} instalados."
            if self.plugins else
            "Nenhum plugin LV2 encontrado. Instale, por exemplo: "
            "sudo apt install swh-lv2 x42-plugins guitarix-lv2"
        )

    def _on_select(self, item, _previous) -> None:
        if item is not None:
            self.info.setText(item.data(URI_ROLE) or "")

    def selected_uri(self) -> str | None:
        item = self.list.currentItem()
        return item.data(URI_ROLE) if item is not None else None
