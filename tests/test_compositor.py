"""Fase 2: compositor (Hyprland con IPC simulado, compositor simulado), configuración,
oscarctl, rutas del servidor y mensajes del anfitrión GTK.

El IPC de Hyprland se simula: estas pruebas verifican la lógica de oscard y las órdenes
que envía, no el comportamiento de un Hyprland real (pendiente en Linux).
"""

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from oscard import ctl
from oscard.compositor import hyprconf
from oscard.compositor.hyprland import ClassicDialect, HyprlandCompositor, LuaDialect, parse_version
from oscard.compositor.simulated import SimulatedCompositor
from oscard.compositor.state import AppResolver, WMError, norm_address
from oscard.config import Paths
from oscard.files import seed_dev_home
from oscard.server import Context, OscarServer
from oscard.store import StoreService
from oscard.store.catalog_flathub import FlathubCatalog
from shellhost.oscar_shell_host import parse_message

SYSTEM_APPS = [{"id": "org.mozilla.firefox.desktop", "name": "Firefox", "icon": "/api/apps/icon?id=x", "wmclass": None,
                "flatpak": "org.mozilla.firefox"},
               {"id": "org.gnome.Calculator.desktop", "name": "Calculadora", "icon": None, "wmclass": None, "flatpak": None}]


class FakeHypr:
    """IPC de Hyprland en memoria: responde a j/… y registra las órdenes."""

    def __init__(self, version="v0.57.2", accept=("classic", "lua")):
        self.version = version
        self.accept = accept
        self.sent = []
        self.layout = "master"
        self.clients = [
            {"address": "0x55AA01", "mapped": True, "workspace": {"id": 1, "name": "1"}, "floating": False,
             "class": "org.oscaros.Files", "title": "Documentos — Archivos", "fullscreen": 0, "focusHistoryID": 1},
            {"address": "0x55aa02", "mapped": True, "workspace": {"id": 1, "name": "1"}, "floating": False,
             "class": "org.mozilla.firefox", "title": "Firefox", "fullscreen": 1, "focusHistoryID": 0},
            {"address": "0x55aa03", "mapped": True, "workspace": {"id": -98, "name": "special:oscar-minimizadas"},
             "floating": True, "class": "kitty", "title": "kitty", "fullscreen": 0, "focusHistoryID": 2},
            {"address": "0x55aa04", "mapped": False, "workspace": {"id": 2, "name": "2"}, "class": "oculta", "title": ""},
        ]

    def request(self, payload):
        if payload == "j/version":
            return json.dumps({"tag": self.version})
        if payload == "j/clients":
            return json.dumps(self.clients)
        if payload == "j/activeworkspace":
            return json.dumps({"id": 1, "name": "1"})
        if payload == "j/activewindow":
            return json.dumps({"address": "0x55aa02"})
        if payload.startswith("j/getoption"):
            return json.dumps({"option": "general:layout", "str": self.layout})
        self.sent.append(payload)
        lua = payload.startswith("dispatch hl.") or payload.startswith("eval hl.")
        return "ok" if ("lua" if lua else "classic") in self.accept else "unknown request"

    def events(self):
        return iter(())


def hypr(version="v0.57.2", accept=("classic", "lua"), dialect=None):
    fake = FakeHypr(version, accept)
    events = []
    comp = HyprlandCompositor(lambda k, d: events.append((k, d)), AppResolver(lambda: SYSTEM_APPS),
                              lambda app, q: events.append(("spawn", app, q)), lambda: 4, fake,
                              dialect=dialect, listen=False)
    return comp, fake, events


class HyprlandTests(unittest.TestCase):
    def test_dialect_by_version(self):
        self.assertIsInstance(hypr("v0.57.2")[0].dialect, LuaDialect)
        self.assertIsInstance(hypr("v0.45.2-b1")[0].dialect, ClassicDialect)
        self.assertEqual(parse_version("v0.55.1"), (0, 55, 1))

    def test_state_normalization(self):
        comp, _, events = hypr()
        st = comp.refresh()
        ids = [w["id"] for w in st["windows"]]
        self.assertEqual(ids, ["55aa01", "55aa02", "55aa03"])          # sin 0x, en minúsculas, sin las no mapeadas
        files, firefox, kitty = st["windows"]
        self.assertEqual(files["app"], {"id": "files", "kind": "internal", "name": "Archivos", "icon": "assets/icons/files.svg"})
        self.assertEqual(firefox["app"]["id"], "org.mozilla.firefox.desktop")
        self.assertTrue(firefox["maximized"])
        self.assertTrue(kitty["minimized"] and kitty["app"]["kind"] == "native")
        self.assertEqual(st["focused"], "55aa02")
        self.assertEqual(st["oscar_layout"], "tile")
        self.assertEqual(st["workspaces"][0], {"id": 1, "windows": 2})
        self.assertEqual(events[-1][0], "wm.state")

    def test_lua_commands(self):
        comp, fake, _ = hypr("v0.57.2")
        comp.action({"action": "workspace", "ws": 3})
        comp.action({"action": "move", "id": "55AA01", "ws": 2})
        comp.action({"action": "minimize", "id": "0x55aa01"})
        comp.action({"action": "layout", "name": "monocle"})
        self.assertEqual(fake.sent, [
            'dispatch hl.dsp.focus({ workspace = "3" })',
            'dispatch hl.dsp.window.move({ window = "address:0x55aa01", workspace = "2", follow = false })',
            'dispatch hl.dsp.window.move({ window = "address:0x55aa01", workspace = "special:oscar-minimizadas", follow = false })',
            'eval hl.config({ ["general.layout"] = "monocle" })',
        ])

    def test_classic_commands_and_restore_origin(self):
        comp, fake, _ = hypr("v0.45.0")
        comp.action({"action": "minimize", "id": "55aa01"})     # estaba en el espacio 1
        comp.action({"action": "restore", "id": "55aa01"})
        comp.action({"action": "maximize", "id": "55aa01"})
        comp.action({"action": "ratio", "delta": 0.05})
        self.assertEqual(fake.sent, [
            "dispatch movetoworkspacesilent special:oscar-minimizadas,address:0x55aa01",
            "dispatch movetoworkspace 1,address:0x55aa01",
            "dispatch focuswindow address:0x55aa01", "dispatch fullscreen 1",
            "dispatch layoutmsg mfact +0.05",
        ])

    def test_dialect_fallback_is_remembered(self):
        comp, fake, _ = hypr("v0.57.2", accept=("classic",))   # versión nueva configurada en hyprlang
        comp.action({"action": "workspace", "ws": 2})
        self.assertEqual(fake.sent, ['dispatch hl.dsp.focus({ workspace = "2" })', "dispatch workspace 2"])
        self.assertIsInstance(comp.dialect, ClassicDialect)
        comp.action({"action": "workspace", "ws": 3})
        self.assertEqual(fake.sent[-1], "dispatch workspace 3")

    def test_rejected_and_invalid_orders(self):
        comp, fake, _ = hypr("v0.57.2", accept=())
        with self.assertRaises(WMError) as ctx:
            comp.action({"action": "workspace", "ws": 2})
        self.assertEqual(ctx.exception.code, "compositor_error")
        comp, fake, _ = hypr()
        for body in ({"action": "workspace", "ws": 0}, {"action": "workspace", "ws": "2; exec rm"},
                     {"action": "move", "id": "0xZZ", "ws": 1}, {"action": "focus", "id": "abc"},
                     {"action": "layout", "name": "spiral"}, {"action": "ratio", "delta": 3},
                     {"action": "exec", "cmd": "rm -rf /"}):
            with self.assertRaises(WMError, msg=body):
                comp.action(body)
        self.assertEqual(fake.sent, [])
        with self.assertRaises(WMError):
            norm_address("0x12;dispatch exit")


class SimulatedTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.comp = SimulatedCompositor(lambda k, d: self.events.append((k, d)), AppResolver(lambda: SYSTEM_APPS),
                                        lambda *a: None, lambda: 4)

    def test_open_single_instance_and_tiling_actions(self):
        c = self.comp
        c.open_internal("files")
        c.open_internal("terminal")
        st = c.open_internal("store", {"view": "search", "query": "gimp", "evil": "x"})
        self.assertEqual([w["app"]["id"] for w in st["windows"]], ["files", "terminal", "store"])
        st = c.open_internal("store", {"view": "installed"})           # una sola instancia: se enfoca
        self.assertEqual(len(st["windows"]), 3)
        self.assertIn(("app.props", {"app": "store", "props": {"view": "installed"}}), self.events)
        store = st["windows"][2]["id"]
        c.action({"action": "promote"})
        self.assertEqual(c.state()["windows"][0]["app"]["id"], "store")
        c.action({"action": "move", "id": store, "ws": 2})
        self.assertEqual(c.state()["focused"], st["windows"][1]["id"])  # el foco pasa a otra ventana del espacio 1
        c.action({"action": "layout", "next": True})
        self.assertEqual(c.state()["layout"], "scrolling")
        c.action({"action": "ratio", "delta": -0.05})
        self.assertEqual(c.state()["ratio"], 0.5)
        term = next(w["id"] for w in c.state()["windows"] if w["app"]["id"] == "terminal")
        c.action({"action": "minimize", "id": term})
        self.assertTrue(next(w for w in c.state()["windows"] if w["id"] == term)["minimized"])
        c.action({"action": "restore", "id": term})
        c.action({"action": "close", "id": term})
        self.assertEqual(len(c.state()["windows"]), 2)
        with self.assertRaises(WMError):
            c.open_internal("calculadora")


class HyprconfTests(unittest.TestCase):
    def test_classic_config(self):
        text = hyprconf.render_conf("/usr/lib/oscar-os", "es", (0, 50, 0))
        self.assertIn("exec-once = '/usr/lib/oscar-os/session/oscar-hyprland-start'", text)
        self.assertIn("bind = $mod, space, exec, oscarctl panel command", text)
        self.assertIn("bind = $mod SHIFT, 9, movetoworkspacesilent, 9", text)
        self.assertIn("layerrule = blur, ^(oscar-(topbar|dock|overlay))$", text)
        self.assertIn("    shadow {", text)
        self.assertIn("kb_layout = es", text)
        self.assertIn("    drop_shadow = true", hyprconf.render_conf("/o", "us", (0, 41, 2)))

    def test_lua_config(self):
        text = hyprconf.render_lua("/usr/lib/oscar-os", "es", (0, 57, 2))
        self.assertIn('hl.bind("SUPER + space", hl.dsp.exec_cmd("oscarctl panel command"))', text)
        self.assertIn('hl.bind("SUPER + SHIFT + 9", hl.dsp.window.move({ workspace = "9", follow = false }))', text)
        self.assertIn('["general.col.active_border"] = 0xee2f8cff', text)
        self.assertIn("hl.layer_rule({ name = \"oscar-blur\"", text)
        self.assertIn('hl.on("hyprland.start", function() hl.exec_cmd("\'/usr/lib/oscar-os/session/oscar-hyprland-start\'") end)', text)
        self.assertEqual(text.count("hl.bind("), len(hyprconf.BINDS) + 18 + len(hyprconf.MEDIA_BINDS))

    def test_format_choice(self):
        self.assertEqual(hyprconf.choose_format((0, 57, 2)), "lua")
        self.assertEqual(hyprconf.choose_format((0, 55, 4)), "conf")
        self.assertEqual(hyprconf.choose_format(None), "conf")
        self.assertRegex(hyprconf.detect_kb_layout(), r"^[a-z]{2,8}")

    def test_keyboard_layout_from_the_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            debian, vconsole = Path(tmp) / "keyboard", Path(tmp) / "vconsole.conf"
            debian.write_text('XKBMODEL="pc105"\nXKBLAYOUT="latam"\n', encoding="utf-8")
            vconsole.write_text("KEYMAP=es\nXKBLAYOUT=es,us\n", encoding="utf-8")
            self.assertEqual(hyprconf.detect_kb_layout((str(debian), str(vconsole))), "latam")
            self.assertEqual(hyprconf.detect_kb_layout((str(Path(tmp) / "no-existe"), str(vconsole))), "es,us")
            self.assertEqual(hyprconf.detect_kb_layout((str(Path(tmp) / "no-existe"),)), "us")


class CtlTests(unittest.TestCase):
    def test_build_request(self):
        self.assertEqual(ctl.build_request(["panel", "command"]), ("POST", "/api/shell/panel", {"panel": "command", "toggle": True}))
        self.assertEqual(ctl.build_request(["open", "files"]), ("POST", "/api/wm/open", {"app": "files"}))
        self.assertEqual(ctl.build_request(["layout", "next"])[2], {"action": "layout", "next": True})
        self.assertEqual(ctl.build_request(["workspace", "3"])[2], {"action": "workspace", "ws": 3})
        for bad in ([], ["open", "firefox; rm -rf ~"], ["panel", "x"], ["workspace", "-1"], ["exec", "ls"]):
            with self.assertRaises(ctl.CtlError):
                ctl.build_request(bad)

    def test_read_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "url"
            p.write_text("http://127.0.0.1:4321/?token=abc123\n", encoding="utf-8")
            self.assertEqual(ctl.read_access(p), (4321, "abc123"))
            p.write_text("http://evil.example:80/?token=abc", encoding="utf-8")
            with self.assertRaises(ctl.CtlError):
                ctl.read_access(p)


class HostMessageTests(unittest.TestCase):
    def test_parse_message(self):
        self.assertEqual(parse_message('{"type":"input","rects":[[0,0,100.4,20],[1,2,3]]}'),
                         {"type": "input", "rects": [[0, 0, 100, 20]]})
        self.assertEqual(parse_message('{"type":"keyboard","mode":"exclusive"}'),
                         {"type": "keyboard", "mode": "exclusive", "watch": False})
        self.assertEqual(parse_message('{"type":"keyboard","mode":"exclusive","watch":"alt"}')["watch"], True)
        self.assertEqual(parse_message('{"type":"keyboard","mode":"none","watch":"<script>"}')["watch"], False)
        self.assertEqual(parse_message('{"type":"exclusive","value":76}'), {"type": "exclusive", "value": 76})
        for bad in ("no json", "[]", '{"type":"keyboard","mode":"root"}', '{"type":"exclusive","value":-1}',
                    '{"type":"exec","cmd":"rm"}', '{"type":"input","rects":' + json.dumps([[0, 0, 1, 1]] * 40) + "}"):
            self.assertIsNone(parse_message(bad), bad)


class ServerCompositorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name)
        seed_dev_home(home)
        paths = Paths.for_home(home, dev=True)
        paths.ensure()
        store = StoreService(lambda *a: None, paths.data, lambda: "user", mode="demo",
                             flathub=FlathubCatalog(opener=lambda *a, **k: None))
        cls.ctx = Context(paths, dev=True, store_mode="demo", store=store, compositor_mode="simulated")
        cls.server = OscarServer(0, cls.ctx)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.ctx.hub.stop()
        cls.tmp.cleanup()

    def call(self, method, path, body=None, auth=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.ctx.port, timeout=10)
        headers = {"Host": f"127.0.0.1:{self.ctx.port}"}
        if auth:
            headers["Authorization"] = f"Bearer {self.ctx.token}"
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        return res, (json.loads(raw) if raw and res.getheader("Content-Type", "").startswith("application/json") else None)

    def test_wm_routes_and_shared_panel(self):
        res, st = self.call("POST", "/api/wm/open", {"app": "terminal"})
        self.assertEqual(res.status, 200)
        self.assertEqual(st["backend"], "simulated")
        self.assertEqual(st["windows"][-1]["app"]["id"], "terminal")
        res, st = self.call("POST", "/api/wm/action", {"action": "workspace", "ws": 2})
        self.assertEqual(st["active"], 2)
        res, err = self.call("POST", "/api/wm/action", {"action": "workspace", "ws": 42})
        self.assertEqual(res.status, 400)
        res, err = self.call("POST", "/api/wm/open", {"app": "../../bin/sh"})
        self.assertEqual(res.status, 404)
        res, p = self.call("POST", "/api/shell/panel", {"panel": "command", "toggle": True})
        self.assertEqual(p["panel"], "command")
        res, p = self.call("POST", "/api/shell/panel", {"panel": "command", "toggle": True})
        self.assertIsNone(p["panel"])
        res, _ = self.call("POST", "/api/shell/panel", {"panel": "<script>"})
        self.assertEqual(res.status, 400)
        res, s = self.call("GET", "/api/session")
        self.assertEqual(s["compositor"], "simulated")

    def test_login_next_is_local_only(self):
        for target, expected in (("/?surface=topbar", "/?surface=topbar"), ("//evil.example/", "/"),
                                 ("https://evil.example/", "/"), ("/\\evil", "/")):
            from urllib.parse import quote
            res, _ = self.call("GET", f"/?token={self.ctx.token}&next={quote(target)}", auth=False)
            self.assertEqual(res.status, 303)
            self.assertEqual(res.getheader("Location"), expected, target)


if __name__ == "__main__":
    unittest.main()
