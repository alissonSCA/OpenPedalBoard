"""Diálogo para escolher entrada, saída, taxa de amostragem e buffer."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from openpedalboard.audio import devices
from openpedalboard.audio.engine import AudioSettings

SAMPLE_RATES = [44100, 48000, 88200, 96000]
BLOCK_SIZES = [32, 64, 128, 256, 512, 1024]


class DeviceDialog(QDialog):
    def __init__(self, settings: AudioSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurar áudio")
        self.setMinimumWidth(480)
        self.settings = settings

        self.host = QComboBox()
        self.input = QComboBox()
        self.input_channel = QSpinBox()
        self.input_channel.setRange(1, 64)
        self.stereo = QCheckBox("Entrada estéreo (canais N e N+1) — teclado, multiefeitos")
        self.output = QComboBox()
        self.rate = QComboBox()
        for sr in SAMPLE_RATES:
            self.rate.addItem(f"{sr} Hz", sr)
        self.block = QComboBox()
        for bs in BLOCK_SIZES:
            self.block.addItem(str(bs), bs)
        self.latency_hint = QLabel()
        self.latency_hint.setStyleSheet("color: #8a8f96;")

        form = QFormLayout()
        form.addRow("Sistema de áudio:", self.host)
        form.addRow("Entrada:", self.input)
        form.addRow("Canal do instrumento:", self.input_channel)
        form.addRow("", self.stereo)
        form.addRow("Saída:", self.output)
        form.addRow("Taxa de amostragem:", self.rate)
        form.addRow("Tamanho do buffer:", self.block)
        form.addRow("", self.latency_hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        tip = QLabel(
            "Dica (Linux): com PipeWire, escolha <b>JACK</b> e rode o app com "
            "<code>pw-jack openpedalboard</code> para a menor latência."
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        layout.addWidget(buttons)

        self._load()
        self.host.currentIndexChanged.connect(self._fill_devices)
        self.input.currentIndexChanged.connect(self._update_channels)
        self.rate.currentIndexChanged.connect(self._update_hint)
        self.block.currentIndexChanged.connect(self._update_hint)

    def _load(self) -> None:
        apis = devices.host_apis()
        all_devices = {d.index: d for d in devices.list_devices()}
        current = all_devices.get(self.settings.input_device) or all_devices.get(
            self.settings.output_device
        )
        wanted = current.host_api if current else devices.preferred_host_api()
        for name in apis:
            self.host.addItem(name)
        if wanted in apis:
            self.host.setCurrentIndex(apis.index(wanted))
        self._fill_devices()
        self.input_channel.setValue(self.settings.input_channel + 1)
        self.stereo.setChecked(self.settings.stereo_input)
        self._select(self.rate, self.settings.sample_rate)
        self._select(self.block, self.settings.block_size)
        self._update_hint()

    @staticmethod
    def _select(combo: QComboBox, data) -> None:
        idx = combo.findData(data)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _fill_devices(self) -> None:
        api = self.host.currentText()
        default_in, default_out = devices.default_devices()
        for combo, items, chosen, default in (
            (self.input, devices.input_devices(api), self.settings.input_device, default_in),
            (self.output, devices.output_devices(api), self.settings.output_device, default_out),
        ):
            combo.blockSignals(True)
            combo.clear()
            for dev in items:
                is_input = combo is self.input
                channels = dev.max_input_channels if is_input else dev.max_output_channels
                combo.addItem(f"{dev.name} ({channels} canais)", dev.index)
            target = chosen if combo.findData(chosen) >= 0 else default
            self._select(combo, target)
            combo.blockSignals(False)
        self._update_channels()

    def _update_channels(self) -> None:
        index = self.input.currentData()
        dev = next((d for d in devices.list_devices() if d.index == index), None)
        self.input_channel.setMaximum(max(1, dev.max_input_channels if dev else 1))

    def _update_hint(self) -> None:
        sr = self.rate.currentData() or 48000
        bs = self.block.currentData() or 128
        self.latency_hint.setText(f"Buffer ≈ {1000 * bs / sr:.1f} ms (latência real é maior)")

    def result_settings(self) -> AudioSettings:
        s = self.settings
        s.input_device = self.input.currentData()
        s.output_device = self.output.currentData()
        s.input_channel = self.input_channel.value() - 1
        s.stereo_input = self.stereo.isChecked()
        s.sample_rate = int(self.rate.currentData())
        s.block_size = int(self.block.currentData())
        return s
