"""Interfaz común de los compositores y validación de las órdenes del shell."""

from __future__ import annotations

import threading
import urllib.parse

from .state import (INTERNAL_IDS, INTERNAL_NAMES, OSCAR_TO_COMPOSITOR, SINGLE_INSTANCE, WMError,
                    norm_address, workspace_number)

PROP_KEYS = {"view", "query", "section", "path", "select"}


def clean_params(params) -> dict:
    """Parámetros que se pasan a una app propia (vista de la Tienda, sección de Ajustes…)."""
    out = {}
    if isinstance(params, dict):
        for key, value in params.items():
            if key in PROP_KEYS and isinstance(value, str) and len(value) <= 1000 and value.isprintable():
                out[key] = value
    return out


class Compositor:
    backend = "base"
    simulated = False

    def __init__(self, publish, resolver, spawn_internal, workspace_count):
        self._publish = publish
        self.resolver = resolver
        self._spawn = spawn_internal
        self._workspace_count = workspace_count
        self._lock = threading.Lock()
        self._state: dict | None = None
        self.panel: str | None = None

    # --- estado ----------------------------------------------------------------
    def snapshot(self) -> dict:
        raise NotImplementedError

    def state(self) -> dict:
        if self._state is None:
            return self.refresh()
        return self._state

    def refresh(self) -> dict:
        new = self.snapshot()
        with self._lock:
            changed = new != self._state
            self._state = new
        if changed:
            self._publish("wm.state", new)
        return new

    def window(self, wid: str) -> dict | None:
        for w in self.state()["windows"]:
            if w["id"] == wid:
                return w
        return None

    def _target(self, body) -> str:
        wid = body.get("id")
        if wid in (None, ""):
            wid = self.state().get("focused")
            if not wid:
                raise WMError(409, "no_window", "No hay ninguna ventana enfocada")
        wid = norm_address(wid)
        if not self.window(wid):
            raise WMError(404, "unknown_window", "Esa ventana ya no existe")
        return wid

    # --- órdenes del shell -------------------------------------------------------
    def action(self, body: dict) -> dict:
        if not isinstance(body, dict):
            raise WMError(400, "bad_action", "Orden no válida")
        name = body.get("action")
        maxws = max(9, self._workspace_count())
        if name == "workspace":
            self.focus_workspace(workspace_number(body.get("ws"), maxws))
        elif name == "move":
            self.move_window(self._target(body), workspace_number(body.get("ws"), maxws))
        elif name == "focus":
            self.focus_window(self._target(body))
        elif name == "close":
            self.close_window(self._target(body))
        elif name == "float":
            self.toggle_floating(self._target(body))
        elif name == "maximize":
            self.toggle_maximize(self._target(body))
        elif name == "minimize":
            self.minimize(self._target(body))
        elif name == "restore":
            wid = self._target(body)
            self.restore(wid, self.state()["active"])
        elif name in ("cycle", "swap"):
            direction = body.get("dir", 1)
            if not isinstance(direction, int) or isinstance(direction, bool):
                raise WMError(400, "bad_direction", "Dirección no válida")
            (self.cycle if name == "cycle" else self.swap)(1 if direction >= 0 else -1)
        elif name == "promote":
            self.promote()
        elif name == "layout":
            layout = body.get("name")
            if body.get("next"):
                order = list(OSCAR_TO_COMPOSITOR.values())
                current = self.state().get("layout")
                layout = order[(order.index(current) + 1) % len(order)] if current in order else order[0]
            elif layout in OSCAR_TO_COMPOSITOR:
                layout = OSCAR_TO_COMPOSITOR[layout]
            if layout not in OSCAR_TO_COMPOSITOR.values():
                raise WMError(400, "bad_layout", "Distribución desconocida")
            self.set_layout(layout)
        elif name == "ratio":
            delta = body.get("delta")
            if isinstance(delta, bool) or not isinstance(delta, (int, float)) or not -0.3 <= delta <= 0.3:
                raise WMError(400, "bad_ratio", "Proporción no válida")
            self.adjust_ratio(round(float(delta), 2))
        else:
            raise WMError(400, "bad_action", "Orden desconocida")
        return self.refresh()

    def open_internal(self, app_id: str, params=None) -> dict:
        if app_id not in INTERNAL_IDS:
            raise WMError(404, "unknown_app", "Esa app de Oscar no existe")
        params = clean_params(params)
        if app_id in SINGLE_INSTANCE:
            for w in self.state()["windows"]:
                if w["app"]["id"] == app_id:
                    if w["minimized"]:
                        self.restore(w["id"], self.state()["active"])
                    else:
                        self.focus_window(w["id"])
                    if params:
                        self._publish("app.props", {"app": app_id, "props": params})
                    return self.refresh()
        self.spawn_internal(app_id, params)
        return self.refresh()

    def spawn_internal(self, app_id: str, params: dict) -> None:
        self._spawn(app_id, urllib.parse.urlencode(params))

    def launch_native(self, app: dict) -> bool:
        """Devuelve True si el compositor se encarga (solo el simulado)."""
        return False

    def stop(self) -> None:
        pass

    def exit_session(self) -> None:
        """Cierra la sesión del compositor (el simulado no hace nada)."""

    # --- a implementar por cada compositor -------------------------------------------
    def focus_workspace(self, n): raise NotImplementedError
    def move_window(self, wid, n): raise NotImplementedError
    def focus_window(self, wid): raise NotImplementedError
    def close_window(self, wid): raise NotImplementedError
    def toggle_floating(self, wid): raise NotImplementedError
    def toggle_maximize(self, wid): raise NotImplementedError
    def minimize(self, wid): raise NotImplementedError
    def restore(self, wid, ws): raise NotImplementedError
    def cycle(self, direction): raise NotImplementedError
    def swap(self, direction): raise NotImplementedError
    def promote(self): raise NotImplementedError
    def set_layout(self, layout): raise NotImplementedError
    def adjust_ratio(self, delta): raise NotImplementedError


def internal_name(app_id: str) -> str:
    return INTERNAL_NAMES.get(app_id, app_id)
