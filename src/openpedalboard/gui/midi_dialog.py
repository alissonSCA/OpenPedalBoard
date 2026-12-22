"""Diálogo do pedal MIDI: escolher a entrada, pisar num botão e dizer o que ele faz."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from openpedalboard.core import preset_library
from openpedalboard.core.midi import (
    ACTION_LABELS,
    ACTIONS_WITH_TARGET,
    OPEN_PRESET,
    TOGGLE_LOOPER,
    TOGGLE_PEDAL,
    MidiAction,
    MidiConfig,
    MidiGesture,
    pedal_target,
)
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import registry
from openpedalboard.gui.midi_controller import SCAN_INTERVAL_MS, MidiController

#: Nomes de controladores de pé conhecidos, sugeridos quando nada foi escolhido ainda
KNOWN_CONTROLLERS = ("sinco",)  # M-VAVE Chocolate

COL_BUTTON, COL_ACTION, COL_TARGET, COL_LOOPER, COL_REMOVE = range(5)


def pedal_choices(pedals: Iterable[Pedal]) -> list[tuple[str, str]]:
    """``(nome, alvo)``: os pedais do board atual e depois os outros tipos."""
    pedals = list(pedals)
    choices = []
    for pedal in pedals:
        target = pedal_target(pedal, pedals)
        order = target.rpartition("#")[2]
        choices.append((pedal.name if order == "1" else f"{pedal.name} ({order}º)", target))
    used = {target for _, target in choices}
    for cls in registry.pedal_types():
        if f"{cls.type_id}#1" not in used:
            choices.append((f"{cls.display_name} (em outros presets)", f"{cls.type_id}#1"))
    return choices


def preset_choices() -> list[tuple[str, str]]:
    root = preset_library.presets_dir()
    return [(f"{e.group} › {e.name}", e.path.relative_to(root).as_posix())
            for e in preset_library.list_presets(root)]


class MidiDialog(QDialog):
    """``pending`` é uma ação já escolhida (menu do pedal): falta só pisar no botão."""

    def __init__(self, controller: MidiController, pedals: Iterable[Pedal],
                 pending: MidiAction | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pedal MIDI")
        self.resize(1040, 520)
        self.controller = controller
        self.pending = pending
        self._original_port = controller.port
        self._choices = {TOGGLE_PEDAL: pedal_choices(pedals), OPEN_PRESET: preset_choices()}
        self._gestures: list[MidiGesture] = []  # um por linha da tabela

        self.port = QComboBox()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #8a8f96;")
        form = QFormLayout()
        form.addRow("Entrada MIDI:", self.port)
        form.addRow("", self.status)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("font-size: 12pt; font-weight: bold;")

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Botão", "O que faz", "Qual", "Com o looper aberto", ""])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_BUTTON, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_ACTION, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_TARGET, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_LOOPER, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_REMOVE, QHeaderView.ResizeMode.ResizeToContents)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        for button in buttons.buttons():
            button.setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.hint)
        layout.addWidget(self.table, 1)
        note = QLabel("Com o looper aberto, um botão que ele usa deixa de fazer as outras coisas. "
                      "Os outros botões continuam iguais.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8a8f96;")
        layout.addWidget(note)
        layout.addWidget(buttons)

        for gesture, action in controller.config.mappings.items():
            self._add_row(gesture, action)
        for gesture, action in controller.config.looper.items():
            row = (self._gestures.index(gesture) if gesture in self._gestures
                   else self._add_row(gesture))
            looper = self.table.cellWidget(row, COL_LOOPER)
            looper.setCurrentIndex(looper.findData(action.kind))
        self._refresh_ports()
        self._suggest_port()
        self._update_hint()
        self._update_status()

        self.port.activated.connect(lambda _: controller.set_port(self.port.currentData()))
        controller.statusChanged.connect(self._update_status)
        controller.gestureReceived.connect(self._on_gesture)
        controller.set_learning(True)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_ports)
        self._timer.start(SCAN_INTERVAL_MS)

    # --- Entrada ----------------------------------------------------------
    def _refresh_ports(self) -> None:
        """Atualiza a lista quando um aparelho é ligado ou desligado."""
        ports = self.controller.ports()
        items = [("Nenhuma", "")] + [(p, p) for p in ports]
        current = self.controller.port
        if current and current not in ports:
            items.append((f"{current} (desligado)", current))
        shown = [(self.port.itemText(i), self.port.itemData(i)) for i in range(self.port.count())]
        if items != shown:
            self.port.clear()
            for text, data in items:
                self.port.addItem(text, data)
        self.port.setCurrentIndex(self.port.findData(current))
        self._update_status()

    def _suggest_port(self) -> None:
        if self.controller.port:
            return
        for port in self.controller.ports():
            if any(name in port.lower() for name in KNOWN_CONTROLLERS):
                self.controller.set_port(port)
                self.port.setCurrentIndex(self.port.findData(port))
                return

    def _update_status(self) -> None:
        c = self.controller
        if c.error:
            text = f"MIDI indisponível: {c.error}"
        elif c.connected:
            text = "Conectado."
        elif c.port:
            text = "Aparelho desligado. O app conecta sozinho quando ele voltar."
        elif self.port.count() <= 1:
            text = "Nenhum aparelho MIDI encontrado. Ligue o controlador no USB."
        else:
            text = "Escolha o seu controlador."
        self.status.setText(text)

    # --- MIDI learn ---------------------------------------------------------
    def _update_hint(self) -> None:
        if self.pending is None:
            self.hint.setText("Pise num botão e escolha o que ele faz. Também vale segurar, "
                              "pisar duas vezes ou pisar em dois botões juntos.")
            return
        names = {target: name for name, target in self._choices.get(self.pending.kind, [])}
        what = names.get(self.pending.target, self.pending.target)
        self.hint.setText(f"Pise no botão que vai ligar/desligar: {what}")

    def _on_gesture(self, gesture: MidiGesture) -> None:
        if gesture in self._gestures:
            row = self._gestures.index(gesture)
        else:
            row = self._add_row(gesture)
        if self.pending is not None:
            self._set_action(row, self.pending)
            self.pending = None
            self._update_hint()
        self.table.selectRow(row)
        self.table.scrollToItem(self.table.item(row, COL_BUTTON))

    # --- Tabela ----------------------------------------------------------------
    def _add_row(self, gesture: MidiGesture, action: MidiAction | None = None) -> int:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._gestures.append(gesture)
        self.table.setItem(row, COL_BUTTON, QTableWidgetItem(gesture.label))

        kind = QComboBox()
        kind.addItem("Nada", "")
        for value, label in ACTION_LABELS.items():
            kind.addItem(label, value)
        target = QComboBox()
        target.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        looper = QComboBox()
        looper.addItem("—", "")
        for value, label in ACTION_LABELS.items():
            if value not in ACTIONS_WITH_TARGET:
                looper.addItem(label.removeprefix("Looper: ").capitalize()
                               if value != TOGGLE_LOOPER else label, value)
        remove = QPushButton("✕")
        remove.setToolTip("Esquecer este botão")
        remove.setAutoDefault(False)
        self.table.setCellWidget(row, COL_ACTION, kind)
        self.table.setCellWidget(row, COL_TARGET, target)
        self.table.setCellWidget(row, COL_LOOPER, looper)
        self.table.setCellWidget(row, COL_REMOVE, remove)

        kind.currentIndexChanged.connect(lambda _: self._fill_targets(kind, target))
        remove.clicked.connect(lambda: self._remove(gesture))
        self._fill_targets(kind, target)
        if action is not None:
            self._set_action(row, action)
        return row

    def _fill_targets(self, kind: QComboBox, target: QComboBox) -> None:
        target.clear()
        for name, value in self._choices.get(kind.currentData(), []):
            target.addItem(name, value)
        target.setEnabled(kind.currentData() in ACTIONS_WITH_TARGET)

    def _set_action(self, row: int, action: MidiAction) -> None:
        kind = self.table.cellWidget(row, COL_ACTION)
        target = self.table.cellWidget(row, COL_TARGET)
        kind.setCurrentIndex(kind.findData(action.kind))
        if not action.target:
            return
        if target.findData(action.target) < 0:  # plugin de outro preset, preset apagado...
            target.addItem(f"{action.target} (não encontrado)", action.target)
        target.setCurrentIndex(target.findData(action.target))

    def _remove(self, gesture: MidiGesture) -> None:
        row = self._gestures.index(gesture)
        self._gestures.pop(row)
        self.table.removeRow(row)

    # --- Resultado -----------------------------------------------------------
    def result_config(self) -> MidiConfig:
        config = MidiConfig(port=self.controller.port, looper={})
        for row, gesture in enumerate(self._gestures):
            action = MidiAction(
                self.table.cellWidget(row, COL_ACTION).currentData(),
                self.table.cellWidget(row, COL_TARGET).currentData() or "",
            )
            if action.is_complete:
                config.mappings[gesture] = action
            looper = MidiAction(self.table.cellWidget(row, COL_LOOPER).currentData())
            if looper.is_complete:
                config.looper[gesture] = looper
        return config

    def done(self, result: int) -> None:
        self._timer.stop()
        self.controller.gestureReceived.disconnect(self._on_gesture)
        self.controller.set_learning(False)
        self.controller.statusChanged.disconnect(self._update_status)
        if result != QDialog.DialogCode.Accepted:
            self.controller.set_port(self._original_port)
        super().done(result)
