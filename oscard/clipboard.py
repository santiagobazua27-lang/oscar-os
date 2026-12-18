"""Historial del portapapeles (Super+V) con cliphist y wl-clipboard, las herramientas habituales en Wayland.

* Mientras el ajuste «clipboardHistory» está activo, oscard mantiene en marcha
  ``wl-paste --watch cliphist store`` (cliphist guarda textos e imágenes en su base de datos,
  en la carpeta del usuario). Al desactivarlo, se para y se borra lo guardado.
* Listar: ``cliphist list`` (líneas «ID<tab>vista previa», lo más reciente primero).
* Volver a copiar: la línea elegida va por la entrada estándar a ``cliphist decode`` y el
  resultado a ``wl-copy``. Borrar: la línea a ``cliphist delete``; todo: ``cliphist wipe``.

Nunca se pasa texto del usuario como argumento: solo líneas que el propio cliphist devolvió,
por la entrada estándar, y siempre a órdenes fijas.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading

from .devices.common import DeviceError

ID_RE = re.compile(r"^\d{1,12}$")
BINARY_RE = re.compile(r"^\[\[ binary data (.+?) (png|jpe?g|webp|gif|bmp) (\d+)x(\d+) \]\]$")
MAX_ITEMS = 60


class CliphistClipboard:
    simulated = False

    def __init__(self, settings, publish=None, runner=None, which=shutil.which, popen=subprocess.Popen):
        self.settings = settings
        self.publish = publish or (lambda *_a: None)
        self.run = runner or self._run
        self.which = which
        self.popen = popen
        self.available = bool(which("cliphist") and which("wl-copy") and which("wl-paste"))
        self.reason = None if self.available else "Falta cliphist o wl-clipboard (historial del portapapeles)"
        self._lines: dict[str, str] = {}
        self._watcher = None
        self._lock = threading.Lock()

    @staticmethod
    def _run(args, data: bytes | None = None, timeout: float = 5.0):
        try:
            res = subprocess.run(args, input=data, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return 124, b"", b"tiempo de espera agotado"
        except OSError as exc:
            return 127, b"", str(exc).encode()
        return res.returncode, res.stdout, res.stderr

    # --- vigilante ----------------------------------------------------------------
    def watch(self) -> None:
        self.apply(self.settings.all())

    def apply(self, values: dict) -> None:
        with self._lock:
            want = self.available and values.get("clipboardHistory", True) and bool(os.environ.get("WAYLAND_DISPLAY"))
            running = self._watcher is not None and self._watcher.poll() is None
            if want and not running:
                self._watcher = self.popen(["wl-paste", "--watch", "cliphist", "store"], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            elif not want and running:
                self._watcher.terminate()
                self._watcher = None
                if self.available:
                    self.run(["cliphist", "wipe"])

    def stop(self) -> None:
        if self._watcher is not None and self._watcher.poll() is None:
            self._watcher.terminate()

    # --- historial -------------------------------------------------------------------
    def state(self) -> dict:
        enabled = bool(self.settings.get("clipboardHistory"))
        if not self.available:
            return {"available": False, "simulated": False, "enabled": enabled, "reason": self.reason, "items": []}
        code, out, err = self.run(["cliphist", "list"])
        if code != 0:
            raise DeviceError(502, "cliphist_failed", "No se pudo leer el historial del portapapeles",
                              err.decode("utf-8", "replace")[:200])
        items, lines = [], {}
        for raw in out.decode("utf-8", "replace").splitlines():
            item_id, _, preview = raw.partition("\t")
            if not ID_RE.match(item_id):
                continue
            lines[item_id] = raw
            m = BINARY_RE.match(preview.strip())
            if m:
                items.append({"id": item_id, "kind": "image", "text": f"Imagen {m.group(3)}×{m.group(4)} ({m.group(1)})",
                              "format": m.group(2)})
            else:
                items.append({"id": item_id, "kind": "text", "text": preview[:400]})
            if len(items) >= MAX_ITEMS:
                break
        self._lines = lines
        return {"available": True, "simulated": False, "enabled": enabled, "items": items}

    def _line(self, item_id) -> str:
        if not isinstance(item_id, str) or not ID_RE.match(item_id):
            raise DeviceError(400, "bad_id", "Elemento no válido")
        if item_id not in self._lines:
            self.state()
        line = self._lines.get(item_id)
        if line is None:
            raise DeviceError(404, "gone", "Ese elemento ya no está en el historial")
        return line

    def decode(self, item_id) -> bytes:
        code, out, _err = self.run(["cliphist", "decode"], (self._line(item_id) + "\n").encode("utf-8"))
        if code != 0:
            raise DeviceError(502, "cliphist_failed", "No se pudo recuperar ese elemento")
        return out

    def copy(self, item_id) -> dict:
        data = self.decode(item_id)
        m = BINARY_RE.match(self._line(item_id).partition("\t")[2].strip())
        mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
                "gif": "image/gif", "bmp": "image/bmp"}.get(m.group(2)) if m else "text/plain;charset=utf-8"
        code, _o, _e = self.run(["wl-copy", "--type", mime], data)
        if code != 0:
            raise DeviceError(502, "copy_failed", "No se pudo copiar al portapapeles")
        return {"ok": True, "kind": "image" if m else "text"}

    def delete(self, item_id) -> dict:
        code, _o, _e = self.run(["cliphist", "delete"], (self._line(item_id) + "\n").encode("utf-8"))
        if code != 0:
            raise DeviceError(502, "cliphist_failed", "No se pudo borrar ese elemento")
        self._lines.pop(item_id, None)
        return self.state()

    def wipe(self) -> dict:
        code, _o, _e = self.run(["cliphist", "wipe"])
        if code != 0:
            raise DeviceError(502, "cliphist_failed", "No se pudo borrar el historial")
        self._lines = {}
        return self.state()


class SimulatedClipboard:
    """Historial de mentira para el modo desarrollo (no toca el portapapeles real)."""

    simulated = True
    available = True

    def __init__(self, settings, publish=None):
        self.settings = settings
        self.items = [
            {"id": "5", "kind": "text", "text": "¿Quedamos mañana a las 10 en la biblioteca?"},
            {"id": "4", "kind": "text", "text": "https://flathub.org/apps/org.gimp.GIMP"},
            {"id": "3", "kind": "image", "text": "Imagen 1280×720 (84 KiB)", "format": "png"},
            {"id": "2", "kind": "text", "text": "print('Hola desde Oscar OS')"},
            {"id": "1", "kind": "text", "text": "Calle del Faro, 12 — 2.º B"},
        ]

    def watch(self) -> None:
        pass

    def apply(self, values: dict) -> None:
        if not values.get("clipboardHistory", True):
            self.items = []

    def state(self) -> dict:
        enabled = bool(self.settings.get("clipboardHistory"))
        return {"available": True, "simulated": True, "enabled": enabled, "items": [dict(i) for i in self.items] if enabled else []}

    def _find(self, item_id):
        for i in self.items:
            if i["id"] == item_id:
                return i
        raise DeviceError(404, "gone", "Ese elemento ya no está en el historial")

    def copy(self, item_id) -> dict:
        item = self._find(item_id)
        return {"ok": True, "kind": item["kind"], "simulated": True, "text": item["text"] if item["kind"] == "text" else None}

    def decode(self, item_id) -> bytes:
        raise DeviceError(404, "no_preview", "Sin vista previa en la simulación")

    def delete(self, item_id) -> dict:
        self._find(item_id)
        self.items = [i for i in self.items if i["id"] != item_id]
        return self.state()

    def wipe(self) -> dict:
        self.items = []
        return self.state()


def create(dev: bool, settings, publish):
    real = CliphistClipboard(settings, publish)
    if real.available or not dev:
        return real
    return SimulatedClipboard(settings, publish)
