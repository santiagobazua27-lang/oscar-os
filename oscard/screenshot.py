"""Capturas de pantalla con grim (y slurp para elegir una zona), las herramientas estándar de Wayland.

* Pantalla completa: ``grim ARCHIVO``.
* Una zona: ``slurp`` devuelve la geometría «x,y anchoxalto» y ``grim -g GEOMETRÍA ARCHIVO``.
* La ventana activa: su geometría sale del IPC de Hyprland (``j/activewindow``).

Las órdenes tienen argumentos fijos; la única parte variable es la geometría, que se
valida con una expresión regular antes de pasarla a grim. La imagen se guarda en
Imágenes/Capturas de pantalla, se comprueba que es un PNG de verdad y, con ``wl-copy``,
se deja también en el portapapeles. Sin grim (p. ej. en Windows con ``--dev``) la captura
es una imagen de prueba claramente marcada como simulada.
"""

from __future__ import annotations

import datetime as _dt
import re
import shutil
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

GEOMETRY_RE = r"^-?\d{1,6},-?\d{1,6} \d{1,6}x\d{1,6}$"
MODES = ("full", "region", "window")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ScreenshotError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _png(width: int, height: int, rows) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + row for row in rows)
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def simulated_png(width: int = 640, height: int = 360) -> bytes:
    """Escritorio de mentira: fondo azul degradado, barra superior y una «ventana» en el centro."""
    rows = []
    for y in range(height):
        t = y / height
        bg = bytes((int(10 + 30 * t), int(30 + 60 * t), int(90 + 110 * t)))
        if y < 18:
            rows.append(bytes((20, 26, 48)) * width)
        elif 70 <= y < 290:
            left, right = 150, width - 150
            win = bytes((236, 240, 248)) if y > 92 else bytes((47, 140, 255))
            rows.append(bg * left + win * (right - left) + bg * (width - right))
        else:
            rows.append(bg * width)
    return _png(width, height, rows)


class Screenshots:
    def __init__(self, files, publish, dev: bool, close_panels=None, active_window=None, runner=None, which=shutil.which):
        self.files = files
        self.publish = publish or (lambda *_a: None)
        self.dev = dev
        self.close_panels = close_panels or (lambda: None)
        self.active_window = active_window or (lambda: None)   # -> (x, y, w, h) o None
        self.run = runner or self._run
        self.which = which
        self._busy = threading.Lock()

    # --- disponibilidad ---------------------------------------------------------
    def info(self) -> dict:
        grim = bool(self.which("grim"))
        return {
            "available": grim or self.dev, "simulated": not grim and self.dev,
            "region": bool(self.which("slurp")) or (not grim and self.dev),
            "clipboard": bool(self.which("wl-copy")),
            "reason": None if grim or self.dev else "Falta grim (capturas de pantalla en Wayland)",
        }

    @staticmethod
    def _run(args, timeout=60, stdin=None):
        try:
            res = subprocess.run(args, capture_output=True, text=False, timeout=timeout, check=False,
                                 stdin=stdin if stdin is not None else subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 124, b"", b"tiempo de espera agotado"
        except OSError as exc:
            return 127, b"", str(exc).encode()
        return res.returncode, res.stdout, res.stderr

    # --- destino -------------------------------------------------------------------
    def folder(self) -> Path:
        root = self.files.root
        dirs = self.files._user_dirs()
        candidates = [dirs["PICTURES"]] if "PICTURES" in dirs else []
        candidates += [root / "Imágenes", root / "Pictures"]
        base = next((c for c in candidates if c.is_dir() and self.files._inside(c.resolve())), root / "Imágenes")
        folder = base / "Capturas de pantalla"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    @staticmethod
    def file_name(now=None) -> str:
        now = now or _dt.datetime.now()
        return f"Captura de pantalla {now:%Y-%m-%d %H-%M-%S}.png"   # sin «:» para poder copiarla a memorias FAT

    # --- captura ---------------------------------------------------------------------
    def start(self, mode, delay=0) -> dict:
        if mode not in MODES:
            raise ScreenshotError(400, "bad_mode", "Modo de captura no válido (full, region o window)")
        if isinstance(delay, bool) or not isinstance(delay, int) or not 0 <= delay <= 10:
            raise ScreenshotError(400, "bad_delay", "El retardo debe estar entre 0 y 10 segundos")
        info = self.info()
        if not info["available"]:
            raise ScreenshotError(501, "unavailable", info["reason"])
        if mode == "region" and not info["region"]:
            raise ScreenshotError(501, "unavailable", "Falta slurp para elegir una zona de la pantalla")
        if not self._busy.acquire(blocking=False):
            raise ScreenshotError(409, "busy", "Ya hay una captura en curso")
        threading.Thread(target=self._capture, args=(mode, delay, info), name="oscard-screenshot", daemon=True).start()
        return {"started": True, "mode": mode, "simulated": info["simulated"]}

    def _capture(self, mode: str, delay: int, info: dict) -> None:
        try:
            self.close_panels()            # que la barra de comandos o el centro de control no salgan en la foto
            time.sleep(0.3 + delay)
            target = self.folder() / self.file_name()
            if info["simulated"]:
                target.write_bytes(simulated_png())
            else:
                geometry = None
                if mode == "region":
                    code, out, _err = self.run(["slurp", "-d"], timeout=120)
                    if code != 0:
                        self.publish("screenshot.cancelled", {})
                        return             # Esc en slurp: el usuario canceló
                    geometry = out.decode("utf-8", "replace").strip()
                elif mode == "window":
                    box = self.active_window()
                    if not box:
                        raise ScreenshotError(409, "no_window", "No hay ninguna ventana activa que capturar")
                    x, y, w, h = (int(v) for v in box)
                    geometry = f"{x},{y} {w}x{h}"
                if geometry is not None and not re.match(GEOMETRY_RE, geometry):
                    raise ScreenshotError(500, "bad_geometry", "La zona elegida no es válida")
                args = ["grim"] + (["-g", geometry] if geometry else []) + [str(target)]
                code, _out, err = self.run(args, timeout=30)
                if code != 0:
                    raise ScreenshotError(500, "grim_failed", "grim no pudo hacer la captura: "
                                          + err.decode("utf-8", "replace").strip()[:200])
            self._verify(target)
            copied = self._copy(target) if info["clipboard"] else False
            rel = self.files.rel(target)
            self.publish("screenshot.taken", {"path": rel, "name": target.name, "clipboard": copied,
                                              "simulated": info["simulated"], "mode": mode})
        except ScreenshotError as exc:
            self.publish("screenshot.failed", {"message": exc.message})
        except OSError as exc:
            self.publish("screenshot.failed", {"message": f"No se pudo guardar la captura: {exc}"})
        finally:
            self._busy.release()

    @staticmethod
    def _verify(target: Path) -> None:
        try:
            with open(target, "rb") as fh:
                head = fh.read(8)
        except OSError:
            head = b""
        if head != PNG_SIGNATURE or target.stat().st_size < 64:
            target.unlink(missing_ok=True)
            raise ScreenshotError(500, "bad_image", "La captura no se guardó bien (no es una imagen PNG válida)")

    def _copy(self, target: Path) -> bool:
        with open(target, "rb") as fh:
            code, _o, _e = self.run(["wl-copy", "--type", "image/png"], timeout=5, stdin=fh)
        return code == 0
