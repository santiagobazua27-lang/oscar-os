"""Servidor de avisos de las apps (org.freedesktop.Notifications): texto, iconos, acciones y D-Bus."""
import io
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from oscard.notifications import (CAPABILITIES, MAX_ITEMS, DBusNotificationServer, NotificationCenter,
                                  image_data_to_png, plain_text)

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


class Variant:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value


class FakeGLib:
    Variant = Variant


class Invocation:
    def __init__(self):
        self.value = self.error = None

    def return_value(self, value):
        self.value = value

    def return_dbus_error(self, name, message):
        self.error = (name, message)


class Center(NotificationCenter):
    def __init__(self, tmp, **kw):
        self.events, self.signals = [], []
        super().__init__(lambda kind, data: self.events.append((kind, data)), Path(tmp) / "iconos", **kw)
        self.emit = lambda signal, args: self.signals.append((signal, args))


def notify(center, summary="Hola", actions=(), hints=None, replaces=0, app="Correo", icon="", timeout=-1, body="Texto"):
    return center.notify(app, replaces, icon, summary, body, list(actions), hints or {}, timeout)


class TextAndImageTests(unittest.TestCase):
    def test_markup_is_removed(self):
        self.assertEqual(plain_text("<b>Hola</b> &amp; adiós<br>segunda <a href='x'>línea</a>", 100),
                         "Hola & adiós\nsegunda línea")
        self.assertEqual(plain_text("a\x07b\x1b[31m", 100), "ab[31m")
        self.assertEqual(plain_text("x" * 50, 10), "x" * 10)
        self.assertEqual(plain_text(None, 10), "")

    def test_image_data_becomes_png(self):
        # 2×2 RGB con relleno al final de cada fila (rowstride 8 > 6)
        pixels = bytes([255, 0, 0, 0, 255, 0, 9, 9, 0, 0, 255, 255, 255, 255, 9, 9])
        png = image_data_to_png((2, 2, 8, False, 8, 3, pixels))
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height, depth, color = struct.unpack(">IIBB", png[16:26])
        self.assertEqual((width, height, depth, color), (2, 2, 8, 2))
        if Image:
            img = Image.open(io.BytesIO(png)).convert("RGB")
            self.assertEqual([img.getpixel(p) for p in ((0, 0), (1, 0), (0, 1), (1, 1))],
                             [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)])
        rgba = image_data_to_png((1, 1, 4, True, 8, 4, bytes([1, 2, 3, 4])))
        self.assertEqual(struct.unpack(">B", rgba[25:26])[0], 6)
        raw = zlib.decompress(rgba[rgba.index(b"IDAT") + 4:-16])
        self.assertEqual(raw, b"\x00\x01\x02\x03\x04")

    def test_bad_image_data_is_ignored(self):
        for data in ((2, 2, 6, False, 16, 3, bytes(12)), (2, 2, 6, False, 8, 3, bytes(5)), (2000, 1, 6000, False, 8, 3, bytes(6000)),
                     (1, 1, 3, False, 8, 2, bytes(3)), "no", None, (1, 2, 3)):
            self.assertIsNone(image_data_to_png(data), data)


class CenterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_notify_publishes_and_replaces(self):
        c = Center(self.tmp.name)
        first = notify(c, "Uno")
        second = notify(c, "Dos")
        self.assertEqual((first, second), (1, 2))
        self.assertEqual(notify(c, "Uno bis", replaces=first), first)
        self.assertEqual([i["summary"] for i in c.list()], ["Uno bis", "Dos"])
        kind, item = c.events[-1]
        self.assertEqual(kind, "notification")
        self.assertEqual((item["id"], item["app"], item["timeout"], item["urgency"]), (1, "Correo", 6000, 1))

    def test_actions_urgency_and_timeouts(self):
        c = Center(self.tmp.name)
        nid = notify(c, actions=["default", "Abrir", "ok", "<b>Aceptar</b>", "suelta"], hints={"urgency": 2})
        item = c.list()[0]
        self.assertEqual(item["actions"], [{"key": "default", "label": "Abrir"}, {"key": "ok", "label": "Aceptar"}])
        self.assertEqual((item["urgency"], item["timeout"]), (2, 0))          # crítico: no caduca solo
        many = notify(c, actions=[x for i in range(10) for x in (f"k{i}", f"L{i}")], hints={"urgency": "mucho"}, timeout=120000)
        item = next(i for i in c.list() if i["id"] == many)
        self.assertEqual((len(item["actions"]), item["urgency"], item["timeout"]), (6, 1, 60000))
        self.assertNotEqual(nid, many)

    def test_close_invoke_and_clear_reach_the_app(self):
        c = Center(self.tmp.name)
        a = notify(c, actions=["ok", "Aceptar"])
        self.assertFalse(c.invoke(a, "inventada"))
        self.assertTrue(c.invoke(a, "ok"))
        self.assertEqual(c.signals, [("ActionInvoked", (a, "ok")), ("NotificationClosed", (a, 2))])
        self.assertEqual(c.events[-1], ("notification.closed", {"id": a, "reason": 2}))
        resident = notify(c, actions=["ok", "Vale"], hints={"resident": True})
        c.invoke(resident, "ok")
        self.assertEqual([i["id"] for i in c.list()], [resident])            # «resident»: sigue ahí
        self.assertTrue(c.close(resident, 3))
        self.assertFalse(c.close(resident, 3))
        notify(c), notify(c)
        self.assertEqual(c.clear(), 2)
        self.assertEqual(c.list(), [])

    def test_icons(self):
        theme = Path(self.tmp.name) / "tema.png"
        theme.write_bytes(b"\x89PNG fake")
        c = Center(self.tmp.name, resolve_icon=lambda name: str(theme) if name == "firefox" else None,
                   resolve_desktop=lambda d: {"name": "Firefox", "_icon": None} if d == "firefox" else None)
        themed = notify(c, icon="firefox")
        self.assertEqual(c.icon_path(themed), theme)
        named = notify(c, app="", hints={"desktop-entry": "firefox"})
        self.assertEqual(c.list()[0]["app"], "Firefox")
        self.assertIsNone(c.icon_path(named))
        avatar = notify(c, hints={"image-data": (1, 1, 3, False, 8, 3, bytes([1, 2, 3]))})
        generated = c.icon_path(avatar)
        self.assertTrue(generated.is_file() and generated.parent == c.icon_dir)
        c.close(avatar, 2)
        self.assertFalse(generated.exists())                                 # el PNG generado se borra
        c.close(themed, 2)
        self.assertTrue(theme.exists())                                      # el del tema, no
        self.assertIsNone(c.icon_path(notify(c, icon="../../etc/passwd")))

    @unittest.skipUnless(os.name == "posix", "rutas absolutas POSIX")
    def test_absolute_icon_paths_must_be_images(self):
        c = Center(self.tmp.name)
        good = Path(self.tmp.name) / "icono.svg"
        good.write_text("<svg/>")
        secret = Path(self.tmp.name) / "secreto.txt"
        secret.write_text("no")
        self.assertEqual(c.icon_path(notify(c, icon=str(good))), good)
        self.assertEqual(c.icon_path(notify(c, icon=good.as_uri())), good)
        self.assertIsNone(c.icon_path(notify(c, icon=str(secret))))

    def test_old_items_are_dropped_with_their_icons(self):
        c = Center(self.tmp.name)
        first = notify(c, hints={"image-data": (1, 1, 3, False, 8, 3, bytes(3))})
        path = c.icon_path(first)
        for _ in range(MAX_ITEMS):
            notify(c)
        self.assertEqual(len(c.list()), MAX_ITEMS)
        self.assertNotIn(first, [i["id"] for i in c.list()])
        self.assertFalse(path.exists())


class DBusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.center = Center(self.tmp.name)
        self.server = DBusNotificationServer(self.center, modules=(object(), FakeGLib))

    def call(self, method, params=None):
        inv = Invocation()
        self.server.handle(None, ":1.42", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", method,
                           params, inv)
        return inv

    def test_methods(self):
        caps = self.call("GetCapabilities").value
        self.assertEqual((caps.sig, caps.value), ("(as)", (CAPABILITIES,)))
        self.assertNotIn("body-markup", CAPABILITIES)
        info = self.call("GetServerInformation").value
        self.assertEqual(info.value[0], "Oscar OS")
        self.assertEqual(info.value[3], "1.2")
        params = Variant("(susssasa{sv}i)", ("notify-send", 0, "", "Hola", "Desde D-Bus", ["ok", "Vale"], {"urgency": 1}, -1))
        nid = self.call("Notify", params).value
        self.assertEqual(nid.sig, "(u)")
        self.assertEqual(self.center.list()[0]["summary"], "Hola")
        self.assertIsNone(self.call("CloseNotification", Variant("(u)", (nid.value[0],))).error)
        self.assertEqual(self.center.signals[-1], ("NotificationClosed", (nid.value[0], 3)))
        self.assertEqual(self.call("Borrar").error[0], "org.freedesktop.DBus.Error.UnknownMethod")
        self.assertEqual(self.call("Notify", Variant("(s)", ("roto",))).error[0], "org.freedesktop.DBus.Error.Failed")

    def test_signals_and_conflict(self):
        sent = []

        class Conn:
            def emit_signal(self, dest, path, iface, name, variant):
                sent.append((path, iface, name, variant.sig, variant.value))

        self.server.conn = Conn()
        self.server.emit("ActionInvoked", (7, "ok"))
        self.assertEqual(sent, [("/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked",
                                 "(us)", (7, "ok"))])
        self.server._on_lost(None, "org.freedesktop.Notifications")
        self.assertEqual(self.center.server["status"], "conflict")
        self.assertIn("mako", self.center.server["error"])


if __name__ == "__main__":
    unittest.main()
