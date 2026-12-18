"""Sonido con PipeWire o PulseAudio mediante pactl en formato JSON (pactl ≥ 16).

Salidas (sinks), entradas (sources, sin los «monitor») y volumen por app
(sink-inputs). Los identificadores que llegan del shell solo se aceptan si
existen en la lista actual.
"""

from __future__ import annotations

import json
import shutil
import threading

from .common import DeviceError, Runner, percent

KINDS = ("output", "input", "app")


def _volume(vol) -> int:
    values = []
    for ch in (vol or {}).values() if isinstance(vol, dict) else []:
        if isinstance(ch, dict):
            try:
                values.append(int(str(ch.get("value_percent", "0")).strip().rstrip("%") or 0))
            except ValueError:
                continue
    return max(values) if values else 0


def _icon(dev: dict, kind: str) -> str:
    props = dev.get("properties") or {}
    text = " ".join(str(v) for v in (dev.get("name"), dev.get("active_port"), props.get("device.form_factor"),
                                      props.get("device.bus"), props.get("device.icon_name"))).lower()
    if "bluetooth" in text or "bluez" in text:
        return "bluetooth"
    if "headphone" in text or "headset" in text:
        return "headphones"
    if "hdmi" in text or "displayport" in text:
        return "desktop"
    return "mic" if kind == "input" else "volume"


class PactlAudio:
    simulated = False

    def __init__(self, publish=None, run=None, which=shutil.which):
        self.run = run or Runner()
        self.available = bool(which("pactl")) and self.run(["pactl", "info"])[0] == 0
        self.reason = None if self.available else "No hay servidor de sonido (PipeWire o PulseAudio) accesible con pactl"

    def _list(self, what: str) -> list:
        rc, out, _ = self.run(["pactl", "-f", "json", "list", what], timeout=6)
        if rc or not out.strip():
            return []
        try:
            data = json.loads(out)
        except ValueError:
            return []
        return data if isinstance(data, list) else []

    def _default(self, what: str) -> str:
        rc, out, _ = self.run(["pactl", f"get-default-{what}"])
        return out.strip() if rc == 0 else ""

    def state(self) -> dict:
        sinks, sources, inputs = self._list("sinks"), self._list("sources"), self._list("sink-inputs")
        default_sink, default_source = self._default("sink"), self._default("source")
        outputs = [{"id": s["name"], "name": s.get("description") or s["name"], "volume": _volume(s.get("volume")),
                    "muted": bool(s.get("mute")), "default": s["name"] == default_sink, "icon": _icon(s, "output")}
                   for s in sinks if isinstance(s, dict) and s.get("name")]
        mics = [{"id": s["name"], "name": s.get("description") or s["name"], "volume": _volume(s.get("volume")),
                 "muted": bool(s.get("mute")), "default": s["name"] == default_source, "icon": _icon(s, "input")}
                for s in sources if isinstance(s, dict) and s.get("name")
                and s.get("monitor_of_sink") in (None, "", "n/a") and not s["name"].endswith(".monitor")]
        apps = []
        for i in inputs:
            if not isinstance(i, dict) or "index" not in i:
                continue
            props = i.get("properties") or {}
            apps.append({"id": str(i["index"]), "name": props.get("application.name") or props.get("media.name") or "App",
                         "detail": props.get("media.name") or "", "volume": _volume(i.get("volume")),
                         "muted": bool(i.get("mute"))})
        return {"available": True, "simulated": False, "outputs": outputs, "inputs": mics, "apps": apps}

    def _check(self, kind, dev_id) -> str:
        if kind not in KINDS:
            raise DeviceError(400, "bad_kind", "Tipo de dispositivo no válido")
        st = self.state()
        group = {"output": "outputs", "input": "inputs", "app": "apps"}[kind]
        if not isinstance(dev_id, str) or dev_id not in {d["id"] for d in st[group]}:
            raise DeviceError(404, "unknown_device", "Ese dispositivo ya no está disponible")
        return dev_id

    def set_default(self, kind, dev_id) -> dict:
        dev_id = self._check(kind, dev_id)
        if kind == "app":
            raise DeviceError(400, "bad_kind", "Una app no puede ser el dispositivo predeterminado")
        rc, _, err = self.run(["pactl", "set-default-sink" if kind == "output" else "set-default-source", dev_id])
        if rc:
            raise DeviceError(409, "audio_failed", "No se pudo cambiar el dispositivo", err.strip()[:300])
        return self.state()

    def set_volume(self, kind, dev_id, value) -> dict:
        dev_id = self._check(kind, dev_id)
        cmd = {"output": "set-sink-volume", "input": "set-source-volume", "app": "set-sink-input-volume"}[kind]
        rc, _, err = self.run(["pactl", cmd, dev_id, f"{percent(value)}%"])
        if rc:
            raise DeviceError(409, "audio_failed", "No se pudo cambiar el volumen", err.strip()[:300])
        return self.state()

    def set_mute(self, kind, dev_id, muted) -> dict:
        dev_id = self._check(kind, dev_id)
        if not isinstance(muted, bool):
            raise DeviceError(400, "bad_value", "Valor no válido")
        cmd = {"output": "set-sink-mute", "input": "set-source-mute", "app": "set-sink-input-mute"}[kind]
        rc, _, err = self.run(["pactl", cmd, dev_id, "1" if muted else "0"])
        if rc:
            raise DeviceError(409, "audio_failed", "No se pudo silenciar", err.strip()[:300])
        return self.state()

    def default_output(self) -> dict | None:
        return next((o for o in self.state()["outputs"] if o["default"]), None)


class SimulatedAudio:
    simulated = True
    available = True

    def __init__(self, publish=None):
        self._lock = threading.Lock()
        self.devices = {
            "output": [
                {"id": "sim.altavoces", "name": "Altavoces del portátil", "volume": 60, "muted": False, "default": True, "icon": "volume"},
                {"id": "sim.auriculares", "name": "Auriculares USB", "volume": 45, "muted": False, "default": False, "icon": "headphones"},
                {"id": "sim.hdmi", "name": "Monitor HDMI", "volume": 80, "muted": False, "default": False, "icon": "desktop"},
            ],
            "input": [
                {"id": "sim.mic", "name": "Micrófono interno", "volume": 70, "muted": False, "default": True, "icon": "mic"},
                {"id": "sim.mic-usb", "name": "Micrófono de los auriculares", "volume": 55, "muted": False, "default": False, "icon": "headphones"},
            ],
            "app": [
                {"id": "41", "name": "Firefox", "detail": "Vídeo de música", "volume": 100, "muted": False},
                {"id": "42", "name": "Ritmo", "detail": "Lista: Estudiar", "volume": 70, "muted": False},
            ],
        }

    def state(self) -> dict:
        with self._lock:
            return {"available": True, "simulated": True, "outputs": [dict(d) for d in self.devices["output"]],
                    "inputs": [dict(d) for d in self.devices["input"]], "apps": [dict(d) for d in self.devices["app"]]}

    def _find(self, kind, dev_id):
        if kind not in KINDS:
            raise DeviceError(400, "bad_kind", "Tipo de dispositivo no válido")
        dev = next((d for d in self.devices[kind] if d["id"] == dev_id), None)
        if dev is None:
            raise DeviceError(404, "unknown_device", "Ese dispositivo ya no está disponible")
        return dev

    def set_default(self, kind, dev_id) -> dict:
        with self._lock:
            self._find(kind, dev_id)
            if kind == "app":
                raise DeviceError(400, "bad_kind", "Una app no puede ser el dispositivo predeterminado")
            for d in self.devices[kind]:
                d["default"] = d["id"] == dev_id
        return self.state()

    def set_volume(self, kind, dev_id, value) -> dict:
        with self._lock:
            self._find(kind, dev_id)["volume"] = percent(value)
        return self.state()

    def set_mute(self, kind, dev_id, muted) -> dict:
        if not isinstance(muted, bool):
            raise DeviceError(400, "bad_value", "Valor no válido")
        with self._lock:
            self._find(kind, dev_id)["muted"] = muted
        return self.state()

    def default_output(self) -> dict | None:
        return next((o for o in self.state()["outputs"] if o["default"]), None)
