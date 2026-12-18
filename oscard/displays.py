"""Pantallas: resolución, frecuencia, escala, giro, posición y varios monitores (Hyprland).

* Se leen con el IPC de Hyprland (``j/monitors all``) y se cambian en vivo:
  hyprlang ``keyword monitor NOMBRE,ANCHOxALTO@HZ,XxY,ESCALA,transform,N`` o Lua
  ``eval hl.monitor({ output = …, mode = …, position = …, scale = …, transform = … })``.
* Como en otros escritorios, un cambio se deshace solo a los 15 s si no se confirma
  (por si la pantalla se queda en negro con un modo que no admite).
* Lo confirmado se guarda en los ajustes («monitors») y la configuración de Hyprland que
  se genera al iniciar sesión lo incluye.

Solo se aceptan nombres de salida que existen, modos de su lista ``availableModes`` y
escalas de una lista fija: nada de texto libre llega al compositor.
"""

from __future__ import annotations

import re
import threading

MONITOR_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MODE_RE = re.compile(r"^(\d{3,5})x(\d{3,5})@(\d{2,3}(?:\.\d{1,3})?)$")
SCALES = (1.0, 1.2, 1.25, 1.5, 1.6, 1.75, 2.0, 2.4, 2.5, 3.0)
REVERT_SECONDS = 15


class DisplayError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def parse_mode(text: str):
    """«1920x1080@60.00Hz» -> (1920, 1080, 60.0)."""
    m = re.match(r"^(\d{3,5})x(\d{3,5})@(\d{1,3}(?:\.\d{1,3})?)(?:Hz)?$", str(text or ""))
    return (int(m.group(1)), int(m.group(2)), float(m.group(3))) if m else None


def mode_text(w: int, h: int, r: float) -> str:
    return f"{w}x{h}@{r:.2f}".rstrip("0").rstrip(".")


def validate_monitor_config(value) -> dict:
    """Valida el ajuste «monitors»: {nombre: {enabled, mode, position, scale, transform}}."""
    from .config import SettingsError
    if not isinstance(value, dict) or len(value) > 8:
        raise SettingsError("monitors debe ser un objeto con hasta 8 pantallas")
    out = {}
    for name, cfg in value.items():
        if not isinstance(name, str) or not MONITOR_NAME_RE.match(name) or not isinstance(cfg, dict):
            raise SettingsError("Pantalla no válida en monitors")
        enabled = cfg.get("enabled", True)
        mode = cfg.get("mode", "preferred")
        pos = cfg.get("position", [0, 0])
        scale = cfg.get("scale", 1.0)
        transform = cfg.get("transform", 0)
        if not isinstance(enabled, bool):
            raise SettingsError("enabled debe ser verdadero o falso")
        if not isinstance(mode, str) or not (mode == "preferred" or MODE_RE.match(mode)):
            raise SettingsError("Modo de pantalla no válido")
        if (not isinstance(pos, list) or len(pos) != 2
                or not all(isinstance(v, int) and not isinstance(v, bool) and -32768 <= v <= 32768 for v in pos)):
            raise SettingsError("Posición de pantalla no válida")
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or float(scale) not in SCALES:
            raise SettingsError("Escala no válida")
        if isinstance(transform, bool) or transform not in (0, 1, 2, 3):
            raise SettingsError("Giro no válido")
        out[name] = {"enabled": enabled, "mode": mode, "position": list(pos), "scale": float(scale), "transform": transform}
    return out


def valid_scales(width: int, height: int) -> list[float]:
    """Escalas que dejan un tamaño lógico entero (Hyprland rechaza las demás y elige otra)."""
    out = []
    for s in SCALES:
        w, h = width / s, height / s
        if abs(w - round(w)) < 1e-6 and abs(h - round(h)) < 1e-6:
            out.append(s)
    return out or [1.0]


def logical_size(m: dict) -> tuple[int, int]:
    w, h = m["width"], m["height"]
    if m.get("transform", 0) in (1, 3):
        w, h = h, w
    scale = m.get("scale") or 1.0
    return int(round(w / scale)), int(round(h / scale))


def suggested_scale(m: dict) -> float:
    """Escala recomendada por densidad (mm físicos): unos 110 ppp lógicos o más, entre las que encajan."""
    mm = m.get("physical_width") or 0
    if not mm or mm < 100:
        return 1.0
    ppi = m["width"] / (mm / 25.4)
    for scale in valid_scales(m["width"], m["height"])[::-1]:
        if ppi / scale >= 110:
            return scale
    return 1.0


class SimulatedScreens:
    """Dos pantallas de mentira (portátil + monitor externo) para el modo desarrollo."""

    def __init__(self):
        self.monitors = [
            {"name": "eDP-1", "description": "Pantalla integrada (simulada)", "make": "Oscar", "model": "Portátil 14″",
             "width": 2560, "height": 1600, "refresh": 120.0, "x": 0, "y": 0, "scale": 1.6, "transform": 0,
             "enabled": True, "focused": True, "physical_width": 300,
             "modes": ["2560x1600@120.00Hz", "2560x1600@60.00Hz", "1920x1200@60.00Hz", "1280x800@60.00Hz"]},
            {"name": "HDMI-A-1", "description": "Monitor externo (simulado)", "make": "Oscar", "model": "Monitor 27″",
             "width": 1920, "height": 1080, "refresh": 60.0, "x": 1600, "y": 0, "scale": 1.0, "transform": 0,
             "enabled": True, "focused": False, "physical_width": 600,
             "modes": ["3840x2160@60.00Hz", "2560x1440@75.00Hz", "2560x1440@60.00Hz", "1920x1080@60.00Hz",
                       "1920x1080@50.00Hz", "1280x720@60.00Hz"]},
        ]

    def list(self) -> list[dict]:
        return [dict(m) for m in self.monitors]

    def apply(self, name: str, cfg: dict) -> None:
        for m in self.monitors:
            if m["name"] == name:
                m["enabled"] = cfg["enabled"]
                if cfg["enabled"]:
                    w, h, r = parse_mode(cfg["mode"]) if cfg["mode"] != "preferred" else parse_mode(m["modes"][0])
                    m.update(width=w, height=h, refresh=r, x=cfg["position"][0], y=cfg["position"][1],
                             scale=cfg["scale"], transform=cfg["transform"])


class Displays:
    def __init__(self, compositor, settings, publish, dev: bool):
        self.compositor = compositor
        self.settings = settings
        self.publish = publish or (lambda *_a: None)
        self.sim = SimulatedScreens() if dev and not self._real() else None
        self._pending = None          # (configuración anterior, temporizador)
        self._lock = threading.Lock()

    def _real(self) -> bool:
        return self.compositor is not None and hasattr(self.compositor, "monitors")

    # --- consulta ---------------------------------------------------------------
    def _list(self) -> list[dict]:
        if self._real():
            return self.compositor.monitors()
        if self.sim:
            return self.sim.list()
        raise DisplayError(501, "unavailable", "Los ajustes de pantalla necesitan la sesión «Oscar OS (Hyprland)».")

    def state(self) -> dict:
        try:
            monitors = self._list()
        except DisplayError as exc:
            return {"available": False, "simulated": False, "reason": exc.message, "monitors": [], "pending": False}
        for m in monitors:
            m["suggested_scale"] = suggested_scale(m)
            m["scales"] = valid_scales(m["width"], m["height"])
            m["logical"] = list(logical_size(m)) if m["enabled"] else None
        return {"available": True, "simulated": self.sim is not None, "monitors": monitors,
                "scales": list(SCALES), "pending": self._pending is not None, "revert_seconds": REVERT_SECONDS}

    # --- cambios ------------------------------------------------------------------
    def _current_config(self, monitors) -> dict:
        return {m["name"]: {"enabled": m["enabled"], "mode": mode_text(m["width"], m["height"], m["refresh"]),
                            "position": [m["x"], m["y"]], "scale": float(m["scale"]) if float(m["scale"]) in SCALES else 1.0,
                            "transform": m["transform"] if m["transform"] in (0, 1, 2, 3) else 0}
                for m in monitors}

    def _check(self, config: dict, monitors) -> dict:
        clean = validate_monitor_config(config)
        known = {m["name"]: m for m in monitors}
        for name, cfg in clean.items():
            m = known.get(name)
            if m is None:
                raise DisplayError(404, "unknown_monitor", f"La pantalla «{name}» no está conectada")
            if cfg["mode"] != "preferred":
                wanted = parse_mode(cfg["mode"])
                modes = [parse_mode(x) for x in m.get("modes", [])]
                if not any(x and x[:2] == wanted[:2] and abs(x[2] - wanted[2]) < 0.05 for x in modes):
                    raise DisplayError(400, "bad_mode", f"«{name}» no admite {cfg['mode']}")
                if cfg["enabled"] and cfg["scale"] not in valid_scales(wanted[0], wanted[1]):
                    raise DisplayError(400, "bad_scale", f"La escala {cfg['scale']:g} no encaja con {wanted[0]}×{wanted[1]}")
        if not any(cfg["enabled"] for cfg in clean.values()) and len(clean) == len(known):
            raise DisplayError(400, "all_off", "Al menos una pantalla tiene que quedar encendida")
        return clean

    def _apply(self, config: dict) -> None:
        for name, cfg in config.items():
            if self._real():
                self.compositor.set_monitor(name, cfg)
            else:
                self.sim.apply(name, cfg)

    def apply(self, config) -> dict:
        monitors = self._list()
        clean = self._check(config, monitors)
        with self._lock:
            previous = self._pending[0] if self._pending else self._current_config(monitors)
            if self._pending:
                self._pending[1].cancel()
            self._apply(clean)
            timer = threading.Timer(REVERT_SECONDS, self._auto_revert)
            timer.daemon = True
            self._pending = (previous, timer)
            timer.start()
        self.publish("displays.changed", {"pending": True})
        return self.state()

    def confirm(self) -> dict:
        with self._lock:
            if not self._pending:
                raise DisplayError(409, "nothing_pending", "No hay cambios que confirmar")
            self._pending[1].cancel()
            self._pending = None
        self.settings.update({"monitors": self._current_config(self._list())})
        self.publish("displays.changed", {"pending": False, "confirmed": True})
        return self.state()

    def revert(self) -> dict:
        with self._lock:
            if not self._pending:
                raise DisplayError(409, "nothing_pending", "No hay cambios que deshacer")
            previous, timer = self._pending
            timer.cancel()
            self._pending = None
            self._apply(previous)
        self.publish("displays.changed", {"pending": False, "reverted": True})
        return self.state()

    def _auto_revert(self) -> None:
        try:
            self.revert()
        except DisplayError:
            pass
