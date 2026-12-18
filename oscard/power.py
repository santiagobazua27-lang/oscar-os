"""Batería y modos de energía.

* Batería: UPower por D-Bus (``/org/freedesktop/UPower/devices/DisplayDevice``: Percentage,
  State, TimeToEmpty, TimeToFull). Sin UPower, se lee /sys/class/power_supply (sin tiempos).
* Modos de energía: power-profiles-daemon (o tuned-ppd, que ofrece la misma API) en
  ``org.freedesktop.UPower.PowerProfiles`` (o el nombre antiguo ``net.hadess.PowerProfiles``):
  propiedad ``ActiveProfile`` = power-saver | balanced | performance. Cambiarla lo autoriza polkit.
* Aviso de batería baja: al 20 % un aviso normal y al 10 % uno crítico (pasa aunque esté
  activado «No molestar»). Una vez por descarga: se rearma al enchufar el cargador.
"""

from __future__ import annotations

import threading

from .devices.common import DeviceError
from .system import Controls

PROFILES = ("power-saver", "balanced", "performance")
PPD = [("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles", "org.freedesktop.UPower.PowerProfiles"),
       ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles")]
UPOWER = ("org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device")
STATES = {1: "charging", 2: "discharging", 3: "empty", 4: "full", 5: "pending-charge", 6: "pending-discharge"}


def low_battery_level(percent: int, charging: bool) -> int | None:
    """Umbral alcanzado (20 o 10) o None."""
    if charging:
        return None
    if percent <= 10:
        return 10
    if percent <= 20:
        return 20
    return None


class Power:
    def __init__(self, settings, notify, dev: bool, bus=None, modules=None, controls: Controls | None = None):
        self.settings = settings
        self.notify = notify            # (resumen, cuerpo, urgencia) -> None
        self.dev = dev
        self.controls = controls or Controls()
        self.Gio = self.GLib = None
        self.bus = bus
        if modules is not None:
            self.Gio, self.GLib = modules
        elif bus is None:
            try:
                import gi  # type: ignore
                gi.require_version("Gio", "2.0")
                from gi.repository import Gio, GLib  # type: ignore
                self.Gio, self.GLib = Gio, GLib
                self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            except Exception:
                self.bus = None
        self.sim = {"profile": "balanced", "percent": 76, "charging": False} if dev and self.bus is None else None
        self._warned: int | None = None
        self._stop = threading.Event()

    # --- D-Bus -----------------------------------------------------------------
    def _get_all(self, dest, path, iface) -> dict:
        res = self.bus.call_sync(dest, path, "org.freedesktop.DBus.Properties", "GetAll",
                                 self.GLib.Variant("(s)", (iface,)), None, self.Gio.DBusCallFlags.NONE, 2000, None)
        return res.unpack()[0]

    def _ppd(self):
        if self.bus is None:
            return None, None
        for dest, path, iface in PPD:
            try:
                return (dest, path, iface), self._get_all(dest, path, iface)
            except Exception:
                continue
        return None, None

    # --- consulta ------------------------------------------------------------------
    def battery(self) -> dict:
        if self.sim is not None:
            pct, charging = self.sim["percent"], self.sim["charging"]
            return {"available": True, "simulated": True, "percent": pct, "charging": charging,
                    "state": "charging" if charging else "discharging",
                    "time_to_empty": None if charging else pct * 156, "time_to_full": 2400 if charging else None}
        if self.bus is not None:
            try:
                d = self._get_all(*UPOWER)
                if d.get("IsPresent") and d.get("Type", 2) == 2:
                    state = STATES.get(int(d.get("State", 0)), "unknown")
                    return {"available": True, "simulated": False, "percent": int(round(float(d.get("Percentage", 0)))),
                            "charging": state in ("charging", "full", "pending-charge"), "state": state,
                            "time_to_empty": int(d.get("TimeToEmpty") or 0) or None,
                            "time_to_full": int(d.get("TimeToFull") or 0) or None}
            except Exception:
                pass
        bat = self.controls._battery()
        if not bat.get("available"):
            return {"available": False, "simulated": False}
        return {"available": True, "simulated": False, "percent": bat["percent"], "charging": bat["charging"],
                "state": "charging" if bat["charging"] else "discharging", "time_to_empty": None, "time_to_full": None}

    def profiles(self) -> dict:
        if self.sim is not None:
            return {"available": True, "simulated": True, "active": self.sim["profile"], "choices": list(PROFILES),
                    "degraded": None}
        where, props = self._ppd()
        if not props:
            return {"available": False, "simulated": False,
                    "reason": "Instala power-profiles-daemon (o tuned-ppd) para elegir el modo de energía"}
        choices = [p.get("Profile") for p in props.get("Profiles") or [] if p.get("Profile") in PROFILES]
        return {"available": True, "simulated": False, "active": props.get("ActiveProfile"), "degraded": props.get("PerformanceDegraded") or None,
                "choices": [p for p in PROFILES if p in choices] or list(PROFILES)}

    def state(self) -> dict:
        return {"battery": self.battery(), "profiles": self.profiles()}

    def set_profile(self, profile) -> dict:
        if profile not in PROFILES:
            raise DeviceError(400, "bad_profile", "Modo de energía no válido")
        if self.sim is not None:
            self.sim["profile"] = profile
            return self.state()
        where, props = self._ppd()
        if not where:
            raise DeviceError(501, "unavailable", "No hay servicio de modos de energía (power-profiles-daemon)")
        if profile not in self.profiles()["choices"]:
            raise DeviceError(409, "not_supported", "Este equipo no admite ese modo")
        dest, path, iface = where
        V = self.GLib.Variant
        flags = getattr(self.Gio.DBusCallFlags, "ALLOW_INTERACTIVE_AUTHORIZATION", self.Gio.DBusCallFlags.NONE)
        try:
            self.bus.call_sync(dest, path, "org.freedesktop.DBus.Properties", "Set",
                               V("(ssv)", (iface, "ActiveProfile", V("s", profile))), None, flags, 30000, None)
        except Exception as exc:
            raise DeviceError(409, "profile_failed", "No se pudo cambiar el modo de energía",
                              str(getattr(exc, "message", exc))[:200])
        return self.state()

    # --- aviso de batería baja ----------------------------------------------------------
    def check_battery(self) -> int | None:
        bat = self.battery()
        if not bat.get("available"):
            return None
        level = low_battery_level(bat["percent"], bat["charging"])
        if level is None:
            if bat["charging"]:
                self._warned = None
            return None
        if self._warned is not None and self._warned <= level:
            return None             # ya se avisó de este umbral (o de uno más bajo)
        self._warned = level
        if not self.settings.get("lowBatteryWarn"):
            return level
        mins = round((bat.get("time_to_empty") or 0) / 60)
        rest = f" Quedan unos {mins} minutos." if mins else ""
        if level == 10:
            self.notify("Batería muy baja", f"Queda un {bat['percent']} %.{rest} Conecta el cargador ya.", 2)
        else:
            self.notify("Batería baja", f"Queda un {bat['percent']} %.{rest} Conecta el cargador pronto.", 1)
        return level

    def watch(self) -> None:
        def loop():
            while not self._stop.wait(60):
                try:
                    self.check_battery()
                except Exception:
                    pass
        threading.Thread(target=loop, name="oscard-power", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
