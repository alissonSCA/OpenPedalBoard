"""Widget visual de um pedal: corpo colorido, knobs, LED e footswitch."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from openpedalboard.core.pedal import Pedal
from openpedalboard.gui.knob import Knob
from openpedalboard.gui.style import text_color_for

MIME_PEDAL_UID = "application/x-openpedalboard-pedal-uid"
MIME_PEDAL_TYPE = "application/x-openpedalboard-pedal-type"

KNOB_CELL = 62
BODY_HEIGHT = 270


class Footswitch(QPushButton):
    """Botão redondo metálico (liga/desliga o pedal)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Liga/desliga (bypass)")
        self.setStyleSheet(
            """
            QPushButton { border-radius: 23px; border: 3px solid #2a2a2a;
              background: qradialgradient(cx:0.4, cy:0.35, radius:0.8,
                 stop:0 #f4f4f4, stop:0.6 #a9a9a9, stop:1 #5c5c5c); }
            QPushButton:pressed { background: qradialgradient(cx:0.5, cy:0.5, radius:0.8,
                 stop:0 #bdbdbd, stop:1 #4a4a4a); }
            """
        )


class PedalWidget(QWidget):
    """Representação de um :class:`Pedal` no board."""

    removeRequested = Signal(object)
    changed = Signal()
    midiRequested = Signal(object)

    def __init__(self, pedal: Pedal, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pedal = pedal
        self._press_pos: QPoint | None = None
        self.text_color = text_color_for(pedal.color)
        self.knobs: dict[str, Knob] = {}

        n = len(pedal.params)
        cols = 1 if n <= 1 else 2 if n <= 4 else 3
        self.setFixedSize(max(140, cols * KNOB_CELL + 24), BODY_HEIGHT if n <= 6 else 360)
        self.setToolTip(pedal.description or pedal.display_name)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 28, 12, 12)
        layout.setSpacing(4)

        grid = QGridLayout()
        grid.setSpacing(2)
        for i, (key, param) in enumerate(pedal.params.items()):
            cell = QVBoxLayout()
            cell.setSpacing(0)
            knob = Knob(param.to_normalized(), param.to_normalized(param.default))
            knob.accent = QColor("#ffffff") if self.text_color.lightness() > 128 else QColor("#222")
            knob.setToolTip(f"{param.label}: {param.display()}")
            knob.valueChanged.connect(lambda v, k=key: self._on_knob(k, v))
            label = QLabel(param.label)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet(
                f"color: {self.text_color.name()}; font-size: 8pt; font-weight: bold;"
            )
            cell.addWidget(knob, alignment=Qt.AlignmentFlag.AlignHCenter)
            cell.addWidget(label)
            grid.addLayout(cell, i // cols, i % cols)
            self.knobs[key] = knob
        layout.addLayout(grid)
        layout.addStretch(1)

        self.name_label = QLabel(pedal.name)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_label.setWordWrap(True)
        self.name_label.setStyleSheet(
            f"color: {self.text_color.name()}; font-size: 11pt; font-weight: 800;"
            "letter-spacing: 1px;"
        )
        layout.addWidget(self.name_label)

        self.footswitch = Footswitch()
        self.footswitch.setChecked(pedal.enabled)
        self.footswitch.toggled.connect(self._on_toggle)
        layout.addWidget(self.footswitch, alignment=Qt.AlignmentFlag.AlignHCenter)

    # --- Ações ----------------------------------------------------------
    def _on_knob(self, key: str, normalized: float) -> None:
        param = self.pedal.params[key]
        self.pedal.set_param(key, param.from_normalized(normalized))
        self.knobs[key].setToolTip(f"{param.label}: {param.display()}")
        self.changed.emit()

    def _on_toggle(self, on: bool) -> None:
        self.pedal.enabled = on
        self.update()
        self.changed.emit()

    def sync_from_model(self) -> None:
        for key, knob in self.knobs.items():
            knob.setValue(self.pedal.params[key].to_normalized(), emit=False)
        self.footswitch.blockSignals(True)
        self.footswitch.setChecked(self.pedal.enabled)
        self.footswitch.blockSignals(False)
        self.name_label.setText(self.pedal.name)
        self.update()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        toggle = menu.addAction("Desligar" if self.pedal.enabled else "Ligar")
        reset = menu.addAction("Restaurar padrões")
        editor = None
        if getattr(self.pedal, "has_editor", False):
            editor = menu.addAction("Abrir editor do plugin…")
        learn = menu.addAction("Controlar com pedal MIDI…")
        menu.addSeparator()
        remove = menu.addAction("Remover pedal")
        chosen = menu.exec(event.globalPos())
        if chosen is toggle:
            self.footswitch.toggle()
        elif chosen is reset:
            for key, param in self.pedal.params.items():
                self.pedal.set_param(key, param.default)
            self.sync_from_model()
            self.changed.emit()
        elif editor is not None and chosen is editor:
            self.pedal.show_editor()
            self.sync_from_model()
        elif chosen is learn:
            self.midiRequested.emit(self.pedal)
        elif chosen is remove:
            self.removeRequested.emit(self.pedal)

    # --- Arrastar para reordenar ---------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self._press_pos is None:
            return
        if (event.position().toPoint() - self._press_pos).manhattanLength() < (
            QApplication.startDragDistance()
        ):
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_PEDAL_UID, self.pedal.uid.encode())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(self._press_pos)
        self._press_pos = None
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event):
        self._press_pos = None

    # --- Desenho --------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        base = QColor(self.pedal.color)

        # sombra
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawRoundedRect(body.translated(3, 4), 12, 12)

        grad = QLinearGradient(body.topLeft(), body.bottomRight())
        grad.setColorAt(0, base.lighter(125))
        grad.setColorAt(1, base.darker(130))
        p.setBrush(grad)
        p.setPen(QPen(base.darker(180), 2))
        p.drawRoundedRect(body, 12, 12)

        # parafusos
        p.setBrush(QColor("#9a9a9a"))
        p.setPen(QPen(QColor("#444"), 1))
        for x, y in ((10, 10), (body.width() - 8, 10), (10, body.height() - 6),
                     (body.width() - 8, body.height() - 6)):
            p.drawEllipse(QRectF(x - 3, y - 3, 6, 6))

        # LED
        on = self.pedal.enabled
        led = QColor("#ff2a2a") if on else QColor("#4a1010")
        if on:
            p.setBrush(QColor(255, 40, 40, 70))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(body.center().x() - 10, 4, 20, 20))
        p.setBrush(led)
        p.setPen(QPen(QColor("#200"), 1))
        p.drawEllipse(QRectF(body.center().x() - 5, 9, 10, 10))

        if not on:  # escurece o pedal em bypass
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawRoundedRect(body, 12, 12)
        p.end()
