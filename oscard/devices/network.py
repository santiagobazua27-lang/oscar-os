"""Red Wi‑Fi con NetworkManager (nmcli en modo «terse», pensado para scripts).

La contraseña de una red nueva nunca va en la línea de órdenes (visible en /proc
para otros usuarios): se escribe en un archivo temporal 0600 dentro de
$XDG_RUNTIME_DIR y se pasa con «nmcli connection up … passwd-file», que es la
forma documentada; el archivo se borra en cuanto nmcli termina.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time

from .common import DeviceError, Runner, clean_text


def split_terse(line: str) -> list[str]:
    """nmcli -t separa campos con «:» y escapa «:» y «\\» con «\\»."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def validate_ssid(ssid) -> str:
    ssid = clean_text(ssid, 32, "Nombre de red")
    if len(ssid.encode("utf-8")) > 32:
        raise DeviceError(400, "bad_value", "Nombre de red no válido (máximo 32 bytes)")
    return ssid


def validate_password(password) -> str:
    password = clean_text(password, 128, "Contraseña")
    if len(password) < 8:
        raise DeviceError(400, "bad_password", "La contraseña de una red WPA tiene al menos 8 caracteres")
    return password


def _sort(networks):
    return sorted(networks, key=lambda n: (not n["in_use"], -n["signal"], n["ssid"].casefold()))


class NmcliNetwork:
    simulated = False

    def __init__(self, publish=None, run=None, which=shutil.which, tmpdir: str | None = None):
        self.run = run or Runner()
        self.tmpdir = tmpdir or os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
        self.available = bool(which("nmcli")) and self._nm_running()
        self.reason = None if self.available else "NetworkManager no está en marcha (nmcli)"

    def _nm_running(self) -> bool:
        rc, out, _ = self.run(["nmcli", "-t", "-f", "RUNNING", "general"])
        return rc == 0 and out.strip() == "running"

    def _wifi_device(self):
        rc, out, _ = self.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"])
        for line in out.splitlines() if rc == 0 else []:
            dev, typ, state = (split_terse(line) + ["", "", ""])[:3]
            if typ == "wifi":
                return dev, state
        return None, None

    def _saved(self) -> set[str]:
        rc, out, _ = self.run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
        saved = set()
        for line in out.splitlines() if rc == 0 else []:
            parts = split_terse(line)
            if len(parts) >= 2 and parts[1] == "802-11-wireless":
                saved.add(parts[0])
        return saved

    def state(self) -> dict:
        rc, out, _ = self.run(["nmcli", "-t", "-f", "WIFI", "radio"])
        enabled = rc == 0 and out.strip() == "enabled"
        device, _dev_state = self._wifi_device()
        saved = self._saved()
        networks: dict[str, dict] = {}
        if enabled and device:
            rc, out, _ = self.run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                                   "ifname", device], timeout=10)
            for line in out.splitlines() if rc == 0 else []:
                in_use, ssid, signal, security = (split_terse(line) + ["", "", "", ""])[:4]
                if not ssid:
                    continue  # redes ocultas: se conectan con «Red oculta…»
                secure = security.strip() not in ("", "--")
                entry = {"ssid": ssid, "signal": int(signal) if signal.isdigit() else 0, "secure": secure,
                         "security": security if secure else "", "in_use": in_use.strip() == "*",
                         "saved": ssid in saved, "enterprise": "802.1X" in security}
                prev = networks.get(ssid)
                if prev is None or entry["in_use"] or (entry["signal"] > prev["signal"] and not prev["in_use"]):
                    networks[ssid] = entry
        nets = _sort(networks.values())
        current = next((n["ssid"] for n in nets if n["in_use"]), None)
        return {"available": True, "simulated": False, "enabled": enabled, "device": device,
                "current": current, "networks": nets[:60], "saved": sorted(saved)}

    def set_enabled(self, on: bool) -> dict:
        rc, _, err = self.run(["nmcli", "radio", "wifi", "on" if on else "off"], timeout=10)
        if rc:
            raise DeviceError(409, "wifi_failed", "No se pudo cambiar el Wi‑Fi", err.strip()[:300])
        return self.state()

    def scan(self) -> dict:
        self.run(["nmcli", "device", "wifi", "rescan"], timeout=12)  # puede fallar si se pide muy seguido
        return self.state()

    def connect(self, ssid, password=None, hidden: bool = False) -> dict:
        ssid = validate_ssid(ssid)
        saved = self._saved()
        if password is None and ssid in saved and not hidden:
            rc, _, err = self.run(["nmcli", "--wait", "30", "connection", "up", "id", ssid], timeout=40)
            if rc:
                raise DeviceError(409, "connect_failed", "No se pudo conectar con la red guardada. Prueba a olvidarla y "
                                  "a conectar de nuevo.", err.strip()[:300])
            return self.state()
        if password is not None:
            password = validate_password(password)
        device, _ = self._wifi_device()
        if not device:
            raise DeviceError(409, "no_device", "No hay ninguna tarjeta Wi‑Fi")
        if ssid in saved:
            self.run(["nmcli", "connection", "delete", "id", ssid], timeout=10)
        add = ["nmcli", "connection", "add", "type", "wifi", "con-name", ssid, "ifname", device, "ssid", ssid]
        if hidden:
            add += ["802-11-wireless.hidden", "yes"]
        if password is not None:
            add += ["wifi-sec.key-mgmt", "wpa-psk"]
        rc, _, err = self.run(add, timeout=10)
        if rc:
            raise DeviceError(400, "add_failed", "No se pudo crear la conexión", err.strip()[:300])
        up = ["nmcli", "--wait", "30", "connection", "up", "id", ssid]
        secret_file = None
        try:
            if password is not None:
                fd, secret_file = tempfile.mkstemp(prefix=".oscar-wifi-", dir=self.tmpdir)  # 0600
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(f"802-11-wireless-security.psk:{password}\n")
                up += ["passwd-file", secret_file]
            rc, _, err = self.run(up, timeout=40)
        finally:
            if secret_file:
                try:
                    os.unlink(secret_file)
                except OSError:
                    pass
        if rc:
            self.run(["nmcli", "connection", "delete", "id", ssid], timeout=10)
            message = ("Contraseña incorrecta o la red no respondió." if password is not None
                       else "No se pudo conectar con la red.")
            raise DeviceError(409, "connect_failed", message, err.strip()[:300])
        return self.state()

    def disconnect(self) -> dict:
        device, _ = self._wifi_device()
        if device:
            self.run(["nmcli", "device", "disconnect", device], timeout=10)
        return self.state()

    def forget(self, ssid) -> dict:
        ssid = validate_ssid(ssid)
        if ssid not in self._saved():
            raise DeviceError(404, "not_saved", "Esa red no está guardada")
        self.run(["nmcli", "connection", "delete", "id", ssid], timeout=10)
        return self.state()


class SimulatedNetwork:
    """Redes ficticias para probar la interfaz. Contraseña de las redes protegidas: «oscar1234»."""

    simulated = True
    available = True
    PASSWORD = "oscar1234"

    def __init__(self, publish=None, delay: float = 0.8):
        self.delay = delay
        self._lock = threading.Lock()
        self.enabled = True
        self.current = "Casa de Oscar"
        self.saved = {"Casa de Oscar"}
        self.networks = [
            {"ssid": "Casa de Oscar", "signal": 92, "security": "WPA2"},
            {"ssid": "Biblioteca Municipal", "signal": 64, "security": ""},
            {"ssid": "Vecinos_5G", "signal": 58, "security": "WPA2 WPA3"},
            {"ssid": "Cafetería Luna", "signal": 41, "security": "WPA2"},
            {"ssid": "Red de invitados", "signal": 37, "security": ""},
            {"ssid": "eduroam", "signal": 30, "security": "WPA2 802.1X"},
        ]

    def state(self) -> dict:
        with self._lock:
            nets = []
            if self.enabled:
                for n in self.networks:
                    secure = bool(n["security"])
                    nets.append({"ssid": n["ssid"], "signal": n["signal"], "secure": secure, "security": n["security"],
                                 "in_use": n["ssid"] == self.current, "saved": n["ssid"] in self.saved,
                                 "enterprise": "802.1X" in n["security"]})
            return {"available": True, "simulated": True, "enabled": self.enabled, "device": "wlan0",
                    "current": self.current if self.enabled else None, "networks": _sort(nets),
                    "saved": sorted(self.saved)}

    def set_enabled(self, on: bool) -> dict:
        with self._lock:
            self.enabled = bool(on)
            if not on:
                self.current = None
        return self.state()

    def scan(self) -> dict:
        time.sleep(self.delay)
        return self.state()

    def connect(self, ssid, password=None, hidden: bool = False) -> dict:
        ssid = validate_ssid(ssid)
        if password is not None:
            password = validate_password(password)
        time.sleep(self.delay)
        with self._lock:
            net = next((n for n in self.networks if n["ssid"] == ssid), None)
            if not self.enabled:
                raise DeviceError(409, "wifi_off", "El Wi‑Fi está apagado")
            if net is None and not hidden:
                raise DeviceError(404, "not_found", "Esa red no está al alcance")
            if net and "802.1X" in net["security"] and ssid not in self.saved:
                raise DeviceError(409, "enterprise", "Esta red pide usuario y contraseña (802.1X): usa el formulario de red de empresa")
            secure = hidden or bool(net and net["security"])
            if secure and ssid not in self.saved and password != self.PASSWORD:
                raise DeviceError(409, "connect_failed", "Contraseña incorrecta o la red no respondió. "
                                  "(Simulación: la contraseña es «oscar1234».)")
            if hidden and net is None:
                self.networks.append({"ssid": ssid, "signal": 50, "security": "WPA2"})
            self.saved.add(ssid)
            self.current = ssid
        return self.state()

    def mark_connected(self, ssid: str) -> None:
        """La simulación de 802.1X da la red por conectada y guardada."""
        with self._lock:
            self.saved.add(ssid)
            self.current = ssid

    def disconnect(self) -> dict:
        with self._lock:
            self.current = None
        return self.state()

    def forget(self, ssid) -> dict:
        ssid = validate_ssid(ssid)
        with self._lock:
            if ssid not in self.saved:
                raise DeviceError(404, "not_saved", "Esa red no está guardada")
            self.saved.discard(ssid)
            if self.current == ssid:
                self.current = None
        return self.state()
