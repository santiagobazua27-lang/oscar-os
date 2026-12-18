"""Estado del llavero (servicio org.freedesktop.secrets): donde los navegadores y otras apps
guardan contraseñas cifradas. Oscar usa gnome-keyring; si se entra por la pantalla de inicio de
Oscar con PAM configurado, se desbloquea solo con la contraseña de la sesión.
"""

from __future__ import annotations

import shutil
import sys

PROVIDERS = (("gnome-keyring-daemon", "gnome-keyring"), ("kwalletd6", "KWallet"), ("kwalletd5", "KWallet"),
             ("keepassxc", "KeePassXC"))


def keyring_state(which=shutil.which, bus=None) -> dict:
    installed = [name for exe, name in PROVIDERS if which(exe)]
    active = None
    if sys.platform.startswith("linux"):
        try:
            if bus is None:
                import gi  # type: ignore
                gi.require_version("Gio", "2.0")
                from gi.repository import Gio, GLib  # type: ignore
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                V, flags = GLib.Variant, Gio.DBusCallFlags.NONE
            else:
                V, flags = bus.Variant, 0
            res = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                                V("(s)", ("org.freedesktop.secrets",)), None, flags, 2000, None)
            active = bool(res.unpack()[0])
        except Exception:
            active = None
    return {
        "installed": installed, "active": active,
        "available": bool(installed),
        "reason": None if installed else "No hay ningún llavero instalado: instala gnome-keyring (el instalador de Oscar lo hace)",
    }
