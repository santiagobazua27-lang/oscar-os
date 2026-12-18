"""Música y vídeo que suena ahora (MPRIS, la interfaz D-Bus estándar de los reproductores).

Spotify, Firefox, Chromium, VLC, Rhythmbox, mpv (con su complemento) y casi cualquier
reproductor se publican en el bus de sesión como ``org.mpris.MediaPlayer2.<nombre>``.
De cada uno se leen ``PlaybackStatus`` y ``Metadata`` (xesam:title, xesam:artist,
mpris:artUrl…) y se llaman sus métodos ``PlayPause``, ``Next`` y ``Previous``.

Carátulas: las de internet (https) las carga el shell directamente; las locales
(file://) las sirve oscard solo si el archivo es de verdad una imagen (PNG, JPEG, WebP o
GIF por sus primeros bytes) y pesa menos de 8 MB.
"""

from __future__ import annotations

import re
import threading
import urllib.parse
from pathlib import Path

from .devices.common import DeviceError
from .glibloop import Debouncer, LoopThread

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
ROOT_IFACE = "org.mpris.MediaPlayer2"
ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
ACTIONS = {"play-pause": "PlayPause", "next": "Next", "prev": "Previous", "play": "Play", "pause": "Pause"}
IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"RIFF")
MAX_ART = 8 * 1024 * 1024


def image_type(path: Path) -> str | None:
    """Tipo MIME si el archivo empieza como una imagen conocida (no se fía de la extensión)."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_ART:
            return None
        with open(path, "rb") as fh:
            head = fh.read(12)
    except OSError:
        return None
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"GIF8"):
        return "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def _text(value, limit=200) -> str:
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v)
    return "".join(ch for ch in str(value or "") if ch.isprintable())[:limit]


def art_for(player_id: str, url) -> tuple[str | None, Path | None]:
    """(URL para el shell, archivo local) a partir de mpris:artUrl."""
    url = str(url or "")
    if url.startswith("https://") and len(url) < 2000:
        return url, None
    if url.startswith("file://"):
        raw = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
        if raw.startswith("/") and "\x00" not in raw:   # ruta absoluta POSIX (las carátulas son de Linux)
            return f"/api/media/art?player={urllib.parse.quote(player_id)}", Path(raw)
    return None, None


class MprisMedia:
    simulated = False

    def __init__(self, publish=None, bus=None, modules=None):
        if modules is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib  # type: ignore
            modules = (Gio, GLib)
        self.Gio, self.GLib = modules
        self.publish = publish or (lambda *_a: None)
        self.bus = bus or self.Gio.bus_get_sync(self.Gio.BusType.SESSION, None)
        self.available = True
        self._recent: list[str] = []      # reproductores por orden de actividad
        self._art: dict[str, Path] = {}

    def _call(self, dest, path, iface, method, params=None, reply=None, timeout=2000):
        return self.bus.call_sync(dest, path, iface, method, params, reply, self.Gio.DBusCallFlags.NONE, timeout, None)

    def _names(self) -> list[str]:
        res = self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames")
        return [n for n in res.unpack()[0] if n.startswith(PREFIX)]

    def _props(self, name: str, iface: str) -> dict:
        try:
            res = self._call(name, PATH, "org.freedesktop.DBus.Properties", "GetAll", self.GLib.Variant("(s)", (iface,)))
            return res.unpack()[0]
        except Exception:
            return {}

    def _player(self, name: str) -> dict | None:
        p = self._props(name, PLAYER)
        if not p:
            return None
        root = self._props(name, ROOT_IFACE)
        meta = p.get("Metadata") or {}
        pid = name[len(PREFIX):]
        art_url, art_path = art_for(pid, meta.get("mpris:artUrl"))
        if art_path is not None:
            self._art[pid] = art_path
        status = p.get("PlaybackStatus") or "Stopped"
        if status == "Playing":
            self._recent = [pid] + [x for x in self._recent if x != pid]
        length = meta.get("mpris:length") or 0
        return {
            "id": pid, "name": _text(root.get("Identity") or pid.split(".")[0], 60),
            "desktop": _text(root.get("DesktopEntry"), 120) or None,
            "status": status if status in ("Playing", "Paused", "Stopped") else "Stopped",
            "title": _text(meta.get("xesam:title")), "artist": _text(meta.get("xesam:artist")),
            "album": _text(meta.get("xesam:album")), "art": art_url,
            "length": int(length // 1_000_000) if isinstance(length, int) else 0,
            "can_next": bool(p.get("CanGoNext")), "can_prev": bool(p.get("CanGoPrevious")),
            "can_play": bool(p.get("CanPlay", True)), "can_pause": bool(p.get("CanPause", True)),
        }

    def state(self) -> dict:
        players = []
        for name in self._names():
            item = self._player(name)
            if item:
                players.append(item)
        rank = {pid: i for i, pid in enumerate(self._recent)}
        players.sort(key=lambda x: (x["status"] != "Playing", rank.get(x["id"], 99), x["name"].casefold()))
        return {"available": True, "simulated": False, "players": players,
                "active": players[0]["id"] if players else None}

    def control(self, player_id, action) -> dict:
        if action not in ACTIONS:
            raise DeviceError(400, "bad_action", "Acción no válida")
        st = self.state()
        if player_id is None:
            player_id = st["active"]
        if not isinstance(player_id, str) or not ID_RE.match(player_id) or player_id not in [p["id"] for p in st["players"]]:
            raise DeviceError(404, "no_player", "No hay ningún reproductor abierto")
        try:
            self._call(PREFIX + player_id, PATH, PLAYER, ACTIONS[action])
        except Exception as exc:
            raise DeviceError(409, "player_failed", "El reproductor no respondió", str(getattr(exc, "message", exc))[:200])
        return self.state()

    def art(self, player_id) -> tuple[Path, str]:
        path = self._art.get(player_id) if isinstance(player_id, str) else None
        ctype = image_type(path) if path else None
        if not ctype:
            raise DeviceError(404, "no_art", "Sin carátula")
        return path, ctype

    def watch(self) -> None:
        changed = Debouncer(0.25, lambda: self.publish("media.changed", {}))

        def setup():
            self.bus.signal_subscribe(None, "org.freedesktop.DBus.Properties", "PropertiesChanged", PATH, None,
                                      self.Gio.DBusSignalFlags.NONE, lambda *a: changed(), None)
            self.bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", None, PREFIX,
                                      self.Gio.DBusSignalFlags.MATCH_ARG0_NAMESPACE if hasattr(
                                          self.Gio.DBusSignalFlags, "MATCH_ARG0_NAMESPACE") else self.Gio.DBusSignalFlags.NONE,
                                      lambda *a: changed(), None)
        LoopThread(self.GLib, "oscard-media").start(setup)


class SimulatedMedia:
    """Un reproductor de mentira para el modo desarrollo (marcado como simulado)."""

    simulated = True
    available = True
    TRACKS = [("Mareas", "Lucía Arenal", "#2f8cff", "#7c6cff"), ("Faro del norte", "Los Gaviotas", "#ff7a5c", "#f5a524"),
              ("Bruma", "Trío Atlántico", "#22c3b5", "#2f8cff")]

    def __init__(self, publish=None):
        self.publish = publish or (lambda *_a: None)
        self.index, self.playing = 0, False

    @staticmethod
    def _cover(c1: str, c2: str) -> str:
        svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><defs><linearGradient id='g' x1='0' y1='1' x2='1' y2='0'>"
               f"<stop offset='0' stop-color='{c1}'/><stop offset='1' stop-color='{c2}'/></linearGradient></defs>"
               "<rect width='64' height='64' fill='url(#g)'/><circle cx='32' cy='32' r='14' fill='none' stroke='white' stroke-width='3' opacity='.8'/>"
               "<circle cx='32' cy='32' r='3' fill='white'/></svg>")
        return "data:image/svg+xml," + urllib.parse.quote(svg)

    def state(self) -> dict:
        title, artist, c1, c2 = self.TRACKS[self.index]
        player = {"id": "simulado", "name": "Reproductor (simulado)", "desktop": None,
                  "status": "Playing" if self.playing else "Paused", "title": title, "artist": artist,
                  "album": "Canciones de prueba", "art": self._cover(c1, c2), "length": 214,
                  "can_next": True, "can_prev": True, "can_play": True, "can_pause": True}
        return {"available": True, "simulated": True, "players": [player], "active": "simulado"}

    def control(self, player_id, action) -> dict:
        if action not in ACTIONS:
            raise DeviceError(400, "bad_action", "Acción no válida")
        if action == "play-pause":
            self.playing = not self.playing
        elif action in ("play", "pause"):
            self.playing = action == "play"
        else:
            self.index = (self.index + (1 if action == "next" else -1)) % len(self.TRACKS)
            self.playing = True
        self.publish("media.changed", {})
        return self.state()

    def art(self, player_id):
        raise DeviceError(404, "no_art", "Sin carátula")

    def watch(self) -> None:
        pass


class NoMedia:
    simulated = False
    available = False

    def __init__(self, reason):
        self.reason = reason

    def state(self) -> dict:
        return {"available": False, "simulated": False, "reason": self.reason, "players": [], "active": None}

    def control(self, *_a):
        raise DeviceError(501, "unavailable", self.reason)

    def art(self, *_a):
        raise DeviceError(404, "no_art", "Sin carátula")

    def watch(self) -> None:
        pass


def create(dev: bool, publish):
    import sys
    reason = "Los controles de música necesitan Linux con D-Bus (MPRIS)"
    if sys.platform.startswith("linux"):
        try:
            return MprisMedia(publish=publish)
        except Exception as exc:
            reason = f"{reason} ({type(exc).__name__})"
    return SimulatedMedia(publish) if dev else NoMedia(reason)


class MediaKeys:
    """Teclas de volumen, brillo, micrófono y música: cambian el valor y muestran el indicador (OSD)."""

    STEP = 5

    def __init__(self, controls, devices, media, settings, publish, dev: bool):
        self.controls, self.devices, self.media = controls, devices, media
        self.settings, self.publish, self.dev = settings, publish or (lambda *_a: None), dev
        self._lock = threading.Lock()

    def press(self, action: str) -> dict:
        with self._lock:
            if action in ("volume-up", "volume-down", "volume-mute"):
                return self._volume(action)
            if action == "mic-mute":
                return self._mic()
            if action in ("brightness-up", "brightness-down"):
                return self._brightness(1 if action.endswith("up") else -1)
            if action in ("play-pause", "next", "prev"):
                st = self.media.control(None, action)
                player = next((p for p in st["players"] if p["id"] == st["active"]), None)
                if player and action != "play-pause":
                    self.publish("osd", {"kind": "media", "title": player["title"], "artist": player["artist"]})
                return st
        raise DeviceError(400, "bad_key", "Tecla desconocida")

    def _volume(self, action):
        vol = self.controls.state()["volume"]
        if not vol.get("available"):
            raise DeviceError(501, "unavailable", "No hay control de volumen en este equipo")
        value, muted = vol["value"], vol.get("muted", False)
        if action == "volume-mute":
            muted = not muted
            self.controls.set("mute", muted)
        else:
            value = max(0, min(100, value + (self.STEP if action == "volume-up" else -self.STEP)))
            self.controls.set("volume", value)
            if muted and action == "volume-up":
                muted = False
                self.controls.set("mute", False)
        data = {"kind": "volume", "value": value, "muted": muted, "simulated": bool(vol.get("simulated"))}
        self.publish("osd", data)
        self.publish("devices.changed", {"kind": "audio"})
        return data

    def _mic(self):
        audio = getattr(self.devices, "audio", None)
        if not audio or not getattr(audio, "available", False):
            raise DeviceError(501, "unavailable", "No hay micrófono controlable en este equipo")
        st = audio.state()
        mic = next((d for d in st.get("inputs", []) if d.get("default")), None)
        if not mic:
            raise DeviceError(404, "no_mic", "No hay ningún micrófono")
        audio.set_mute("input", mic["id"], not mic.get("muted"))
        data = {"kind": "mic", "muted": not mic.get("muted"), "simulated": bool(st.get("simulated"))}
        self.publish("osd", data)
        self.publish("devices.changed", {"kind": "audio"})
        return data

    def _brightness(self, direction: int):
        br = self.controls.state()["brightness"]
        if br.get("available"):
            value = max(5, min(100, br["value"] + direction * self.STEP))
            self.controls.set("brightness", value)
            simulated = False
        elif self.dev:   # simulado: el shell guarda el brillo en sus ajustes
            value = max(5, min(100, int(self.settings.get("brightness")) + direction * self.STEP))
            self.publish("settings.changed", self.settings.update({"brightness": value}))
            simulated = True
        else:
            raise DeviceError(501, "unavailable", "No hay control de brillo en este equipo")
        data = {"kind": "brightness", "value": value, "simulated": simulated}
        self.publish("osd", data)
        return data
