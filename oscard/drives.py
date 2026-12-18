"""Memorias USB y discos externos con UDisks2 (D-Bus del sistema), usando Gio de PyGObject.

API documentada de UDisks2: org.freedesktop.UDisks2.Block (IdLabel, IdUsage, HintIgnore,
HintSystem, Drive), .Filesystem (Mount, Unmount, MountPoints) y .Drive (Removable,
Ejectable, CanPowerOff, Eject, PowerOff). Montar unidades extraíbles no pide contraseña
en una sesión local activa (regla polkit por defecto de udisks); si hiciera falta, la
pide el agente de polkit de la sesión.

Las unidades cifradas (LUKS) se muestran pero todavía no se pueden abrir desde Oscar.
"""

from __future__ import annotations

import re
from pathlib import Path

from .devices.common import DeviceError
from .glibloop import Debouncer, LoopThread

UDISKS = "org.freedesktop.UDisks2"
ROOT = "/org/freedesktop/UDisks2"
BLOCK = "org.freedesktop.UDisks2.Block"
FS = "org.freedesktop.UDisks2.Filesystem"
DRIVE = "org.freedesktop.UDisks2.Drive"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ERRORS = [
    ("DeviceBusy", "La unidad está en uso: cierra los archivos y programas que la usan y vuelve a intentarlo."),
    ("target is busy", "La unidad está en uso: cierra los archivos y programas que la usan y vuelve a intentarlo."),
    ("NotAuthorized", "No tienes permiso para hacerlo (lo decide polkit)."),
    ("Cancelled", "Se canceló la operación."),
    ("AlreadyMounted", "La unidad ya estaba montada."),
    ("NotMounted", "La unidad no estaba montada."),
    ("wrong fs type", "No se reconoce el sistema de archivos de la unidad."),
]


def validate_id(drive_id) -> str:
    if not isinstance(drive_id, str) or not ID_RE.match(drive_id):
        raise DeviceError(400, "bad_drive", "Unidad no válida")
    return drive_id


def _friendly(exc) -> str:
    text = str(getattr(exc, "message", exc))
    for needle, message in ERRORS:
        if needle in text:
            return message
    return "La operación con la unidad falló."


def _bytes(value) -> str:
    """Las propiedades «ay» (rutas) llegan como bytes o como lista de enteros, con un NUL final."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    raw = bytes(value)
    return raw.rstrip(b"\x00").decode("utf-8", errors="replace")


def size_label(size: int) -> str:
    if not size:
        return ""
    for unit, factor in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6)):
        if size >= factor:
            value = size / factor
            return f"{value:.0f} {unit}" if value >= 10 else f"{value:.1f} {unit}".replace(".", ",")
    return f"{size} B"


class UDisksDrives:
    simulated = False

    def __init__(self, publish=None, bus=None, modules=None):
        if modules is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib  # type: ignore
            modules = (Gio, GLib)
        self.Gio, self.GLib = modules
        self.publish = publish or (lambda *_a: None)
        self.bus = bus or self.Gio.bus_get_sync(self.Gio.BusType.SYSTEM, None)
        self.available = self._has_udisks()
        self.reason = None if self.available else "UDisks2 no está instalado (memorias USB y discos externos)"
        self._known: set[str] = set()
        self._watcher = None

    def _call(self, path, iface, method, params=None, reply=None, timeout=10000, dest=UDISKS, interactive=False):
        flags = self.Gio.DBusCallFlags.NONE
        if interactive and hasattr(self.Gio.DBusCallFlags, "ALLOW_INTERACTIVE_AUTHORIZATION"):
            flags = self.Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION
        return self.bus.call_sync(dest, path, iface, method, params, reply, flags, timeout, None)

    def _has_udisks(self) -> bool:
        try:
            for method in ("NameHasOwner", "ListActivatableNames"):
                params = self.GLib.Variant("(s)", (UDISKS,)) if method == "NameHasOwner" else None
                res = self._call("/org/freedesktop/DBus", "org.freedesktop.DBus", method, params,
                                 dest="org.freedesktop.DBus").unpack()[0]
                if (method == "NameHasOwner" and res) or (method == "ListActivatableNames" and UDISKS in res):
                    return True
        except Exception:
            return False
        return False

    def _objects(self) -> dict:
        res = self._call(ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                         self.GLib.VariantType.new("(a{oa{sa{sv}}})"))
        return res.unpack()[0]

    def _scan(self) -> list[dict]:
        objects = self._objects()
        out = []
        for path, ifaces in objects.items():
            block = ifaces.get(BLOCK)
            if not block or block.get("HintIgnore"):
                continue
            usage = block.get("IdUsage")
            fs = ifaces.get(FS)
            drive_path = block.get("Drive") or "/"
            drive = (objects.get(drive_path) or {}).get(DRIVE) or {}
            removable = bool(drive.get("Removable") or drive.get("MediaRemovable")
                             or drive.get("ConnectionBus") in ("usb", "sdio", "ieee1394"))
            if block.get("HintSystem") and not removable:
                continue
            if usage == "filesystem" and fs is not None:
                kind = "filesystem"
            elif usage == "crypto":
                kind = "encrypted"
            else:
                continue
            drive_id = path.rsplit("/", 1)[-1]
            if not ID_RE.match(drive_id):
                continue
            mounts = [_bytes(m) for m in (fs or {}).get("MountPoints") or []]
            size = int(block.get("Size") or 0)
            name = (block.get("IdLabel") or block.get("HintName")
                    or " ".join(x for x in (drive.get("Vendor"), drive.get("Model")) if x).strip()
                    or f"Unidad de {size_label(size)}")
            out.append({
                "id": drive_id, "label": name, "size": size, "size_label": size_label(size),
                "fs": block.get("IdType") or "", "kind": kind, "removable": removable,
                "mounted": bool(mounts), "mount_point": mounts[0] if mounts else None,
                "can_eject": bool(drive.get("Ejectable") or drive.get("CanPowerOff")),
                "_path": path, "_drive": drive_path if drive_path != "/" else None,
                "_power_off": bool(drive.get("CanPowerOff")), "_eject": bool(drive.get("Ejectable")),
            })
        out.sort(key=lambda d: d["label"].casefold())
        return out

    @staticmethod
    def _public(d: dict) -> dict:
        item = {k: v for k, v in d.items() if not k.startswith("_")}
        item["path"] = f"drive:{d['id']}" if d["mounted"] else None
        return item

    def list(self) -> dict:
        return {"available": True, "simulated": False, "drives": [self._public(d) for d in self._scan()]}

    def _find(self, drive_id) -> dict:
        drive_id = validate_id(drive_id)
        for d in self._scan():
            if d["id"] == drive_id:
                return d
        raise DeviceError(404, "drive_gone", "Esa unidad ya no está conectada")

    def roots(self) -> dict:
        try:
            return {d["id"]: (d["label"], Path(d["mount_point"])) for d in self._scan() if d["mount_point"]}
        except Exception:
            return {}

    def mount(self, drive_id) -> dict:
        d = self._find(drive_id)
        if d["kind"] == "encrypted":
            raise DeviceError(409, "encrypted", "Las unidades cifradas aún no se pueden abrir desde Oscar.")
        if not d["mounted"]:
            V = self.GLib.Variant
            try:
                self._call(d["_path"], FS, "Mount", V("(a{sv})", ({},)), self.GLib.VariantType.new("(s)"),
                           timeout=120000, interactive=True)
            except Exception as exc:
                raise DeviceError(409, "mount_failed", _friendly(exc), str(getattr(exc, "message", exc))[:300])
        self.publish("drives.changed", {})
        return self._public(self._find(drive_id))

    def unmount(self, drive_id, eject: bool = False) -> dict:
        d = self._find(drive_id)
        V = self.GLib.Variant
        try:
            if d["mounted"]:
                self._call(d["_path"], FS, "Unmount", V("(a{sv})", ({},)), timeout=120000, interactive=True)
            if eject and d["_drive"]:
                method = "PowerOff" if d["_power_off"] else ("Eject" if d["_eject"] else None)
                if method:
                    self._call(d["_drive"], DRIVE, method, V("(a{sv})", ({},)), timeout=120000, interactive=True)
        except Exception as exc:
            raise DeviceError(409, "unmount_failed", _friendly(exc), str(getattr(exc, "message", exc))[:300])
        self.publish("drives.changed", {"removed_safely": d["label"]} if eject else {})
        return {"ok": True, "label": d["label"], "ejected": bool(eject)}

    # --- avisos al conectar --------------------------------------------------------
    def watch(self) -> None:
        try:
            self._known = {d["id"] for d in self._scan()}
        except Exception:
            self._known = set()
        notify = Debouncer(0.6, self._changed)

        def setup():
            self.bus.signal_subscribe(UDISKS, "org.freedesktop.DBus.ObjectManager", None, ROOT, None,
                                      self.Gio.DBusSignalFlags.NONE, lambda *a: notify(), None)
            self.bus.signal_subscribe(UDISKS, "org.freedesktop.DBus.Properties", "PropertiesChanged", None, None,
                                      self.Gio.DBusSignalFlags.NONE, lambda *a: notify(), None)
        self._watcher = LoopThread(self.GLib, "oscard-drives")
        self._watcher.start(setup)

    def _changed(self) -> None:
        try:
            drives = self._scan()
        except Exception:
            return
        ids = {d["id"] for d in drives}
        added = [self._public(d) for d in drives if d["id"] not in self._known]
        self._known = ids
        self.publish("drives.changed", {"added": added})


class SimulatedDrives:
    """Una memoria USB de mentira (una carpeta fuera de la carpeta de pruebas), para el modo desarrollo."""

    simulated = True
    available = True

    def __init__(self, base: Path, publish=None):
        self.base = Path(base)
        self.publish = publish or (lambda *_a: None)
        self.items = {"sim_usb1": {"label": "OSCAR-USB", "size": 16_000_000_000, "fs": "vfat",
                                   "mounted": False, "present": True}}
        self._seed()

    def _folder(self, drive_id: str) -> Path:
        return self.base / self.items[drive_id]["label"]

    def _seed(self) -> None:
        folder = self.base / "OSCAR-USB"
        if folder.exists():
            return
        (folder / "Fotos del viaje").mkdir(parents=True, exist_ok=True)
        (folder / "Léeme.txt").write_text("Memoria USB simulada de Oscar OS.\nNada de aquí sale de tu equipo.\n",
                                          encoding="utf-8")
        (folder / "Fotos del viaje" / "Playa.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200"><rect width="320" height="200" fill="#7cc6ff"/>'
            '<rect y="120" width="320" height="80" fill="#f2d39b"/><circle cx="250" cy="50" r="26" fill="#ffd34d"/></svg>',
            encoding="utf-8")
        (folder / "Presentación final.txt").write_text("Diapositivas de la presentación (simulada).\n", encoding="utf-8")

    def _item(self, drive_id: str) -> dict:
        drive_id = validate_id(drive_id)
        d = self.items.get(drive_id)
        if not d or not d["present"]:
            raise DeviceError(404, "drive_gone", "Esa unidad ya no está conectada")
        return d

    def _public(self, drive_id: str) -> dict:
        d = self.items[drive_id]
        return {"id": drive_id, "label": d["label"], "size": d["size"], "size_label": size_label(d["size"]),
                "fs": d["fs"], "kind": "filesystem", "removable": True, "mounted": d["mounted"],
                "mount_point": str(self._folder(drive_id)) if d["mounted"] else None, "can_eject": True,
                "path": f"drive:{drive_id}" if d["mounted"] else None, "simulated": True}

    def list(self) -> dict:
        return {"available": True, "simulated": True,
                "drives": [self._public(k) for k, d in self.items.items() if d["present"]]}

    def roots(self) -> dict:
        return {k: (d["label"], self._folder(k)) for k, d in self.items.items() if d["present"] and d["mounted"]}

    def mount(self, drive_id) -> dict:
        d = self._item(drive_id)
        self._seed()
        d["mounted"] = True
        self.publish("drives.changed", {})
        return self._public(drive_id)

    def unmount(self, drive_id, eject: bool = False) -> dict:
        d = self._item(drive_id)
        d["mounted"] = False
        if eject:
            d["present"] = False
        self.publish("drives.changed", {"removed_safely": d["label"]} if eject else {})
        return {"ok": True, "label": d["label"], "ejected": bool(eject)}

    def plug(self) -> dict:
        """Solo en desarrollo: «enchufa» otra vez la memoria simulada."""
        d = self.items["sim_usb1"]
        was = d["present"]
        d["present"], d["mounted"] = True, False
        self.publish("drives.changed", {"added": [] if was else [self._public("sim_usb1")]})
        return self._public("sim_usb1")

    def watch(self) -> None:
        pass


class NoDrives:
    simulated = False
    available = False

    def __init__(self, reason: str):
        self.reason = reason

    def list(self) -> dict:
        return {"available": False, "simulated": False, "reason": self.reason, "drives": []}

    def roots(self) -> dict:
        return {}

    def watch(self) -> None:
        pass

    def __getattr__(self, name):
        def fail(*_a, **_k):
            raise DeviceError(501, "unavailable", self.reason)
        return fail


def create(dev: bool, publish, sim_base: Path):
    import sys
    reason = "UDisks2 no está disponible (memorias USB y discos externos)"
    if sys.platform.startswith("linux"):
        try:
            real = UDisksDrives(publish=publish)
            if real.available:
                return real
            reason = real.reason or reason
        except Exception as exc:  # sin PyGObject o sin bus del sistema
            reason = f"{reason} ({type(exc).__name__})"
    if dev:
        return SimulatedDrives(sim_base, publish)
    return NoDrives(reason)

