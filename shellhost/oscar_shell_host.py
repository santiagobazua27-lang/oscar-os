#!/usr/bin/env python3
"""Anfitrión de Oscar Shell para compositores Wayland con wlr-layer-shell (fase 2, Hyprland).

Modos:
  --surfaces            crea las superficies del escritorio (capas de wlr-layer-shell):
                          oscar-wallpaper (fondo), oscar-topbar (barra superior) y
                          oscar-dock (dock) en cada pantalla, y una oscar-overlay (paneles,
                          barra de comandos, Alt+Tab y avisos). Si se conecta o desconecta
                          una pantalla, sus superficies se crean o se quitan.
  --app ID [--query Q]  abre una app de Oscar como ventana normal con app_id org.oscaros.<App>;
                        el compositor la coloca en mosaico junto a las apps nativas.

Cada superficie es una vista WebKitGTK transparente que carga una página del shell
servida por oscard (/?surface=topbar, /?app=files…). La página informa al anfitrión con
window.webkit.messageHandlers.oscar.postMessage(JSON):
  {"type": "input", "rects": [[x, y, w, h], …]}   zonas que reciben el puntero (el resto deja pasar los clics)
  {"type": "keyboard", "mode": "none" | "on_demand" | "exclusive", "watch": "alt"?}
                                                  con «watch: alt» (selector Alt+Tab) el anfitrión avisa a la
                                                  página con el evento «oscar:alt-up» cuando se suelta Alt,
                                                  también si se soltó antes de que la superficie tuviera el foco
  {"type": "exclusive", "value": N}               zona reservada para la barra o el dock (píxeles)
  {"type": "close"}                                cerrar la ventana (modo --app)

Requisitos: Python 3, PyGObject con cairo, GTK 3, gtk-layer-shell (GtkLayerShell 0.1) y WebKitGTK (WebKit2 4.1 o 4.0).
  Debian/Ubuntu: python3-gi python3-gi-cairo gir1.2-gtklayershell-0.1 gir1.2-webkit2-4.1
  Fedora:        python3-gobject gtk-layer-shell webkit2gtk4.1
  Arch:          python-gobject gtk-layer-shell webkit2gtk-4.1

NOTA: no se ha podido ejecutar en un Linux real todavía (escrito en Windows); ver docs/FASE-2-HYPRLAND.md.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import urllib.parse
from pathlib import Path

APP_IDS = {"files": "org.oscaros.Files", "terminal": "org.oscaros.Terminal", "store": "org.oscaros.Store",
           "settings": "org.oscaros.Settings", "about": "org.oscaros.About", "welcome": "org.oscaros.Welcome"}
APP_SIZES = {"files": (960, 620), "terminal": (820, 500), "store": (1100, 720), "settings": (920, 640),
             "about": (560, 520), "welcome": (760, 560)}
TOPBAR_HEIGHT = 46     # 6 de margen + 34 de barra + 6
DOCK_SURFACE_HEIGHT = 300  # deja sitio a menús contextuales y descripciones sobre el dock


def load_gi():
    import gi  # type: ignore
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    for version in ("4.1", "4.0"):
        try:
            gi.require_version("WebKit2", version)
            break
        except ValueError:
            continue
    from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # type: ignore
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell  # type: ignore
    except (ValueError, ImportError):
        GtkLayerShell = None
    try:
        import cairo  # type: ignore  # pycairo: regiones de entrada
        gi.require_foreign("cairo")
    except (ImportError, Exception):
        cairo = None
    return Gdk, Gio, GLib, Gtk, WebKit2, GtkLayerShell, cairo


def read_access():
    path = os.environ.get("OSCAR_URL_FILE") or os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "oscar-os", "url")
    url = Path(path).read_text(encoding="utf-8").strip()
    parts = urllib.parse.urlsplit(url)
    token = urllib.parse.parse_qs(parts.query).get("token", [""])[0]
    if parts.hostname != "127.0.0.1" or not token:
        raise SystemExit(f"oscar-shell-host: URL de acceso no válida en {path}")
    return f"http://127.0.0.1:{parts.port}", token


def login_url(base: str, token: str, target: str) -> str:
    # El token viaja en la URL de la vista (no en la línea de órdenes); oscard lo cambia por una cookie.
    return f"{base}/?" + urllib.parse.urlencode({"token": token, "next": target})


def parse_message(raw: str) -> dict | None:
    """Valida los mensajes de la página antes de tocar GTK."""
    try:
        msg = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(msg, dict):
        return None
    kind = msg.get("type")
    if kind == "input":
        rects = msg.get("rects")
        if not isinstance(rects, list) or len(rects) > 32:
            return None
        clean = []
        for r in rects:
            if (isinstance(r, list) and len(r) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r)
                    and r[2] >= 0 and r[3] >= 0):
                clean.append([int(round(v)) for v in r])
        return {"type": "input", "rects": clean}
    if kind == "keyboard" and msg.get("mode") in ("none", "on_demand", "exclusive"):
        return {"type": "keyboard", "mode": msg["mode"], "watch": msg.get("watch") == "alt"}
    if kind == "exclusive" and isinstance(msg.get("value"), int) and 0 <= msg["value"] <= 600:
        return {"type": "exclusive", "value": msg["value"]}
    if kind == "close":
        return {"type": "close"}
    return None


class WebSurface:
    """Ventana GTK con una vista WebKit transparente (superficie de capa o ventana de app)."""

    def __init__(self, mods, window, target: str, on_message=None):
        Gdk, Gio, GLib, Gtk, WebKit2, LS, cairo = mods
        self.mods, self.win, self.on_message = mods, window, on_message
        visual = window.get_screen().get_rgba_visual()
        if visual is not None:
            window.set_visual(visual)
        window.set_app_paintable(True)
        manager = WebKit2.UserContentManager()
        manager.register_script_message_handler("oscar")
        manager.connect("script-message-received::oscar", self._message)
        self.view = WebKit2.WebView.new_with_user_content_manager(manager)
        self.view.set_background_color(Gdk.RGBA(0, 0, 0, 0))
        settings = self.view.get_settings()
        settings.set_property("enable-developer-extras", bool(os.environ.get("OSCAR_DEBUG")))
        settings.set_property("javascript-can-access-clipboard", True)
        self.view.connect("web-process-terminated", lambda *_: GLib.timeout_add_seconds(1, self._reload))
        window.add(self.view)
        self.view.load_uri(target)

    def _reload(self):
        self.view.reload()
        return False

    def dispatch(self, event: str) -> None:
        """Lanza un evento en la página (solo nombres fijos de Oscar, nunca texto recibido)."""
        script = f"window.dispatchEvent(new Event('{event}'))"
        if hasattr(self.view, "evaluate_javascript"):          # WebKitGTK ≥ 2.40
            self.view.evaluate_javascript(script, -1, None, None, None, None, None)
        else:
            self.view.run_javascript(script, None, None, None)

    def _message(self, _manager, result):
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        msg = parse_message(value.to_string())
        if msg and self.on_message:
            self.on_message(msg)


class LayerSurface:
    def __init__(self, mods, name: str, target: str, layer, anchors: set, exclusive: int, height: int | None = None,
                 monitor=None):
        Gdk, Gio, GLib, Gtk, WebKit2, LS, cairo = mods
        self.mods, self.name = mods, name
        self.win = Gtk.Window(title=f"Oscar {name}")
        LS.init_for_window(self.win)
        LS.set_namespace(self.win, f"oscar-{name}")
        if monitor is not None:
            LS.set_monitor(self.win, monitor)
        LS.set_layer(self.win, layer)
        for edge in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
            LS.set_anchor(self.win, edge, edge in anchors)
        LS.set_exclusive_zone(self.win, exclusive)
        if height:
            self.win.set_size_request(-1, height)
        self.watch_alt = False
        self.set_keyboard("none")
        self.surface = WebSurface(mods, self.win, target, self.handle)
        self.win.connect("key-release-event", self._key_release)
        self.win.show_all()

    # --- Alt+Tab: saber cuándo se suelta Alt ------------------------------------------
    def _key_release(self, _win, event):
        Gdk = self.mods[0]
        if self.watch_alt and event.keyval in (Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R):
            self.watch_alt = False
            self.surface.dispatch("oscar:alt-up")
        return False   # la página también recibe la tecla

    def _check_alt(self):
        """Si Alt ya no está pulsada al recibir el foco (Alt+Tab muy rápido), se avisa igual."""
        Gdk = self.mods[0]
        if not self.watch_alt:
            return False
        keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
        if not keymap.get_modifier_state() & Gdk.ModifierType.MOD1_MASK:
            self.watch_alt = False
            self.surface.dispatch("oscar:alt-up")
        return False

    def set_keyboard(self, mode: str, watch_alt: bool = False):
        LS, GLib = self.mods[5], self.mods[2]
        self.watch_alt = watch_alt and mode == "exclusive"
        if hasattr(LS, "set_keyboard_mode"):  # gtk-layer-shell ≥ 0.6
            LS.set_keyboard_mode(self.win, {"none": LS.KeyboardMode.NONE, "on_demand": LS.KeyboardMode.ON_DEMAND,
                                            "exclusive": LS.KeyboardMode.EXCLUSIVE}[mode])
        else:
            LS.set_keyboard_interactivity(self.win, mode != "none")
        if mode == "exclusive" and getattr(self, "surface", None):
            self.surface.view.grab_focus()
            if self.watch_alt:
                GLib.timeout_add(120, self._check_alt)

    def set_input(self, rects):
        cairo = self.mods[6]
        gdk_window = self.win.get_window()
        if cairo is None or gdk_window is None:
            return
        region = cairo.Region([cairo.RectangleInt(x, y, w, h) for x, y, w, h in rects]) if rects else cairo.Region()
        gdk_window.input_shape_combine_region(region, 0, 0)

    def handle(self, msg: dict):
        if msg["type"] == "input":
            self.set_input(msg["rects"])
        elif msg["type"] == "keyboard":
            self.set_keyboard(msg["mode"], msg.get("watch", False))
        elif msg["type"] == "exclusive":
            self.mods[5].set_exclusive_zone(self.win, msg["value"])


def run_surfaces(mods, base: str, token: str) -> int:
    Gdk, Gio, GLib, Gtk, WebKit2, LS, cairo = mods
    if LS is None or (hasattr(LS, "is_supported") and not LS.is_supported()):
        print("oscar-shell-host: el compositor no ofrece wlr-layer-shell (o falta gtk-layer-shell)", file=sys.stderr)
        return 1
    if cairo is None:
        print("oscar-shell-host: aviso: sin pycairo no se pueden ajustar las zonas de clic", file=sys.stderr)
    E, L = LS.Edge, LS.Layer
    all_edges = {E.TOP, E.BOTTOM, E.LEFT, E.RIGHT}
    page = lambda surface: login_url(base, token, f"/?surface={surface}")
    display = Gdk.Display.get_default()
    per_monitor: dict = {}   # GdkMonitor -> [fondo, barra, dock]

    def add_monitor(monitor):
        """Fondo, barra superior y dock en cada pantalla."""
        if monitor in per_monitor:
            return
        dock = LayerSurface(mods, "dock", page("dock"), L.TOP, {E.BOTTOM, E.LEFT, E.RIGHT}, 0, DOCK_SURFACE_HEIGHT, monitor)
        dock.set_input([])  # hasta que la página informe de sus zonas, no captura clics
        per_monitor[monitor] = [
            LayerSurface(mods, "wallpaper", page("wallpaper"), L.BACKGROUND, all_edges, -1, None, monitor),
            LayerSurface(mods, "topbar", page("topbar"), L.TOP, {E.TOP, E.LEFT, E.RIGHT}, TOPBAR_HEIGHT, TOPBAR_HEIGHT,
                         monitor),
            dock,
        ]

    def remove_monitor(_display, monitor):
        for surface in per_monitor.pop(monitor, []):
            surface.win.destroy()

    for i in range(display.get_n_monitors()):
        add_monitor(display.get_monitor(i))
    display.connect("monitor-added", lambda _d, m: add_monitor(m))
    display.connect("monitor-removed", remove_monitor)
    # Paneles, barra de comandos, Alt+Tab y avisos: una sola superposición, en la pantalla activa.
    overlay = LayerSurface(mods, "overlay", page("overlay"), L.OVERLAY, all_edges, -1)
    overlay.set_input([])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
    Gtk.main()
    return 0


def run_app(mods, base: str, token: str, app: str, query: str) -> int:
    Gdk, Gio, GLib, Gtk, WebKit2, LS, cairo = mods
    params = urllib.parse.parse_qs(query or "")
    target = "/?" + urllib.parse.urlencode([("app", app)] + [(k, v[0]) for k, v in params.items()
                                                             if k in ("view", "query", "section", "path", "select")])
    application = Gtk.Application(application_id=APP_IDS[app], flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate(gapp):
        win = Gtk.ApplicationWindow(application=gapp, title="Oscar OS")
        win.set_default_size(*APP_SIZES[app])
        win.set_decorated(False)  # bordes y esquinas los dibuja el compositor
        surface = WebSurface(mods, win, login_url(base, token, target),
                             lambda msg: win.close() if msg["type"] == "close" else None)
        surface.view.connect("notify::title", lambda view, _p: win.set_title(view.get_title() or "Oscar OS"))
        win.show_all()

    application.connect("activate", activate)
    return application.run([sys.argv[0]])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Anfitrión de Oscar Shell para Wayland (fase 2)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--surfaces", action="store_true", help="crea las superficies del escritorio")
    group.add_argument("--app", choices=sorted(APP_IDS), help="abre una app de Oscar como ventana")
    parser.add_argument("--query", default="", help="parámetros de la app (view, query, section, path)")
    args = parser.parse_args(argv)
    base, token = read_access()
    mods = load_gi()
    if args.surfaces:
        return run_surfaces(mods, base, token)
    return run_app(mods, base, token, args.app, args.query)


if __name__ == "__main__":
    sys.exit(main())
