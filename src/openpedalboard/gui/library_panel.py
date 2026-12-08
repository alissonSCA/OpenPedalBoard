"""Biblioteca de pedais: lista por categoria + importação de NAM/IR/VST3."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from openpedalboard.core.registry import CATEGORY_LABELS, registry
from openpedalboard.gui.pedal_widget import MIME_PEDAL_TYPE

TYPE_ROLE = Qt.ItemDataRole.UserRole + 1


class PedalTree(QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QTreeWidget.DragDropMode.DragOnly)
        self.populate()

    def populate(self) -> None:
        self.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for cls in registry.builtin_types():
            group = groups.get(cls.category)
            if group is None:
                group = QTreeWidgetItem([CATEGORY_LABELS.get(cls.category, cls.category)])
                group.setFlags(Qt.ItemFlag.ItemIsEnabled)
                groups[cls.category] = group
            item = QTreeWidgetItem([cls.display_name])
            item.setData(0, TYPE_ROLE, cls.type_id)
            item.setToolTip(0, cls.description)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            group.addChild(item)
        order = list(CATEGORY_LABELS)
        for key in sorted(groups, key=lambda k: order.index(k) if k in order else 99):
            self.addTopLevelItem(groups[key])
        self.expandAll()

    def mimeTypes(self):
        return [MIME_PEDAL_TYPE]

    def mimeData(self, items):
        mime = QMimeData()
        type_id = items[0].data(0, TYPE_ROLE) if items else None
        if type_id:
            mime.setData(MIME_PEDAL_TYPE, type_id.encode())
        return mime


class LibraryPanel(QWidget):
    addRequested = Signal(str)        # type_id
    importFileRequested = Signal()
    importBundleRequested = Signal()
    lv2Requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(210)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        title = QLabel("Biblioteca de pedais")
        title.setStyleSheet("font-weight: bold; font-size: 11pt;")
        layout.addWidget(title)

        self.tree = PedalTree()
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self.tree, 1)

        btn_file = QPushButton("Importar NAM / IR…")
        btn_file.setToolTip("Modelo .nam (amp/drive) ou resposta ao impulso .wav (gabinete)")
        btn_file.clicked.connect(self.importFileRequested)
        layout.addWidget(btn_file)
        btn_vst = QPushButton("Importar plugin VST3…")
        btn_vst.clicked.connect(self.importBundleRequested)
        layout.addWidget(btn_vst)
        btn_lv2 = QPushButton("Adicionar plugin LV2…")
        btn_lv2.setToolTip("Plugins LV2 instalados no sistema (Linux)")
        btn_lv2.clicked.connect(self.lv2Requested)
        layout.addWidget(btn_lv2)

        lines = []
        for loader in registry.loaders():
            ok, reason = loader.is_available()
            mark = "✔" if ok else "✖"
            if hasattr(loader, "short_status"):
                lines.append(f"{mark} {loader.format_name} — {loader.short_status()}")
                continue
            lines.append(f"{mark} {loader.format_name}" + ("" if ok else f" — {reason}"))
        status = QLabel("\n".join(lines))
        status.setWordWrap(True)
        status.setStyleSheet("color: #8a8f96; font-size: 8pt;")
        layout.addWidget(status)

    def _on_double_click(self, item, _column):
        type_id = item.data(0, TYPE_ROLE)
        if type_id:
            self.addRequested.emit(type_id)
