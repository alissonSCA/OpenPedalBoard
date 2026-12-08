"""Painel do afinador: nota grande, agulha em cents e LEDs, no estilo de pedal."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from openpedalboard.audio.tuner import NoteReading, Tuner

GREEN = QColor("#2ecc71")
YELLOW = QColor("#f1c40f")
RED = QColor("#e74c3c")
DIM = QColor("#3a3e44")

# Afinações de referência mostradas como dica (nota -> corda).
GUITAR_STRINGS = {"E2": "6ª", "A2": "5ª", "D3": "4ª", "G3": "3ª", "B3": "2ª", "E4": "1ª"}
BASS_STRINGS = {"B0": "B", "E1": "4ª", "A1": "3ª", "D2": "2ª", "G2": "1ª"}


def _color_for(cents: float) -> QColor:
    a = abs(cents)
    if a <= 3:
        return GREEN
    if a <= 15:
        return YELLOW
    return RED


class TunerDisplay(QWidget):
    """Mostrador: arco de -50 a +50 cents com agulha, nota no centro."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.reading: NoteReading | None = None
        self._needle = 0.0        # posição animada da agulha, em cents
        self._fade = 0.0          # 1 = leitura fresca, cai até 0 sem sinal
        self.muted = True
        self.setMinimumSize(360, 190)

    def set_reading(self, reading: NoteReading | None) -> None:
        if reading is not None:
            self.reading = reading
            self._fade = 1.0
            # Agulha com inércia leve, como um afinador de ponteiro.
            self._needle += (reading.cents - self._needle) * 0.45
        else:
            self._fade = max(0.0, self._fade - 0.06)
            if self._fade == 0.0:
                self.reading = None
                self._needle *= 0.8
        self.update()

    def paintEvent(self, event):  # noqa: ARG002
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0, QColor("#202428"))
        bg.setColorAt(1, QColor("#111315"))
        p.setPen(QPen(QColor("#454a51"), 2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 12, 12)

        cx, cy = w / 2, h * 0.86
        radius = min(w * 0.42, h * 0.72)
        sweep = 70.0  # graus para cada lado

        def point(cents: float, r: float) -> QPointF:
            ang = math.radians(90 - cents / 50.0 * sweep)
            return QPointF(cx + r * math.cos(ang), cy - r * math.sin(ang))

        # Marcas de escala
        for c in range(-50, 51, 5):
            major = c % 25 == 0
            col = _color_for(c) if self.reading else DIM
            if not major and c != 0:
                col = col.darker(160)
            p.setPen(QPen(col, 3 if major else 1.5))
            p.drawLine(point(c, radius), point(c, radius - (14 if major else 8)))
        p.setPen(QColor("#8a8f96"))
        p.setFont(QFont(self.font().family(), 8))
        for c in (-50, -25, 25, 50):
            pt = point(c, radius + 12)
            p.drawText(QRectF(pt.x() - 16, pt.y() - 8, 32, 16), Qt.AlignmentFlag.AlignCenter,
                       f"{c:+d}")

        reading = self.reading
        in_tune = reading is not None and reading.in_tune
        color = _color_for(self._needle) if reading else DIM

        # Setas de direção (♭ apertar / ♯ afrouxar) e LED central
        led_r = 9
        for side, active in ((-1, reading is not None and self._needle < -3),
                             (1, reading is not None and self._needle > 3)):
            x = cx + side * 46
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(RED if active else DIM.darker(130))
            tri = [QPointF(x - side * 8, 22), QPointF(x + side * 8, 30), QPointF(x - side * 8, 38)]
            p.drawPolygon(tri)
        p.setBrush(GREEN if in_tune else DIM.darker(130))
        p.drawEllipse(QPointF(cx, 30), led_r, led_r)

        # Nota
        note_font = QFont(self.font().family(), int(h * 0.24))
        note_font.setBold(True)
        p.setFont(note_font)
        p.setPen(color.lighter(110) if reading else QColor("#5c6168"))
        text = reading.note if reading else "—"
        p.drawText(QRectF(0, h * 0.24, w, h * 0.34), Qt.AlignmentFlag.AlignCenter, text)
        if reading:
            p.setFont(QFont(self.font().family(), int(h * 0.08)))
            p.drawText(QRectF(cx + w * 0.12, h * 0.40, 60, h * 0.2),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       str(reading.octave))

        # Agulha
        p.setPen(QPen(color if reading else QColor("#5c6168"), 3, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy), point(max(-50.0, min(50.0, self._needle)), radius - 4))
        p.setBrush(QColor("#c9a227"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), 6, 6)

        # Rodapé: frequência / cents / corda
        p.setFont(QFont(self.font().family(), 9))
        p.setPen(QColor("#b8bcc2"))
        if reading:
            hint = GUITAR_STRINGS.get(reading.label) or BASS_STRINGS.get(reading.label)
            info = f"{reading.frequency:.1f} Hz  ·  {reading.cents:+.0f} cents"
            if hint:
                info += f"  ·  corda {hint}"
        else:
            info = "Toque uma nota…"
        p.drawText(QRectF(8, h - 22, w - 16, 18), Qt.AlignmentFlag.AlignCenter, info)
        if self.muted:
            p.setPen(RED)
            p.setFont(QFont(self.font().family(), 8, QFont.Weight.Bold))
            p.drawText(QRectF(12, 10, 80, 16), Qt.AlignmentFlag.AlignLeft, "● MUDO")
        p.end()


class TunerPanel(QWidget):
    """Mostrador + controles (referência A4, mudo). Atualiza ~25 vezes por segundo."""

    closeRequested = Signal()
    muteChanged = Signal(bool)

    def __init__(self, tuner_provider, parent=None):
        """``tuner_provider`` é uma função que devolve o :class:`Tuner` atual."""
        super().__init__(parent)
        self._tuner_provider = tuner_provider
        self.setObjectName("TunerPanel")
        self.setStyleSheet("#TunerPanel { background: #16181a; border-bottom: 1px solid #333; }")

        self.display = TunerDisplay()

        title = QLabel("AFINADOR")
        title.setStyleSheet("font-weight: bold; letter-spacing: 2px; color: #c9a227;")
        self.mute_box = QCheckBox("Mudo ao afinar")
        self.mute_box.setChecked(True)
        self.mute_box.toggled.connect(self._on_mute)
        self.a4_spin = QSpinBox()
        self.a4_spin.setRange(415, 466)
        self.a4_spin.setValue(440)
        self.a4_spin.setSuffix(" Hz")
        self.a4_spin.setPrefix("A4 = ")
        self.a4_spin.valueChanged.connect(self._on_a4)
        close = QPushButton("Fechar (Ctrl+T)")
        close.clicked.connect(self.closeRequested)
        self.status = QLabel()
        self.status.setStyleSheet("color: #8a8f96; font-size: 8pt;")
        self.status.setWordWrap(True)

        side = QVBoxLayout()
        side.addWidget(title)
        side.addWidget(self.mute_box)
        side.addWidget(self.a4_spin)
        side.addWidget(self.status)
        side.addStretch(1)
        side.addWidget(close)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addStretch(1)
        layout.addWidget(self.display, 3)
        layout.addLayout(side)
        layout.addStretch(1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def tuner(self) -> Tuner:
        return self._tuner_provider()

    def _on_mute(self, on: bool) -> None:
        self.display.muted = on
        self.display.update()
        self.muteChanged.emit(on)

    def _on_a4(self, value: int) -> None:
        self.tuner().a4 = float(value)

    def set_audio_running(self, running: bool) -> None:
        self.status.setText("" if running else "Ligue o áudio (F5) para afinar.")

    def showEvent(self, event):
        self.tuner().clear()
        self.tuner().a4 = float(self.a4_spin.value())
        self.timer.start(40)
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        self.display.set_reading(self.tuner().read())
