"""Servicio de la tienda: elige catálogo y backend según el entorno.

Modos:
  * ``flatpak`` - libflatpak disponible: catálogo de Flathub + operaciones reales.
  * ``browse``  - sin libflatpak: se puede explorar Flathub, pero no instalar.
                  El catálogo de demostración (simulado) queda disponible aparte.
  * ``demo``    - solo el catálogo de demostración (también sin red).
"""

from __future__ import annotations

from pathlib import Path

from . import validate
from .backend_demo import DemoBackend
from .catalog_demo import DemoCatalog
from .catalog_flathub import FlathubCatalog
from .ops import OperationManager, OpError

CATEGORY_LABELS = {
    "audiovideo": "Audio y vídeo", "development": "Desarrollo", "education": "Educación",
    "game": "Juegos", "graphics": "Gráficos y fotografía", "healthfitness": "Salud y deporte",
    "network": "Internet y redes", "office": "Oficina", "science": "Ciencia",
    "system": "Sistema", "utility": "Utilidades",
}


class StoreService:
    def __init__(self, publish, data_dir: Path, scope_getter, mode: str = "auto", locale: str = "es",
                 flathub: FlathubCatalog | None = None, flatpak_backend=None, demo_speed: float = 1.0):
        self.requested_mode = mode
        self.flatpak = flatpak_backend
        self.flatpak_error = None
        if self.flatpak is None and mode in ("auto", "flatpak"):
            try:
                from .backend_flatpak import FlatpakBackend
                self.flatpak = FlatpakBackend(scope_getter)
            except Exception as exc:  # ImportError, ValueError (typelib), GLib.Error…
                self.flatpak_error = f"{type(exc).__name__}: {exc}"
                if mode == "flatpak":
                    raise RuntimeError(f"Se pidió --store flatpak, pero libflatpak no está disponible ({self.flatpak_error})")
        if mode == "demo":
            self.flatpak = None
        self.flathub = flathub or FlathubCatalog(locale=locale)
        self.demo_catalog = DemoCatalog()
        self.demo = DemoBackend(self.demo_catalog, data_dir / "demo-store.json", speed=demo_speed)
        self.mode = "flatpak" if self.flatpak else ("demo" if mode == "demo" else "browse")
        self.ops = OperationManager(publish, {"flathub": self.flatpak, "demo": self.demo})

    # --- utilidades ---------------------------------------------------------------
    def sources(self) -> list[str]:
        if self.mode == "flatpak":
            return ["flathub"]
        if self.mode == "demo":
            return ["demo"]
        return ["flathub", "demo"]

    def default_source(self) -> str:
        return self.sources()[0]

    def source(self, value) -> str:
        if value in (None, ""):
            return self.default_source()
        return validate.source(value, self.sources())

    def catalog(self, source: str):
        return self.flathub if source == "flathub" else self.demo_catalog

    def backend(self, source: str):
        return self.flatpak if source == "flathub" else self.demo

    def status(self) -> dict:
        if self.flatpak:
            flatpak = self.flatpak.status()
        else:
            flatpak = {"available": False,
                       "reason": "libflatpak no está disponible en este sistema"
                                 + (f" ({self.flatpak_error})" if self.flatpak_error else "")}
        return {
            "mode": self.mode,
            "sources": self.sources(),
            "default_source": self.default_source(),
            "can_install": {s: self.backend(s) is not None for s in self.sources()},
            "flatpak": flatpak,
            "flathub_api": {"last_error": self.flathub.last_error, "last_ok": self.flathub.last_ok},
            "categories": [{"id": k, "label": v} for k, v in CATEGORY_LABELS.items()],
        }

    def _installed_map(self, source: str) -> dict:
        backend = self.backend(source)
        if backend is None:
            return {}
        try:
            return backend.installed()
        except Exception:
            return {}

    def _annotate(self, source: str, apps: list[dict]) -> list[dict]:
        installed = self._installed_map(source)
        for app in apps:
            info = installed.get(app.get("id"))
            app["installed"] = bool(info)
            app["update"] = bool(info and info.get("update"))
            if source == "demo":
                app["demo"] = True
        return apps

    # --- catálogo --------------------------------------------------------------------
    def home(self, source: str) -> dict:
        data = self.catalog(source).home()
        for section in data["sections"]:
            self._annotate(source, section["apps"])
        return data

    def category(self, source: str, cat: str, page: int) -> dict:
        data = self.catalog(source).category(validate.category(cat), validate.page(page))
        self._annotate(source, data["apps"])
        data["label"] = CATEGORY_LABELS[cat]
        return data

    def search(self, source: str, query: str, page: int, cat: str | None) -> dict:
        data = self.catalog(source).search(validate.query(query), validate.page(page),
                                           category=validate.category(cat) if cat else None)
        self._annotate(source, data["apps"])
        return data

    def details(self, source: str, app_id: str) -> dict:
        app_id = validate.app_id(app_id)
        info = self._installed_map(source).get(app_id)
        try:
            data = self.catalog(source).details(app_id)
        except OpError as exc:
            if not info or exc.code not in ("offline", "not_found", "flathub_http"):
                raise
            # Instalada pero sin ficha disponible (sin red): se muestra lo que sabe Flatpak.
            data = {"id": app_id, "name": info.get("name") or app_id, "summary": info.get("summary", ""),
                    "icon": info.get("icon"), "developer": "", "license": "", "categories": [],
                    "description": [], "screenshots": [], "releases": [], "urls": {}, "permissions": [],
                    "version": info.get("version"), "partial": True, "partial_reason": exc.message}
        data["installed"] = bool(info)
        data["installed_info"] = info
        data["update"] = bool(info and info.get("update"))
        data["operation"] = self.ops.active_for(source, app_id)
        data["can_install"] = self.backend(source) is not None
        if source == "demo":
            data["demo"] = True
        if source == "flathub" and self.flatpak and data.get("arches"):
            data["arch_supported"] = self.flatpak.arch in data["arches"]
        return data

    def installed(self, source: str) -> dict:
        backend = self.backend(source)
        if backend is None:
            return {"apps": [], "available": False}
        apps = sorted(backend.installed().values(), key=lambda a: (a.get("name") or a["id"]).casefold())
        return {"apps": apps, "available": True}

    def check_updates(self, source: str) -> dict:
        backend = self.backend(source)
        if backend is None:
            raise OpError("unavailable", "No hay un backend de instalación para este origen")
        apps = sorted(backend.check_updates().values(), key=lambda a: (a.get("name") or a["id"]).casefold())
        return {"apps": apps, "available": True}

    # --- operaciones ---------------------------------------------------------------------
    def submit(self, source: str, action: str, app_id: str, name: str | None) -> dict:
        action = validate.action(action)
        app_id = validate.app_id(app_id)
        if self.backend(source) is None:
            raise OpError("unavailable", "Flatpak no está disponible en este sistema: solo se puede explorar el catálogo.")
        if source == "demo" and not self.demo_catalog.raw(app_id):
            raise OpError("not_found", "Esa app no está en el catálogo de demostración")
        if isinstance(name, str):
            name = "".join(ch for ch in name if ch.isprintable())[:80] or None
        else:
            name = None
        return self.ops.submit(action, app_id, source, name)

    def launch(self, source: str, app_id: str) -> dict:
        backend = self.backend(source)
        if backend is None:
            raise OpError("unavailable", "Flatpak no está disponible en este sistema")
        return backend.launch(validate.app_id(app_id))

    def icon_path(self, app_id: str):
        if not self.flatpak:
            return None
        return self.flatpak.icon_path(validate.app_id(app_id))

    def setup_flathub(self) -> dict:
        if not self.flatpak:
            raise OpError("unavailable", "Flatpak no está disponible en este sistema")
        return self.flatpak.setup_flathub_user()
