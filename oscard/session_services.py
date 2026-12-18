"""Servicios de la sesión: bloqueo de pantalla (hyprlock) y reposo (hypridle).

Solo funcionan dentro de la sesión «Oscar OS (Hyprland)»: hyprlock usa el
protocolo ext-session-lock de Wayland y autentica con PAM (la contraseña la
comprueba el sistema, nunca oscard). oscard genera sus configuraciones a partir
de los Ajustes y reinicia hypridle cuando cambian los tiempos.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .compositor.hyprconf import render_hypridle, render_hyprlock
from .system import SystemError_

IS_LINUX = sys.platform.startswith("linux")
IDLE_KEYS = ("lockAfter", "suspendAfter", "lockOnSuspend")


def _quiet_popen(args):
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)


class LockService:
    def __init__(self, rundir: Path, libdir: Path, compositor_backend: str | None, which=shutil.which,
                 popen=_quiet_popen):
        self.rundir, self.libdir = rundir, libdir
        self.hyprlock = which("hyprlock") if IS_LINUX else None
        self.in_hyprland = compositor_backend == "hyprland"
        self.popen = popen
        self.config = rundir / "hyprlock.conf"

    def info(self) -> dict:
        if self.hyprlock and self.in_hyprland:
            return {"available": True, "backend": "hyprlock"}
        reason = ("El bloqueo con contraseña funciona en la sesión «Oscar OS (Hyprland)»."
                  if not self.in_hyprland else "Falta hyprlock: instálalo con scripts/instalar.sh.")
        return {"available": False, "backend": None, "reason": reason}

    def write_config(self) -> Path:
        self.rundir.mkdir(parents=True, exist_ok=True)
        self.config.write_text(render_hyprlock(self.libdir.as_posix()), encoding="utf-8")
        return self.config

    def lock(self) -> dict:
        info = self.info()
        if not info["available"]:
            raise SystemError_(409, "lock_unavailable", info["reason"])
        self.write_config()
        self.popen([self.hyprlock, "--config", str(self.config)])
        return {"ok": True}


class IdleService:
    def __init__(self, rundir: Path, lock: LockService, which=shutil.which, popen=_quiet_popen):
        self.rundir, self.lock = rundir, lock
        self.hypridle = which("hypridle") if IS_LINUX else None
        self.brightness = bool(which("brightnessctl")) if IS_LINUX else False
        self.popen = popen
        self.config = rundir / "hypridle.conf"
        self._proc = None
        self._applied = None
        self._lock = threading.Lock()

    def info(self) -> dict:
        if self.hypridle and self.lock.in_hyprland:
            return {"available": True}
        return {"available": False, "reason": "El bloqueo y la suspensión automáticos funcionan en la sesión "
                                              "«Oscar OS (Hyprland)» con hypridle."}

    def apply(self, settings: dict) -> None:
        if not self.info()["available"]:
            return
        values = tuple(settings.get(k) for k in IDLE_KEYS)
        with self._lock:
            if values == self._applied and self._proc and self._proc.poll() is None:
                return
            self.lock.write_config()
            self.config.write_text(render_hypridle(int(values[0]), int(values[1]), bool(values[2]),
                                                   str(self.lock.config), dim=self.brightness), encoding="utf-8")
            self._stop_locked()
            self._proc = self.popen([self.hypridle, "--config", str(self.config)])
            self._applied = values

    def _stop_locked(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        return Path(base) / "oscar-os"
    import tempfile
    return Path(tempfile.gettempdir()) / f"oscar-os-{os.getpid()}"
