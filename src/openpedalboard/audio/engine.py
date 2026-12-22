"""Motor de áudio: lê a entrada, passa pela cadeia de pedais e envia à saída."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from openpedalboard.audio.looper import Looper
from openpedalboard.audio.tuner import Tuner
from openpedalboard.core.chain import PedalChain

log = logging.getLogger(__name__)


@dataclass
class AudioSettings:
    input_device: int | None = None
    output_device: int | None = None
    input_channel: int = 0          # canal da interface onde está o instrumento
    stereo_input: bool = False      # True para teclado/fontes estéreo (canais N e N+1)
    output_channels: int = 2
    sample_rate: int = 48000
    block_size: int = 128
    latency: str | float = "low"
    extra: dict = field(default_factory=dict)


class AudioEngine:
    """Encapsula um ``sounddevice.Stream`` duplex.

    O sinal entra mono (ou estéreo), percorre ``chain`` e é espalhado para
    todos os canais de saída. Ganho de entrada, volume master e medidores de
    pico ficam aqui para a interface mostrar.
    """

    def __init__(self, chain: PedalChain, settings: AudioSettings | None = None) -> None:
        self.chain = chain
        self.settings = settings or AudioSettings()
        self.stream = None
        self.input_gain = 1.0
        self.master_gain = 1.0
        self.muted = False
        # Afinador: lê a entrada (antes dos pedais). Com ``tuner_mute`` a saída
        # fica muda enquanto afina, como um pedal afinador de verdade.
        self.tuner = Tuner(self.settings.sample_rate)
        self.tuner_active = False
        self.tuner_mute = True
        # Depois dos pedais: grava o som com efeitos e não muda ao trocar de preset.
        self.looper = Looper(self.settings.sample_rate)
        self.input_peak = 0.0
        self.output_peak = 0.0
        self.xruns = 0
        self.cpu_load = 0.0
        self.last_error: str | None = None

    # ------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self.stream is not None and self.stream.active

    @property
    def latency_ms(self) -> float | None:
        if self.stream is None:
            return None
        lat = self.stream.latency
        total = sum(lat) if isinstance(lat, (tuple, list)) else lat
        return total * 1000.0

    def start(self) -> None:
        import sounddevice as sd

        self.stop()
        s = self.settings
        in_channels = s.input_channel + (2 if s.stereo_input else 1)
        self.chain.prepare(s.sample_rate, s.block_size)
        self.chain.reset()
        self.tuner.set_sample_rate(s.sample_rate)
        self.stream = sd.Stream(
            device=(s.input_device, s.output_device),
            channels=(in_channels, s.output_channels),
            samplerate=s.sample_rate,
            blocksize=s.block_size,
            dtype="float32",
            latency=s.latency,
            callback=self._callback,
        )
        self.looper.prepare(s.sample_rate, 2 if s.stereo_input else 1)
        latency = self.stream.latency
        if not isinstance(latency, (tuple, list)):
            latency = (latency / 2, latency / 2)
        self.looper.set_latency(*latency)
        self.looper.live = True
        self.stream.start()
        self.last_error = None
        log.info("Áudio iniciado: %s", s)

    def stop(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            finally:
                self.stream = None
                self.looper.halt()

    # ------------------------------------------------------------------
    def process_block(self, indata: np.ndarray, out_channels: int) -> np.ndarray:
        """Processa um bloco (amostras, canais) e devolve (amostras, out_channels).

        Separado do callback para poder ser testado sem hardware.
        """
        s = self.settings
        ch = s.input_channel
        width = 2 if s.stereo_input else 1
        x = np.ascontiguousarray(indata[:, ch : ch + width].T, dtype=np.float32)
        x *= self.input_gain
        self.input_peak = max(self.input_peak * 0.9, float(np.max(np.abs(x))) if x.size else 0.0)

        tuning = self.tuner_active
        if tuning:
            self.tuner.feed(x[0])
        frames = indata.shape[0]
        if self.muted or (tuning and self.tuner_mute):
            y = np.zeros_like(x)
        else:
            y = np.nan_to_num(self.chain.process(x), copy=False)
            if y.shape[-1] < frames:  # alguns plugins com latência devolvem menos amostras
                y = np.pad(y, ((0, 0), (frames - y.shape[-1], 0)))
        # o loop continua soando enquanto se afina
        y = self.looper.process(y[:, -frames:])
        y *= 0.0 if self.muted else self.master_gain
        np.clip(y, -1.0, 1.0, out=y)
        self.output_peak = max(self.output_peak * 0.9, float(np.max(np.abs(y))) if y.size else 0.0)

        out = np.empty((frames, out_channels), dtype=np.float32)
        for c in range(out_channels):
            out[:, c] = y[c % y.shape[0]]
        return out

    def _callback(self, indata, outdata, frames, time, status) -> None:  # noqa: ARG002
        if status:
            self.xruns += 1
        try:
            outdata[:] = self.process_block(indata, outdata.shape[1])
        except Exception as exc:  # noqa: BLE001 - nunca derrubar a thread de áudio
            outdata.fill(0)
            self.last_error = str(exc)
        if self.stream is not None:
            self.cpu_load = self.stream.cpu_load
