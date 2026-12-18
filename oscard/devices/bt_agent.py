"""Agente de emparejamiento Bluetooth (org.bluez.Agent1): para dispositivos que piden un código.

BlueZ llama al agente durante ``Device1.Pair``:

* ``RequestConfirmation(dispositivo, clave)``: ¿coincide el número que muestran los dos? (móviles)
* ``DisplayPasskey`` / ``DisplayPinCode``: hay que escribir este número en el dispositivo (teclados)
* ``RequestPinCode`` / ``RequestPasskey``: hay que escribir el código del dispositivo (aparatos antiguos)
* ``RequestAuthorization`` / ``AuthorizeService``: ¿permitir que se conecte?

Cada petición se manda al shell (evento «bluetooth.agent»), que pregunta a la persona; la
respuesta vuelve por la API. Si nadie responde en 60 s, se rechaza. El agente se registra con
la capacidad «KeyboardDisplay» y como agente predeterminado de la sesión.
"""

from __future__ import annotations

import itertools
import re
import threading

from ..glibloop import LoopThread
from .common import DeviceError

AGENT_PATH = "/org/oscaros/BluetoothAgent"
TIMEOUT = 60
PIN_RE = re.compile(r"^[\x21-\x7e]{1,16}$")
INTROSPECTION = """<node><interface name="org.bluez.Agent1">
  <method name="Release"/>
  <method name="RequestPinCode"><arg type="o" name="device" direction="in"/><arg type="s" name="pincode" direction="out"/></method>
  <method name="DisplayPinCode"><arg type="o" name="device" direction="in"/><arg type="s" name="pincode" direction="in"/></method>
  <method name="RequestPasskey"><arg type="o" name="device" direction="in"/><arg type="u" name="passkey" direction="out"/></method>
  <method name="DisplayPasskey"><arg type="o" name="device" direction="in"/><arg type="u" name="passkey" direction="in"/><arg type="q" name="entered" direction="in"/></method>
  <method name="RequestConfirmation"><arg type="o" name="device" direction="in"/><arg type="u" name="passkey" direction="in"/></method>
  <method name="RequestAuthorization"><arg type="o" name="device" direction="in"/></method>
  <method name="AuthorizeService"><arg type="o" name="device" direction="in"/><arg type="s" name="uuid" direction="in"/></method>
  <method name="Cancel"/>
</interface></node>"""
SERVICES = {  # UUID cortos más comunes -> nombre para la pregunta
    "0000110b": "audio", "0000110a": "audio", "0000111e": "manos libres", "00001108": "auriculares",
    "00001124": "teclado o ratón", "00001105": "envío de archivos", "0000112f": "agenda",
}


class AgentRequests:
    """Peticiones pendientes del agente (las usan el agente real y la simulación)."""

    def __init__(self, publish, timeout: float = TIMEOUT):
        self.publish = publish or (lambda *_a: None)
        self.timeout = timeout
        self._ids = itertools.count(1)
        self._pending: dict[str, dict] = {}
        self._lock = threading.Lock()

    def ask(self, kind: str, device: str, reply=None, simulated: bool = False, **extra) -> str:
        """Pregunta al shell. ``reply(aceptado, valor)`` se llama una sola vez (o con False al caducar)."""
        req_id = f"bt{next(self._ids)}"
        done = threading.Event()
        item = {"kind": kind, "reply": reply, "done": done, "answer": None}
        with self._lock:
            self._pending[req_id] = item
        timer = threading.Timer(self.timeout, lambda: self._finish(req_id, False, None, expired=True))
        timer.daemon = True
        item["timer"] = timer
        timer.start()
        self.publish("bluetooth.agent", {"id": req_id, "kind": kind, "device": device, "simulated": simulated, **extra})
        return req_id

    def show(self, device: str, code: str, simulated: bool = False) -> str:
        """Solo informa (escribe este número en el dispositivo): no espera respuesta."""
        req_id = f"bt{next(self._ids)}"
        self.publish("bluetooth.agent", {"id": req_id, "kind": "display", "device": device, "code": code, "simulated": simulated})
        return req_id

    def close(self, req_id: str) -> None:
        self.publish("bluetooth.agent", {"id": req_id, "kind": "close"})

    def _finish(self, req_id, accept, value, expired=False):
        with self._lock:
            item = self._pending.pop(req_id, None)
        if not item:
            return False
        item["timer"].cancel()
        item["answer"] = (bool(accept), value)
        if item["reply"]:
            item["reply"](bool(accept), value)
        item["done"].set()
        if expired:
            self.publish("bluetooth.agent", {"id": req_id, "kind": "close", "expired": True})
        return True

    def answer(self, req_id, accept, value=None) -> dict:
        with self._lock:
            item = self._pending.get(req_id) if isinstance(req_id, str) else None
        if not item:
            raise DeviceError(404, "expired", "Esa petición de emparejamiento ya no está activa")
        if not isinstance(accept, bool):
            raise DeviceError(400, "bad_value", "Respuesta no válida")
        if accept and item["kind"] == "pin":
            if not isinstance(value, str) or not PIN_RE.match(value):
                raise DeviceError(400, "bad_pin", "El PIN debe tener de 1 a 16 caracteres sin espacios")
        if accept and item["kind"] == "passkey":
            if not isinstance(value, str) or not value.isdigit() or len(value) > 6:
                raise DeviceError(400, "bad_pin", "La clave son hasta 6 cifras")
            value = int(value)
        self._finish(req_id, accept, value if accept else None)
        return {"ok": True}

    def wait(self, req_id: str, timeout: float | None = None):
        with self._lock:
            item = self._pending.get(req_id)
        if item is None:
            return None
        item["done"].wait(timeout if timeout is not None else self.timeout + 1)
        return item["answer"]

    def cancel_all(self) -> None:
        with self._lock:
            ids = list(self._pending)
        for req_id in ids:
            self._finish(req_id, False, None)
            self.close(req_id)


class BluezAgent:
    """Agente real: objeto D-Bus en el bus del sistema registrado en org.bluez.AgentManager1."""

    def __init__(self, bluetooth, requests: AgentRequests):
        self.bt = bluetooth
        self.requests = requests
        self.loop = None
        self.registered = False

    def watch(self) -> None:
        Gio, GLib = self.bt.Gio, self.bt.GLib

        def setup():
            node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
            self.bt.bus.register_object(AGENT_PATH, node.interfaces[0], self._handle, None, None)
            V = GLib.Variant
            self.bt._call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", V("(os)", (AGENT_PATH, "KeyboardDisplay")))
            self.bt._call("/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent", V("(o)", (AGENT_PATH,)))
            self.registered = True
        self.loop = LoopThread(GLib, "oscard-bt-agent")
        self.loop.start(setup)

    def _name(self, device_path: str) -> str:
        try:
            V = self.bt.GLib.Variant
            res = self.bt._call(device_path, "org.freedesktop.DBus.Properties", "Get", V("(ss)", ("org.bluez.Device1", "Alias")))
            value = res.unpack()[0]
            return str(value)[:60] if value else "Dispositivo Bluetooth"
        except Exception:
            return "Dispositivo Bluetooth"

    def _reply(self, invocation, kind):
        V = self.bt.GLib.Variant

        def reply(accept, value):
            def send():
                if not accept:
                    invocation.return_dbus_error("org.bluez.Error.Rejected", "Rechazado por el usuario")
                elif kind == "pin":
                    invocation.return_value(V("(s)", (value,)))
                elif kind == "passkey":
                    invocation.return_value(V("(u)", (int(value),)))
                else:
                    invocation.return_value(None)
            self.loop.call_soon(send)
        return reply

    def _handle(self, _conn, _sender, _path, _iface, method, params, invocation):
        try:
            args = params.unpack() if params is not None else ()
            if method in ("Release",):
                invocation.return_value(None)
            elif method == "Cancel":
                self.requests.cancel_all()
                invocation.return_value(None)
            elif method == "DisplayPinCode":
                self.requests.show(self._name(args[0]), str(args[1])[:16])
                invocation.return_value(None)
            elif method == "DisplayPasskey":
                self.requests.show(self._name(args[0]), f"{int(args[1]):06d}")
                invocation.return_value(None)
            elif method == "RequestConfirmation":
                self.requests.ask("confirm", self._name(args[0]), self._reply(invocation, "confirm"), code=f"{int(args[1]):06d}")
            elif method == "RequestPinCode":
                self.requests.ask("pin", self._name(args[0]), self._reply(invocation, "pin"))
            elif method == "RequestPasskey":
                self.requests.ask("passkey", self._name(args[0]), self._reply(invocation, "passkey"))
            elif method == "RequestAuthorization":
                self.requests.ask("authorize", self._name(args[0]), self._reply(invocation, "authorize"))
            elif method == "AuthorizeService":
                uuid = str(args[1]).lower()
                self.requests.ask("authorize", self._name(args[0]), self._reply(invocation, "authorize"),
                                  service=SERVICES.get(uuid[:8], "un servicio"))
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)
        except Exception as exc:  # nunca se deja a BlueZ sin respuesta
            invocation.return_dbus_error("org.bluez.Error.Rejected", str(exc)[:120])


class NoAgent:
    def watch(self) -> None:
        pass
