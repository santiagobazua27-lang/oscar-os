#!/usr/bin/env python3
"""Pantalla de inicio de sesión de Oscar OS para greetd.

greetd la arranca (como su usuario «greeter», sin privilegios) dentro de cage:
    [default_session]
    command = "cage -s -m last -- python3 /usr/lib/oscar-os/greeter/oscar_greeter.py"

Muestra shell/greeter/index.html en una vista WebKitGTK a pantalla completa (archivo local,
sin red ni servidor) y habla con greetd por su socket ($GREETD_SOCK). La página manda
{type: hello | login | answer | power}; las respuestas vuelven con window.oscarGreeter.receive.
Solo se aceptan usuarios y sesiones de las listas que el propio programa ofrece.

Requisitos: python3-gi con GTK 3 y WebKit2 (4.1 o 4.0), cage y greetd.
NOTA: escrito y probado sin pantalla (la lógica de greetd tiene pruebas); falta probarlo en un Linux real.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

LIBDIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LIBDIR))

from oscard.greetd import GreetdClient, GreetdError, LoginFlow, list_sessions, list_users  # noqa: E402

STATE_FILE = Path("/var/cache/oscar-greeter/ultimo.json")   # último usuario y sesión (si se puede escribir)
MAX_FIELD = 512


def load_last() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_last(user: str, session: str) -> None:
    try:
        STATE_FILE.write_text(json.dumps({"user": user, "session": session}), encoding="utf-8")
    except OSError:
        pass   # sin carpeta de caché escribible no pasa nada


class Greeter:
    def __init__(self, mods):
        self.Gdk, self.GLib, self.Gtk, self.WebKit2 = mods
        self.users = list_users()
        self.sessions = list_sessions()
        self.flow = None
        self.busy = False
        try:
            self.flow = LoginFlow(GreetdClient())
            self.error = None
        except (GreetdError, OSError) as exc:
            self.error = str(exc)

    # --- ventana ------------------------------------------------------------------
    def run(self) -> int:
        Gtk, WebKit2 = self.Gtk, self.WebKit2
        win = Gtk.Window(title="Oscar OS")
        win.fullscreen()
        manager = WebKit2.UserContentManager()
        manager.register_script_message_handler("greeter")
        manager.connect("script-message-received::greeter", self._message)
        self.view = WebKit2.WebView.new_with_user_content_manager(manager)
        settings = self.view.get_settings()
        settings.set_property("enable-developer-extras", False)
        settings.set_property("allow-file-access-from-file-urls", True)
        self.view.connect("decide-policy", self._policy)
        win.add(self.view)
        win.connect("destroy", Gtk.main_quit)
        self.view.load_uri((LIBDIR / "shell" / "greeter" / "index.html").as_uri())
        win.show_all()
        Gtk.main()
        return 0

    def _policy(self, _view, decision, kind):
        """Solo la propia página: ningún enlace ni redirección fuera de ella."""
        WebKit2 = self.WebKit2
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not uri.startswith((LIBDIR / "shell").as_uri()):
                decision.ignore()
                return True
        return False

    def send(self, msg: dict) -> None:
        script = "window.oscarGreeter && window.oscarGreeter.receive(" + json.dumps(msg, ensure_ascii=True) + ")"

        def run():
            if hasattr(self.view, "evaluate_javascript"):
                self.view.evaluate_javascript(script, -1, None, None, None, None, None)
            else:
                self.view.run_javascript(script, None, None, None)
            return False
        self.GLib.idle_add(run)

    # --- mensajes de la página ----------------------------------------------------------
    def _message(self, _manager, result):
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        try:
            msg = json.loads(value.to_string())
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        kind = msg.get("type")
        if kind == "hello":
            last = load_last()
            self.send({"type": "init", "simulated": False, "users": self.users,
                       "sessions": [{"id": s["id"], "name": s["name"]} for s in self.sessions], "last": last})
            if self.error:
                self.send({"type": "result", "state": "failed", "message": f"No hay conexión con greetd: {self.error}"})
        elif kind == "login":
            self._start(self._login, msg)
        elif kind == "answer":
            value = msg.get("value")
            if isinstance(value, str) and len(value) <= MAX_FIELD:
                self._start(lambda m: self.flow.answer(value), msg)
        elif kind == "power" and msg.get("action") in ("poweroff", "reboot"):
            subprocess.Popen(["systemctl", msg["action"]], stdin=subprocess.DEVNULL)

    def _start(self, fn, msg):
        if self.busy or self.flow is None:
            if self.flow is None:
                self.send({"type": "result", "state": "failed", "message": "greetd no está disponible"})
            return
        self.busy = True

        def work():
            try:
                res = fn(msg)
            except (GreetdError, OSError, ValueError) as exc:
                res = {"state": "failed", "message": f"Error con greetd: {exc}"}
            self.busy = False
            self.send({"type": "result", **res})
            if res.get("state") == "started":
                self.GLib.timeout_add(400, self.Gtk.main_quit)   # greetd arranca la sesión al salir
        threading.Thread(target=work, daemon=True).start()

    def _login(self, msg) -> dict:
        user, password, session_id = msg.get("user"), msg.get("password"), msg.get("session")
        if user not in [u["name"] for u in self.users]:
            return {"state": "failed", "message": "Usuario desconocido"}
        session = next((s for s in self.sessions if s["id"] == session_id), None)
        if session is None:
            return {"state": "failed", "message": "Elige una sesión"}
        if not isinstance(password, str) or len(password) > MAX_FIELD:
            return {"state": "failed", "message": "Contraseña no válida"}
        res = self.flow.login(user, password, session["cmd"])
        if res.get("state") == "started":
            save_last(user, session["id"])
        return res


def main() -> int:
    import gi  # type: ignore
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    for version in ("4.1", "4.0"):
        try:
            gi.require_version("WebKit2", version)
            break
        except ValueError:
            continue
    from gi.repository import Gdk, GLib, Gtk, WebKit2  # type: ignore
    return Greeter((Gdk, GLib, Gtk, WebKit2)).run()


if __name__ == "__main__":
    sys.exit(main())
