#!/usr/bin/env python3
"""Quiosco WebKitGTK para la sesión clásica de Oscar OS (dentro de cage).

oscar-session-inner lo usa cuando no hay Chromium ni Firefox, como en la imagen en vivo:
    oscar_kiosk.py $XDG_RUNTIME_DIR/oscar-os/url   abre el shell servido por oscard
    oscar_kiosk.py --check                          termina con 0 si hay GTK 3 y WebKit2

Lee la dirección de acceso (con su token) del archivo que escribe oscard, así que el token no
pasa por la línea de órdenes. Solo navega por esa dirección de oscard en 127.0.0.1: los enlaces
a otros sitios y las ventanas nuevas se ignoran. Con OSCAR_SOFTWARE_RENDER=1 (sin aceleración
3D; lo pone oscar-cage) WebKit no usa la GPU.

Requisitos: PyGObject con GTK 3 y WebKit2 (4.1 o 4.0).
NOTA: escrito sin pantalla (la lógica tiene pruebas); falta probarlo en un Linux real.
"""

from __future__ import annotations

import os
import sys
import urllib.parse
from pathlib import Path


def read_access(path: str) -> tuple[str, str]:
    """Dirección de acceso y origen de oscard. Solo se acepta http://127.0.0.1:PUERTO/…"""
    try:
        url = Path(path).read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError, UnicodeDecodeError) as exc:
        raise ValueError(f"no se pudo leer la dirección de oscard en {path}") from exc
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = None
    if parts.scheme != "http" or parts.hostname != "127.0.0.1" or not port or parts.username or parts.password:
        raise ValueError("la dirección de oscard debe ser http://127.0.0.1:PUERTO/…")
    return url, f"http://127.0.0.1:{port}"


def allowed(uri: str, origin: str) -> bool:
    """Las páginas de oscard (también sus blob:) y about:blank; nada más."""
    if uri == "about:blank":
        return True
    if uri.startswith("blob:"):
        uri = uri[len("blob:"):]
    parts = urllib.parse.urlsplit(uri)
    return f"{parts.scheme}://{parts.netloc}" == origin


def load_gi():
    import gi  # type: ignore
    gi.require_version("Gtk", "3.0")
    for version in ("4.1", "4.0"):
        try:
            gi.require_version("WebKit2", version)
            break
        except ValueError:
            continue
    else:
        raise ImportError("falta WebKit2 (4.1 o 4.0)")
    from gi.repository import GLib, Gtk, WebKit2  # type: ignore
    return GLib, Gtk, WebKit2


def run(url: str, origin: str) -> int:
    GLib, Gtk, WebKit2 = load_gi()
    GLib.set_prgname("oscar-shell")   # app_id de la ventana y carpeta de datos de WebKit
    win = Gtk.Window(title="Oscar OS")
    win.fullscreen()
    view = WebKit2.WebView()
    settings = view.get_settings()
    settings.set_property("enable-developer-extras", False)
    if os.environ.get("OSCAR_SOFTWARE_RENDER"):
        never = getattr(getattr(WebKit2, "HardwareAccelerationPolicy", None), "NEVER", None)
        if never is not None:
            settings.set_property("hardware-acceleration-policy", never)

    def decide(_view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            return True
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not allowed(uri, origin):
                decision.ignore()
                return True
        return False

    view.connect("decide-policy", decide)
    view.connect("close", lambda _view: win.destroy())   # window.close() desde la página
    win.add(view)
    win.connect("destroy", Gtk.main_quit)
    view.load_uri(url)
    win.show_all()
    Gtk.main()
    return 0


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--check"]:
        try:
            load_gi()
        except (ImportError, ValueError):
            return 1
        return 0
    if len(args) != 1:
        print("uso: oscar_kiosk.py ARCHIVO_CON_LA_DIRECCIÓN | --check", file=sys.stderr)
        return 2
    try:
        url, origin = read_access(args[0])
    except ValueError as exc:
        print(f"oscar_kiosk: {exc}", file=sys.stderr)
        return 1
    return run(url, origin)


if __name__ == "__main__":
    sys.exit(main())
