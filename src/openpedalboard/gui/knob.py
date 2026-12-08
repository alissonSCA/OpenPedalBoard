"""Knob giratório desenhado à mão, no estilo de pedal."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

START_ANGLE = 225.0  # graus (posição 0)
SWEEP = 270.0        # amplitude do giro


class Knob(QWidget):
    """Knob com valor normalizado 0..1.

    Arraste para cima/baixo (Shift = ajuste fino), use a roda do mouse ou
    clique duplo para voltar ao padrão.
    """

    valueChanged = Signal(float)

    def __init__(self, value: float = 0.5, default: float = 0.5, size: int = 44,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = value
        self._default = default
        self._drag_y: float | None = None
        self.accent = QColor("#f2f2f2")
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)

    def value(self) -> float:
        return self._value

    def setValue(self, value: float, emit: bool = True) -> None:
        value = min(1.0, max(0.0, value))
        if abs(value - self._value) < 1e-6:
            return
        self._value = value
        self.update()
        if emit:
            self.valueChanged.emit(value)

    # --- Interação ------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_y = event.position().y()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_y is None:
            return
        dy = self._drag_y - event.position().y()
        self._drag_y = event.position().y()
        fine = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        self.setValue(self._value + dy / (800.0 if fine else 150.0))
        event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_y = None
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.setValue(self._default)
        event.accept()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120.0
        self.setValue(self._value + steps * 0.02)
        event.accept()

    # --- Desenho --------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        rect = QRectF(4, 4, side - 8, side - 8)
        center = rect.center()
        radius = rect.width() / 2

        # trilha de valor
        p.setPen(QPen(QColor(0, 0, 0, 90), 3))
        p.drawArc(rect.adjusted(-2, -2, 2, 2), int((START_ANGLE - SWEEP) * 16), int(SWEEP * 16))
        p.setPen(QPen(self.accent, 3))
        p.drawArc(rect.adjusted(-2, -2, 2, 2), int(START_ANGLE * 16),
                  int(-SWEEP * self._value * 16))

        # corpo do knob
        grad = QRadialGradient(center - QPointF(radius * 0.3, radius * 0.3), radius * 1.4)
        grad.setColorAt(0, QColor("#5a5a5a"))
        grad.setColorAt(1, QColor("#111111"))
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(grad)
        p.drawEllipse(rect.adjusted(3, 3, -3, -3))

        # ponteiro
        angle = math.radians(START_ANGLE - SWEEP * self._value)
        inner = radius * 0.25
        outer = radius * 0.8
        p.setPen(QPen(QColor("#ffffff"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(
            QPointF(center.x() + inner * math.cos(angle), center.y() - inner * math.sin(angle)),
            QPointF(center.x() + outer * math.cos(angle), center.y() - outer * math.sin(angle)),
        )
        p.end()
