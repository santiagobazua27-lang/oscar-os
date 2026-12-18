"""Estado normalizado del gestor de ventanas, común a todos los compositores.

El shell recibe siempre la misma forma, venga de Hyprland o del compositor
simulado:

    {"backend": "hyprland", "layout": "master", "active": 1, "focused": "5581e1c0",
     "workspaces": [{"id": 1, "windows": 2}, ...],
     "windows": [{"id": "5581e1c0", "class": "firefox", "title": "…", "ws": 1,
                  "floating": false, "maximized": false, "fullscreen": false,
                  "minimized": false, "app": {"id": …, "kind": …, "name": …, "icon": …}}]}
"""

from __future__ import annotations

import re

# Apps propias de Oscar: cada una es una ventana con este app_id (clase en Hyprland).
INTERNAL_CLASSES = {
    "org.oscaros.Files": "files",
    "org.oscaros.Terminal": "terminal",
    "org.oscaros.Store": "store",
    "org.oscaros.Settings": "settings",
    "org.oscaros.About": "about",
    "org.oscaros.Welcome": "welcome",
}
INTERNAL_IDS = {v: k for k, v in INTERNAL_CLASSES.items()}
INTERNAL_NAMES = {"files": "Archivos", "terminal": "Terminal", "store": "Tienda", "settings": "Ajustes",
                  "about": "Acerca de Oscar OS", "welcome": "Bienvenida"}
INTERNAL_ICONS = {"files": "assets/icons/files.svg", "terminal": "assets/icons/terminal.svg",
                  "store": "assets/icons/store.svg", "settings": "assets/icons/settings.svg",
                  "about": "assets/brand/oscar-mark-128.png", "welcome": "assets/brand/oscar-mark-128.png"}
SINGLE_INSTANCE = {"store", "settings", "about", "welcome"}
LAYOUTS = ("master", "scrolling", "dwindle", "monocle")
# Distribuciones de Oscar (fase 1) -> distribución del compositor
OSCAR_TO_COMPOSITOR = {"tile": "master", "columns": "scrolling", "grid": "dwindle", "monocle": "monocle"}
COMPOSITOR_TO_OSCAR = {v: k for k, v in OSCAR_TO_COMPOSITOR.items()}

ADDRESS_RE = re.compile(r"^(?:0x)?([0-9a-fA-F]{1,16})$")
MINIMIZED_WORKSPACE = "special:oscar-minimizadas"


class WMError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def norm_address(value) -> str:
    """Las direcciones llegan como «0x5581e1c0» (JSON) o «5581e1c0» (eventos)."""
    m = ADDRESS_RE.match(str(value or ""))
    if not m:
        raise WMError(400, "bad_window", "Identificador de ventana no válido")
    return m.group(1).lower()


def workspace_number(value, maximum: int = 10) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise WMError(400, "bad_workspace", f"El espacio de trabajo debe estar entre 1 y {maximum}")
    return value


class AppResolver:
    """Relaciona la clase de una ventana con una app conocida (propia o .desktop)."""

    def __init__(self, list_system_apps):
        self._list = list_system_apps

    def resolve(self, cls: str, title: str = "") -> dict:
        if cls in INTERNAL_CLASSES:
            app_id = INTERNAL_CLASSES[cls]
            return {"id": app_id, "kind": "internal", "name": INTERNAL_NAMES[app_id], "icon": INTERNAL_ICONS[app_id]}
        low = (cls or "").lower()
        if low:
            for app in self._list():
                stem = app["id"][:-8] if app["id"].endswith(".desktop") else app["id"]
                candidates = {stem.lower(), (app.get("wmclass") or "").lower(), (app.get("flatpak") or "").lower()}
                if low in candidates or low == stem.rsplit(".", 1)[-1].lower():
                    return {"id": app["id"], "kind": "system", "name": app["name"], "icon": app.get("icon")}
        name = (cls or title or "Ventana").rsplit(".", 1)[-1]
        return {"id": f"class:{cls or 'desconocida'}", "kind": "native", "name": name[:1].upper() + name[1:], "icon": None}


def build_state(backend: str, layout: str, active: int, focused: str | None, windows: list[dict],
                workspace_count: int) -> dict:
    counts: dict[int, int] = {}
    for w in windows:
        if not w["minimized"]:
            counts[w["ws"]] = counts.get(w["ws"], 0) + 1
    upto = max([workspace_count, active] + list(counts))
    return {
        "backend": backend,
        "layout": layout,
        "oscar_layout": COMPOSITOR_TO_OSCAR.get(layout, "tile"),
        "active": active,
        "focused": focused,
        "workspaces": [{"id": n, "windows": counts.get(n, 0)} for n in range(1, upto + 1)],
        "windows": windows,
    }
