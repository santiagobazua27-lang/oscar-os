"""Aplicaciones del sistema (entradas .desktop de XDG) y su lanzamiento.

Con PyGObject se usa Gio (GDesktopAppInfo), que respeta la especificación
de entradas de escritorio. Sin PyGObject se leen los .desktop a mano y se
lanzan con ``gtk-launch``. Nunca se ejecuta texto escrito por el usuario:
solo identificadores de apps que existen en el índice.
"""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

ICON_EXTS = (".svg", ".png")
ICON_SIZES = ("scalable", "512x512", "256x256", "192x192", "128x128", "96x96", "64x64", "48x48", "32x32")


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _data_dirs() -> list[Path]:
    home = Path.home()
    dirs = [Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")]
    dirs += [Path(p) for p in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p]
    # Exportaciones de Flatpak por si el perfil de la sesión no las añadió.
    dirs += [home / ".local" / "share" / "flatpak" / "exports" / "share", Path("/var/lib/flatpak/exports/share")]
    seen, out = set(), []
    for d in dirs:
        if str(d) not in seen:
            seen.add(str(d))
            out.append(d)
    return out


def _load_gio():
    try:
        import gi  # type: ignore
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio  # type: ignore
        return Gio
    except Exception:
        return None


class AppRegistry:
    def __init__(self):
        self.enabled = sys.platform.startswith("linux")
        self._gio = _load_gio() if self.enabled else None
        self._lock = threading.Lock()
        self._cache: list[dict] = []
        self._icons: dict[str, str | None] = {}
        self._stamp = 0.0

    def backend(self) -> str:
        if not self.enabled:
            return "none"
        return "gio" if self._gio else "desktop-files"

    # --- índice ------------------------------------------------------------
    def list(self, refresh: bool = False) -> list[dict]:
        if not self.enabled:
            return []
        with self._lock:
            if refresh or time.monotonic() - self._stamp > 15 or not self._cache:
                entries = self._scan_gio() if self._gio else self._scan_files()
                entries.sort(key=lambda a: a["name"].casefold())
                self._cache = entries
                self._stamp = time.monotonic()
            return [dict(a) for a in self._cache]

    def _entry(self, desktop_id, name, summary, icon, keywords, categories, flatpak, wmclass=None):
        return {
            "id": desktop_id,
            "wmclass": wmclass or None,  # StartupWMClass: casa ventanas nativas con su app
            "name": name,
            "summary": summary or "",
            "keywords": [k for k in (keywords or []) if k],
            "categories": [c for c in (categories or "").split(";") if c],
            "icon": f"/api/apps/icon?id={quote(desktop_id)}" if icon else None,
            "flatpak": flatpak,
            "_icon": icon,
        }

    def _scan_gio(self) -> list[dict]:
        Gio = self._gio
        out = []
        for info in Gio.AppInfo.get_all():
            try:
                if not info.should_show():
                    continue
                desktop_id = info.get_id()
                if not desktop_id:
                    continue
                icon = None
                gicon = info.get_icon()
                if gicon is not None:
                    if isinstance(gicon, Gio.ThemedIcon):
                        names = gicon.get_names()
                        icon = names[0] if names else None
                    elif isinstance(gicon, Gio.FileIcon):
                        icon = gicon.get_file().get_path()
                keywords = info.get_keywords() if hasattr(info, "get_keywords") else []
                categories = info.get_categories() if hasattr(info, "get_categories") else ""
                flatpak = info.get_string("X-Flatpak") if hasattr(info, "get_string") else None
                wmclass = info.get_startup_wm_class() if hasattr(info, "get_startup_wm_class") else None
                out.append(self._entry(desktop_id, info.get_display_name() or info.get_name(),
                                       info.get_description(), icon, keywords, categories, flatpak, wmclass))
            except Exception:
                continue
        return out

    def _scan_files(self) -> list[dict]:
        found: dict[str, dict] = {}
        for base in _data_dirs():
            appdir = base / "applications"
            if not appdir.is_dir():
                continue
            for path in appdir.rglob("*.desktop"):
                desktop_id = str(path.relative_to(appdir)).replace(os.sep, "-")
                if desktop_id in found:
                    continue  # el primero en XDG_DATA_DIRS tiene prioridad
                parser = configparser.ConfigParser(interpolation=None, strict=False)
                parser.optionxform = str
                try:
                    parser.read(path, encoding="utf-8")
                    sec = parser["Desktop Entry"]
                except Exception:
                    continue
                if sec.get("Type") != "Application" or sec.get("NoDisplay") == "true" or sec.get("Hidden") == "true":
                    found[desktop_id] = None  # oculta también las de menor prioridad
                    continue
                name = sec.get("Name[es]") or sec.get("Name")
                if not name or not sec.get("Exec"):
                    continue
                found[desktop_id] = self._entry(
                    desktop_id, name, sec.get("Comment[es]") or sec.get("Comment"), sec.get("Icon"),
                    (sec.get("Keywords[es]") or sec.get("Keywords") or "").split(";"),
                    sec.get("Categories"), sec.get("X-Flatpak"), sec.get("StartupWMClass"))
        return [e for e in found.values() if e]

    def get(self, desktop_id: str) -> dict | None:
        for app in self.list():
            if app["id"] == desktop_id:
                return app
        return None

    # --- iconos --------------------------------------------------------------
    def icon_path(self, desktop_id: str) -> Path | None:
        app = self.get(desktop_id)
        if not app or not app.get("_icon"):
            return None
        return self.icon_for_name(app["_icon"])

    def desktop_entry(self, desktop_id: str) -> dict | None:
        """Entrada .desktop por id, con o sin la extensión (para el «hint» desktop-entry)."""
        if not isinstance(desktop_id, str) or not desktop_id:
            return None
        return self.get(desktop_id) or self.get(desktop_id + ".desktop")

    def icon_for_name(self, name: str) -> Path | None:
        """Busca un icono por nombre del tema (hicolor, pixmaps) o ruta absoluta con extensión de imagen."""
        if not self.enabled or not isinstance(name, str) or not name:
            return None
        if not os.path.isabs(name) and ("/" in name or "\\" in name):
            return None  # un nombre de icono no es una ruta relativa
        if name in self._icons:
            cached = self._icons[name]
            return Path(cached) if cached else None
        result = None
        if os.path.isabs(name):
            p = Path(name)
            if p.suffix.lower() in ICON_EXTS and p.is_file():
                result = p
        else:
            for base in _data_dirs():
                for size in ICON_SIZES:
                    for ext in ICON_EXTS:
                        p = base / "icons" / "hicolor" / size / "apps" / (name + ext)
                        if p.is_file():
                            result = p
                            break
                    if result:
                        break
                if result:
                    break
            if not result:
                for ext in ICON_EXTS:
                    p = Path("/usr/share/pixmaps") / (name + ext)
                    if p.is_file():
                        result = p
                        break
        self._icons[name] = str(result) if result else None
        return result

    # --- lanzamiento -------------------------------------------------------
    def launch(self, desktop_id) -> dict:
        if not self.enabled:
            raise AppError(501, "unsupported", "Las apps del sistema solo se pueden abrir en Linux")
        if not isinstance(desktop_id, str) or desktop_id.startswith("-") or not self.get(desktop_id):
            raise AppError(404, "unknown_app", "Esa aplicación no está en el índice del sistema")
        if self._gio:
            try:
                info = self._gio.DesktopAppInfo.new(desktop_id)
                if info is None:
                    raise AppError(404, "unknown_app", "No se encontró la entrada de escritorio")
                info.launch([], None)
                return {"ok": True}
            except AppError:
                raise
            except Exception as exc:
                raise AppError(500, "launch_failed", f"No se pudo abrir la aplicación: {exc}")
        launcher = shutil.which("gtk-launch") or shutil.which("gtk4-launch")
        if not launcher:
            raise AppError(501, "unsupported", "Instala PyGObject o gtk-launch para abrir apps del sistema")
        subprocess.Popen([launcher, desktop_id[:-8] if desktop_id.endswith(".desktop") else desktop_id],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return {"ok": True}


def public(apps: list[dict]) -> list[dict]:
    return [{k: v for k, v in a.items() if not k.startswith("_")} for a in apps]
