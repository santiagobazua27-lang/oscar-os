"""Validación de entradas de la tienda.

Los identificadores de app son nombres de estilo DNS inverso
(p. ej. ``org.gimp.GIMP``). La validación impide inyectar opciones
(``--algo``), rutas (``/``, ``..``) o espacios antes de pasarlos a libflatpak.
"""

from __future__ import annotations

import re

APP_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+){2,}$")
CATEGORIES = ("audiovideo", "development", "education", "game", "graphics", "healthfitness",
              "network", "office", "science", "system", "utility")
ACTIONS = ("install", "uninstall", "update")
SOURCES = ("flathub", "demo")


class StoreInputError(ValueError):
    pass


def app_id(value) -> str:
    if not isinstance(value, str) or not (3 <= len(value) <= 255) or not APP_ID_RE.match(value):
        raise StoreInputError("Identificador de aplicación no válido")
    return value


def category(value) -> str:
    if value not in CATEGORIES:
        raise StoreInputError("Categoría desconocida")
    return value


def action(value) -> str:
    if value not in ACTIONS:
        raise StoreInputError("Acción no válida (install, uninstall o update)")
    return value


def source(value, allowed) -> str:
    if value not in allowed:
        raise StoreInputError("Origen de catálogo no disponible")
    return value


def query(value) -> str:
    if not isinstance(value, str):
        raise StoreInputError("Búsqueda no válida")
    value = "".join(ch for ch in value if ch.isprintable()).strip()
    if not value:
        raise StoreInputError("Escribe algo para buscar")
    return value[:100]


def page(value, default: int = 1) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(50, n))
