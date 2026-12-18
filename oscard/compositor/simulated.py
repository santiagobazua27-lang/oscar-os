"""Compositor SIMULADO para desarrollar y probar las superficies del shell sin Hyprland.

Mantiene en memoria ventanas y espacios de trabajo con el mismo comportamiento
básico que el compositor real (foco, mosaico, flotantes, minimizar, distribución).
El estado lleva ``backend: "simulated"`` y el shell lo indica en pantalla.
"""

from __future__ import annotations

import threading

from .base import Compositor
from .state import INTERNAL_IDS, INTERNAL_NAMES, build_state


class SimulatedCompositor(Compositor):
    backend = "simulated"
    simulated = True

    def __init__(self, publish, resolver, spawn_internal, workspace_count):
        super().__init__(publish, resolver, spawn_internal, workspace_count)
        self._mut = threading.RLock()
        self._windows: list[dict] = []   # orden = orden del mosaico
        self._history: list[str] = []    # foco, el más reciente primero
        self._active = 1
        self._layout = "master"
        self._ratio = 0.55
        self._seq = 0x55A0E000

    # --- estado ------------------------------------------------------------------
    def snapshot(self) -> dict:
        with self._mut:
            focused = self._focused()
            windows = [{
                "id": w["id"], "class": w["class"], "title": w["title"], "ws": w["ws"],
                "floating": w["floating"], "maximized": w["maximized"], "fullscreen": False,
                "minimized": w["minimized"],
                "focus_rank": self._history.index(w["id"]) if w["id"] in self._history else 99,
                "app": self.resolver.resolve(w["class"], w["title"]),
            } for w in self._windows]
            state = build_state(self.backend, self._layout, self._active, focused, windows, self._workspace_count())
            state["ratio"] = self._ratio
            return state

    def _focused(self):
        for wid in self._history:
            w = self._get(wid)
            if w and w["ws"] == self._active and not w["minimized"]:
                return wid
        return None

    def _get(self, wid):
        return next((w for w in self._windows if w["id"] == wid), None)

    def _touch(self, wid):
        self._history = [wid] + [x for x in self._history if x != wid]

    def _add(self, cls: str, title: str) -> str:
        with self._mut:
            self._seq += 0x40
            wid = f"{self._seq:x}"
            self._windows.append({"id": wid, "class": cls, "title": title, "ws": self._active,
                                  "floating": cls == "org.oscaros.About", "maximized": False, "minimized": False})
            self._touch(wid)
            return wid

    # --- abrir apps ------------------------------------------------------------------
    def spawn_internal(self, app_id: str, params: dict) -> None:
        self._add(INTERNAL_IDS[app_id], INTERNAL_NAMES[app_id])

    def launch_native(self, app: dict) -> bool:
        stem = app["id"][:-8] if app["id"].endswith(".desktop") else app["id"]
        self._add(app.get("wmclass") or stem, app.get("name") or stem)
        self.refresh()
        return True

    # --- órdenes -------------------------------------------------------------------------
    def focus_workspace(self, n):
        with self._mut:
            self._active = n

    def move_window(self, wid, n):
        with self._mut:
            self._get(wid)["ws"] = n

    def focus_window(self, wid):
        with self._mut:
            w = self._get(wid)
            self._active = w["ws"]
            self._touch(wid)

    def close_window(self, wid):
        with self._mut:
            self._windows = [w for w in self._windows if w["id"] != wid]
            self._history = [x for x in self._history if x != wid]

    def toggle_floating(self, wid):
        with self._mut:
            w = self._get(wid)
            w["floating"] = not w["floating"]
            w["maximized"] = False

    def toggle_maximize(self, wid):
        with self._mut:
            w = self._get(wid)
            w["maximized"] = not w["maximized"]
            self._touch(wid)

    def minimize(self, wid):
        with self._mut:
            self._get(wid)["minimized"] = True

    def restore(self, wid, ws):
        with self._mut:
            w = self._get(wid)
            w["minimized"] = False
            self._active = w["ws"]
            self._touch(wid)

    def _visible(self):
        return [w for w in self._windows if w["ws"] == self._active and not w["minimized"]]

    def cycle(self, direction):
        with self._mut:
            vis = self._visible()
            if not vis:
                return
            ids = [w["id"] for w in vis]
            cur = self._focused()
            i = ids.index(cur) if cur in ids else -1
            self._touch(ids[(i + direction) % len(ids)])

    def swap(self, direction):
        with self._mut:
            tiled = [w for w in self._visible() if not w["floating"]]
            cur = self._focused()
            ids = [w["id"] for w in tiled]
            if cur not in ids or len(ids) < 2:
                return
            a = self._windows.index(self._get(cur))
            b = self._windows.index(self._get(ids[(ids.index(cur) + direction) % len(ids)]))
            self._windows[a], self._windows[b] = self._windows[b], self._windows[a]

    def promote(self):
        with self._mut:
            cur = self._focused()
            w = self._get(cur) if cur else None
            if not w or w["floating"]:
                return
            self._windows.remove(w)
            first = next((i for i, x in enumerate(self._windows) if x["ws"] == w["ws"]), len(self._windows))
            self._windows.insert(first, w)

    def set_layout(self, layout):
        with self._mut:
            self._layout = layout

    def adjust_ratio(self, delta):
        with self._mut:
            self._ratio = round(min(0.8, max(0.2, self._ratio + delta)), 2)
