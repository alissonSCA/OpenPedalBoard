"""O pedalboard: pedais lado a lado ligados por cabos, com arrastar e soltar."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLayout, QScrollArea, QWidget

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.registry import registry
from openpedalboard.gui.pedal_widget import MIME_PEDAL_TYPE, MIME_PEDAL_UID, PedalWidget


class Jack(QLabel):
    """Plug de entrada/saída nas pontas do board."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setFixedSize(56, 56)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            "background: qradialgradient(cx:0.5, cy:0.5, fx:0.5, fy:0.5, radius:0.5,"
            " stop:0 #111, stop:0.45 #111, stop:0.5 #c9a227, stop:0.8 #7a6012, stop:1 #333);"
            "border-radius: 28px; color: #fff; font-weight: bold; font-size: 9pt;"
        )


class BoardCanvas(QWidget):
    chainEdited = Signal()
    midiRequested = Signal(object)

    def __init__(self, chain: PedalChain, parent=None):
        super().__init__(parent)
        self.chain = chain
        self.widgets: dict[str, PedalWidget] = {}
        self._drop_index: int | None = None
        self.setAcceptDrops(True)
        self.setMinimumHeight(340)

        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(24, 30, 24, 30)
        # o board cresce com a cadeia (e a barra de rolagem aparece) em vez de
        # espremer os pedais uns sobre os outros quando a janela é estreita
        self.row.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.row.setSpacing(28)
        self.input_jack = Jack("IN")
        self.output_jack = Jack("OUT")
        self.hint = QLabel(
            "Arraste pedais da biblioteca para cá\nou dê duplo clique em um pedal da lista"
        )
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setStyleSheet("color: #8a8f96; font-size: 12pt;")
        chain.add_listener(self.rebuild)
        self.rebuild()

    # --- Sincronização com o modelo ------------------------------------
    def rebuild(self) -> None:
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        alive = {p.uid for p in self.chain}
        for uid in list(self.widgets):
            if uid not in alive:
                self.widgets.pop(uid).deleteLater()

        self.row.addWidget(self.input_jack, alignment=Qt.AlignmentFlag.AlignVCenter)
        if len(self.chain) == 0:
            self.row.addWidget(self.hint, 1)
        for pedal in self.chain:
            widget = self.widgets.get(pedal.uid)
            if widget is None:
                widget = PedalWidget(pedal)
                widget.removeRequested.connect(self._remove)
                widget.changed.connect(self.chainEdited)
                widget.midiRequested.connect(self.midiRequested)
                self.widgets[pedal.uid] = widget
            self.row.addWidget(widget, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.row.addWidget(self.output_jack, alignment=Qt.AlignmentFlag.AlignVCenter)
        if len(self.chain):
            self.row.addStretch(1)
        self.update()

    def _remove(self, pedal) -> None:
        self.chain.remove(pedal)
        self.chainEdited.emit()

    def ordered_widgets(self) -> list[PedalWidget]:
        return [self.widgets[p.uid] for p in self.chain if p.uid in self.widgets]

    # --- Drag & drop ------------------------------------------------------
    def _index_at(self, x: float) -> int:
        for i, widget in enumerate(self.ordered_widgets()):
            if x < widget.geometry().center().x():
                return i
        return len(self.chain)

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasFormat(MIME_PEDAL_UID) or mime.hasFormat(MIME_PEDAL_TYPE):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self._drop_index = self._index_at(event.position().x())
        self.update()
        event.acceptProposedAction()

    def dragLeaveEvent(self, _event):
        self._drop_index = None
        self.update()

    def dropEvent(self, event):
        mime = event.mimeData()
        index = self._index_at(event.position().x())
        self._drop_index = None
        if mime.hasFormat(MIME_PEDAL_UID):
            uid = bytes(mime.data(MIME_PEDAL_UID)).decode()
            pedal = next((p for p in self.chain if p.uid == uid), None)
            if pedal is not None:
                if self.chain.index_of(pedal) < index:
                    index -= 1
                self.chain.move(pedal, index)
        elif mime.hasFormat(MIME_PEDAL_TYPE):
            type_id = bytes(mime.data(MIME_PEDAL_TYPE)).decode()
            self.chain.add(registry.create(type_id), index)
        self.chainEdited.emit()
        event.acceptProposedAction()

    # --- Desenho: tapete do board e cabos ---------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())

        bg = QLinearGradient(r.topLeft(), r.bottomLeft())
        bg.setColorAt(0, QColor("#2b2b2b"))
        bg.setColorAt(1, QColor("#1a1a1a"))
        p.fillRect(r, bg)
        # trilhos metálicos
        p.setPen(Qt.PenStyle.NoPen)
        for y in (r.height() * 0.3, r.height() * 0.7):
            p.setBrush(QColor(255, 255, 255, 12))
            p.drawRect(QRectF(0, y - 6, r.width(), 12))

        # cabos entre os elementos
        points = [self.input_jack.geometry()] + [w.geometry() for w in self.ordered_widgets()]
        points.append(self.output_jack.geometry())
        pen = QPen(QColor("#0d0d0d"), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        for a, b in zip(points, points[1:], strict=False):
            start = QPointF(a.right(), a.center().y())
            end = QPointF(b.left(), b.center().y())
            path = QPainterPath(start)
            sag = 18.0
            path.cubicTo(start + QPointF(10, sag), end + QPointF(-10, sag), end)
            p.setPen(pen)
            p.drawPath(path)
            p.setPen(QPen(QColor("#3a3a3a"), 2))
            p.drawPath(path)

        if self._drop_index is not None:
            widgets = self.ordered_widgets()
            if widgets:
                if self._drop_index < len(widgets):
                    x = widgets[self._drop_index].geometry().left() - 14
                else:
                    x = widgets[-1].geometry().right() + 14
            else:
                x = self.input_jack.geometry().right() + 14
            p.setPen(QPen(QColor("#3a9ad9"), 4))
            p.drawLine(QPointF(x, 20), QPointF(x, r.height() - 20))
        p.end()


class BoardWidget(QScrollArea):
    """Área rolável horizontalmente contendo o :class:`BoardCanvas`."""

    def __init__(self, chain: PedalChain, parent=None):
        super().__init__(parent)
        self.canvas = BoardCanvas(chain)
        self.setWidget(self.canvas)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
