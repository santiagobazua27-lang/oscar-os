"""Cliente del IPC de greetd y lógica de la pantalla de inicio de sesión de Oscar.

Protocolo (greetd-ipc(7)): cada mensaje es un entero de 32 bits en el orden de bytes de la
máquina con la longitud, seguido de JSON en UTF-8. El socket está en ``$GREETD_SOCK``.
Peticiones: create_session(username), post_auth_message_response(response opcional),
start_session(cmd, env), cancel_session. Respuestas: success, error(error_type, description)
y auth_message(auth_message_type: visible | secret | info | error, auth_message).

La contraseña la comprueba PAM a través de greetd; Oscar no la guarda ni la registra.
"""

from __future__ import annotations

import configparser
import json
import os
import re
import shlex
import socket
import struct
from pathlib import Path

MAX_MESSAGE = 1 << 20
USER_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}\$?$")
SESSION_DIRS = ("/usr/share/wayland-sessions", "/usr/local/share/wayland-sessions")
NO_LOGIN_SHELLS = ("nologin", "false")


class GreetdError(Exception):
    pass


class GreetdClient:
    def __init__(self, sock=None, path: str | None = None):
        if sock is None:
            path = path or os.environ.get("GREETD_SOCK")
            if not path:
                raise GreetdError("GREETD_SOCK no está definido: la pantalla de inicio debe arrancarla greetd")
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.connect(path)
        self.sock = sock

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise GreetdError("greetd cerró la conexión")
            buf += chunk
        return buf

    def request(self, obj: dict) -> dict:
        data = json.dumps(obj).encode("utf-8")
        self.sock.sendall(struct.pack("=I", len(data)) + data)
        (size,) = struct.unpack("=I", self._read(4))
        if size > MAX_MESSAGE:
            raise GreetdError("Respuesta de greetd demasiado grande")
        reply = json.loads(self._read(size).decode("utf-8"))
        if not isinstance(reply, dict) or "type" not in reply:
            raise GreetdError("Respuesta de greetd no válida")
        return reply

    def create_session(self, username: str) -> dict:
        return self.request({"type": "create_session", "username": username})

    def respond(self, response: str | None) -> dict:
        msg = {"type": "post_auth_message_response"}
        if response is not None:
            msg["response"] = response
        return self.request(msg)

    def start_session(self, cmd: list[str], env: list[str] | None = None) -> dict:
        msg = {"type": "start_session", "cmd": cmd}
        if env:
            msg["env"] = env
        return self.request(msg)

    def cancel(self) -> dict:
        return self.request({"type": "cancel_session"})


class LoginFlow:
    """Lleva el diálogo con greetd. Cada paso devuelve lo que la pantalla tiene que mostrar.

    * {"state": "started"}                              sesión arrancada: la pantalla se cierra
    * {"state": "prompt", "secret": bool, "text": str}  PAM pide otro dato (p. ej. un código)
    * {"state": "failed", "message": str}               contraseña mala u otro error
    """

    def __init__(self, client: GreetdClient):
        self.client = client
        self.cmd: list[str] = []
        self.password: str | None = None
        self.notes: list[str] = []
        self.active = False

    def login(self, user: str, password: str, cmd: list[str]) -> dict:
        if self.active:
            self._cancel()
        self.cmd, self.password, self.notes, self.active = cmd, password, [], True
        return self._drive(self.client.create_session(user))

    def answer(self, value: str | None) -> dict:
        if not self.active:
            return {"state": "failed", "message": "No hay ningún inicio de sesión en curso"}
        return self._drive(self.client.respond(value))

    def _cancel(self) -> None:
        self.active = False
        try:
            self.client.cancel()
        except Exception:
            pass

    def _drive(self, reply: dict) -> dict:
        while True:
            kind = reply.get("type")
            if kind == "auth_message":
                mtype, text = reply.get("auth_message_type"), str(reply.get("auth_message") or "")[:300]
                if mtype in ("info", "error"):
                    self.notes.append(text)
                    reply = self.client.respond(None)
                    continue
                if self.password is not None:          # la primera pregunta es la contraseña
                    answer, self.password = self.password, None
                    reply = self.client.respond(answer)
                    continue
                return {"state": "prompt", "secret": mtype == "secret", "text": text, "notes": self.notes[-3:]}
            if kind == "success":
                if self.cmd:
                    cmd, self.cmd = self.cmd, []
                    reply = self.client.start_session(cmd)
                    continue
                self.active = False
                return {"state": "started"}
            if kind == "error":
                self._cancel()
                if reply.get("error_type") == "auth_error":
                    return {"state": "failed", "message": "Contraseña incorrecta. Vuelve a intentarlo.", "notes": self.notes[-3:]}
                return {"state": "failed", "message": str(reply.get("description") or "No se pudo iniciar la sesión")[:300]}
            self._cancel()
            return {"state": "failed", "message": "Respuesta inesperada de greetd"}


# --- usuarios y sesiones -------------------------------------------------------------------
def _login_defs(path: str = "/etc/login.defs") -> tuple[int, int]:
    lo, hi = 1000, 60000
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                if parts[0] == "UID_MIN":
                    lo = int(parts[1])
                elif parts[0] == "UID_MAX":
                    hi = int(parts[1])
    except OSError:
        pass
    return lo, hi


def list_users(passwd: str = "/etc/passwd", login_defs: str = "/etc/login.defs") -> list[dict]:
    lo, hi = _login_defs(login_defs)
    users = []
    try:
        lines = Path(passwd).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return users
    for line in lines:
        f = line.split(":")
        if len(f) < 7 or not f[2].isdigit():
            continue
        name, uid, gecos, shell = f[0], int(f[2]), f[4], f[6]
        if not (lo <= uid <= hi) or not USER_RE.match(name) or shell.rsplit("/", 1)[-1] in NO_LOGIN_SHELLS:
            continue
        users.append({"name": name, "display": (gecos.split(",")[0].strip() or name)[:60]})
    return users


def list_sessions(dirs=SESSION_DIRS) -> list[dict]:
    found = {}
    for d in dirs:
        base = Path(d)
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.desktop")):
            if path.name in found:
                continue
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try:
                parser.read(path, encoding="utf-8")
                sec = parser["Desktop Entry"]
            except Exception:
                continue
            if sec.get("Hidden") == "true" or sec.get("NoDisplay") == "true" or not sec.get("Exec"):
                continue
            try:
                cmd = [a for a in shlex.split(sec["Exec"]) if not re.match(r"^%[a-zA-Z]$", a)]
            except ValueError:
                continue
            if not cmd:
                continue
            found[path.name] = {"id": path.name, "name": (sec.get("Name[es]") or sec.get("Name") or path.stem)[:60], "cmd": cmd}
    sessions = list(found.values())
    order = {"oscar-hyprland.desktop": 0, "oscar.desktop": 1}
    sessions.sort(key=lambda s: (order.get(s["id"], 9), s["name"].casefold()))
    return sessions
