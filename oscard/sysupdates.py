"""Actualizaciones del sistema con PackageKit (la API D-Bus que usan las tiendas de los escritorios).

* Buscar: transacción ``RefreshCache(false)`` y luego ``GetUpdates(filtro «none»)``; cada
  actualización llega como señal ``Package(info, id, resumen)``.
* Actualizar: transacción con ``SetHints(["interactive=true"])`` (así polkit puede pedir la
  contraseña) y ``UpdatePackages(ONLY_TRUSTED, ids)``. El progreso se lee de la propiedad
  ``Percentage``; ``Cancel()`` la detiene si ``AllowCancel`` lo permite.
* Solo se da por terminada si ``Finished`` llega con éxito y, al volver a consultar, ya no
  quedan pendientes los paquetes actualizados. Si alguno pide reiniciar (``RequireRestart``),
  se dice.

Los identificadores de paquete que se mandan a PackageKit son solo los que él mismo devolvió.
"""

from __future__ import annotations

import itertools
import threading
import time

from .devices.common import DeviceError
from .glibloop import LoopThread

PK = "org.freedesktop.PackageKit"
PK_PATH = "/org/freedesktop/PackageKit"
TX = "org.freedesktop.PackageKit.Transaction"
FILTER_NONE = 1 << 1            # PK_FILTER_ENUM_NONE
FLAG_ONLY_TRUSTED = 1 << 1      # PK_TRANSACTION_FLAG_ENUM_ONLY_TRUSTED
EXIT_SUCCESS, EXIT_CANCELLED = 1, 3
SEVERITY = {3: "low", 4: "enhancement", 5: "normal", 6: "bugfix", 7: "important", 8: "security", 9: "blocked"}
RESTART_SYSTEM = (4, 6)         # PK_RESTART_ENUM_SYSTEM y SECURITY_SYSTEM
INTERVALS = {"daily": 24 * 3600, "weekly": 7 * 24 * 3600}


def parse_package_id(pid: str) -> dict:
    name, version, arch, data = (pid.split(";") + ["", "", "", ""])[:4]
    return {"id": pid, "name": name, "version": version, "arch": arch, "repo": data}


class _Tx:
    """Una transacción de PackageKit: suscribe sus señales antes de lanzar el método."""

    def __init__(self, svc, path: str):
        self.svc, self.path = svc, path
        self.packages, self.errors, self.restart = [], [], False
        self.exit = None
        self.done = threading.Event()
        self._subs = []

    def watch(self):
        bus, Gio = self.svc.bus, self.svc.Gio

        def on_signal(_c, _s, _p, _i, name, params):
            args = params.unpack()
            if name == "Package":
                self.packages.append((int(args[0]), str(args[1]), str(args[2])))
            elif name == "ErrorCode":
                self.errors.append(str(args[1])[:300])
            elif name == "RequireRestart" and int(args[0]) in RESTART_SYSTEM:
                self.restart = True
            elif name == "Finished":
                self.exit = int(args[0])
                self.done.set()

        ready = threading.Event()

        def subscribe():   # en el hilo del bucle de GLib: ahí llegarán las señales
            self._subs.append(bus.signal_subscribe(PK, TX, None, self.path, None, Gio.DBusSignalFlags.NONE, on_signal, None))
            ready.set()
        self.svc.loop.call_soon(subscribe)
        ready.wait(2)
        return self

    def call(self, method, params=None):
        flags = getattr(self.svc.Gio.DBusCallFlags, "ALLOW_INTERACTIVE_AUTHORIZATION", self.svc.Gio.DBusCallFlags.NONE)
        return self.svc.bus.call_sync(PK, self.path, TX, method, params, None, flags, 30000, None)

    def prop(self, name):
        V = self.svc.GLib.Variant
        res = self.svc.bus.call_sync(PK, self.path, "org.freedesktop.DBus.Properties", "Get", V("(ss)", (TX, name)),
                                     None, self.svc.Gio.DBusCallFlags.NONE, 5000, None)
        return res.unpack()[0]

    def close(self):
        for sub in self._subs:
            try:
                self.svc.bus.signal_unsubscribe(sub)
            except Exception:
                pass


class PackageKitUpdates:
    simulated = False

    def __init__(self, settings, publish, bus=None, modules=None, loop=None):
        if modules is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib  # type: ignore
            modules = (Gio, GLib)
        self.Gio, self.GLib = modules
        self.settings = settings
        self.publish = publish or (lambda *_a: None)
        self.bus = bus or self.Gio.bus_get_sync(self.Gio.BusType.SYSTEM, None)
        self.available = self._has_pk()
        self.reason = None if self.available else ("PackageKit no está instalado: actualiza el sistema con el gestor de "
                                                   "paquetes de tu distribución (apt, dnf o pacman)")
        if loop is None:
            loop = LoopThread(self.GLib, "oscard-packagekit")
            loop.start(lambda: None)
        self.loop = loop
        self.updates: list[dict] = []
        self.checked: float | None = None
        self.op: dict | None = None
        self._tx: _Tx | None = None
        self._lock = threading.Lock()
        self._ids = itertools.count(1)

    def _has_pk(self) -> bool:
        try:
            for method, params in (("NameHasOwner", self.GLib.Variant("(s)", (PK,))), ("ListActivatableNames", None)):
                res = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method,
                                         params, None, self.Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
                if res is True or (isinstance(res, list) and PK in res):
                    return True
        except Exception:
            return False
        return False

    def _new_tx(self) -> _Tx:
        res = self.bus.call_sync(PK, PK_PATH, PK, "CreateTransaction", None, None, self.Gio.DBusCallFlags.NONE, 10000, None)
        tx = _Tx(self, res.unpack()[0]).watch()
        try:
            tx.call("SetHints", self.GLib.Variant("(as)", (["interactive=true", "locale=es_ES.UTF-8"],)))
        except Exception:
            pass
        return tx

    def _run(self, method, params, timeout=600) -> _Tx:
        tx = self._new_tx()
        try:
            tx.call(method, params)
            if not tx.done.wait(timeout):
                raise DeviceError(504, "timeout", "PackageKit tardó demasiado en responder")
        finally:
            tx.close()
        return tx

    def state(self) -> dict:
        return {"available": self.available, "simulated": False, "reason": self.reason, "updates": self.updates,
                "checked": self.checked, "op": self.op}

    def check(self, refresh: bool = True) -> dict:
        if not self.available:
            raise DeviceError(501, "unavailable", self.reason)
        V = self.GLib.Variant
        if refresh:
            tx = self._run("RefreshCache", V("(b)", (False,)))
            if tx.exit != EXIT_SUCCESS:
                raise DeviceError(502, "refresh_failed", "No se pudo consultar los repositorios del sistema",
                                  "; ".join(tx.errors) or None)
        tx = self._run("GetUpdates", V("(t)", (FILTER_NONE,)))
        if tx.exit != EXIT_SUCCESS:
            raise DeviceError(502, "updates_failed", "No se pudo obtener la lista de actualizaciones", "; ".join(tx.errors) or None)
        self.updates = [dict(parse_package_id(pid), summary=summary[:200], severity=SEVERITY.get(info, "normal"))
                        for info, pid, summary in tx.packages if info != 9]   # 9 = bloqueada
        self.checked = time.time()
        self.publish("sysupdates.changed", {"count": len(self.updates)})
        return self.state()

    def update(self) -> dict:
        if not self.available:
            raise DeviceError(501, "unavailable", self.reason)
        with self._lock:
            if self.op and self.op["state"] == "running":
                raise DeviceError(409, "busy", "Ya se está actualizando el sistema")
            if not self.updates:
                raise DeviceError(409, "nothing", "No hay actualizaciones pendientes (busca primero)")
            ids = [u["id"] for u in self.updates]
            self.op = {"id": f"u{next(self._ids)}", "state": "running", "percent": None, "count": len(ids),
                       "error": None, "restart": False, "message": ""}
        threading.Thread(target=self._do_update, args=(ids,), name="oscard-sysupdate", daemon=True).start()
        return self.state()

    def _do_update(self, ids) -> None:
        op = self.op
        try:
            tx = self._new_tx()
            self._tx = tx
            tx.call("UpdatePackages", self.GLib.Variant("(tas)", (FLAG_ONLY_TRUSTED, ids)))
            while not tx.done.wait(0.7):
                try:
                    pct = int(tx.prop("Percentage"))
                    op["percent"] = None if pct > 100 else pct
                except Exception:
                    pass
                self.publish("sysupdates.op", op)
            tx.close()
            if tx.exit == EXIT_CANCELLED:
                op.update(state="cancelled", message="Se canceló la actualización. Lo que ya se instaló se queda.")
            elif tx.exit != EXIT_SUCCESS:
                op.update(state="error", error="; ".join(tx.errors) or "PackageKit no pudo terminar la actualización")
            else:
                self.check(refresh=False)       # comprobación: ¿siguen pendientes?
                left = [u for u in self.updates if u["id"] in ids]
                if left:
                    op.update(state="error", error=f"{len(left)} paquetes siguen sin actualizar")
                else:
                    op.update(state="done", percent=100, restart=tx.restart,
                              message="Sistema actualizado." + (" Reinicia el equipo para terminar." if tx.restart else ""))
        except DeviceError as exc:
            op.update(state="error", error=exc.message)
        except Exception as exc:
            op.update(state="error", error=f"PackageKit: {str(getattr(exc, 'message', exc))[:200]}")
        finally:
            self._tx = None
            self.publish("sysupdates.op", op)

    def cancel(self) -> dict:
        tx = self._tx
        if not tx or not self.op or self.op["state"] != "running":
            raise DeviceError(409, "nothing", "No hay ninguna actualización en curso")
        try:
            if not tx.prop("AllowCancel"):
                raise DeviceError(409, "not_cancellable", "En este punto ya no se puede cancelar sin dañar el sistema")
            tx.call("Cancel")
        except DeviceError:
            raise
        except Exception as exc:
            raise DeviceError(409, "cancel_failed", "No se pudo cancelar", str(exc)[:200])
        return self.state()

    def watch(self) -> None:
        start_periodic_check(self)


class SimulatedUpdates:
    simulated = True
    available = True

    def __init__(self, settings, publish):
        self.settings, self.publish = settings, publish or (lambda *_a: None)
        self.pending = [
            {"id": "firefox;133.0;x86_64;updates", "name": "firefox", "version": "133.0", "arch": "x86_64", "repo": "updates",
             "summary": "Navegador web", "severity": "security"},
            {"id": "linux;6.12.4;x86_64;updates", "name": "linux", "version": "6.12.4", "arch": "x86_64", "repo": "updates",
             "summary": "Núcleo del sistema", "severity": "important"},
            {"id": "mesa;24.3.1;x86_64;updates", "name": "mesa", "version": "24.3.1", "arch": "x86_64", "repo": "updates",
             "summary": "Gráficos 3D", "severity": "bugfix"},
        ]
        self.updates: list[dict] = []
        self.checked = None
        self.op = None
        self._cancel = threading.Event()

    def state(self) -> dict:
        return {"available": True, "simulated": True, "reason": None, "updates": self.updates, "checked": self.checked, "op": self.op}

    def check(self, refresh: bool = True) -> dict:
        time.sleep(0.6)
        self.updates = [dict(u) for u in self.pending]
        self.checked = time.time()
        self.publish("sysupdates.changed", {"count": len(self.updates)})
        return self.state()

    def update(self) -> dict:
        if self.op and self.op["state"] == "running":
            raise DeviceError(409, "busy", "Ya se está actualizando el sistema")
        if not self.updates:
            raise DeviceError(409, "nothing", "No hay actualizaciones pendientes (busca primero)")
        self._cancel.clear()
        self.op = {"id": "u1", "state": "running", "percent": 0, "count": len(self.updates), "error": None, "restart": False, "message": ""}

        def run():
            for pct in range(0, 101, 10):
                if self._cancel.is_set():
                    self.op.update(state="cancelled", message="Se canceló la actualización (simulada).")
                    self.publish("sysupdates.op", self.op)
                    return
                self.op["percent"] = pct
                self.publish("sysupdates.op", self.op)
                time.sleep(0.4)
            self.pending, self.updates = [], []
            self.op.update(state="done", restart=True, message="Sistema actualizado (simulado). Reinicia el equipo para terminar.")
            self.publish("sysupdates.op", self.op)
            self.publish("sysupdates.changed", {"count": 0})
        threading.Thread(target=run, daemon=True).start()
        return self.state()

    def cancel(self) -> dict:
        if not self.op or self.op["state"] != "running":
            raise DeviceError(409, "nothing", "No hay ninguna actualización en curso")
        self._cancel.set()
        return self.state()

    def watch(self) -> None:
        pass


class NoUpdates:
    simulated = False
    available = False

    def __init__(self, reason):
        self.reason = reason

    def state(self) -> dict:
        return {"available": False, "simulated": False, "reason": self.reason, "updates": [], "checked": None, "op": None}

    def watch(self) -> None:
        pass

    def __getattr__(self, name):
        def fail(*_a, **_k):
            raise DeviceError(501, "unavailable", self.reason)
        return fail


def start_periodic_check(svc) -> None:
    """Busca actualizaciones a diario o cada semana (según Ajustes) y avisa si hay."""
    def loop():
        time.sleep(120)   # no al arrancar la sesión: que no compita con todo lo demás
        while True:
            every = INTERVALS.get(svc.settings.get("updatesCheck"))
            if every and (svc.checked is None or time.time() - svc.checked >= every):
                try:
                    st = svc.check(refresh=True)
                    if st["updates"]:
                        n = len(st["updates"])
                        svc.publish("sysupdates.available", {"count": n})
                except Exception:
                    pass
            time.sleep(3600)
    threading.Thread(target=loop, name="oscard-updates-check", daemon=True).start()


def create(dev: bool, settings, publish):
    import sys
    reason = "PackageKit no está disponible: actualiza el sistema con el gestor de paquetes de tu distribución"
    if sys.platform.startswith("linux"):
        try:
            real = PackageKitUpdates(settings, publish)
            if real.available:
                return real
            reason = real.reason
        except Exception as exc:
            reason = f"{reason} ({type(exc).__name__})"
    return SimulatedUpdates(settings, publish) if dev else NoUpdates(reason)
