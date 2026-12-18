"""Compositor Hyprland mediante su IPC (sockets UNIX documentados en wiki.hypr.land/ipc).

* ``.socket.sock``: peticiones («j/clients», «dispatch …»). Se abre, se escribe,
  se lee la respuesta y se cierra (una conexión abierta puede bloquear Hyprland).
* ``.socket2.sock``: eventos «EVENTO>>DATOS\\n»; ante cualquier evento relevante se
  vuelve a leer el estado completo (más robusto que seguir cada cambio).

Hyprland ≥ 0.55 configura y despacha órdenes con Lua («dispatch hl.dsp.focus({…})»);
las versiones anteriores usan la sintaxis clásica («dispatch workspace 2»). Se elige
el dialecto por la versión y, si una orden no devuelve «ok», se prueba el otro.

Todos los argumentos que llegan a Hyprland son números de espacio validados,
direcciones hexadecimales o constantes: nunca texto libre del usuario.

NOTA: escrito y probado contra un IPC simulado; pendiente de verificar con Hyprland real.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from pathlib import Path

from .base import Compositor
from .state import MINIMIZED_WORKSPACE, WMError, build_state, norm_address

RELEVANT_EVENTS = {
    "workspace", "workspacev2", "focusedmon", "focusedmonv2", "activewindow", "activewindowv2",
    "openwindow", "closewindow", "movewindow", "movewindowv2", "windowtitle", "windowtitlev2",
    "changefloatingmode", "fullscreen", "createworkspace", "createworkspacev2", "destroyworkspace",
    "destroyworkspacev2", "minimized", "configreloaded", "moveworkspace", "moveworkspacev2", "activespecial",
}


def socket_dir(env=os.environ) -> Path | None:
    sig = env.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig or "/" in sig:
        return None
    candidates = []
    if env.get("XDG_RUNTIME_DIR"):
        candidates.append(Path(env["XDG_RUNTIME_DIR"]) / "hypr" / sig)   # Hyprland ≥ 0.40
    candidates.append(Path("/tmp/hypr") / sig)                            # versiones anteriores
    for c in candidates:
        if (c / ".socket.sock").exists():
            return c
    return None


class UnixTransport:
    def __init__(self, directory: Path):
        self.request_path = str(directory / ".socket.sock")
        self.events_path = str(directory / ".socket2.sock")

    def request(self, payload: str, timeout: float = 2.0) -> str:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(self.request_path)
            s.sendall(payload.encode("utf-8"))
            chunks = []
            while True:
                data = s.recv(65536)
                if not data:
                    break
                chunks.append(data)
        finally:
            s.close()
        return b"".join(chunks).decode("utf-8", errors="replace")

    def events(self):
        """Generador de líneas del socket de eventos (bloqueante)."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(self.events_path)
        buf = b""
        try:
            while True:
                data = s.recv(4096)
                if not data:
                    return
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    yield line.decode("utf-8", errors="replace")
        finally:
            s.close()


class ClassicDialect:
    """Sintaxis de Hyprland < 0.55 (hyprlang)."""
    name = "classic"

    def focus_workspace(self, n): return [f"dispatch workspace {n}"]
    def move_window(self, a, n): return [f"dispatch movetoworkspacesilent {n},address:0x{a}"]
    def focus_window(self, a): return [f"dispatch focuswindow address:0x{a}"]
    def close_window(self, a): return [f"dispatch closewindow address:0x{a}"]
    def toggle_floating(self, a): return [f"dispatch togglefloating address:0x{a}"]
    def toggle_maximize(self, a): return [f"dispatch focuswindow address:0x{a}", "dispatch fullscreen 1"]
    def minimize(self, a): return [f"dispatch movetoworkspacesilent {MINIMIZED_WORKSPACE},address:0x{a}"]
    def restore(self, a, n): return [f"dispatch movetoworkspace {n},address:0x{a}"]
    def cycle(self, d): return ["dispatch cyclenext" if d > 0 else "dispatch cyclenext prev"]
    def swap(self, d): return ["dispatch swapnext" if d > 0 else "dispatch swapnext prev"]
    def promote(self): return ["dispatch layoutmsg swapwithmaster master"]
    def set_layout(self, layout): return [f"keyword general:layout {layout}"]
    def exit_session(self): return ["dispatch exit"]

    def adjust_ratio(self, delta, layout):
        if layout == "dwindle":
            return [f"dispatch splitratio {delta:+.2f}"]
        return [f"dispatch layoutmsg mfact {delta:+.2f}"]

    def layout_query(self): return "j/getoption general:layout"

    def set_monitor(self, name, cfg):
        if not cfg["enabled"]:
            return [f"keyword monitor {name},disable"]
        x, y = cfg["position"]
        return [f"keyword monitor {name},{cfg['mode']},{x}x{y},{cfg['scale']:g},transform,{cfg['transform']}"]

    def set_option(self, key, value):
        from ..inputs import KEYS, classic_value
        return [f"keyword {KEYS[key][0]} {classic_value(value)}"]


class LuaDialect:
    """Sintaxis de Hyprland ≥ 0.55: los despachadores son expresiones Lua (hl.dsp.*)."""
    name = "lua"

    def focus_workspace(self, n): return [f'dispatch hl.dsp.focus({{ workspace = "{n}" }})']
    def move_window(self, a, n): return [f'dispatch hl.dsp.window.move({{ window = "address:0x{a}", workspace = "{n}", follow = false }})']
    def focus_window(self, a): return [f'dispatch hl.dsp.focus({{ window = "address:0x{a}" }})']
    def close_window(self, a): return [f'dispatch hl.dsp.window.close({{ window = "address:0x{a}" }})']
    def toggle_floating(self, a): return [f'dispatch hl.dsp.window.float({{ window = "address:0x{a}", action = "toggle" }})']
    def toggle_maximize(self, a): return [f'dispatch hl.dsp.window.fullscreen({{ window = "address:0x{a}", mode = "maximized", action = "toggle" }})']
    def minimize(self, a): return [f'dispatch hl.dsp.window.move({{ window = "address:0x{a}", workspace = "{MINIMIZED_WORKSPACE}", follow = false }})']
    def restore(self, a, n): return [f'dispatch hl.dsp.window.move({{ window = "address:0x{a}", workspace = "{n}", follow = true }})']
    def cycle(self, d): return [f'dispatch hl.dsp.window.cycle_next({{ next = {"true" if d > 0 else "false"} }})']
    def swap(self, d): return [f'dispatch hl.dsp.window.swap({{ {"next" if d > 0 else "prev"} = true }})']
    def promote(self): return ['dispatch hl.dsp.layout("swapwithmaster master")']
    def set_layout(self, layout): return [f'eval hl.config({{ ["general.layout"] = "{layout}" }})']
    def exit_session(self): return ["dispatch hl.dsp.exit()"]

    def adjust_ratio(self, delta, layout):
        return [f'dispatch hl.dsp.layout("mfact {delta:+.2f}")']

    def layout_query(self): return "j/getoption general.layout"

    def set_monitor(self, name, cfg):
        if not cfg["enabled"]:
            return [f'eval hl.monitor({{ output = "{name}", disabled = true }})']
        x, y = cfg["position"]
        return [f'eval hl.monitor({{ output = "{name}", mode = "{cfg["mode"]}", position = "{x}x{y}", '
                f'scale = {cfg["scale"]:g}, transform = {cfg["transform"]} }})']

    def set_option(self, key, value):
        from ..inputs import KEYS, lua_value
        return [f'eval hl.config({{ ["{KEYS[key][1]}"] = {lua_value(value)} }})']


def parse_version(text: str):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


class HyprlandCompositor(Compositor):
    backend = "hyprland"

    def __init__(self, publish, resolver, spawn_internal, workspace_count, transport, dialect: str | None = None,
                 listen: bool = True):
        super().__init__(publish, resolver, spawn_internal, workspace_count)
        self.t = transport
        self.version = None
        forced = dialect or os.environ.get("OSCAR_HYPR_DIALECT")
        self._forced = forced in ("classic", "lua")
        if self._forced:
            self.dialect = LuaDialect() if forced == "lua" else ClassicDialect()
        else:
            self.dialect = self._detect_dialect()
        self._origins: dict[str, int] = {}   # ventana minimizada -> espacio original
        self._stop = threading.Event()
        self._timer: threading.Timer | None = None
        if listen:
            threading.Thread(target=self._listen, name="oscard-hyprland-events", daemon=True).start()

    # --- IPC ---------------------------------------------------------------------
    def _query(self, what: str):
        raw = self.t.request(what)
        try:
            return json.loads(raw) if raw.strip() else None
        except ValueError:
            return None

    def _detect_dialect(self):
        info = self._query("j/version") or {}
        self.version = parse_version(str(info.get("tag") or info.get("version") or ""))
        return LuaDialect() if self.version and self.version >= (0, 55) else ClassicDialect()

    def _run(self, op: str, *args):
        """Ejecuta una operación; si Hyprland no la acepta, prueba el otro dialecto."""
        first = self.dialect
        dialects = [first] if self._forced else [first, ClassicDialect() if first.name == "lua" else LuaDialect()]
        last = ""
        for d in dialects:
            requests = getattr(d, op)(*args)
            replies = [self.t.request(r) for r in requests]
            if all(r.strip() == "ok" for r in replies):
                if d is not first:
                    self.dialect = d  # se recuerda el dialecto que funciona
                return
            last = next((r for r in replies if r.strip() != "ok"), "")
        raise WMError(502, "compositor_error", f"Hyprland rechazó la orden: {last.strip()[:200] or 'sin respuesta'}")

    # --- estado ------------------------------------------------------------------
    def _layout(self) -> str:
        info = self._query(self.dialect.layout_query())
        if not isinstance(info, dict) or not info.get("str"):
            alt = ClassicDialect() if self.dialect.name == "lua" else LuaDialect()
            info = self._query(alt.layout_query())
        value = (info or {}).get("str") if isinstance(info, dict) else None
        return value if value in ("master", "dwindle", "scrolling", "monocle") else "dwindle"

    def snapshot(self) -> dict:
        clients = self._query("j/clients") or []
        active_ws = self._query("j/activeworkspace") or {}
        active_win = self._query("j/activewindow") or {}
        active = active_ws.get("id") if isinstance(active_ws.get("id"), int) and active_ws.get("id") > 0 else 1
        windows = []
        for c in clients if isinstance(clients, list) else []:
            if not isinstance(c, dict) or c.get("mapped") is False:
                continue
            try:
                wid = norm_address(c.get("address"))
            except WMError:
                continue
            ws = c.get("workspace") or {}
            ws_id, ws_name = ws.get("id", active), str(ws.get("name", ""))
            minimized = ws_name.startswith("special:") or (isinstance(ws_id, int) and ws_id < 0)
            fs = c.get("fullscreen")
            if isinstance(fs, bool):  # versiones antiguas: bool + fullscreenMode
                maximized = fs and c.get("fullscreenMode") == 1
                fullscreen = fs and c.get("fullscreenMode", 0) == 0
            else:
                maximized, fullscreen = fs == 1, fs == 2
            cls = c.get("class") or c.get("initialClass") or ""
            title = c.get("title") or c.get("initialTitle") or ""
            windows.append({
                "id": wid, "class": cls, "title": title,
                "ws": self._origins.get(wid, active) if minimized else ws_id,
                "floating": bool(c.get("floating")), "maximized": bool(maximized), "fullscreen": bool(fullscreen),
                "minimized": minimized, "focus_rank": c.get("focusHistoryID", 99),
                "app": self.resolver.resolve(cls, title),
            })
        focused = None
        if isinstance(active_win, dict) and active_win.get("address"):
            try:
                focused = norm_address(active_win["address"])
            except WMError:
                focused = None
        return build_state(self.backend, self._layout(), active, focused, windows, self._workspace_count())

    def _listen(self) -> None:
        delay = 0.5
        while not self._stop.is_set():
            try:
                for line in self.t.events():
                    delay = 0.5
                    if self._stop.is_set():
                        return
                    event = line.split(">>", 1)[0]
                    if event in RELEVANT_EVENTS:
                        self._schedule_refresh()
                    elif event == "activelayout":   # cambió la distribución de teclado (Alt+Mayús…)
                        self._publish("input.layout", {"name": line.split(">>", 1)[1].rsplit(",", 1)[-1][:60]})
            except OSError:
                pass
            if self._stop.wait(delay):
                return
            delay = min(delay * 2, 8)

    def _schedule_refresh(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(0.06, self._safe_refresh)
            self._timer.daemon = True
            self._timer.start()

    def _safe_refresh(self) -> None:
        try:
            self.refresh()
        except (OSError, WMError):
            pass

    def stop(self) -> None:
        self._stop.set()

    # --- órdenes -----------------------------------------------------------------
    def focus_workspace(self, n): self._run("focus_workspace", n)
    def move_window(self, wid, n): self._run("move_window", wid, n)
    def focus_window(self, wid): self._run("focus_window", wid)
    def close_window(self, wid): self._run("close_window", wid)
    def toggle_floating(self, wid): self._run("toggle_floating", wid)
    def toggle_maximize(self, wid): self._run("toggle_maximize", wid)

    def minimize(self, wid):
        w = self.window(wid)
        if w and not w["minimized"]:
            self._origins[wid] = w["ws"]
        self._run("minimize", wid)

    def restore(self, wid, ws):
        self._run("restore", wid, self._origins.pop(wid, ws))

    # --- pantallas y entrada (Ajustes) ----------------------------------------------
    def monitors(self) -> list[dict]:
        raw = self._query("j/monitors all") or []
        out = []
        for m in raw if isinstance(raw, list) else []:
            if not isinstance(m, dict) or not isinstance(m.get("name"), str):
                continue
            modes = [x for x in m.get("availableModes") or [] if isinstance(x, str)][:60]
            try:
                out.append({
                    "name": m["name"], "description": str(m.get("description") or "")[:120],
                    "make": str(m.get("make") or "")[:60], "model": str(m.get("model") or "")[:60],
                    "width": int(m.get("width") or 0), "height": int(m.get("height") or 0),
                    "refresh": round(float(m.get("refreshRate") or 60.0), 2),
                    "x": int(m.get("x") or 0), "y": int(m.get("y") or 0),
                    "scale": round(float(m.get("scale") or 1.0), 2), "transform": int(m.get("transform") or 0),
                    "enabled": not m.get("disabled", False), "focused": bool(m.get("focused")),
                    "physical_width": int(m.get("physicalWidth") or 0), "modes": modes,
                })
            except (TypeError, ValueError):
                continue
        return out

    def set_monitor(self, name, cfg):
        self._run("set_monitor", name, cfg)

    def set_input(self, options: dict):
        for key, value in options.items():
            self._run("set_option", key, value)

    def switch_kb_layout(self):
        reply = self.t.request("switchxkblayout all next")
        if reply.strip() != "ok":
            raise WMError(502, "compositor_error", f"Hyprland no cambió la distribución: {reply.strip()[:120]}")

    def kb_layout_active(self):
        devices = self._query("j/devices") or {}
        for kb in devices.get("keyboards", []) if isinstance(devices, dict) else []:
            if isinstance(kb, dict) and kb.get("main"):
                return {"name": kb.get("active_keymap"), "index": kb.get("active_layout_index")}
        return None

    def active_geometry(self):
        """(x, y, ancho, alto) de la ventana activa, para capturarla."""
        win = self._query("j/activewindow")
        if not isinstance(win, dict):
            return None
        at, size = win.get("at"), win.get("size")
        if (isinstance(at, list) and isinstance(size, list) and len(at) == 2 and len(size) == 2
                and all(isinstance(v, int) and not isinstance(v, bool) for v in at + size) and size[0] > 0 and size[1] > 0):
            return at[0], at[1], size[0], size[1]
        return None

    def cycle(self, direction): self._run("cycle", direction)
    def swap(self, direction): self._run("swap", direction)
    def promote(self): self._run("promote")
    def set_layout(self, layout): self._run("set_layout", layout)
    def exit_session(self): self._run("exit_session")
    def adjust_ratio(self, delta): self._run("adjust_ratio", delta, self.state().get("layout"))


def wait_for_socket(timeout: float = 0.0) -> Path | None:
    deadline = time.monotonic() + timeout
    while True:
        d = socket_dir()
        if d or time.monotonic() >= deadline:
            return d
        time.sleep(0.2)
