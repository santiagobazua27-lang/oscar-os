"""Información del sistema, controles rápidos y acciones de energía.

Los controles usan herramientas estándar de Linux si están instaladas
(wpctl de PipeWire, brightnessctl, nmcli de NetworkManager, bluetoothctl).
Cada orden es una lista fija de argumentos; los valores numéricos se
validan antes de usarse y nunca se pasa texto libre a un intérprete.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import CODENAME, __version__

IS_LINUX = sys.platform.startswith("linux")


class SystemError_(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _run(args: list[str], timeout: float = 3.0) -> str | None:
    if not IS_LINUX or not shutil.which(args[0]):
        return None
    try:
        res = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False,
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def os_name() -> str:
    if IS_LINUX:
        text = _read("/etc/os-release") or ""
        m = re.search(r'^PRETTY_NAME="?([^"\n]+)"?', text, re.M)
        if m:
            return m.group(1)
        return "Linux"
    if sys.platform == "win32":
        return f"Windows {platform.release()} (modo desarrollo)"
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]} (modo desarrollo)"
    return platform.system()


def info(extra: dict | None = None) -> dict:
    data = {
        "oscar": {"version": __version__, "codename": CODENAME},
        "os": os_name(),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "hostname": socket.gethostname(),
        "python": platform.python_version(),
        "session": os.environ.get("XDG_SESSION_TYPE") or ("wayland" if os.environ.get("WAYLAND_DISPLAY") else None),
        "desktop_session": bool(os.environ.get("OSCAR_SESSION")),
        "cpu": None,
        "memory_total": None,
        "uptime": None,
    }
    if IS_LINUX:
        cpu = _read("/proc/cpuinfo") or ""
        m = re.search(r"^model name\s*:\s*(.+)$", cpu, re.M)
        data["cpu"] = m.group(1).strip() if m else None
        mem = _read("/proc/meminfo") or ""
        m = re.search(r"^MemTotal:\s*(\d+)\s*kB", mem, re.M)
        data["memory_total"] = int(m.group(1)) * 1024 if m else None
        up = _read("/proc/uptime")
        if up:
            try:
                data["uptime"] = int(float(up.split()[0]))
            except ValueError:
                pass
    else:
        data["cpu"] = platform.processor() or None
    if extra:
        data.update(extra)
    return data


class Controls:
    """Accesos rápidos del centro de control: volumen, brillo, wifi, bluetooth y batería.

    Wi‑Fi, Bluetooth y volumen se toman de los backends de dispositivos (reales o
    simulados en desarrollo); si no hay, se recurre a wpctl / nmcli / bluetoothctl.
    """

    def __init__(self, devices=None):
        self._lock = threading.Lock()
        self.devices = devices

    def _dev(self, name):
        backend = getattr(self.devices, name, None) if self.devices else None
        return backend if backend is not None and getattr(backend, "available", False) else None

    # --- lectura -------------------------------------------------------------
    def state(self) -> dict:
        return {
            "volume": self._volume(),
            "brightness": self._brightness(),
            "wifi": self._wifi(),
            "bluetooth": self._bluetooth(),
            "battery": self._battery(),
        }

    def _volume(self) -> dict:
        audio = self._dev("audio")
        if audio:
            out = audio.default_output()
            if out:
                return {"available": True, "value": min(100, out["volume"]), "muted": out["muted"],
                        "backend": "simulado" if audio.simulated else "pactl", "simulated": audio.simulated}
        out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        if out:
            m = re.search(r"Volume:\s*([\d.]+)", out)
            if m:
                return {"available": True, "value": round(min(1.5, float(m.group(1))) * 100),
                        "muted": "MUTED" in out, "backend": "wpctl"}
        return {"available": False}

    def _brightness(self) -> dict:
        out = _run(["brightnessctl", "-m", "-c", "backlight"])
        if out:
            parts = out.strip().split("\n")[0].split(",")
            if len(parts) >= 4 and parts[3].endswith("%"):
                try:
                    return {"available": True, "value": int(parts[3][:-1]), "backend": "brightnessctl"}
                except ValueError:
                    pass
        return {"available": False}

    def _wifi(self) -> dict:
        net = self._dev("network")
        if net:
            st = net.state()
            return {"available": True, "on": st["enabled"], "ssid": st["current"],
                    "backend": "simulado" if net.simulated else "nmcli", "simulated": net.simulated}
        out = _run(["nmcli", "-t", "-f", "WIFI", "radio"])
        if out is None:
            return {"available": False}
        on = out.strip() == "enabled"
        ssid = None
        if on:
            lines = _run(["nmcli", "-t", "-f", "ACTIVE,SSID", "device", "wifi"]) or ""
            for line in lines.splitlines():
                if line.startswith("yes:"):
                    ssid = line[4:].replace("\\:", ":") or None
                    break
        return {"available": True, "on": on, "ssid": ssid, "backend": "nmcli"}

    def _bluetooth(self) -> dict:
        bt = self._dev("bluetooth")
        if bt:
            st = bt.state()
            connected = [d["name"] for d in st.get("devices", []) if d["connected"]]
            return {"available": st.get("adapter", True), "on": st.get("powered", False),
                    "connected": connected, "backend": "simulado" if bt.simulated else "bluez", "simulated": bt.simulated}
        out = _run(["bluetoothctl", "show"], timeout=2.5)
        if not out or "Controller" not in out:
            return {"available": False}
        return {"available": True, "on": bool(re.search(r"Powered:\s*yes", out)), "backend": "bluetoothctl"}

    def _battery(self) -> dict:
        if not IS_LINUX:
            return {"available": False}
        for bat in sorted(Path("/sys/class/power_supply").glob("BAT*")):
            cap = _read(str(bat / "capacity"))
            status = (_read(str(bat / "status")) or "").strip()
            if cap:
                try:
                    return {"available": True, "percent": int(cap.strip()),
                            "charging": status in ("Charging", "Full"), "status": status}
                except ValueError:
                    continue
        return {"available": False}

    # --- escritura -----------------------------------------------------------
    def set(self, name, value) -> dict:
        audio, net, bt = self._dev("audio"), self._dev("network"), self._dev("bluetooth")
        if name in ("volume", "mute") and audio and audio.default_output():
            out = audio.default_output()
            if name == "volume":
                audio.set_volume("output", out["id"], self._num(value, 0, 100))
            else:
                if not isinstance(value, bool):
                    raise SystemError_(400, "bad_value", "Valor no válido")
                audio.set_mute("output", out["id"], value)
            return self.state()
        if name == "wifi" and net:
            if not isinstance(value, bool):
                raise SystemError_(400, "bad_value", "Valor no válido")
            net.set_enabled(value)
            return self.state()
        if name == "bluetooth" and bt:
            if not isinstance(value, bool):
                raise SystemError_(400, "bad_value", "Valor no válido")
            bt.set_powered(value)
            return self.state()
        with self._lock:
            if name == "volume":
                v = self._num(value, 0, 100)
                if _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{v / 100:.2f}"]) is None:
                    raise SystemError_(501, "unavailable", "No hay control de volumen (wpctl) en este sistema")
            elif name == "mute":
                if not isinstance(value, bool):
                    raise SystemError_(400, "bad_value", "Valor no válido")
                if _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if value else "0"]) is None:
                    raise SystemError_(501, "unavailable", "No hay control de volumen (wpctl) en este sistema")
            elif name == "brightness":
                v = self._num(value, 1, 100)
                if _run(["brightnessctl", "-q", "-c", "backlight", "set", f"{v}%"]) is None:
                    raise SystemError_(501, "unavailable", "No hay control de brillo (brightnessctl) en este sistema")
            elif name == "wifi":
                if not isinstance(value, bool):
                    raise SystemError_(400, "bad_value", "Valor no válido")
                if _run(["nmcli", "radio", "wifi", "on" if value else "off"], timeout=6) is None:
                    raise SystemError_(501, "unavailable", "No hay control de wifi (NetworkManager) en este sistema")
            elif name == "bluetooth":
                if not isinstance(value, bool):
                    raise SystemError_(400, "bad_value", "Valor no válido")
                if _run(["bluetoothctl", "power", "on" if value else "off"], timeout=6) is None:
                    raise SystemError_(501, "unavailable", "No hay control de bluetooth en este sistema")
            else:
                raise SystemError_(400, "unknown_control", "Control desconocido")
        time.sleep(0.05)
        return self.state()

    @staticmethod
    def _num(value, lo, hi) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SystemError_(400, "bad_value", "Se esperaba un número")
        return int(max(lo, min(hi, value)))


def power(action, request_shutdown) -> dict:
    """Acciones de energía. Solo dentro de una sesión de Oscar OS en Linux."""
    if action not in ("logout", "suspend", "reboot", "poweroff"):
        raise SystemError_(400, "bad_action", "Acción no válida")
    if not (IS_LINUX and os.environ.get("OSCAR_SESSION")):
        raise SystemError_(409, "not_in_session",
                           "Solo disponible dentro de una sesión de Oscar OS (inicia «Oscar OS» desde el gestor de sesiones)")
    if action == "logout":
        request_shutdown(delay=0.6)
        return {"ok": True}
    systemctl = shutil.which("systemctl") or shutil.which("loginctl")
    if not systemctl:
        raise SystemError_(501, "unavailable", "No se encontró systemctl/loginctl")
    subprocess.Popen([systemctl, action], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return {"ok": True}
