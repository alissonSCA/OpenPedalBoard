"""Janela principal."""

from __future__ import annotations

import logging
import math
import time
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from openpedalboard import __version__
from openpedalboard.audio.engine import AudioEngine, AudioSettings
from openpedalboard.audio.looper import BANKS, STOPPED
from openpedalboard.core import library, midi, preset, preset_library
from openpedalboard.core.chain import PedalChain
from openpedalboard.core.preset_library import PresetEntry
from openpedalboard.core.profiles import PROFILES, apply_profile
from openpedalboard.core.registry import CATEGORY_LABELS, registry
from openpedalboard.gui.board_widget import BoardWidget
from openpedalboard.gui.device_dialog import DeviceDialog
from openpedalboard.gui.knob import Knob
from openpedalboard.gui.library_panel import LibraryPanel
from openpedalboard.gui.looper_widget import STATE_COLORS, CalibrationDialog, LooperBar
from openpedalboard.gui.midi_controller import MidiController
from openpedalboard.gui.midi_dialog import MidiDialog
from openpedalboard.gui.tuner_widget import TunerPanel

log = logging.getLogger(__name__)

#: Prazo para pisar de novo e trocar de preset descartando alterações não salvas
MIDI_CONFIRM_SECONDS = 4.0


#: Ações MIDI do looper -> comandos de :class:`openpedalboard.audio.looper.Looper`
LOOP_COMMANDS = {
    midi.LOOP_RECORD: "record",
    midi.LOOP_STOP: "stop",
    midi.LOOP_UNDO: "undo",
    midi.LOOP_CLEAR: "clear",
    midi.LOOP_TAP_OR_NEXT: "tap_or_next",
    midi.LOOP_TAP: "tap",
    midi.LOOP_NEXT: "next_loop",
    midi.LOOP_NEXT_BANK: "next_bank",
    midi.LOOP_RHYTHM: "rhythm",
}


def _db_to_gain(db: float) -> float:
    return 10 ** (db / 20)


def _peak_to_meter(peak: float) -> int:
    """Pico linear -> 0..100 numa escala de -60 a 0 dBFS."""
    if peak <= 1e-6:
        return 0
    return int(max(0.0, min(100.0, (20 * math.log10(peak) + 60) / 60 * 100)))


class LabeledKnob(QWidget):
    def __init__(self, label: str, value: float, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.knob = Knob(value, value, size=34)
        layout.addWidget(self.knob, alignment=Qt.AlignmentFlag.AlignHCenter)
        text = QLabel(label)
        text.setStyleSheet("font-size: 7pt; color: #9aa0a6;")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(text)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("OpenPedalBoard")
        self.resize(1200, 560)
        self.qsettings = QSettings("OpenPedalBoard", "OpenPedalBoard")
        self.preset_path: Path | None = None
        self.preset_meta: dict = {}  # grupo, descrição... preservados ao salvar
        self.preset_name = ""
        self.dirty = False
        self._midi_confirm: tuple[Path, float] | None = None

        self.chain = PedalChain()
        self.engine = AudioEngine(self.chain, self._load_audio_settings())

        self.board = BoardWidget(self.chain)
        self.board.canvas.chainEdited.connect(self._mark_dirty)
        self.board.canvas.midiRequested.connect(self.learn_pedal)
        self.library = LibraryPanel()
        self.library.addRequested.connect(self.add_pedal)
        self.library.importFileRequested.connect(self.import_file)
        self.library.importBundleRequested.connect(self.import_bundle)
        self.library.lv2Requested.connect(self.add_lv2)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.library)
        self.tuner_panel = TunerPanel(lambda: self.engine.tuner)
        self.tuner_panel.closeRequested.connect(lambda: self.set_tuner(False))
        self.tuner_panel.muteChanged.connect(lambda on: setattr(self.engine, "tuner_mute", on))
        self.tuner_panel.hide()
        board_area = QWidget()
        board_layout = QVBoxLayout(board_area)
        board_layout.setContentsMargins(0, 0, 0, 0)
        board_layout.setSpacing(0)
        board_layout.addWidget(self.tuner_panel)
        board_layout.addWidget(self.board, 1)
        splitter.addWidget(board_area)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([230, 970])
        self.looper_bar = LooperBar(self.engine.looper, self.qsettings)
        self.looper_bar.commandRequested.connect(self.loop)
        self.looper_bar.exportRequested.connect(self.export_loop)
        self.looper_bar.calibrateRequested.connect(self.calibrate_latency)
        self.looper_bar.closeRequested.connect(lambda: self.set_looper(False))
        self.looper_bar.hide()
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        central_layout.addWidget(splitter, 1)
        central_layout.addWidget(self.looper_bar)
        self.setCentralWidget(central)
        self._loop_ticks = 0

        try:  # 1ª execução (ou versão nova): copia os pacotes de presets do app
            preset_library.install_bundled_packs()
        except OSError as exc:
            log.warning("Não foi possível instalar os presets do app: %s", exc)
        self.midi = MidiController(self)
        self.midi.gestureReceived.connect(self.handle_midi)
        self.midi.statusChanged.connect(self._update_midi_status)
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()

        self.meter_timer = QTimer(self)
        self.meter_timer.timeout.connect(self._refresh_meters)
        self.meter_timer.start(33)

        apply_profile(self.chain, "Guitarra")
        self.dirty = False

    # ------------------------------------------------------------ Menus
    def _build_menus(self) -> None:
        bar = self.menuBar()

        m_file = bar.addMenu("&Arquivo")
        self._action(m_file, "&Novo board", self.new_board, QKeySequence.StandardKey.New)
        self._action(m_file, "&Abrir preset…", self.open_preset, QKeySequence.StandardKey.Open)
        self._action(m_file, "&Salvar preset", self.save_preset, QKeySequence.StandardKey.Save)
        self._action(m_file, "Salvar preset &como…", self.save_preset_as,
                     QKeySequence.StandardKey.SaveAs)
        m_file.addSeparator()
        self._action(m_file, "Sai&r", self.close, QKeySequence.StandardKey.Quit)

        self.presets_menu = bar.addMenu("P&resets")
        self.rebuild_presets_menu()

        m_audio = bar.addMenu("Á&udio")
        self._action(m_audio, "&Entrada e saída…", self.configure_audio, "Ctrl+,")
        self.power_action = self._action(m_audio, "&Ligar áudio", self.toggle_audio, "F5")
        self.power_action.setCheckable(True)
        m_audio.addSeparator()
        self.tuner_action = self._action(m_audio, "&Afinador", self.toggle_tuner, "Ctrl+T")
        self.tuner_action.setCheckable(True)
        m_audio.addSeparator()
        self._action(m_audio, "&Pedal MIDI…", lambda: self.configure_midi(), "Ctrl+M")

        m_looper = bar.addMenu("&Looper")
        self.looper_action = self._action(m_looper, "&Mostrar o looper", self.toggle_looper,
                                          "Ctrl+K")
        self.looper_action.setCheckable(True)
        m_looper.addSeparator()
        for text, command, shortcut in (
            ("&Gravar / tocar / gravar por cima", "record", "F6"),
            ("&Parar", "stop", "F7"),
            ("&Desfazer a última camada", "undo", "F8"),
            ("&Tap tempo / próximo loop", "tap_or_next", "F9"),
            ("&Ligar/desligar o ritmo", "rhythm", "F10"),
            ("&Apagar o loop", "clear", "Shift+F7"),
        ):
            action = self._action(m_looper, text, lambda _=False, c=command: self.loop(c), shortcut)
            action.setAutoRepeat(False)  # segurar a tecla não é pisar várias vezes
        m_banks = m_looper.addMenu("&Banco")
        for i in range(BANKS):
            self._action(m_banks, f"Banco {i + 1}",
                         lambda _=False, i=i: self.engine.looper.post("bank", i), f"Ctrl+{i + 1}")
        m_looper.addSeparator()
        self._action(m_looper, "&Exportar o loop em WAV…", self.export_loop)
        self._action(m_looper, "&Calibrar a latência…", self.calibrate_latency)

        m_pedals = bar.addMenu("&Pedais")
        submenus = {}
        for cls in registry.builtin_types():
            if cls.category not in submenus:
                submenus[cls.category] = m_pedals.addMenu(
                    CATEGORY_LABELS.get(cls.category, cls.category)
                )
            self._action(submenus[cls.category], cls.display_name,
                         lambda _=False, t=cls.type_id: self.add_pedal(t))
        m_pedals.addSeparator()
        self._action(m_pedals, "Importar modelo NAM / IR…", self.import_file, "Ctrl+I")
        self._action(m_pedals, "Importar plugin VST3…", self.import_bundle)
        self._action(m_pedals, "Adicionar plugin LV2…", self.add_lv2, "Ctrl+L")
        self._action(m_pedals, "Abrir pasta da biblioteca (NAM / IR)", self.open_library_folder)
        m_profiles = m_pedals.addMenu("Carregar cadeia de instrumento")
        for name in PROFILES:
            self._action(m_profiles, name, lambda _=False, n=name: self.load_profile(n))

        m_help = bar.addMenu("A&juda")
        self._action(m_help, "&Sobre", self.about)

    def rebuild_presets_menu(self) -> None:
        """Lê a pasta de presets de novo e monta o menu Presets.

        Cada pasta de 1º nível (pacote) vira uma seção; o campo ``group`` do
        preset (ou a subpasta) vira submenu.
        """
        menu = self.presets_menu
        menu.clear()
        sections = preset_library.grouped_presets()
        for index, (section, groups) in enumerate(sections.items()):
            if index:
                menu.addSeparator()
            header = menu.addAction(section)  # título da seção (pacote)
            header.setEnabled(False)
            font = header.font()
            font.setBold(True)
            header.setFont(font)
            for group, items in groups.items():
                target = menu if group == section and len(groups) == 1 else menu.addMenu(group)
                for item in items:
                    action = self._action(target, item.name,
                                          lambda _=False, p=item: self.load_library_preset(p))
                    action.setStatusTip(item.description)
                    action.setToolTip(item.description)
        if not sections:
            empty = menu.addAction("(nenhum preset na pasta)")
            empty.setEnabled(False)
        menu.addSeparator()
        self._action(menu, "Abrir pasta de presets", self.open_presets_folder)
        self._action(menu, "Recarregar presets da pasta", self.rebuild_presets_menu, "Ctrl+R")
        self._action(menu, "Restaurar presets que vêm com o app…", self.restore_bundled_presets)
        menu.setToolTipsVisible(True)

    def open_presets_folder(self) -> None:
        folder = preset_library.presets_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def restore_bundled_presets(self) -> None:
        answer = QMessageBox.question(
            self, "Restaurar presets do app",
            "Recolocar os presets que vêm com o OpenPedalBoard na pasta de presets?\n\n"
            "Presets do app que você alterou ou apagou voltam ao original. "
            "Os presets que você criou não são mexidos.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        preset_library.install_bundled_packs(force=True)
        self.rebuild_presets_menu()

    def _action(self, menu, text, slot, shortcut=None) -> QAction:
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("Principal")
        tb.setMovable(False)

        self.power_button = QPushButton("⏻  Áudio desligado")
        self.power_button.setCheckable(True)
        self.power_button.clicked.connect(self.toggle_audio)
        tb.addWidget(self.power_button)

        self.tuner_button = QPushButton("♪  Afinador")
        self.tuner_button.setCheckable(True)
        self.tuner_button.setToolTip("Abre o afinador e silencia a saída (Ctrl+T)")
        self.tuner_button.clicked.connect(self.toggle_tuner)
        tb.addWidget(self.tuner_button)

        self.looper_button = QPushButton("↻  Looper")
        self.looper_button.setCheckable(True)
        self.looper_button.setToolTip("Mostra ou esconde o looper (Ctrl+K). "
                                      "Escondido, o loop continua tocando")
        self.looper_button.clicked.connect(self.toggle_looper)
        tb.addWidget(self.looper_button)

        tb.addWidget(QLabel("  Instrumento: "))
        self.profile_combo = QComboBox()
        self.profile_combo.addItems(list(PROFILES))
        self.profile_combo.textActivated.connect(self.load_profile)
        tb.addWidget(self.profile_combo)
        tb.addSeparator()

        self.in_meter = self._meter("IN")
        tb.addWidget(self.in_meter)
        self.in_knob = LabeledKnob("Ganho", 0.5)
        self.in_knob.knob.valueChanged.connect(
            lambda v: setattr(self.engine, "input_gain", _db_to_gain((v - 0.5) * 48))
        )
        tb.addWidget(self.in_knob)
        self.out_knob = LabeledKnob("Master", 0.75)
        self.out_knob.knob.valueChanged.connect(
            lambda v: setattr(self.engine, "master_gain", _db_to_gain((v - 0.75) * 80))
        )
        tb.addWidget(self.out_knob)
        self.out_meter = self._meter("OUT")
        tb.addWidget(self.out_meter)

    @staticmethod
    def _meter(name: str) -> QProgressBar:
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(True)
        bar.setFormat(name)
        bar.setFixedSize(120, 14)
        return bar

    def _build_statusbar(self) -> None:
        self.midi_label = QLabel()
        self.statusBar().addPermanentWidget(self.midi_label)
        self._update_midi_status()
        self.status_label = QLabel()
        self.statusBar().addPermanentWidget(self.status_label)
        self._update_status()

    # ------------------------------------------------------------ Pedais
    def add_pedal(self, type_id: str) -> None:
        self.chain.add(registry.create(type_id))
        self._mark_dirty()

    def import_file(self) -> None:
        loaders = [l for l in registry.loaders() if not l.is_bundle]
        all_ext = " ".join(f"*{e}" for l in loaders for e in l.extensions)
        filters = ";;".join([f"Todos suportados ({all_ext})"] + [l.file_filter() for l in loaders])
        start = self.qsettings.value("last_import_dir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Importar modelo ou IR", start, filters)
        if path:
            self.qsettings.setValue("last_import_dir", str(Path(path).parent))
            self._load_external(path)

    def import_bundle(self) -> None:
        start = self.qsettings.value("last_vst_dir", str(Path.home() / ".vst3"))
        path = QFileDialog.getExistingDirectory(
            self, "Selecione a pasta .vst3 do plugin", start
        )
        if not path:  # Windows: .vst3 pode ser um arquivo
            path, _ = QFileDialog.getOpenFileName(self, "Plugin VST3", start, "VST3 (*.vst3)")
        if path:
            self.qsettings.setValue("last_vst_dir", str(Path(path).parent))
            self._load_external(path)

    def add_lv2(self) -> None:
        try:
            from openpedalboard.gui.lv2_dialog import LV2Dialog
            from openpedalboard.pedals.lv2 import LV2Pedal

            dialog = LV2Dialog(self)
        except Exception as exc:  # noqa: BLE001 - lilv ausente etc.
            QMessageBox.warning(self, "LV2 indisponível", str(exc))
            return
        if not dialog.exec() or not dialog.selected_uri():
            return
        try:
            self.chain.add(LV2Pedal(dialog.selected_uri()))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Não foi possível carregar o plugin", str(exc))
            return
        self._mark_dirty()

    def _load_external(self, path: str) -> None:
        try:
            # NAM/IR são copiados para a biblioteca do app: apagar o original
            # (ex.: em Downloads) não quebra o pedal nem os presets. VST3 fica no lugar.
            pedal = registry.import_file(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Não foi possível importar", f"{Path(path).name}\n\n{exc}")
            return
        if getattr(pedal, "engine", None):
            msg = f"{pedal.name}: motor {pedal.engine}"
            amp_only = (getattr(pedal, "metadata", {}) or {}).get("gear_type") == "amp"
            if amp_only and not any(p.category == "cab" for p in self.chain):
                msg += ". Captura só do amplificador: adicione um Cab IR depois dele"
            self.statusBar().showMessage(msg, 15000)
        if self.engine.running and getattr(pedal, "model_sample_rate", None):
            if pedal.model_sample_rate != self.engine.settings.sample_rate:
                self.statusBar().showMessage(
                    f"Atenção: modelo treinado em {pedal.model_sample_rate:.0f} Hz", 8000
                )
        self.chain.add(pedal, self.chain.suggested_index(pedal))
        self._mark_dirty()

    def open_library_folder(self) -> None:
        folder = library.library_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def load_profile(self, name: str) -> None:
        if not self._confirm_discard():
            return
        apply_profile(self.chain, name)
        self._set_preset(None)

    # ------------------------------------------------------------ Presets
    def _set_preset(self, path: Path | None, name: str = "", meta: dict | None = None) -> None:
        self.preset_path = path
        self.preset_name = name
        self.preset_meta = dict(meta or {})
        self.dirty = False
        self._update_title()

    def new_board(self) -> None:
        if self._confirm_discard():
            self.chain.clear()
            self._set_preset(None)

    def open_preset(self) -> None:
        if not self._confirm_discard():
            return
        start = self.qsettings.value("last_preset_dir", str(preset_library.presets_dir()))
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir preset", start,
            f"Preset OpenPedalBoard (*{preset.PRESET_EXTENSION} *.json)",
        )
        if not path:
            return
        if not self._load_preset_file(Path(path)):
            return
        self.qsettings.setValue("last_preset_dir", str(Path(path).parent))
        # preset antigo apontando para NAM/IR fora da biblioteca: copia agora,
        # enquanto o original ainda existe, e pede para salvar o preset.
        # Arquivos que ficam junto dos presets (ex.: ir/ de um pacote) ficam lá.
        adopted = registry.adopt_into_library(self.chain,
                                              keep_under=[preset_library.presets_dir(),
                                                          Path(path).parent])
        self.dirty = adopted > 0
        if adopted:
            self.statusBar().showMessage(
                f"{adopted} arquivo(s) NAM/IR copiado(s) para a biblioteca do app. "
                "Salve o preset (Ctrl+S) para usar as cópias.", 10000
            )
        self._update_title()

    def _load_preset_file(self, path: Path, quiet: bool = False) -> bool:
        """``quiet``: avisa na barra de status em vez de abrir janelas (troca pelo pé)."""
        try:
            data = preset.read_preset(path)
            warnings = preset.load_preset_dict(self.chain, data)
        except Exception as exc:  # noqa: BLE001
            if quiet:
                self.statusBar().showMessage(f"Erro ao abrir preset: {exc}", 10000)
            else:
                QMessageBox.warning(self, "Erro ao abrir preset", str(exc))
            return False
        self._set_preset(path, data.get("name", ""), preset.metadata_of(data))
        if quiet:
            text = f"Preset: {self.preset_name or path.name}"
            if warnings:
                text += f" (não carregaram: {'; '.join(warnings)})"
            self.statusBar().showMessage(text, 10000)
        elif warnings:
            QMessageBox.information(self, "Alguns pedais não carregaram", "\n".join(warnings))
        return True

    def load_library_preset(self, item: PresetEntry) -> None:
        """Abre um preset da pasta de presets (menu Presets)."""
        if not self._confirm_discard() or not self._load_preset_file(item.path):
            return
        tip = " ".join(t for t in (item.description, item.notes) if t)
        if tip:
            self.statusBar().showMessage(tip, 20000)

    def save_preset(self) -> bool:
        if self.preset_path is None:
            return self.save_preset_as()
        try:
            preset.save_preset(self.chain, self.preset_path, self.preset_name, self.preset_meta)
        except OSError as exc:
            QMessageBox.warning(self, "Erro ao salvar preset", str(exc))
            return False
        self.dirty = False
        self._update_title()
        if library.is_inside(self.preset_path, preset_library.presets_dir()):
            self.rebuild_presets_menu()
        return True

    def save_preset_as(self) -> bool:
        start = self.qsettings.value("last_preset_dir", str(preset_library.presets_dir()))
        path, _ = QFileDialog.getSaveFileName(
            self, "Salvar preset", start, f"Preset OpenPedalBoard (*{preset.PRESET_EXTENSION})"
        )
        if not path:
            return False
        if not path.endswith(preset.PRESET_EXTENSION):
            path += preset.PRESET_EXTENSION
        self.preset_path = Path(path)
        self.preset_name = ""  # o nome passa a ser o do arquivo
        self.qsettings.setValue("last_preset_dir", str(self.preset_path.parent))
        return self.save_preset()

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        answer = QMessageBox.question(
            self, "Alterações não salvas", "Descartar as alterações do board atual?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    def _mark_dirty(self) -> None:
        self.dirty = True
        self._update_title()

    def _update_title(self) -> None:
        name = self.preset_name or (self.preset_path.name if self.preset_path else "sem título")
        self.setWindowTitle(f"OpenPedalBoard — {name}{' *' if self.dirty else ''}")

    # ------------------------------------------------------------ Afinador
    def toggle_tuner(self) -> None:
        self.set_tuner(not self.engine.tuner_active)

    def set_tuner(self, on: bool) -> None:
        """Liga/desliga o modo afinador (como pisar no pedal afinador)."""
        self.engine.tuner_mute = self.tuner_panel.mute_box.isChecked()
        if on:
            self.tuner_panel.set_audio_running(self.engine.running)
            self.tuner_panel.show()
        else:
            self.tuner_panel.hide()
        self.engine.tuner_active = on
        self.tuner_action.setChecked(on)
        self.tuner_button.setChecked(on)
        self.tuner_button.setStyleSheet("background: #b8860b; color: #111;" if on else "")

    # ------------------------------------------------------------ Looper
    def toggle_looper(self) -> None:
        self.set_looper(self.looper_bar.isHidden())

    def set_looper(self, on: bool) -> None:
        """Mostra ou esconde a barra. Não muda o que está tocando."""
        self.looper_bar.setVisible(on)
        self.midi.looper_open = on  # os botões do pedal MIDI passam a comandar o looper
        self.looper_action.setChecked(on)
        self.looper_button.setChecked(on)

    def loop(self, command: str, at: float | None = None) -> None:
        """Executa um comando do looper. ``at``: instante da pisada, em ``time.monotonic``."""
        looper = self.engine.looper
        if not looper.live and command in ("record", "rhythm"):
            self.set_looper(True)
            self.statusBar().showMessage("Ligue o áudio (F5) para usar o looper", 5000)
            return
        looper.post(command, at=at)
        if command == "record":
            self.set_looper(True)

    def export_loop(self) -> None:
        looper = self.engine.looper
        if looper.current is None:
            self.statusBar().showMessage("Este banco está vazio", 5000)
            return
        start = Path(self.qsettings.value("last_loop_dir", str(Path.home()))) / "loop.wav"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar o loop", str(start), "WAV (*.wav)")
        if not path:
            return
        if not path.lower().endswith(".wav"):
            path += ".wav"
        try:
            looper.export_wav(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Erro ao exportar o loop", str(exc))
            return
        self.qsettings.setValue("last_loop_dir", str(Path(path).parent))
        self.statusBar().showMessage(f"Loop gravado em {path}", 8000)

    def calibrate_latency(self) -> None:
        looper = self.engine.looper
        if not looper.live:
            self.statusBar().showMessage("Ligue o áudio (F5) para calibrar a latência", 5000)
        elif looper.view().state != STOPPED:
            self.statusBar().showMessage("Pare o loop para calibrar a latência", 5000)
        elif CalibrationDialog(looper, self).exec():
            self.looper_bar.save_settings()

    def _refresh_looper(self) -> None:
        looper = self.engine.looper
        view = looper.view()
        if not self.looper_bar.isHidden():
            self.looper_bar.refresh(view)
        color = "" if view.state == STOPPED else (
            f"background: {STATE_COLORS[view.state].name()}; color: #111;")
        if self.looper_button.styleSheet() != color:
            self.looper_button.setStyleSheet(color)
        while looper.notices:
            self.statusBar().showMessage(looper.notices.popleft(), 5000)
        self._loop_ticks += 1
        if self._loop_ticks % 30 == 0:
            looper.compact()

    # ------------------------------------------------------------ Pedal MIDI
    def configure_midi(self, pending: midi.MidiAction | None = None) -> None:
        dialog = MidiDialog(self.midi, self.chain, pending, self)
        if not dialog.exec():
            return
        self.midi.config = dialog.result_config()
        try:
            midi.save_config(self.midi.config)
        except OSError as exc:
            QMessageBox.warning(self, "Erro ao salvar a configuração MIDI", str(exc))

    def learn_pedal(self, pedal) -> None:
        """Menu do pedal: falta só pisar no botão que vai ligá-lo e desligá-lo."""
        target = midi.pedal_target(pedal, self.chain)
        self.configure_midi(midi.MidiAction(midi.TOGGLE_PEDAL, target))

    def handle_midi(self, gesture: midi.MidiGesture) -> None:
        action = self.midi.actions.get(gesture)
        # com uma janela aberta (salvar, configurar...) o pé não mexe no board
        if action is None or QApplication.activeModalWidget() is not None:
            return
        if action.kind == midi.TOGGLE_PEDAL:
            self._midi_toggle_pedal(action.target)
        elif action.kind == midi.TOGGLE_TUNER:
            self.toggle_tuner()
        elif action.kind == midi.TOGGLE_LOOPER:
            self.toggle_looper()
        elif action.kind in LOOP_COMMANDS:
            self.loop(LOOP_COMMANDS[action.kind], self.midi.pressed_at(gesture))
        elif action.kind == midi.OPEN_PRESET:
            path = preset_library.presets_dir() / action.target
            if path.is_file():
                self._midi_open_preset(path)
            else:
                self.statusBar().showMessage(f"Preset não encontrado: {action.target}", 5000)
        else:
            step = 1 if action.kind == midi.NEXT_PRESET else -1
            entry = preset_library.neighbor(self.preset_path, step)
            if entry is not None:
                self._midi_open_preset(entry.path)

    def _midi_toggle_pedal(self, target: str) -> None:
        pedal = midi.find_pedal(target, self.chain)
        if pedal is None:
            self.statusBar().showMessage("Este board não tem o pedal desse botão", 5000)
            return
        # não marca o preset como alterado: ligar e desligar faz parte de tocar
        pedal.enabled = not pedal.enabled
        self.board.canvas.widgets[pedal.uid].sync_from_model()
        self.statusBar().showMessage(
            f"{pedal.name}: {'ligado' if pedal.enabled else 'desligado'}", 3000
        )

    def _midi_open_preset(self, path: Path) -> None:
        """Troca sem abrir janelas. Com alterações não salvas, pede para pisar de novo."""
        now = time.monotonic()
        confirmed = (self._midi_confirm is not None and self._midi_confirm[0] == path
                     and now - self._midi_confirm[1] <= MIDI_CONFIRM_SECONDS)
        if self.dirty and not confirmed:
            self._midi_confirm = (path, now)
            self.statusBar().showMessage(
                "O board tem alterações não salvas. Pise de novo para trocar sem salvar.",
                int(MIDI_CONFIRM_SECONDS * 1000),
            )
            return
        self._midi_confirm = None
        self._load_preset_file(path, quiet=True)

    def _update_midi_status(self) -> None:
        port = self.midi.port
        self.midi_label.setVisible(bool(port))
        name = port.split(":")[0]  # ALSA: "aparelho:porta"
        self.midi_label.setText(f"MIDI: {name}" if self.midi.connected
                                else f"MIDI: {name} desligado")
        self.midi_label.setToolTip(self.midi.error or port)

    # ------------------------------------------------------------ Áudio
    def _load_audio_settings(self) -> AudioSettings:
        s = AudioSettings()
        q = self.qsettings
        for key, cast in (("input_device", int), ("output_device", int), ("input_channel", int),
                          ("sample_rate", int), ("block_size", int)):
            value = q.value(f"audio/{key}")
            if value not in (None, "", "None"):
                setattr(s, key, cast(value))
        s.stereo_input = q.value("audio/stereo_input", False, type=bool)
        return s

    def _save_audio_settings(self) -> None:
        s = self.engine.settings
        for key in ("input_device", "output_device", "input_channel", "sample_rate",
                    "block_size", "stereo_input"):
            self.qsettings.setValue(f"audio/{key}", getattr(s, key))

    def configure_audio(self) -> None:
        try:
            dialog = DeviceDialog(self.engine.settings, self)
        except Exception as exc:  # noqa: BLE001 - ex.: PortAudio ausente
            QMessageBox.critical(self, "Áudio indisponível", str(exc))
            return
        if dialog.exec():
            was_running = self.engine.running
            self.engine.settings = dialog.result_settings()
            self._save_audio_settings()
            if was_running:
                self.start_audio()

    def toggle_audio(self) -> None:
        if self.engine.running:
            self.stop_audio()
        else:
            self.start_audio()

    def start_audio(self) -> None:
        try:
            from openpedalboard.audio import devices

            out = next((d for d in devices.list_devices()
                        if d.index == self.engine.settings.output_device), None)
            if out is not None:
                self.engine.settings.output_channels = max(1, min(2, out.max_output_channels))
            self.engine.start()
        except Exception as exc:  # noqa: BLE001
            self.engine.stop()
            QMessageBox.critical(
                self, "Erro ao iniciar áudio",
                f"{exc}\n\nVerifique os dispositivos em Áudio → Entrada e saída.",
            )
        self._sync_power()

    def stop_audio(self) -> None:
        self.engine.stop()
        self._sync_power()

    def _sync_power(self) -> None:
        on = self.engine.running
        self.power_button.setChecked(on)
        self.power_action.setChecked(on)
        self.power_button.setText("⏻  Áudio ligado" if on else "⏻  Áudio desligado")
        self.power_button.setStyleSheet("background: #2e7d32;" if on else "")
        self.tuner_panel.set_audio_running(on)
        self._update_status()

    def _refresh_meters(self) -> None:
        self._refresh_looper()
        self.in_meter.setValue(_peak_to_meter(self.engine.input_peak))
        self.out_meter.setValue(_peak_to_meter(self.engine.output_peak))
        if not self.engine.running:
            self.engine.input_peak *= 0.8
            self.engine.output_peak *= 0.8
        if self.engine.running:
            self._update_status()

    def _update_status(self) -> None:
        e = self.engine
        if e.running:
            s = e.settings
            text = (f"{s.sample_rate} Hz · buffer {s.block_size} · latência ≈ "
                    f"{e.latency_ms:.1f} ms · CPU {e.cpu_load * 100:.0f}% · xruns {e.xruns}")
            if e.last_error:
                text += f" · erro: {e.last_error}"
        else:
            text = "Áudio desligado — escolha os dispositivos em Áudio → Entrada e saída"
        self.status_label.setText(text)

    # ------------------------------------------------------------ Outros
    def about(self) -> None:
        QMessageBox.about(
            self, "Sobre o OpenPedalBoard",
            f"<b>OpenPedalBoard {__version__}</b><br>Pedalboard virtual open source (GPL-3.0)."
            "<br><br>Efeitos: Spotify pedalboard · Modelos: Neural Amp Modeler · GUI: Qt/PySide6",
        )

    def closeEvent(self, event):
        if not self._confirm_discard():
            event.ignore()
            return
        if self.engine.looper.has_loops:
            answer = QMessageBox.question(
                self, "Loops gravados",
                "Os loops gravados são perdidos ao sair. Para guardar, use Exportar o loop em "
                "WAV.\n\nSair mesmo assim?",
                QMessageBox.StandardButton.Close | QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Close:
                event.ignore()
                return
        self.looper_bar.save_settings()
        self.engine.stop()
        self.midi.close()
        event.accept()
