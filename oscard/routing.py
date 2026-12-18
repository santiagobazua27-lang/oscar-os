"""Registro de rutas de la API de oscard.

Lo comparten ``server.py`` y los módulos de ``oscard/api``: cada función decorada con
``@route`` recibe el contexto del demonio y la petición, y devuelve un objeto JSON o un
``FileResponse``. Los errores esperables se lanzan como ``ApiError`` (u otra excepción con
``status``/``code``/``message`` que el servidor ya sabe traducir).
"""

from __future__ import annotations

import re
from pathlib import Path

ROUTES: list[tuple[str, re.Pattern, object]] = []

MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif", ".ico": "image/x-icon", ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8",
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail=None):
        super().__init__(message)
        self.status, self.code, self.message, self.detail = status, code, message, detail


class FileResponse:
    def __init__(self, path: Path, ctype: str, extra_headers: dict | None = None):
        self.path, self.ctype, self.extra = path, ctype, extra_headers or {}


def route(method: str, pattern: str):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn))
        return fn
    return deco


def flag(body: dict, key: str) -> bool:
    value = body.get(key)
    if not isinstance(value, bool):
        raise ApiError(400, "bad_value", f"«{key}» debe ser verdadero o falso")
    return value


def dev_only(ctx) -> None:
    """Rutas de prueba: solo existen en modo desarrollo."""
    if not ctx.dev:
        raise ApiError(404, "not_found", "Ruta de la API desconocida")
