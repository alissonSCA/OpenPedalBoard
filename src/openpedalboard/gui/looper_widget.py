"""Barra do looper: botões de pé, mostrador, bancos, andamento e ritmo."""

from __future__ import annotations

from dataclasses import fields

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from openpedalboard.audio import looper as lp
from openpedalboard.audio.looper import Looper, LooperView
from openpedalboard.audio.rhythm import MAX_BPM, METRONOME, MIN_BPM, PATTERNS
from openpedalboard.gui.knob import Knob

RED, GREEN, AMBER = QColor("#e74c3c"), QColor("#2ecc71"), QColor("#f39c12")
BLUE, DIM = QColor("#5dade2"), QColor("#3a3e44")

STATE_COLORS = {lp.STOPPED: DIM, lp.COUNT_IN: BLUE, lp.RECORDING: RED, lp.PLAYING: GREEN,
                lp.OVERDUB: AMBER, lp.CALIBRATING: BLUE}
STATE_NAMES = {lp.COUNT_IN: "CONTAGEM", lp.RECORDING: "GRAVANDO", lp.PLAYING: "TOCANDO",
               lp.OVERDUB: "OVERDUB", lp.CALIBRATING: "CALIBRANDO"}

UNITY = 0.8  # posição do knob em que o volume não muda


def knob_to_gain(value: float) -> float:
    return (value / UNITY) ** 2


def gain_to_knob(gain: float) -> float:
    return UNITY * max(0.0, gain) ** 0.5


class FootSwitch(QAbstractButton):
    """Botão de pé com LED. Age ao apertar, e não ao soltar: no looper, o instante importa."""

    def __init__(self, label: str, key: str, parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.led = DIM
        self.setText(label)
        self.setFixedSize(92, 128)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_look(self, label: str, led: QColor) -> None:
        if (label, led) != (self.text(), self.led):
            self.led = led
            self.setText(label)
            self.update()

    def paintEvent(self, event):  # noqa: ARG002
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        body = QLinearGradient(0, 0, 0, h)
        body.setColorAt(0, QColor("#34383e"))
        body.setColorAt(1, QColor("#22252a"))
        p.setPen(QPen(QColor("#4a4f57"), 1))
        p.setBrush(body)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)
        p.setPen(Qt.PenStyle.NoPen)
        if self.led != DIM:
            glow = QColor(self.led)
            glow.setAlpha(70)
            p.setBrush(glow)
            p.drawEllipse(QPointF(w / 2, 14), 9, 9)
        p.setBrush(self.led)
        p.drawEllipse(QPointF(w / 2, 14), 5, 5)
        p.setPen(QColor("#f2f2f2"))
        p.setFont(QFont(self.font().family(), 9, QFont.Weight.Bold))
        p.drawText(QRectF(2, 24, w - 4, 34),
                   Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.text())
        # o botão de metal
        center, radius = QPointF(w / 2, 83), 21 if not self.isDown() else 19
        metal = QLinearGradient(0, 62, 0, 104)
        metal.setColorAt(0, QColor("#d9dce0"))
        metal.setColorAt(1, QColor("#7d828a"))
        p.setPen(QPen(QColor("#15171a"), 2))
        p.setBrush(metal)
        p.drawEllipse(center, radius, radius)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(center, radius - 6, radius - 6)
        p.setPen(QColor("#9aa0a6"))
        p.setFont(QFont(self.font().family(), 8))
        p.drawText(QRectF(0, h - 20, w, 16), Qt.AlignmentFlag.AlignCenter, self.key)
        p.end()


class LooperDisplay(QWidget):
    """Estado, contagem, batidas e o loop avançando."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.view: LooperView | None = None
        self.blink = False
        self.setMinimumSize(270, 128)

    def set_view(self, view: LooperView, blink: bool) -> None:
        if view != self.view or blink != self.blink:
            self.view, self.blink = view, blink
            self.update()

    @staticmethod
    def headline(v: LooperView) -> str:
        if v.state == lp.STOPPED:
            return "PARADO" if v.banks[v.bank].filled else "VAZIO"
        return STATE_NAMES[v.state]

    @staticmethod
    def details(v: LooperView) -> str:
        if v.pending == "bank":
            return f"Banco {v.next_bank + 1} em seguida"
        if v.pending == "stop":
            return "Parando no fim…"
        if v.pending == "overdub":
            return "Grava por cima em seguida"
        if v.state == lp.COUNT_IN:
            return "Prepare-se"
        if v.state == lp.CALIBRATING:
            return "Toque junto com os cliques"
        if v.state == lp.STOPPED and not v.banks[v.bank].filled:
            return "Pise em Gravar"
        if v.state == lp.RECORDING and not v.bars:
            return f"{v.seconds:.1f} s"
        if v.state == lp.STOPPED:
            return (f"{v.bars} compasso{'s' if v.bars != 1 else ''} "
                    f"({v.bars * v.beats_per_bar} tempos)")
        return f"Compasso {min(v.bar, max(1, v.bars))} de {v.bars}"

    def paintEvent(self, event):  # noqa: ARG002
        v = self.view
        if v is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor("#454a51"), 1))
        p.setBrush(QColor("#0f1113"))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 8, 8)
        color = STATE_COLORS[v.state] if v.state != lp.STOPPED else QColor("#b8bcc2")
        family = self.font().family()

        # Número grande: a contagem antes de gravar, a batida depois
        moving = v.state in (lp.COUNT_IN, lp.RECORDING, lp.PLAYING, lp.OVERDUB)
        big = ""
        if v.state == lp.COUNT_IN:
            big = str(v.countdown)
        elif moving and not (v.state == lp.RECORDING and not v.bars and not v.rhythm_on):
            big = str(v.beat)
        text_width = w - 100
        if big:
            p.setPen(color)
            p.setFont(QFont(family, 40, QFont.Weight.Bold))
            p.drawText(QRectF(w - 92, 6, 82, 72), Qt.AlignmentFlag.AlignCenter, big)

        p.setPen(color if not (v.pending in ("bank", "stop") and self.blink) else DIM)
        p.setFont(QFont(family, 16, QFont.Weight.Bold))
        p.drawText(QRectF(14, 10, text_width, 28), Qt.AlignmentFlag.AlignVCenter,
                   self.headline(v))
        p.setPen(QColor("#d5d8dc"))
        p.setFont(QFont(family, 10))
        p.drawText(QRectF(14, 38, text_width, 20), Qt.AlignmentFlag.AlignVCenter, self.details(v))
        bank = v.banks[v.bank]
        p.setPen(QColor("#8a8f96"))
        p.setFont(QFont(family, 9))
        info = f"{v.bpm:.0f} BPM"
        if v.state == lp.RECORDING and v.bars:
            info += "  ·  fecha sozinho"
        if bank.filled:
            info += (f"  ·  {bank.seconds:.1f} s  ·  {bank.layers} "
                     f"camada{'s' if bank.layers != 1 else ''}")
        p.drawText(QRectF(14, 58, text_width, 18), Qt.AlignmentFlag.AlignVCenter, info)

        # Batidas do compasso
        count = v.beats_per_bar
        size = min(14.0, (w - 28) / count - 6)
        for i in range(count):
            on = moving and v.state != lp.COUNT_IN and i == v.beat - 1
            if v.state == lp.COUNT_IN:
                on = i == (count - (v.countdown - 1) % count - 1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color if on else DIM)
            p.drawEllipse(QRectF(14 + i * (size + 7), 84, size, size))

        # O loop, com a divisão dos compassos
        track = QRectF(14, h - 20, w - 28, 9)
        p.setBrush(QColor("#2a2d32"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(track, 4, 4)
        if v.position > 0:
            p.setBrush(color)
            filled = QRectF(track)
            filled.setWidth(max(4.0, track.width() * v.position))
            p.drawRoundedRect(filled, 4, 4)
        if 1 < v.bars <= 32:
            p.setPen(QPen(QColor("#0f1113"), 2))
            for i in range(1, v.bars):
                x = track.left() + track.width() * i / v.bars
                p.drawLine(QPointF(x, track.top()), QPointF(x, track.bottom()))
        p.end()


class LooperBar(QWidget):
    """``commandRequested`` leva o nome de um comando do :class:`Looper`."""

    commandRequested = Signal(str)
    exportRequested = Signal()
    calibrateRequested = Signal()
    closeRequested = Signal()

    def __init__(self, looper: Looper, qsettings: QSettings, parent=None) -> None:
        super().__init__(parent)
        self.looper = looper
        self.qsettings = qsettings
        self._ticks = 0
        self._load_settings()
        self.setObjectName("LooperBar")
        self.setStyleSheet("#LooperBar { background: #16181a; border-top: 1px solid #333; }")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

        self.record = self._switch("Gravar", "F6", "record")
        self.stop = self._switch("Parar", "F7", "stop")
        self.undo = self._switch("Desfazer", "F8", "undo")
        self.tap = self._switch("Tap tempo", "F9", "tap_or_next")
        self.display = LooperDisplay()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)
        for switch in (self.record, self.stop, self.undo, self.tap):
            layout.addWidget(switch)
        layout.addWidget(self.display, 1)
        layout.addLayout(self._build_banks())
        layout.addLayout(self._build_controls())
        layout.addLayout(self._build_side())
        self.refresh(looper.view())

    def _switch(self, label: str, key: str, command: str) -> FootSwitch:
        switch = FootSwitch(label, key)
        switch.pressed.connect(lambda: self.commandRequested.emit(command))
        return switch

    # --- Montagem -------------------------------------------------------------
    def _build_banks(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(4)
        title = QLabel("BANCOS")
        title.setStyleSheet("color: #8a8f96; font-size: 8pt;")
        grid.addWidget(title, 0, 0, 1, 2, Qt.AlignmentFlag.AlignCenter)
        self.banks = []
        for i in range(lp.BANKS):
            button = QPushButton(str(i + 1))
            button.setFixedSize(44, 44)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip(f"Banco {i + 1} (Ctrl+{i + 1}). Tocando, troca no fim do compasso")
            button.pressed.connect(lambda i=i: self.looper.post("bank", i))
            grid.addWidget(button, 1 + i // 2, i % 2)
            self.banks.append(button)
        grid.setRowStretch(3, 1)
        return grid

    def _build_controls(self) -> QGridLayout:
        s = self.looper.settings
        self.mode = self._combo([("Guiado", lp.GUIDED), ("Livre", lp.FREE)], s.mode)
        self.mode.setToolTip("Guiado: contagem e encaixe no compasso.\n"
                             "Livre: sem metrônomo; você abre e fecha com o pé.")
        self.bars = self._combo([(str(n), n) for n in (1, 2, 4, 8, 12, 16)] + [("Com o pé", 0)],
                                s.bars)
        self.bars.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._label_bars(s.beats_per_bar)
        self.bars.setToolTip("Quantos compassos gravar. O loop fecha sozinho.\n"
                             "Em 4/4, cada compasso tem 4 tempos (4 cliques).")
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(MIN_BPM, MAX_BPM)
        self.bpm.setDecimals(0)
        self.bpm.setSuffix(" BPM")
        self.bpm.setKeyboardTracking(False)
        self.meter = self._combo([(f"{n}/4", n) for n in range(2, 8)], s.beats_per_bar)
        self.pattern = self._combo([("Metrônomo", METRONOME)]
                                   + [(p.name, key) for key, p in PATTERNS.items()], s.pattern)
        self.rhythm = QPushButton("▶")
        self.rhythm.setCheckable(True)
        self.rhythm.setFixedWidth(40)
        self.rhythm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.rhythm.setToolTip("Liga e desliga o ritmo (F10)")
        self.rhythm.clicked.connect(lambda: self.commandRequested.emit("rhythm"))

        self.mode.activated.connect(lambda _: self._set("mode", self.mode.currentData()))
        self.bars.activated.connect(lambda _: self._set("bars", self.bars.currentData()))
        self.bpm.valueChanged.connect(lambda v: self.looper.post("bpm", v))
        self.meter.activated.connect(
            lambda _: self.looper.post("beats_per_bar", self.meter.currentData()))
        self.pattern.activated.connect(lambda _: self._choose_pattern())

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        for row, (text, one, two) in enumerate((
            ("Modo", self.mode, None),
            ("Compassos", self.bars, self.meter),
            ("Andamento", self.bpm, None),
            ("Ritmo", self.pattern, self.rhythm),
        )):
            label = QLabel(text)
            label.setStyleSheet("color: #9aa0a6; font-size: 9pt;")
            grid.addWidget(label, row, 0)
            if two is None:
                grid.addWidget(one, row, 1, 1, 2)
            else:
                grid.addWidget(one, row, 1)
                grid.addWidget(two, row, 2)
        return grid

    def _build_side(self) -> QGridLayout:
        s = self.looper.settings
        grid = QGridLayout()
        grid.setSpacing(2)
        for column, (text, key, default) in enumerate((("Loop", "loop_gain", 1.0),
                                                       ("Ritmo", "rhythm_gain", 0.7))):
            knob = Knob(gain_to_knob(getattr(s, key)), gain_to_knob(default), size=44)
            knob.setToolTip(f"Volume: {text.lower()}")
            knob.valueChanged.connect(lambda v, key=key: self._set(key, knob_to_gain(v)))
            label = QLabel(text)
            label.setStyleSheet("font-size: 8pt; color: #9aa0a6;")
            grid.addWidget(knob, 0, column, Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(label, 1, column, Qt.AlignmentFlag.AlignCenter)
        options = QToolButton()
        options.setText("Opções")
        options.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        options.setMenu(self._build_menu())
        close = QPushButton("Fechar")
        close.setToolTip("Esconde a barra. O loop continua tocando.")
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.closeRequested)
        options.setSizePolicy(close.sizePolicy())
        grid.addWidget(options, 3, 0, 1, 2)
        grid.addWidget(close, 4, 0, 1, 2)
        grid.setRowStretch(2, 1)
        return grid

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        self._choice(menu, "Contagem antes de gravar", "count_in",
                     [("Sem contagem", 0), ("1 compasso", 1), ("2 compassos", 2)])
        self._choice(menu, "Começar a gravar por cima", "overdub_at",
                     [("Na hora", lp.NOW), ("No início do compasso", lp.BAR),
                      ("No início do loop", lp.LOOP)])
        self._choice(menu, "Parar", "stop_at",
                     [("Na hora", lp.NOW), ("No fim do compasso", lp.BAR),
                      ("No fim do loop", lp.LOOP)])
        self._choice(menu, "Trocar de banco", "switch_at",
                     [("No fim do compasso", lp.BAR), ("No fim do loop", lp.LOOP)])
        menu.addSeparator()
        menu.addAction("Calibrar a latência…", self.calibrateRequested)
        self.export_action = menu.addAction("Exportar o loop em WAV…", self.exportRequested)
        self.clear_action = menu.addAction("Apagar o loop deste banco (Shift+F7)",
                                           lambda: self.commandRequested.emit("clear"))
        return menu

    def _choice(self, menu: QMenu, title: str, key: str, options: list[tuple[str, object]]) -> None:
        submenu = menu.addMenu(title)
        group = QActionGroup(submenu)
        for text, value in options:
            action = submenu.addAction(text)
            action.setCheckable(True)
            action.setChecked(getattr(self.looper.settings, key) == value)
            action.triggered.connect(lambda _=False, value=value: self._set(key, value))
            group.addAction(action)

    @staticmethod
    def _combo(items: list[tuple[str, object]], current) -> QComboBox:
        combo = QComboBox()
        for text, value in items:
            combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        return combo

    # --- Opções --------------------------------------------------------------------
    def _load_settings(self) -> None:
        s = self.looper.settings
        for f in fields(s):
            default = getattr(s, f.name)
            value = self.qsettings.value(f"looper/{f.name}")
            try:
                setattr(s, f.name, default if value is None else type(default)(value))
            except (TypeError, ValueError):
                pass
        s.bpm = min(MAX_BPM, max(MIN_BPM, s.bpm))
        s.beats_per_bar = min(7, max(2, s.beats_per_bar))
        s.bars = min(16, max(0, s.bars))

    def save_settings(self) -> None:
        s = self.looper.settings
        for f in fields(s):
            self.qsettings.setValue(f"looper/{f.name}", getattr(s, f.name))

    def _set(self, key: str, value) -> None:
        setattr(self.looper.settings, key, value)
        self.bars.setEnabled(self.looper.settings.mode == lp.GUIDED)

    def _choose_pattern(self) -> None:
        key = self.pattern.currentData()
        self._set("pattern", key)
        if key in PATTERNS:  # os ritmos prontos definem o compasso
            self.looper.post("beats_per_bar", PATTERNS[key].beats_per_bar)

    # --- Atualização ------------------------------------------------------------------
    def refresh(self, v: LooperView) -> None:
        self._ticks += 1
        blink = self._ticks // 8 % 2 == 1
        self.display.set_view(v, blink)
        filled = v.banks[v.bank].filled
        label = {lp.STOPPED: "Tocar" if filled else "Gravar", lp.COUNT_IN: "Cancelar",
                 lp.RECORDING: "Fechar loop", lp.PLAYING: "Gravar por cima",
                 lp.OVERDUB: "Parar de gravar"}.get(v.state, "Gravar")
        led = STATE_COLORS[v.state]
        if v.pending == "overdub":
            label, led = "Cancelar", AMBER if blink else led
        self.record.set_look(label, led)
        self.stop.set_look("Parar", AMBER if v.pending == "stop" and blink else DIM)
        self.undo.set_look("Recuperar" if v.state == lp.STOPPED and not filled and v.can_undo
                           else "Desfazer", BLUE if v.can_undo else DIM)
        playing = v.state in (lp.PLAYING, lp.OVERDUB)
        on_beat = v.rhythm_on and v.beat == 1
        self.tap.set_look("Próximo loop" if playing else "Tap tempo",
                          BLUE if on_beat or (v.pending == "bank" and blink) else DIM)
        for i, (button, bank) in enumerate(zip(self.banks, v.banks, strict=True)):
            waiting = v.next_bank == i and blink
            color = "#3a6ea5" if i == v.bank or waiting else "#2f3338"
            border = "#2ecc71" if bank.filled else "#454a51"
            style = (f"background: {color}; border: 2px solid {border}; font-weight: bold;"
                     " padding: 0;")
            if button.styleSheet() != style:
                button.setStyleSheet(style)

        idle = v.state == lp.STOPPED
        self.bpm.setEnabled(idle and not v.tempo_locked)
        self.meter.setEnabled(idle and not v.tempo_locked
                              and self.looper.settings.pattern not in PATTERNS)
        self.mode.setEnabled(idle or playing)
        self.bars.setEnabled(self.looper.settings.mode == lp.GUIDED and (idle or playing))
        if not self.bpm.lineEdit().hasFocus() or not self.bpm.isEnabled():
            self.bpm.blockSignals(True)  # mostrar não é escolher: não arredonda o andamento
            self.bpm.setValue(v.bpm)
            self.bpm.blockSignals(False)
        self.meter.setCurrentIndex(self.meter.findData(v.beats_per_bar))
        self._label_bars(v.beats_per_bar)
        self.rhythm.setChecked(v.rhythm_on)
        self.rhythm.setText("■" if v.rhythm_on else "▶")
        self.export_action.setEnabled(filled)
        self.clear_action.setEnabled(filled)

    def _label_bars(self, beats_per_bar: int) -> None:
        """Mostra também os tempos: "2 (8 tempos)"."""
        for i in range(self.bars.count()):
            bars = self.bars.itemData(i)
            text = f"{bars} ({bars * beats_per_bar} tempos)" if bars else "Com o pé"
            if self.bars.itemText(i) != text:
                self.bars.setItemText(i, text)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), 146)


class CalibrationDialog(QDialog):
    """Mede o atraso entre o que o app toca e o que ele recebe de volta."""

    def __init__(self, looper: Looper, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Calibrar a latência")
        self.setMinimumWidth(460)
        self.looper = looper
        self._offset: float | None = None

        text = QLabel(
            "Serve para o que você grava cair exatamente no tempo.\n\n"
            "Abafe as cordas com a mão. Clique em Começar, ouça 4 cliques e depois dê uma "
            "palhetada seca junto com cada um dos 8 seguintes.")
        text.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-size: 12pt; font-weight: bold;")
        self.start = QPushButton("Começar")
        self.start.clicked.connect(self.begin)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save.setText("Usar esta medida")
        self.save.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (text, self.status, self.start, buttons):
            layout.addWidget(widget)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        current = looper.reported_latency * 1000 + looper.settings.latency_offset_ms
        self.status.setText(f"Hoje o app desconta {current:.0f} ms.")

    def begin(self) -> None:
        self.start.setEnabled(False)
        self.save.setEnabled(False)
        self._offset = None
        self.status.setText("Ouça os 4 primeiros e toque junto com os outros…")
        self.looper.post("calibrate")
        self.timer.start(100)

    def poll(self) -> None:
        if self.looper.view().state == lp.CALIBRATING:
            return
        done, seconds = self.looper.calibration_result()
        if not done and self.looper.live and self.timer.isActive():
            return
        self.timer.stop()
        self.start.setEnabled(True)
        self.start.setText("Medir de novo")
        if seconds is None:
            self.status.setText("Não deu para medir. Toque um pouco mais forte, uma nota seca "
                                "por clique, e tente de novo.")
            return
        self._offset = (seconds - self.looper.reported_latency) * 1000
        self.status.setText(f"Atraso medido: {seconds * 1000:.0f} ms.")
        self.save.setEnabled(True)

    def done(self, result: int) -> None:
        self.timer.stop()
        if self.looper.view().state == lp.CALIBRATING:
            self.looper.post("stop")
        if result == QDialog.DialogCode.Accepted and self._offset is not None:
            self.looper.settings.latency_offset_ms = self._offset
        super().done(result)
