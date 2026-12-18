"""Redes Wi‑Fi de empresa o universidad (802.1X, p. ej. eduroam) y VPN (WireGuard y OpenVPN).

802.1X: se crea el perfil con la API D-Bus documentada de NetworkManager
(``Settings.AddConnection`` y ``ActivateConnection``). Así el usuario y la contraseña no
pasan nunca por la línea de órdenes; NetworkManager guarda la contraseña en su almacén
(solo legible por root). Se valida el servidor con los certificados del sistema y, si se
indica, con el dominio («domain-suffix-match»), que es lo que recomienda eduroam. Solo se da
por conectada cuando NetworkManager informa de que la conexión está activa; si falla, se
borra el perfil a medias.

VPN: ``nmcli connection import type wireguard|openvpn file RUTA`` (la forma documentada de
importar un .conf de WireGuard o un .ovpn), y ``nmcli connection up|down|delete uuid UUID``.
"""

from __future__ import annotations

import re
import shutil
import threading
import time
import uuid as uuid_mod
from pathlib import Path

from .common import DeviceError, Runner, clean_text
from .network import split_terse, validate_ssid

NM = "org.freedesktop.NetworkManager"
EAP_METHODS = {"peap": "mschapv2", "ttls": "pap"}
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
VPN_TYPES = {".conf": "wireguard", ".ovpn": "openvpn"}
MAX_VPN_FILE = 256 * 1024
ACTIVATED, DEACTIVATED = 2, 4


def validate_enterprise(opts) -> dict:
    if not isinstance(opts, dict):
        raise DeviceError(400, "bad_value", "Datos de la red no válidos")
    eap = opts.get("eap", "peap")
    if eap not in EAP_METHODS:
        raise DeviceError(400, "bad_value", "Método no válido (PEAP o TTLS)")
    out = {"eap": eap, "phase2": EAP_METHODS[eap],
           "identity": clean_text(opts.get("identity"), 128, "Usuario"),
           "password": clean_text(opts.get("password"), 128, "Contraseña")}
    anon = opts.get("anonymous") or ""
    out["anonymous"] = clean_text(anon, 128, "Identidad anónima") if anon else ""
    domain = (opts.get("domain") or "").strip().lower()
    if domain and not DOMAIN_RE.match(domain):
        raise DeviceError(400, "bad_value", "Dominio no válido (por ejemplo: universidad.es)")
    out["domain"] = domain
    return out


def enterprise_settings(ssid: str, o: dict, V) -> dict:
    """Perfil de NetworkManager (a{sa{sv}}) para una red WPA-Enterprise."""
    x = {"eap": V("as", [o["eap"]]), "identity": V("s", o["identity"]), "password": V("s", o["password"]),
         "phase2-auth": V("s", o["phase2"]), "system-ca-certs": V("b", True), "password-flags": V("u", 0)}
    if o["anonymous"]:
        x["anonymous-identity"] = V("s", o["anonymous"])
    if o["domain"]:
        x["domain-suffix-match"] = V("s", o["domain"])
    return {
        "connection": {"id": V("s", ssid), "uuid": V("s", str(uuid_mod.uuid4())), "type": V("s", "802-11-wireless"),
                       "autoconnect": V("b", True)},
        "802-11-wireless": {"ssid": V("ay", ssid.encode("utf-8")), "mode": V("s", "infrastructure")},
        "802-11-wireless-security": {"key-mgmt": V("s", "wpa-eap")},
        "802-1x": x,
        "ipv4": {"method": V("s", "auto")},
        "ipv6": {"method": V("s", "auto")},
    }


class NmEnterprise:
    def __init__(self, bus=None, modules=None, wait_seconds: float = 45.0):
        if modules is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib  # type: ignore
            modules = (Gio, GLib)
        self.Gio, self.GLib = modules
        self.bus = bus or self.Gio.bus_get_sync(self.Gio.BusType.SYSTEM, None)
        self.wait_seconds = wait_seconds

    def _call(self, path, iface, method, params=None, reply=None, timeout=30000):
        flags = getattr(self.Gio.DBusCallFlags, "ALLOW_INTERACTIVE_AUTHORIZATION", self.Gio.DBusCallFlags.NONE)
        return self.bus.call_sync(NM, path, iface, method, params, reply, flags, timeout, None)

    def _state(self, active_path: str) -> int:
        V = self.GLib.Variant
        res = self._call(active_path, "org.freedesktop.DBus.Properties", "Get",
                         V("(ss)", ("org.freedesktop.NetworkManager.Connection.Active", "State")))
        return int(res.unpack()[0])

    def connect(self, ssid, opts) -> dict:
        ssid = validate_ssid(ssid)
        o = validate_enterprise(opts)
        V = self.GLib.Variant
        try:
            res = self._call("/org/freedesktop/NetworkManager/Settings", "org.freedesktop.NetworkManager.Settings",
                             "AddConnection", V("(a{sa{sv}})", (enterprise_settings(ssid, o, V),)))
            conn_path = res.unpack()[0]
        except Exception as exc:
            raise DeviceError(409, "nm_failed", "NetworkManager no aceptó la red", str(getattr(exc, "message", exc))[:200])
        try:
            res = self._call("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "ActivateConnection",
                             V("(ooo)", (conn_path, "/", "/")))
            active = res.unpack()[0]
            deadline = time.monotonic() + self.wait_seconds
            state = 1
            while time.monotonic() < deadline:
                try:
                    state = self._state(active)
                except Exception:
                    state = DEACTIVATED   # la conexión activa desapareció: falló
                if state in (ACTIVATED, DEACTIVATED):
                    break
                time.sleep(0.5)
            if state != ACTIVATED:
                raise DeviceError(409, "auth_failed", "No se pudo conectar: revisa el usuario y la contraseña, "
                                  "o el dominio del certificado (lo indica tu universidad o empresa).")
        except DeviceError:
            self._delete(conn_path)
            raise
        except Exception as exc:
            self._delete(conn_path)
            raise DeviceError(409, "nm_failed", "No se pudo activar la red", str(getattr(exc, "message", exc))[:200])
        return {"ok": True, "ssid": ssid}

    def _delete(self, conn_path: str) -> None:
        try:
            self._call(conn_path, "org.freedesktop.NetworkManager.Settings.Connection", "Delete")
        except Exception:
            pass


class NmcliVpn:
    simulated = False

    def __init__(self, run=None, which=shutil.which):
        self.run = run or Runner()
        self.available = bool(which("nmcli"))
        self.reason = None if self.available else "NetworkManager (nmcli) no está disponible"

    def state(self) -> dict:
        if not self.available:
            return {"available": False, "simulated": False, "reason": self.reason, "connections": []}
        code, out, err = self.run(["nmcli", "-t", "-f", "NAME,UUID,TYPE,ACTIVE", "connection", "show"], timeout=8)
        if code != 0:
            raise DeviceError(502, "nm_failed", "No se pudieron leer las conexiones", err[:200])
        conns = []
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) >= 4 and f[2] in ("vpn", "wireguard") and UUID_RE.match(f[1]):
                conns.append({"name": f[0][:80], "uuid": f[1], "kind": "WireGuard" if f[2] == "wireguard" else "VPN",
                              "active": f[3] == "yes"})
        return {"available": True, "simulated": False, "connections": conns}

    def import_file(self, path: Path) -> dict:
        kind = VPN_TYPES.get(path.suffix.lower())
        if not kind:
            raise DeviceError(400, "bad_file", "Elige un archivo .conf (WireGuard) o .ovpn (OpenVPN)")
        if not path.is_file() or path.stat().st_size > MAX_VPN_FILE or not looks_like_vpn(path):
            raise DeviceError(400, "bad_file", "Ese archivo no parece una configuración de VPN")
        code, out, err = self.run(["nmcli", "connection", "import", "type", kind, "file", str(path)], timeout=20)
        if code != 0:
            msg = "No se pudo importar la VPN"
            if kind == "openvpn" and ("plugin" in err.lower() or "not available" in err.lower() or "unknown" in err.lower()):
                msg = "Falta el complemento de NetworkManager para OpenVPN (paquete network-manager-openvpn o NetworkManager-openvpn)"
            raise DeviceError(409, "import_failed", msg, err[:300])
        return self.state()

    def _uuid(self, value) -> str:
        if not isinstance(value, str) or not UUID_RE.match(value):
            raise DeviceError(400, "bad_uuid", "Conexión no válida")
        if value not in [c["uuid"] for c in self.state()["connections"]]:
            raise DeviceError(404, "unknown_vpn", "Esa VPN ya no existe")
        return value

    def action(self, value, action) -> dict:
        uid = self._uuid(value)
        if action not in ("up", "down", "delete"):
            raise DeviceError(400, "bad_action", "Acción no válida")
        code, _out, err = self.run(["nmcli", "connection", action, "uuid", uid], timeout=45)
        if code != 0:
            raise DeviceError(409, "vpn_failed", {"up": "No se pudo conectar la VPN", "down": "No se pudo desconectar la VPN",
                                                  "delete": "No se pudo borrar la VPN"}[action], err[:300])
        st = self.state()
        if action == "up" and not any(c["uuid"] == uid and c["active"] for c in st["connections"]):
            raise DeviceError(409, "vpn_failed", "La VPN no quedó conectada")
        return st


class SimulatedVpn:
    simulated = True
    available = True

    def __init__(self):
        self.connections = [{"name": "Casa (simulada)", "uuid": "0b6d9f0e-6c1d-4c51-9f2a-6b8f1c2d3e4f", "kind": "WireGuard", "active": False}]
        self._lock = threading.Lock()

    def state(self) -> dict:
        return {"available": True, "simulated": True, "connections": [dict(c) for c in self.connections]}

    def import_file(self, path: Path) -> dict:
        kind = VPN_TYPES.get(path.suffix.lower())
        if not kind or not path.is_file():
            raise DeviceError(400, "bad_file", "Elige un archivo .conf (WireGuard) o .ovpn (OpenVPN)")
        self.connections.append({"name": f"{path.stem} (simulada)", "uuid": str(uuid_mod.uuid4()),
                                 "kind": "WireGuard" if kind == "wireguard" else "VPN", "active": False})
        return self.state()

    def action(self, value, action) -> dict:
        with self._lock:
            conn = next((c for c in self.connections if c["uuid"] == value), None)
            if conn is None or action not in ("up", "down", "delete"):
                raise DeviceError(404, "unknown_vpn", "Esa VPN ya no existe")
            if action == "delete":
                self.connections.remove(conn)
            else:
                time.sleep(0.6)
                conn["active"] = action == "up"
        return self.state()


class SimulatedEnterprise:
    """En la simulación, la contraseña buena es «oscar1234» (como en el resto de redes de prueba)."""

    def __init__(self, network):
        self.network = network

    def connect(self, ssid, opts) -> dict:
        ssid = validate_ssid(ssid)
        o = validate_enterprise(opts)
        time.sleep(1.0)
        if o["password"] != "oscar1234":
            raise DeviceError(409, "auth_failed", "No se pudo conectar: revisa el usuario y la contraseña. "
                                                  "(Simulación: la contraseña correcta es «oscar1234».)")
        self.network.mark_connected(ssid)
        return {"ok": True, "ssid": ssid, "simulated": True}


def looks_like_vpn(path: Path) -> bool:
    """Un .conf solo cuenta si parece de WireGuard ([Interface] con PrivateKey)."""
    if path.suffix.lower() == ".ovpn":
        return True
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(4096)
    except OSError:
        return False
    return "[Interface]" in head and "PrivateKey" in head


def find_vpn_files(files, limit: int = 30) -> list[dict]:
    """Archivos .conf y .ovpn en Descargas y Documentos (para elegir cuál importar)."""
    out = []
    for place in files.places():
        if place["id"] not in ("download", "documents", "desktop", "home"):
            continue
        try:
            base = files.resolve(place["path"])
        except Exception:
            continue
        depth = 0 if place["id"] == "home" else 1
        stack = [(base, 0)]
        while stack and len(out) < limit:
            folder, level = stack.pop()
            try:
                entries = list(folder.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir() and not entry.is_symlink() and level < depth:
                    stack.append((entry, level + 1))
                elif entry.suffix.lower() in VPN_TYPES and entry.is_file() and looks_like_vpn(entry):
                    rel = files.rel(entry)
                    if rel not in [x["path"] for x in out]:
                        out.append({"path": rel, "name": entry.name, "kind": "WireGuard" if entry.suffix.lower() == ".conf" else "OpenVPN"})
    return out
