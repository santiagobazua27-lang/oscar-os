"""Bluetooth con BlueZ por D-Bus (bus del sistema), usando Gio de PyGObject.

API documentada de BlueZ: org.bluez.Adapter1 (Powered, Discovering, StartDiscovery,
RemoveDevice) y org.bluez.Device1 (Pair, Connect, Disconnect, Trusted). Los dispositivos
que piden un código (teclados, móviles) los atiende el agente de bt_agent.py.
"""

from __future__ import annotations

import re
import threading
import time

from .common import DeviceError

ADDRESS_RE = re.compile(r"^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$")
SCAN_SECONDS = 30
ERRORS = [  # fragmento del error de BlueZ -> mensaje
    ("AuthenticationFailed", "El emparejamiento falló: el código no coincidía o no se escribió a tiempo."),
    ("AuthenticationRejected", "El dispositivo rechazó el emparejamiento."),
    ("AuthenticationCanceled", "Se canceló el emparejamiento."),
    ("page-timeout", "El dispositivo no responde: comprueba que está encendido, cerca y en modo de emparejamiento."),
    ("AlreadyExists", "El dispositivo ya estaba emparejado."),
    ("Blocked", "El Bluetooth está bloqueado (modo avión o interruptor físico)."),
    ("NotReady", "El Bluetooth está apagado."),
    ("InProgress", "Ya hay una operación en curso con ese dispositivo."),
]


def validate_address(address) -> str:
    if not isinstance(address, str) or not ADDRESS_RE.match(address.upper()):
        raise DeviceError(400, "bad_address", "Dirección Bluetooth no válida")
    return address.upper()


def _friendly(exc) -> str:
    text = str(getattr(exc, "message", exc))
    for needle, message in ERRORS:
        if needle in text:
            return message
    return "La operación de Bluetooth falló."


def _sort(devices):
    return sorted(devices, key=lambda d: (not d["connected"], not d["paired"], d["name"].casefold()))


class BluezBluetooth:
    simulated = False

    def __init__(self, publish=None, bus=None, modules=None):
        if modules is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib  # type: ignore
            modules = (Gio, GLib)
        self.Gio, self.GLib = modules
        self.bus = bus or self.Gio.bus_get_sync(self.Gio.BusType.SYSTEM, None)
        self._timer: threading.Timer | None = None
        self.available = self._has_bluez()
        self.reason = None if self.available else "El servicio de Bluetooth (bluetoothd) no está en marcha"

    def _call(self, path, iface, method, params=None, reply=None, timeout=10000, dest="org.bluez"):
        return self.bus.call_sync(dest, path, iface, method, params, reply, self.Gio.DBusCallFlags.NONE, timeout, None)

    def _has_bluez(self) -> bool:
        try:
            res = self._call("/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                             self.GLib.Variant("(s)", ("org.bluez",)), dest="org.freedesktop.DBus")
            return bool(res.unpack()[0])
        except Exception:
            return False

    def _objects(self) -> dict:
        res = self._call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                         self.GLib.VariantType.new("(a{oa{sa{sv}}})"))
        return res.unpack()[0]

    @staticmethod
    def _adapter(objects):
        for path in sorted(objects):
            if "org.bluez.Adapter1" in objects[path]:
                return path, objects[path]["org.bluez.Adapter1"]
        return None, None

    def state(self) -> dict:
        objects = self._objects()
        adapter, props = self._adapter(objects)
        if adapter is None:
            return {"available": True, "simulated": False, "adapter": False, "powered": False,
                    "discovering": False, "devices": []}
        devices = []
        for path, ifaces in objects.items():
            d = ifaces.get("org.bluez.Device1")
            if not d or d.get("Adapter") != adapter:
                continue
            name = d.get("Alias") or d.get("Name")
            if not name and not d.get("Paired"):
                continue  # dispositivos anónimos de la búsqueda: solo ruido
            devices.append({"address": d.get("Address"), "name": name or d.get("Address"), "icon": d.get("Icon") or "",
                            "paired": bool(d.get("Paired")), "connected": bool(d.get("Connected")),
                            "trusted": bool(d.get("Trusted")),
                            "battery": (ifaces.get("org.bluez.Battery1") or {}).get("Percentage")})
        return {"available": True, "simulated": False, "adapter": True, "powered": bool(props.get("Powered")),
                "discovering": bool(props.get("Discovering")), "name": props.get("Alias") or "",
                "devices": _sort(devices)}

    def _adapter_path(self) -> str:
        adapter, _ = self._adapter(self._objects())
        if adapter is None:
            raise DeviceError(409, "no_adapter", "Este equipo no tiene Bluetooth")
        return adapter

    def _device_path(self, address) -> str:
        address = validate_address(address)
        for path, ifaces in self._objects().items():
            d = ifaces.get("org.bluez.Device1")
            if d and str(d.get("Address", "")).upper() == address:
                return path
        raise DeviceError(404, "unknown_device", "Ese dispositivo ya no está a la vista")

    def _do(self, fn):
        try:
            fn()
        except DeviceError:
            raise
        except Exception as exc:  # GLib.Error de D-Bus
            raise DeviceError(409, "bluetooth_failed", _friendly(exc), str(getattr(exc, "message", exc))[:300])
        return self.state()

    def set_powered(self, on: bool) -> dict:
        path = self._adapter_path()
        V = self.GLib.Variant
        return self._do(lambda: self._call(path, "org.freedesktop.DBus.Properties", "Set",
                                           V("(ssv)", ("org.bluez.Adapter1", "Powered", V("b", bool(on))))))

    def scan(self, on: bool) -> dict:
        path = self._adapter_path()
        if self._timer:
            self._timer.cancel()
            self._timer = None

        def run():
            self._call(path, "org.bluez.Adapter1", "StartDiscovery" if on else "StopDiscovery")
            if on:  # la búsqueda gasta batería: se detiene sola
                self._timer = threading.Timer(SCAN_SECONDS, lambda: self._safe_stop(path))
                self._timer.daemon = True
                self._timer.start()
        return self._do(run)

    def _safe_stop(self, path):
        try:
            self._call(path, "org.bluez.Adapter1", "StopDiscovery")
        except Exception:
            pass

    def device(self, action, address) -> dict:
        path = self._device_path(address)
        V = self.GLib.Variant
        if action == "pair":
            def run():
                self._call(path, "org.bluez.Device1", "Pair", timeout=60000)
                self._call(path, "org.freedesktop.DBus.Properties", "Set",
                           V("(ssv)", ("org.bluez.Device1", "Trusted", V("b", True))))
                self._call(path, "org.bluez.Device1", "Connect", timeout=30000)
            return self._do(run)
        if action == "connect":
            return self._do(lambda: self._call(path, "org.bluez.Device1", "Connect", timeout=30000))
        if action == "disconnect":
            return self._do(lambda: self._call(path, "org.bluez.Device1", "Disconnect"))
        if action == "forget":
            adapter = self._adapter_path()
            return self._do(lambda: self._call(adapter, "org.bluez.Adapter1", "RemoveDevice", V("(o)", (path,))))
        raise DeviceError(400, "bad_action", "Acción de Bluetooth no válida")


def _simulated_code() -> str:
    import random
    return f"{random.randint(0, 999999):06d}"


class SimulatedBluetooth:
    simulated = True
    available = True

    def __init__(self, publish=None, delay: float = 1.0):
        self.delay = delay
        self._lock = threading.Lock()
        self.powered = True
        self.discovering = False
        self._scan_started = 0.0
        self.devices = [
            {"address": "A0:B1:C2:D3:E4:01", "name": "Auriculares de Oscar", "icon": "audio-headphones",
             "paired": True, "connected": False, "trusted": True, "battery": 80},
            {"address": "A0:B1:C2:D3:E4:02", "name": "Ratón inalámbrico", "icon": "input-mouse",
             "paired": True, "connected": True, "trusted": True, "battery": 45},
        ]
        self._found = [
            {"address": "A0:B1:C2:D3:E4:03", "name": "Altavoz de la cocina", "icon": "audio-speaker",
             "paired": False, "connected": False, "trusted": False, "battery": None, "_after": 1.5},
            {"address": "A0:B1:C2:D3:E4:04", "name": "Teclado K380", "icon": "input-keyboard",
             "paired": False, "connected": False, "trusted": False, "battery": None, "_after": 3.0, "_agent": "display"},
            {"address": "A0:B1:C2:D3:E4:05", "name": "Móvil de Ana", "icon": "phone",
             "paired": False, "connected": False, "trusted": False, "battery": None, "_after": 2.0, "_agent": "confirm"},
        ]
        self.agent = None   # AgentRequests: lo pone oscard para simular los códigos
        self.type_delay = 4.0   # lo que tarda la «persona» en escribir el número en el teclado simulado

    def _discover(self):
        if not self.discovering:
            return
        elapsed = time.monotonic() - self._scan_started
        if elapsed > SCAN_SECONDS:
            self.discovering = False
        for d in self._found:
            if elapsed >= d["_after"] and not any(x["address"] == d["address"] for x in self.devices):
                self.devices.append({k: v for k, v in d.items() if not k.startswith("_")})

    def state(self) -> dict:
        with self._lock:
            self._discover()
            devices = [dict(d) for d in self.devices] if self.powered else [dict(d) for d in self.devices if d["paired"]]
            return {"available": True, "simulated": True, "adapter": True, "powered": self.powered,
                    "discovering": self.discovering and self.powered, "name": "oscar-portatil", "devices": _sort(devices)}

    def set_powered(self, on: bool) -> dict:
        with self._lock:
            self.powered = bool(on)
            if not on:
                self.discovering = False
                for d in self.devices:
                    d["connected"] = False
        return self.state()

    def scan(self, on: bool) -> dict:
        with self._lock:
            if not self.powered:
                raise DeviceError(409, "bluetooth_failed", "El Bluetooth está apagado.")
            self.discovering = bool(on)
            self._scan_started = time.monotonic()
        return self.state()

    def _simulate_agent(self, kind: str, name: str) -> None:
        """Como haría BlueZ con el agente: confirmar el número (móvil) o escribirlo en el teclado."""
        code = _simulated_code()
        if kind == "confirm":
            req = self.agent.ask("confirm", name, simulated=True, code=code)
            answer = self.agent.wait(req)
            if not answer or not answer[0]:
                raise DeviceError(409, "bluetooth_failed", "Se canceló el emparejamiento.", "AuthenticationCanceled")
        else:   # teclado: se muestra el número y la «persona» lo escribe (aquí, 4 segundos)
            req = self.agent.show(name, code, simulated=True)
            time.sleep(self.type_delay)
            self.agent.close(req)

    def device(self, action, address) -> dict:
        address = validate_address(address)
        with self._lock:
            self._discover()
            dev = next((d for d in self.devices if d["address"] == address), None)
            if dev is None:
                raise DeviceError(404, "unknown_device", "Ese dispositivo ya no está a la vista")
            if not self.powered:
                raise DeviceError(409, "bluetooth_failed", "El Bluetooth está apagado.")
        if action in ("pair", "connect"):
            time.sleep(self.delay)
        kind = next((d.get("_agent") for d in self._found if d["address"] == address), None)
        if action == "pair" and kind and self.agent is not None:
            self._simulate_agent(kind, dev["name"])
        with self._lock:
            if action == "pair":
                dev.update(paired=True, trusted=True, connected=True)
            elif action == "connect":
                if not dev["paired"]:
                    raise DeviceError(409, "not_paired", "Primero hay que emparejar el dispositivo.")
                dev["connected"] = True
            elif action == "disconnect":
                dev["connected"] = False
            elif action == "forget":
                self.devices.remove(dev)
            else:
                raise DeviceError(400, "bad_action", "Acción de Bluetooth no válida")
        return self.state()
