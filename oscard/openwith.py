"""«Abrir con…» y aplicaciones predeterminadas, con Gio (especificaciones XDG de tipos MIME).

* ``Gio.content_type_guess`` deduce el tipo de un archivo (por nombre y primeros bytes).
* ``Gio.AppInfo.get_all_for_type`` lista las apps que declaran ese tipo en su .desktop.
* ``DesktopAppInfo.launch`` abre el archivo con la app elegida (sin intérprete de órdenes).
* ``set_as_default_for_type`` guarda la preferencia en ``~/.config/mimeapps.list``.

Solo se aceptan identificadores de apps que existen en el índice del sistema, nunca órdenes.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from .apps import AppError

APP_ID_RE = re.compile(r"^[A-Za-z0-9_.+-]{1,200}\.desktop$")

GROUPS = {
    "web": ("Navegador web", ["x-scheme-handler/https", "x-scheme-handler/http", "text/html"]),
    "mail": ("Correo", ["x-scheme-handler/mailto"]),
    "music": ("Música", ["audio/mpeg", "audio/flac", "audio/ogg", "audio/x-wav", "audio/mp4"]),
    "video": ("Vídeo", ["video/mp4", "video/x-matroska", "video/webm", "video/quicktime"]),
    "images": ("Imágenes", ["image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"]),
    "text": ("Texto", ["text/plain"]),
    "pdf": ("Documentos PDF", ["application/pdf"]),
}


def validate_app_id(app_id) -> str:
    if not isinstance(app_id, str) or not APP_ID_RE.match(app_id):
        raise AppError(400, "bad_app", "Aplicación no válida")
    return app_id


class GioOpenWith:
    simulated = False

    def __init__(self, registry, Gio=None):
        if Gio is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio  # type: ignore
        self.Gio = Gio
        self.registry = registry

    def _ctype(self, path: Path) -> str:
        if path.is_dir():
            return "inode/directory"
        data = b""
        try:
            with open(path, "rb") as fh:
                data = fh.read(4096)
        except OSError:
            pass
        ctype, _uncertain = self.Gio.content_type_guess(path.name, data or None)
        return ctype or "application/octet-stream"

    def _app(self, info, default_id=None) -> dict:
        app_id = info.get_id()
        known = self.registry.get(app_id) if app_id else None
        return {"id": app_id, "name": info.get_display_name() or info.get_name(),
                "icon": known.get("icon") if known else None, "default": app_id == default_id}

    def _apps_for(self, ctype: str) -> tuple[list[dict], str | None]:
        default = self.Gio.AppInfo.get_default_for_type(ctype, False)
        default_id = default.get_id() if default else None
        apps, seen = [], set()
        for info in self.Gio.AppInfo.get_all_for_type(ctype) or []:
            app_id = info.get_id()
            if not app_id or app_id in seen:
                continue
            seen.add(app_id)
            apps.append(self._app(info, default_id))
        apps.sort(key=lambda a: (not a["default"], a["name"].casefold()))
        return apps, default_id

    def for_file(self, path: Path) -> dict:
        ctype = self._ctype(path)
        apps, default_id = self._apps_for(ctype)
        description = self.Gio.content_type_get_description(ctype) if hasattr(self.Gio, "content_type_get_description") else ctype
        return {"content_type": ctype, "description": description, "default": default_id, "apps": apps,
                "simulated": False}

    def open(self, path: Path, app_id, remember: bool = False) -> dict:
        app_id = validate_app_id(app_id)
        info = self.Gio.DesktopAppInfo.new(app_id)
        if info is None:
            raise AppError(404, "unknown_app", "Esa aplicación no está instalada")
        try:
            info.launch([self.Gio.File.new_for_path(str(path))], None)
        except Exception as exc:
            raise AppError(500, "launch_failed", f"No se pudo abrir con {info.get_display_name()}: {exc}")
        if remember:
            ctype = self._ctype(path)
            try:
                info.set_as_default_for_type(ctype)
            except Exception as exc:
                raise AppError(500, "default_failed", f"Se abrió, pero no se pudo recordar la elección: {exc}")
        return {"ok": True, "app": info.get_display_name()}

    def defaults(self) -> dict:
        groups = []
        for key, (label, types) in GROUPS.items():
            apps, default_id = self._apps_for(types[0])
            groups.append({"id": key, "label": label, "default": default_id, "apps": apps})
        return {"groups": groups, "simulated": False}

    def set_default(self, group, app_id) -> dict:
        if group not in GROUPS:
            raise AppError(400, "bad_group", "Categoría desconocida")
        app_id = validate_app_id(app_id)
        info = self.Gio.DesktopAppInfo.new(app_id)
        if info is None:
            raise AppError(404, "unknown_app", "Esa aplicación no está instalada")
        supported = set(info.get_supported_types() or [])
        types = [t for t in GROUPS[group][1] if t in supported] or GROUPS[group][1][:1]
        try:
            for t in types:
                info.set_as_default_for_type(t)
        except Exception as exc:
            raise AppError(500, "default_failed", f"No se pudo guardar la preferencia: {exc}")
        return self.defaults()


class SimulatedOpenWith:
    """Para el modo desarrollo: apps de mentira, marcadas como simuladas, que no abren nada."""

    simulated = True
    APPS = {
        "org.oscaros.Sim.Imagenes.desktop": ("Visor de imágenes (simulado)", ["image/"]),
        "org.oscaros.Sim.Texto.desktop": ("Editor de texto (simulado)", ["text/", "application/json"]),
        "org.oscaros.Sim.Musica.desktop": ("Reproductor de música (simulado)", ["audio/"]),
        "org.oscaros.Sim.Video.desktop": ("Reproductor de vídeo (simulado)", ["video/"]),
        "org.oscaros.Sim.Navegador.desktop": ("Navegador (simulado)", ["x-scheme-handler/http", "text/html",
                                                                        "application/pdf", "image/svg+xml"]),
        "org.oscaros.Sim.Correo.desktop": ("Correo (simulado)", ["x-scheme-handler/mailto"]),
        "org.oscaros.Sim.PDF.desktop": ("Lector de PDF (simulado)", ["application/pdf"]),
    }

    def __init__(self):
        self.chosen: dict[str, str] = {}

    @staticmethod
    def _ctype(path: Path) -> str:
        if path.is_dir():
            return "inode/directory"
        import mimetypes
        return mimetypes.guess_type(path.name)[0] or "application/octet-stream"

    def _apps_for(self, ctype: str):
        ids = [k for k, (_n, prefixes) in self.APPS.items()
               if any(ctype == p or (p.endswith("/") and ctype.startswith(p)) for p in prefixes)]
        default = self.chosen.get(ctype) or (ids[0] if ids else None)
        apps = [{"id": k, "name": self.APPS[k][0], "icon": None, "default": k == default} for k in ids]
        apps.sort(key=lambda a: (not a["default"], a["name"]))
        return apps, default

    def for_file(self, path: Path) -> dict:
        ctype = self._ctype(path)
        apps, default = self._apps_for(ctype)
        return {"content_type": ctype, "description": ctype, "default": default, "apps": apps, "simulated": True}

    def open(self, path: Path, app_id, remember: bool = False) -> dict:
        app_id = validate_app_id(app_id)
        if app_id not in self.APPS:
            raise AppError(404, "unknown_app", "Esa aplicación no está instalada")
        if remember:
            self.chosen[self._ctype(path)] = app_id
        return {"ok": True, "app": self.APPS[app_id][0], "simulated": True}

    def defaults(self) -> dict:
        groups = []
        for key, (label, types) in GROUPS.items():
            apps, default = self._apps_for(types[0])
            groups.append({"id": key, "label": label, "default": default, "apps": apps})
        return {"groups": groups, "simulated": True}

    def set_default(self, group, app_id) -> dict:
        if group not in GROUPS:
            raise AppError(400, "bad_group", "Categoría desconocida")
        app_id = validate_app_id(app_id)
        if app_id not in self.APPS:
            raise AppError(404, "unknown_app", "Esa aplicación no está instalada")
        for t in GROUPS[group][1]:
            self.chosen[t] = app_id
        return self.defaults()


class NoOpenWith:
    simulated = False

    def __init__(self, reason: str):
        self.reason = reason

    def __getattr__(self, name):
        def fail(*_a, **_k):
            raise AppError(501, "unsupported", self.reason)
        return fail


def create(dev: bool, registry):
    reason = "«Abrir con» necesita Linux con PyGObject (Gio)"
    if sys.platform.startswith("linux"):
        try:
            return GioOpenWith(registry)
        except Exception as exc:
            reason = f"{reason} ({type(exc).__name__})"
    return SimulatedOpenWith() if dev else NoOpenWith(reason)
