"""Rutas de Oscar OS y almacén de ajustes validado."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path


class SettingsError(ValueError):
    """Un ajuste tiene un nombre o un valor no válido."""


@dataclass
class Paths:
    home: Path          # raíz que ve la app Archivos
    config: Path        # ~/.config/oscar-os
    cache: Path         # ~/.cache/oscar-os
    data: Path          # ~/.local/share/oscar-os

    @classmethod
    def for_home(cls, home: Path, dev: bool) -> "Paths":
        home = home.resolve()
        if dev:
            # En modo desarrollo todo queda dentro de la carpeta de pruebas.
            return cls(home, home / ".config" / "oscar-os", home / ".cache" / "oscar-os",
                       home / ".local" / "share" / "oscar-os")
        xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        xdg_cache = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
        xdg_data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
        return cls(home, xdg_config / "oscar-os", xdg_cache / "oscar-os", xdg_data / "oscar-os")

    def ensure(self) -> None:
        for p in (self.config, self.cache, self.data):
            p.mkdir(parents=True, exist_ok=True)


_ID_RE = re.compile(r"^[A-Za-z0-9_.:+-]{1,200}$")

# nombre -> (tipo, parámetros, valor por defecto)
SCHEMA: dict[str, tuple] = {
    "theme": ("enum", ("dark", "light"), "dark"),
    "accent": ("enum", ("azul", "coral", "iris", "laguna", "lima", "rosa", "ambar"), "azul"),
    "wallpaper": ("enum", ("oceano", "aurora", "duna", "marea", "grafito"), "oceano"),
    "transparency": ("float", (0.35, 0.95), 0.62),
    "blur": ("int", (0, 48), 24),
    "reduceMotion": ("bool", (), False),
    "animatedWallpaper": ("bool", (), True),
    "powerSaver": ("bool", (), False),
    "nightLight": ("bool", (), False),
    "doNotDisturb": ("bool", (), False),
    "dockSize": ("int", (40, 72), 52),
    "dockMagnify": ("bool", (), True),
    "dockAutohide": ("bool", (), False),
    "dockPinned": ("idlist", (24,), ["files", "terminal", "store", "settings"]),
    "workspaces": ("int", (1, 9), 4),
    "gaps": ("int", (0, 24), 10),
    "defaultLayout": ("enum", ("tile", "columns", "grid", "monocle"), "tile"),
    "modKey": ("enum", ("super", "ctrlalt"), "super"),
    "clock24h": ("bool", (), True),
    "showSeconds": ("bool", (), False),
    "storeScope": ("enum", ("user", "system"), "user"),
    "lockAfter": ("int", (0, 120), 5),          # minutos sin uso hasta bloquear (0 = nunca)
    "suspendAfter": ("int", (0, 240), 20),      # minutos sin uso hasta suspender (0 = nunca)
    "lockOnSuspend": ("bool", (), True),
    "volume": ("int", (0, 100), 60),        # solo se usa si no hay control real
    "brightness": ("int", (0, 100), 80),    # idem
    # Pantallas (sesión Hyprland): {salida: {enabled, mode, position, scale, transform}}
    "monitors": ("monitors", (), {}),
    # Luz nocturna con horario (hyprsunset en Hyprland; si no, un filtro cálido del shell)
    "nightLightAuto": ("bool", (), False),
    "nightLightFrom": ("time", (), "21:00"),
    "nightLightTo": ("time", (), "07:00"),
    "nightLightTemp": ("int", (2500, 6000), 4000),
    # Teclado y ratón: distribuciones XKB («es», «us:intl»…); vacío = la del sistema
    "kbLayouts": ("layouts", (4,), []),
    "kbSwitch": ("enum", ("alt_shift", "ctrl_shift", "caps"), "alt_shift"),
    "pointerSpeed": ("float", (-1.0, 1.0), 0.0),
    "mouseNatural": ("bool", (), False),
    "touchpadTap": ("bool", (), True),
    "touchpadNatural": ("bool", (), True),
    "touchpadDwt": ("bool", (), True),
    # Portapapeles, batería, actualizaciones y primer inicio
    "clipboardHistory": ("bool", (), True),
    "lowBatteryWarn": ("bool", (), True),
    "updatesCheck": ("enum", ("daily", "weekly", "never"), "daily"),
    "firstRunDone": ("bool", (), False),
}

DEFAULTS = {k: (list(v[2]) if isinstance(v[2], list) else dict(v[2]) if isinstance(v[2], dict) else v[2])
            for k, v in SCHEMA.items()}
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_LAYOUT_RE = re.compile(r"^[a-z]{2,8}(?::[a-z0-9_-]{1,24})?$")


def validate_value(name: str, value):
    if name not in SCHEMA:
        raise SettingsError(f"Ajuste desconocido: {name}")
    kind, params, _default = SCHEMA[name]
    if kind == "enum":
        if value not in params:
            raise SettingsError(f"Valor no válido para {name}")
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise SettingsError(f"{name} debe ser verdadero o falso")
        return value
    if kind in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SettingsError(f"{name} debe ser un número")
        lo, hi = params
        if not (lo <= value <= hi):
            raise SettingsError(f"{name} debe estar entre {lo} y {hi}")
        return int(value) if kind == "int" else float(value)
    if kind == "idlist":
        (max_len,) = params
        if not isinstance(value, list) or len(value) > max_len:
            raise SettingsError(f"{name} debe ser una lista de hasta {max_len} elementos")
        out = []
        for item in value:
            if not isinstance(item, str) or not _ID_RE.match(item):
                raise SettingsError(f"Identificador no válido en {name}")
            if item not in out:
                out.append(item)
        return out
    if kind == "time":
        if not isinstance(value, str) or not _TIME_RE.match(value):
            raise SettingsError(f"{name} debe ser una hora HH:MM")
        return value
    if kind == "layouts":
        (max_len,) = params
        if not isinstance(value, list) or len(value) > max_len:
            raise SettingsError(f"{name} admite hasta {max_len} distribuciones")
        out = []
        for item in value:
            if not isinstance(item, str) or not _LAYOUT_RE.match(item):
                raise SettingsError(f"Distribución de teclado no válida: {item!r}")
            if item not in out:
                out.append(item)
        return out
    if kind == "monitors":
        from .displays import validate_monitor_config
        return validate_monitor_config(value)
    raise SettingsError(f"Tipo de ajuste no soportado: {kind}")


class SettingsStore:
    """Ajustes persistentes en ``settings.json`` con escritura atómica."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._values = json.loads(json.dumps(DEFAULTS))   # copia profunda (listas y objetos)
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            return  # archivo dañado: se usan los valores por defecto
        if not isinstance(raw, dict):
            return
        for key, value in raw.items():
            try:
                self._values[key] = validate_value(key, value)
            except SettingsError:
                continue

    def all(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._values))

    def get(self, name: str):
        with self._lock:
            return self._values.get(name)

    def update(self, patch: dict) -> dict:
        if not isinstance(patch, dict) or not patch:
            raise SettingsError("Se esperaba un objeto con ajustes")
        clean = {k: validate_value(k, v) for k, v in patch.items()}
        with self._lock:
            self._values.update(clean)
            self._save_locked()
            return json.loads(json.dumps(self._values))

    def _save_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._values, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
