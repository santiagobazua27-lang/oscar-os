"""Notificaciones de las apps: servidor org.freedesktop.Notifications (especificación 1.2).

Las apps de escritorio (navegadores, correo, mensajería, notify-send…) envían sus
avisos por D-Bus al nombre org.freedesktop.Notifications del bus de sesión. oscard
ocupa ese nombre dentro de una sesión de Oscar OS y reenvía cada aviso al shell
(evento «notification»), que lo muestra como aviso emergente y en el centro de
notificaciones. Las acciones y los cierres vuelven a la app con las señales
ActionInvoked y NotificationClosed.

El texto llega como texto plano: no se anuncia «body-markup» y, aun así, se quitan
las etiquetas por si una app las manda. Los iconos se sirven por id de aviso, nunca
por una ruta pedida desde el navegador.
"""

from __future__ import annotations

import collections
import html
import struct
import threading
import time
import zlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import __version__

SPEC_VERSION = "1.2"
CAPABILITIES = ["body", "actions", "icon-static", "persistence"]
MAX_ITEMS = 60
ICON_EXTS = {".png", ".svg", ".jpg", ".jpeg", ".webp", ".gif"}
REASON_EXPIRED, REASON_DISMISSED, REASON_CLOSED = 1, 2, 3

INTROSPECTION = """
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="GetCapabilities"><arg type="as" name="capabilities" direction="out"/></method>
    <method name="Notify">
      <arg type="s" name="app_name" direction="in"/>
      <arg type="u" name="replaces_id" direction="in"/>
      <arg type="s" name="app_icon" direction="in"/>
      <arg type="s" name="summary" direction="in"/>
      <arg type="s" name="body" direction="in"/>
      <arg type="as" name="actions" direction="in"/>
      <arg type="a{sv}" name="hints" direction="in"/>
      <arg type="i" name="expire_timeout" direction="in"/>
      <arg type="u" name="id" direction="out"/>
    </method>
    <method name="CloseNotification"><arg type="u" name="id" direction="in"/></method>
    <method name="GetServerInformation">
      <arg type="s" name="name" direction="out"/>
      <arg type="s" name="vendor" direction="out"/>
      <arg type="s" name="version" direction="out"/>
      <arg type="s" name="spec_version" direction="out"/>
    </method>
    <signal name="NotificationClosed"><arg type="u" name="id"/><arg type="u" name="reason"/></signal>
    <signal name="ActionInvoked"><arg type="u" name="id"/><arg type="s" name="action_key"/></signal>
  </interface>
</node>
"""


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")


def plain_text(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    parser = _Text()
    try:
        parser.feed(value)
        parser.close()
        text = "".join(parser.parts)
    except Exception:
        text = html.unescape(value)
    text = "".join(ch for ch in text if ch == "\n" or ch.isprintable())
    return text.strip()[:limit]


def image_data_to_png(data) -> bytes | None:
    """Convierte el «hint» image-data (iiibiiay: ancho, alto, salto, alfa, bits, canales, píxeles) en PNG."""
    try:
        width, height, rowstride, _has_alpha, bits, channels, pixels = data
        width, height, rowstride, bits, channels = int(width), int(height), int(rowstride), int(bits), int(channels)
        pixels = bytes(pixels)
    except (TypeError, ValueError):
        return None
    if not (1 <= width <= 1024 and 1 <= height <= 1024) or bits != 8 or channels not in (3, 4):
        return None
    if rowstride < width * channels or len(pixels) < rowstride * (height - 1) + width * channels:
        return None
    raw = b"".join(b"\x00" + pixels[y * rowstride:y * rowstride + width * channels] for y in range(height))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 6 if channels == 4 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


class NotificationCenter:
    def __init__(self, publish, icon_dir: Path, resolve_icon=None, resolve_desktop=None):
        self._publish = publish
        self.icon_dir = icon_dir
        self._resolve_icon = resolve_icon or (lambda name: None)
        self._resolve_desktop = resolve_desktop or (lambda desktop_id: None)
        self._items: "collections.OrderedDict[int, dict]" = collections.OrderedDict()
        self._icons: dict[int, Path] = {}
        self._next = 1
        self._lock = threading.Lock()
        self.emit = lambda signal, args: None   # lo sustituye el servidor D-Bus
        self.server = {"status": "inactive", "error": None}

    # --- entrada de avisos ---------------------------------------------------------
    def notify(self, app_name, replaces_id, app_icon, summary, body, actions, hints, expire_timeout) -> int:
        hints = hints if isinstance(hints, dict) else {}
        with self._lock:
            if isinstance(replaces_id, int) and replaces_id in self._items:
                nid = replaces_id
            else:
                nid = self._next
                self._next += 1
        try:
            urgency = max(0, min(2, int(hints.get("urgency", 1))))
        except (TypeError, ValueError):
            urgency = 1
        pairs = []
        items = list(actions) if isinstance(actions, (list, tuple)) else []
        for key, label in zip(items[0::2], items[1::2]):
            if isinstance(key, str) and isinstance(label, str) and key and len(pairs) < 6:
                pairs.append({"key": key[:64], "label": plain_text(label, 40) or key[:40]})
        desktop = hints.get("desktop-entry") if isinstance(hints.get("desktop-entry"), str) else None
        app = plain_text(app_name, 60)
        if desktop and not app:
            app = (self._resolve_desktop(desktop) or {}).get("name", "")
        try:
            timeout = int(expire_timeout)
        except (TypeError, ValueError):
            timeout = -1
        if timeout < 0:
            timeout = 0 if urgency == 2 else 6000   # «por defecto del servidor»; los críticos no caducan
        icon = self._icon_for(nid, app_icon, hints, desktop)
        item = {
            "id": nid, "app": app or "Aplicación", "summary": plain_text(summary, 200),
            "body": plain_text(body, 2000), "actions": pairs, "urgency": urgency, "timeout": min(timeout, 60000),
            "time": time.time(), "icon": bool(icon), "resident": bool(hints.get("resident")),
            "transient": bool(hints.get("transient")),
        }
        with self._lock:
            self._items.pop(nid, None)
            self._items[nid] = item
            if icon:
                self._icons[nid] = icon
            while len(self._items) > MAX_ITEMS:
                old, _ = self._items.popitem(last=False)
                self._drop_icon(self._icons.pop(old, None))
        self._publish("notification", dict(item))
        return nid

    def _icon_for(self, nid, app_icon, hints, desktop) -> Path | None:
        for key in ("image-data", "image_data", "icon_data"):
            if key in hints:
                png = image_data_to_png(hints[key])
                if png:
                    self.icon_dir.mkdir(parents=True, exist_ok=True)
                    path = self.icon_dir / f"{nid}.png"
                    path.write_bytes(png)
                    return path
        for candidate in (hints.get("image-path"), hints.get("image_path"), app_icon):
            path = self._icon_path(candidate)
            if path:
                return path
        if desktop:
            entry = self._resolve_desktop(desktop) or {}
            if entry.get("_icon"):
                return self._icon_path(entry["_icon"])
        return None

    def _icon_path(self, value) -> Path | None:
        if not isinstance(value, str) or not value or len(value) > 1024:
            return None
        if value.startswith("file://"):
            value = unquote(urlsplit(value).path)
        if value.startswith("/"):
            p = Path(value)
            try:
                if p.suffix.lower() in ICON_EXTS and p.is_file() and p.stat().st_size <= 4 * 1024 * 1024:
                    return p
            except OSError:
                return None
            return None
        found = self._resolve_icon(value)
        return Path(found) if found else None

    # --- respuestas del usuario --------------------------------------------------------
    def _drop_icon(self, path: Path | None) -> None:
        """Borra el PNG que se generó para un aviso (los iconos del tema no se tocan)."""
        if path is not None and path.parent == self.icon_dir:
            try:
                path.unlink()
            except OSError:
                pass

    def close(self, nid: int, reason: int = REASON_CLOSED) -> bool:
        with self._lock:
            item = self._items.pop(nid, None)
            self._drop_icon(self._icons.pop(nid, None))
        if item is None:
            return False
        self._publish("notification.closed", {"id": nid, "reason": reason})
        self.emit("NotificationClosed", (nid, reason))
        return True

    def invoke(self, nid: int, key: str) -> bool:
        with self._lock:
            item = self._items.get(nid)
        if item is None or key not in {"default", *[a["key"] for a in item["actions"]]}:
            return False
        self.emit("ActionInvoked", (nid, key))
        if not item["resident"]:
            self.close(nid, REASON_DISMISSED)
        return True

    def clear(self) -> int:
        with self._lock:
            ids = list(self._items)
        for nid in ids:
            self.close(nid, REASON_DISMISSED)
        return len(ids)

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(i) for i in reversed(self._items.values())]

    def icon_path(self, nid: int) -> Path | None:
        with self._lock:
            return self._icons.get(nid)


class DBusNotificationServer:
    """Expone NotificationCenter en el bus de sesión (necesita PyGObject; solo Linux)."""

    def __init__(self, center: NotificationCenter, modules=None):
        if modules is None:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib  # type: ignore
            modules = (Gio, GLib)
        self.Gio, self.GLib = modules
        self.center = center
        self.conn = None

    def start(self) -> None:
        self.center.server = {"status": "starting", "error": None}
        threading.Thread(target=self._run, name="oscard-notifications", daemon=True).start()

    def _run(self) -> None:
        Gio, GLib = self.Gio, self.GLib
        context = GLib.MainContext.new()
        context.push_thread_default()
        loop = GLib.MainLoop.new(context, False)
        Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.Notifications",
                         Gio.BusNameOwnerFlags.DO_NOT_QUEUE, self._on_bus, self._on_name, self._on_lost)
        loop.run()

    def _on_bus(self, conn, _name):
        self.conn = conn
        node = self.Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        conn.register_object("/org/freedesktop/Notifications", node.interfaces[0], self.handle, None, None)

    def _on_name(self, _conn, _name):
        self.center.emit = self.emit
        self.center.server = {"status": "active", "error": None}

    def _on_lost(self, _conn, _name):
        self.center.server = {"status": "conflict",
                              "error": "Otro servicio de notificaciones (por ejemplo mako, dunst o el de otro escritorio) "
                                       "ya está en marcha; ciérralo para que Oscar reciba los avisos."}

    def handle(self, _conn, _sender, _path, _iface, method, params, invocation):
        V = self.GLib.Variant
        try:
            if method == "GetCapabilities":
                invocation.return_value(V("(as)", (CAPABILITIES,)))
            elif method == "GetServerInformation":
                invocation.return_value(V("(ssss)", ("Oscar OS", "Oscar OS", __version__, SPEC_VERSION)))
            elif method == "Notify":
                nid = self.center.notify(*params.unpack())
                invocation.return_value(V("(u)", (nid,)))
            elif method == "CloseNotification":
                (nid,) = params.unpack()
                self.center.close(int(nid), REASON_CLOSED)
                invocation.return_value(None)
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", f"Método desconocido: {method}")
        except Exception as exc:  # nunca se deja sin respuesta a la app
            invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(exc)[:200])

    def emit(self, signal: str, args) -> None:
        signature = {"NotificationClosed": "(uu)", "ActionInvoked": "(us)"}[signal]
        if self.conn is None:
            return
        try:
            self.conn.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", signal,
                                  self.GLib.Variant(signature, args))
        except Exception:
            pass
