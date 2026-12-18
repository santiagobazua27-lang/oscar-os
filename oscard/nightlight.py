"""Luz nocturna con horario.

* En la sesión Hyprland, con hyprsunset (filtro de color del propio compositor, afecta a
  todas las ventanas): ``hyprctl hyprsunset temperature N`` / ``hyprctl hyprsunset identity``.
* Si no hay hyprsunset, el shell pone un filtro cálido encima de todo (como hasta ahora).

El horario («de 21:00 a 07:00») lo vigila oscard: en cada cambio de tramo enciende o apaga
el ajuste «nightLight», así se puede seguir encendiendo o apagando a mano entre medias.
"""

from __future__ import annotations

import datetime as _dt
import shutil
import subprocess
import threading


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def in_window(now: _dt.time, start: str, end: str) -> bool:
    """¿Está «now» dentro del tramo [start, end)? El tramo puede cruzar la medianoche."""
    t, a, b = now.hour * 60 + now.minute, _minutes(start), _minutes(end)
    if a == b:
        return False
    return a <= t < b if a < b else (t >= a or t < b)


class NightLight:
    def __init__(self, settings, publish, session_hyprland: bool, runner=None, which=shutil.which, clock=None):
        self.settings = settings
        self.publish = publish or (lambda *_a: None)
        self.run = runner or self._run
        self.clock = clock or (lambda: _dt.datetime.now().time())
        self.backend = "hyprsunset" if session_hyprland and which("hyprsunset") and which("hyprctl") else "overlay"
        self._last_auto = None
        self._stop = threading.Event()

    @staticmethod
    def _run(args) -> bool:
        try:
            return subprocess.run(args, capture_output=True, timeout=5, check=False,
                                  stdin=subprocess.DEVNULL).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def info(self) -> dict:
        return {"backend": self.backend}

    def apply(self, values: dict) -> bool:
        """Aplica el estado actual del filtro (solo con hyprsunset; el filtro del shell lo dibuja la página)."""
        if self.backend != "hyprsunset":
            return True
        if values.get("nightLight"):
            temp = int(values.get("nightLightTemp", 4000))
            return self.run(["hyprctl", "hyprsunset", "temperature", str(max(2500, min(6000, temp)))])
        return self.run(["hyprctl", "hyprsunset", "identity"])

    def tick(self) -> None:
        """Comprueba el horario: solo cambia el ajuste al entrar o salir del tramo."""
        values = self.settings.all()
        if not values.get("nightLightAuto"):
            self._last_auto = None
            return
        should = in_window(self.clock(), values["nightLightFrom"], values["nightLightTo"])
        if should == self._last_auto:
            return
        self._last_auto = should
        if values.get("nightLight") != should:
            values = self.settings.update({"nightLight": should})
            self.publish("settings.changed", values)
        self.apply(values)

    def on_settings(self, changed: dict, values: dict) -> None:
        if any(k in changed for k in ("nightLightAuto", "nightLightFrom", "nightLightTo")):
            self._last_auto = None   # el horario cambió: se reevalúa ya
            self.tick()
        if any(k in changed for k in ("nightLight", "nightLightTemp")):
            self.apply(self.settings.all())

    def watch(self) -> None:
        def loop():
            # hyprsunset tarda un momento en arrancar con la sesión: se reintenta al principio.
            for _ in range(10):
                if self.apply(self.settings.all()) or self._stop.wait(1.5):
                    break
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:
                    pass
                self._stop.wait(30)
        threading.Thread(target=loop, name="oscard-nightlight", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
