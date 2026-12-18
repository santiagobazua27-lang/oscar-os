"""oscarctl: control de oscard desde la línea de órdenes (lo usan los atajos de Hyprland).

    oscarctl panel command|control|oscar|shortcuts|clipboard|calendar   alterna un panel del shell
    oscarctl panel close                             cierra el panel abierto
    oscarctl open files|terminal|store|settings|about
    oscarctl minimize | restore-last
    oscarctl lock                                    bloquea la pantalla (hyprlock)
    oscarctl layout next|tile|columns|grid|monocle
    oscarctl workspace N
    oscarctl state                                   estado del gestor de ventanas (JSON)
    oscarctl switcher next|prev                      selector de ventanas (Alt+Tab)
    oscarctl screenshot full|region|window           captura de pantalla
    oscarctl key volume-up|volume-down|volume-mute|mic-mute|brightness-up|brightness-down|play-pause|next|prev
                                                     teclas multimedia (con indicador en pantalla)

Lee la URL de acceso (con el token) de $OSCAR_URL_FILE o de
$XDG_RUNTIME_DIR/oscar-os/url, que oscard escribe con permisos 0600.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import urllib.parse
from pathlib import Path

PANELS = ("command", "control", "oscar", "shortcuts", "clipboard", "calendar")
KEYS = ("volume-up", "volume-down", "volume-mute", "mic-mute", "brightness-up", "brightness-down", "play-pause", "next", "prev")
# Si oscard no responde, las teclas siguen funcionando con las herramientas del sistema (sin indicador).
KEY_FALLBACK = {
    "volume-up": ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"],
    "volume-down": ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
    "volume-mute": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"],
    "mic-mute": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
    "brightness-up": ["brightnessctl", "-q", "set", "5%+"],
    "brightness-down": ["brightnessctl", "-q", "set", "5%-"],
    "play-pause": ["playerctl", "play-pause"],
    "next": ["playerctl", "next"],
    "prev": ["playerctl", "previous"],
}
APPS = ("files", "terminal", "store", "settings", "about")
LAYOUTS = ("next", "tile", "columns", "grid", "monocle")


class CtlError(Exception):
    pass


class Unreachable(CtlError):
    """oscard no está en marcha (o no se puede leer su dirección de acceso)."""


def url_file() -> Path:
    if os.environ.get("OSCAR_URL_FILE"):
        return Path(os.environ["OSCAR_URL_FILE"])
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise Unreachable("XDG_RUNTIME_DIR no está definido y no hay OSCAR_URL_FILE")
    return Path(runtime) / "oscar-os" / "url"


def read_access(path: Path):
    try:
        url = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise Unreachable(f"No se pudo leer {path}: ¿está oscard en marcha? ({exc})")
    parts = urllib.parse.urlsplit(url)
    token = urllib.parse.parse_qs(parts.query).get("token", [""])[0]
    if parts.hostname != "127.0.0.1" or not parts.port or not token:
        raise CtlError(f"URL de acceso no válida en {path}")
    return parts.port, token


def call(method: str, path: str, body=None, access=None):
    port, token = access or read_access(url_file())
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Authorization": f"Bearer {token}", "Host": f"127.0.0.1:{port}"}
    data = None
    if body is not None:
        data = json.dumps(body)
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        payload = res.read().decode("utf-8")
    except OSError as exc:
        raise Unreachable(f"No se pudo contactar con oscard: {exc}")
    finally:
        conn.close()
    result = json.loads(payload) if payload else {}
    if res.status >= 400:
        raise CtlError((result.get("error") or {}).get("message") or f"Error {res.status}")
    return result


def build_request(argv: list[str]):
    """Traduce los argumentos a (método, ruta, cuerpo). Solo acepta valores conocidos."""
    if not argv:
        raise CtlError(__doc__.strip().splitlines()[0])
    cmd, rest = argv[0], argv[1:]
    if cmd == "panel" and len(rest) == 1:
        if rest[0] == "close":
            return "POST", "/api/shell/panel", {"panel": None}
        if rest[0] in PANELS:
            return "POST", "/api/shell/panel", {"panel": rest[0], "toggle": True}
    elif cmd == "open" and len(rest) == 1 and rest[0] in APPS:
        return "POST", "/api/wm/open", {"app": rest[0]}
    elif cmd == "lock" and not rest:
        return "POST", "/api/system/lock", {}
    elif cmd == "minimize" and not rest:
        return "POST", "/api/wm/action", {"action": "minimize"}
    elif cmd == "layout" and len(rest) == 1 and rest[0] in LAYOUTS:
        body = {"action": "layout", "next": True} if rest[0] == "next" else {"action": "layout", "name": rest[0]}
        return "POST", "/api/wm/action", body
    elif cmd == "workspace" and len(rest) == 1 and rest[0].isdigit():
        return "POST", "/api/wm/action", {"action": "workspace", "ws": int(rest[0])}
    elif cmd == "state" and not rest:
        return "GET", "/api/wm/state", None
    elif cmd == "key" and len(rest) == 1 and rest[0] in KEYS:
        return "POST", f"/api/keys/{rest[0]}", {}
    elif cmd == "switcher" and len(rest) == 1 and rest[0] in ("next", "prev"):
        return "POST", "/api/shell/switcher", {"dir": 1 if rest[0] == "next" else -1}
    elif cmd == "screenshot" and len(rest) == 1 and rest[0] in ("full", "region", "window"):
        return "POST", "/api/screenshot", {"mode": rest[0]}
    raise CtlError(f"Orden no válida: {' '.join(argv)}\n{__doc__}")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv in (["restore-last"],):
            state = call("GET", "/api/wm/state")
            hidden = [w for w in state.get("windows", []) if w.get("minimized")]
            if hidden:
                call("POST", "/api/wm/action", {"action": "restore", "id": hidden[-1]["id"]})
            return 0
        method, path, body = build_request(argv)
        result = call(method, path, body)
        if argv[0] == "state":
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Unreachable as exc:
        if len(argv) == 2 and argv[0] == "key" and argv[1] in KEY_FALLBACK:
            import subprocess
            try:
                return subprocess.run(KEY_FALLBACK[argv[1]], stdin=subprocess.DEVNULL, timeout=5, check=False).returncode
            except (OSError, subprocess.SubprocessError):
                pass
        print(f"oscarctl: {exc}", file=sys.stderr)
        return 1
    except CtlError as exc:
        print(f"oscarctl: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
