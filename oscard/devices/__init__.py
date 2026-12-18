"""Dispositivos del sistema: Wi‑Fi (NetworkManager), sonido (PipeWire/PulseAudio) y Bluetooth (BlueZ).

En Linux se usan los servicios reales si están disponibles. En modo desarrollo
(``oscard --dev``) y sin ellos, se usan versiones simuladas, marcadas como tales
en todo lo que devuelven (``"simulated": true``) para que el shell lo indique.
"""

from __future__ import annotations

import sys

from .audio import PactlAudio, SimulatedAudio
from .bluetooth import BluezBluetooth, SimulatedBluetooth
from .common import DeviceError, Unavailable
from .network import NmcliNetwork, SimulatedNetwork

__all__ = ["Devices", "DeviceError", "create"]

IS_LINUX = sys.platform.startswith("linux")


class Devices:
    def __init__(self, network, audio, bluetooth):
        self.network = network
        self.audio = audio
        self.bluetooth = bluetooth


def _pick(real_cls, simulated_cls, dev: bool, publish, reason: str):
    if IS_LINUX:
        try:
            real = real_cls(publish=publish)
            if real.available:
                return real
            reason = getattr(real, "reason", None) or reason
        except Exception as exc:  # p. ej. sin PyGObject para BlueZ
            reason = f"{reason} ({type(exc).__name__})"
    return simulated_cls(publish=publish) if dev else Unavailable(reason)


def create(dev: bool, publish=None) -> Devices:
    return Devices(
        _pick(NmcliNetwork, SimulatedNetwork, dev, publish, "NetworkManager no está disponible"),
        _pick(PactlAudio, SimulatedAudio, dev, publish, "No hay servidor de sonido accesible"),
        _pick(BluezBluetooth, SimulatedBluetooth, dev, publish, "El Bluetooth no está disponible"),
    )
