"""Descoberta de dispositivos de áudio (via PortAudio/sounddevice)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    host_api: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: float

    @property
    def label(self) -> str:
        return f"{self.name} [{self.host_api}]"


def _sd():
    import sounddevice as sd  # import tardio: falha sem PortAudio instalado

    return sd


def host_apis() -> list[str]:
    return [api["name"] for api in _sd().query_hostapis()]


def list_devices() -> list[AudioDevice]:
    sd = _sd()
    apis = sd.query_hostapis()
    devices = []
    for idx, dev in enumerate(sd.query_devices()):
        devices.append(
            AudioDevice(
                index=idx,
                name=dev["name"],
                host_api=apis[dev["hostapi"]]["name"],
                max_input_channels=int(dev["max_input_channels"]),
                max_output_channels=int(dev["max_output_channels"]),
                default_samplerate=float(dev["default_samplerate"]),
            )
        )
    return devices


def input_devices(host_api: str | None = None) -> list[AudioDevice]:
    return [
        d for d in list_devices()
        if d.max_input_channels > 0 and (host_api is None or d.host_api == host_api)
    ]


def output_devices(host_api: str | None = None) -> list[AudioDevice]:
    return [
        d for d in list_devices()
        if d.max_output_channels > 0 and (host_api is None or d.host_api == host_api)
    ]


def default_devices() -> tuple[int | None, int | None]:
    inp, out = _sd().default.device
    return (inp if inp is not None and inp >= 0 else None,
            out if out is not None and out >= 0 else None)


def preferred_host_api() -> str | None:
    """No Linux, prefere JACK (PipeWire-JACK) para baixa latência."""
    names = host_apis()
    for wanted in ("JACK Audio Connection Kit", "Windows WASAPI", "ASIO", "Core Audio", "ALSA"):
        if wanted in names:
            return wanted
    return names[0] if names else None
