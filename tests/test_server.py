"""Servidor real en 127.0.0.1: autenticación, Host/Origin, estáticos, API, WebSocket y archivos."""

import base64
import http.client
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from oscard.config import Paths, SettingsError, SettingsStore
from oscard.files import FileError, FileService, seed_dev_home
from oscard.server import Context, OscarServer
from oscard.store import StoreService
from oscard.store.catalog_flathub import FlathubCatalog
from oscard.websocket import OP_TEXT, WebSocket, accept_key, encode_frame


def offline_opener(req, timeout):
    raise OSError("sin red en las pruebas")


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name)
        seed_dev_home(home)
        paths = Paths.for_home(home, dev=True)
        paths.ensure()
        store = StoreService(lambda *a: None, paths.data, lambda: "user", mode="browse",
                             flathub=FlathubCatalog(opener=offline_opener))
        cls.ctx = Context(paths, dev=True, store_mode="browse", store=store)
        store.ops._publish = cls.ctx.hub.publish
        cls.server = OscarServer(0, cls.ctx)
        cls.port = cls.ctx.port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.ctx.hub.stop()
        cls.tmp.cleanup()

    def request(self, method, path, body=None, headers=None, auth=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        if auth:
            h["Cookie"] = f"oscar_session_{self.port}={self.ctx.token}"
        if body is not None:
            h["Content-Type"] = "application/json"
            body = json.dumps(body)
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res, data

    def test_auth_required_and_login_cookie(self):
        res, _ = self.request("GET", "/api/session", auth=False)
        self.assertEqual(res.status, 401)
        res, _ = self.request("GET", "/?token=malo", auth=False)
        self.assertEqual(res.status, 403)
        res, _ = self.request("GET", f"/?token={self.ctx.token}", auth=False)
        self.assertEqual(res.status, 303)
        cookie = res.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        res, data = self.request("GET", "/api/session", auth=False, headers={"Authorization": f"Bearer {self.ctx.token}"})
        self.assertEqual(res.status, 200)
        self.assertTrue(json.loads(data)["ok"])

    def test_host_and_origin_checks(self):
        res, _ = self.request("GET", "/api/session", headers={"Host": "evil.example:80"})
        self.assertEqual(res.status, 400)
        res, _ = self.request("POST", "/api/files/mkdir", body={"path": "/", "name": "x"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(res.status, 403)
        res, _ = self.request("POST", "/api/files/mkdir", body={"path": "/", "name": "Desde test"},
                              headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(res.status, 200)

    def test_static_files_and_csp(self):
        res, data = self.request("GET", "/", auth=False)
        self.assertEqual(res.status, 200)
        self.assertIn("default-src 'self'", res.getheader("Content-Security-Policy"))
        self.assertIn(b"Oscar OS", data)
        res, _ = self.request("GET", "/js/main.js", auth=False)
        self.assertTrue(res.getheader("Content-Type").startswith("text/javascript"))
        for bad in ("/../oscard/server.py", "/%2e%2e/oscard/server.py", "/js/../../oscard/__init__.py"):
            res, _ = self.request("GET", bad, auth=False)
            self.assertIn(res.status, (400, 404), bad)

    def test_settings_validation(self):
        res, data = self.request("PUT", "/api/settings", body={"accent": "iris", "workspaces": 6})
        self.assertEqual(res.status, 200)
        self.assertEqual(json.loads(data)["workspaces"], 6)
        res, _ = self.request("PUT", "/api/settings", body={"workspaces": 99})
        self.assertEqual(res.status, 400)
        res, _ = self.request("PUT", "/api/settings", body={"nope": 1})
        self.assertEqual(res.status, 400)

    def test_store_endpoints_in_browse_mode(self):
        res, data = self.request("GET", "/api/store/status")
        self.assertEqual(json.loads(data)["mode"], "browse")
        res, data = self.request("GET", "/api/store/search?source=flathub&q=gimp")
        self.assertEqual(res.status, 503)  # sin red: error claro, no se inventa nada
        self.assertEqual(json.loads(data)["error"]["code"], "offline")
        res, _ = self.request("POST", "/api/store/ops", body={"source": "flathub", "action": "install", "app_id": "org.gimp.GIMP"})
        self.assertEqual(res.status, 409)
        res, _ = self.request("POST", "/api/store/ops", body={"source": "demo", "action": "install", "app_id": "--help"})
        self.assertEqual(res.status, 400)
        res, data = self.request("GET", "/api/store/home?source=demo")
        self.assertEqual(res.status, 200)
        self.assertTrue(json.loads(data)["sections"])

    def ws_connect(self, path, origin=True):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        lines = [f"GET {path} HTTP/1.1", f"Host: 127.0.0.1:{self.port}", "Upgrade: websocket", "Connection: Upgrade",
                 f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13", f"Cookie: oscar_session_{self.port}={self.ctx.token}"]
        if origin:
            lines.append(f"Origin: http://127.0.0.1:{self.port}")
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += sock.recv(1)
        return sock, head.decode(), key

    def read_frame(self, sock):
        b1, b2 = sock.recv(1)[0], sock.recv(1)[0]
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", sock.recv(2))[0]
        data = b""
        while len(data) < n:
            data += sock.recv(n - len(data))
        return b1 & 0x0F, data

    def test_websocket_events_and_origin(self):
        sock, head, key = self.ws_connect("/ws/events", origin=False)
        self.assertIn("403", head.split("\r\n")[0])
        sock.close()
        sock, head, key = self.ws_connect("/ws/events")
        self.assertIn("101", head.split("\r\n")[0])
        self.assertIn(accept_key(key), head)
        op, data = self.read_frame(sock)
        self.assertEqual(op, OP_TEXT)
        self.assertEqual(json.loads(data)["type"], "hello")
        self.ctx.hub.publish("prueba", {"x": 1})
        op, data = self.read_frame(sock)
        self.assertEqual(json.loads(data), {"type": "prueba", "data": {"x": 1}})
        sock.sendall(encode_frame(0x8, struct.pack("!H", 1000), mask=os.urandom(4)))
        sock.close()

    @unittest.skipIf(sys.platform.startswith("linux") or sys.platform == "darwin", "con PTY se prueba en test_terminal_pty")
    def test_terminal_reports_unavailable_without_pty(self):
        sock, head, _ = self.ws_connect("/ws/terminal?cols=80&rows=24")
        self.assertIn("101", head)
        op, data = self.read_frame(sock)
        self.assertEqual(json.loads(data)["t"], "unavailable")
        sock.close()

    @unittest.skipUnless(sys.platform.startswith("linux"), "requiere un PTY de Linux")
    def test_terminal_pty(self):
        sock, head, _ = self.ws_connect("/ws/terminal?cols=80&rows=24")
        self.assertIn("101", head)
        op, data = self.read_frame(sock)
        self.assertEqual(json.loads(data)["t"], "ready")
        sock.sendall(encode_frame(0x1, json.dumps({"t": "i", "d": "echo oscar-$((40+2))\n"}).encode(), mask=os.urandom(4)))
        out = b""
        for _ in range(50):
            op, data = self.read_frame(sock)
            if op == 0x2:
                out += data
            if b"oscar-42" in out:
                break
        self.assertIn(b"oscar-42", out)
        sock.close()


class DeviceAndNotificationRouteTests(unittest.TestCase):
    """Rutas de Wi‑Fi, sonido, Bluetooth, avisos y bloqueo, con dispositivos simulados inyectados
    (así nunca se toca el NetworkManager real aunque las pruebas corran en un Linux de verdad)."""

    @classmethod
    def setUpClass(cls):
        from oscard.devices import Devices
        from oscard.devices.audio import SimulatedAudio
        from oscard.devices.bluetooth import SimulatedBluetooth
        from oscard.devices.network import SimulatedNetwork
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name)
        seed_dev_home(home)
        paths = Paths.for_home(home, dev=True)
        store = StoreService(lambda *a: None, paths.data, lambda: "user", mode="demo",
                             flathub=FlathubCatalog(opener=offline_opener))
        devices = Devices(SimulatedNetwork(delay=0), SimulatedAudio(), SimulatedBluetooth(delay=0))
        cls.ctx = Context(paths, dev=True, store_mode="demo", store=store, devices=devices,
                          rundir=home / "run", notifications_mode="off")
        cls.server = OscarServer(0, cls.ctx)
        cls.port = cls.ctx.port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.ctx.hub.stop()
        cls.tmp.cleanup()

    request = ServerTests.request

    def call(self, method, path, body=None):
        res, data = self.request(method, path, body)
        return res.status, json.loads(data) if data else None

    def test_wifi(self):
        status, st = self.call("GET", "/api/network")
        self.assertEqual((status, st["simulated"], st["current"]), (200, True, "Casa de Oscar"))
        status, err = self.call("POST", "/api/network/connect", {"ssid": "Vecinos_5G", "password": "equivocada"})
        self.assertEqual((status, err["error"]["code"]), (409, "connect_failed"))
        status, err = self.call("POST", "/api/network/connect", {"ssid": "Vecinos_5G", "password": "corta"})
        self.assertEqual((status, err["error"]["code"]), (400, "bad_password"))
        status, st = self.call("POST", "/api/network/connect", {"ssid": "Vecinos_5G", "password": "oscar1234"})
        self.assertEqual((status, st["current"]), (200, "Vecinos_5G"))
        self.assertEqual(self.call("POST", "/api/network/wifi", {"on": "sí"})[0], 400)
        self.assertEqual(self.call("POST", "/api/network/connect", ["no", "es", "un", "objeto"])[0], 400)
        self.assertEqual(self.call("POST", "/api/network/forget", {"ssid": "Biblioteca Municipal"})[0], 404)

    def test_audio_and_quick_volume_follow_the_default_output(self):
        status, st = self.call("POST", "/api/audio/default", {"kind": "output", "id": "sim.auriculares"})
        self.assertEqual(status, 200)
        self.call("POST", "/api/audio/volume", {"kind": "output", "id": "sim.auriculares", "value": 33})
        status, controls = self.call("GET", "/api/system/controls")
        self.assertEqual((controls["volume"]["value"], controls["volume"]["simulated"]), (33, True))
        self.assertEqual(self.call("POST", "/api/audio/volume", {"kind": "output", "id": "nada", "value": 5})[0], 404)
        self.assertEqual(self.call("POST", "/api/audio/mute", {"kind": "input", "id": "sim.mic", "value": 1})[0], 400)

    def test_bluetooth(self):
        self.assertEqual(self.call("POST", "/api/bluetooth/device", {"action": "borrar", "address": "A0:B1:C2:D3:E4:01"})[0], 400)
        self.assertEqual(self.call("POST", "/api/bluetooth/device", {"action": "connect", "address": "rm -rf"})[0], 400)
        status, st = self.call("POST", "/api/bluetooth/device", {"action": "connect", "address": "A0:B1:C2:D3:E4:01"})
        self.assertEqual(status, 200)
        self.assertTrue(next(d for d in st["devices"] if d["address"] == "A0:B1:C2:D3:E4:01")["connected"])

    def test_notifications_and_lock(self):
        status, created = self.call("POST", "/api/notifications/test", {"kind": "mail"})
        self.assertEqual(status, 200)
        nid = created["id"]
        status, listing = self.call("GET", "/api/notifications")
        self.assertEqual(listing["server"]["status"], "inactive")
        item = next(i for i in listing["items"] if i["id"] == nid)
        self.assertEqual([a["key"] for a in item["actions"]], ["reply", "archive"])
        res, png = self.request("GET", f"/api/notifications/{nid}/icon")
        self.assertEqual((res.status, png[:4]), (200, b"\x89PNG"))
        self.assertIn("sandbox", res.getheader("Content-Security-Policy"))
        self.assertEqual(self.call("POST", f"/api/notifications/{nid}/action", {"key": "borrar"})[0], 404)
        self.assertEqual(self.call("POST", f"/api/notifications/{nid}/action", {"key": "reply"})[0], 200)
        self.assertEqual(self.call("GET", f"/api/notifications/{nid}/icon")[0], 404)
        self.assertEqual(self.call("POST", "/api/notifications/999/close")[1], {"ok": False})
        status, err = self.call("POST", "/api/system/lock")
        self.assertEqual((status, err["error"]["code"]), (409, "lock_unavailable"))
        session = self.call("GET", "/api/session")[1]
        self.assertFalse(session["lock"]["available"])
        self.assertEqual(session["notifications"]["status"], "inactive")

    def test_session_reports_the_fallback_modes(self):
        """Los lanzadores avisan si Hyprland no arrancó o si se dibuja sin aceleración 3D."""
        flags = ("OSCAR_SOFTWARE_RENDER", "OSCAR_HYPRLAND_FAILED")
        clean = {k: v for k, v in os.environ.items() if k not in flags}
        with mock.patch.dict(os.environ, clean, clear=True):
            session = self.call("GET", "/api/session")[1]
        self.assertEqual((session["software_render"], session["hyprland_failed"]), (False, False))
        with mock.patch.dict(os.environ, dict.fromkeys(flags, "1")):
            session = self.call("GET", "/api/session")[1]
        self.assertEqual((session["software_render"], session["hyprland_failed"]), (True, True))


class FileServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "home"
        seed_dev_home(self.root)
        self.fs = FileService(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_paths_never_escape_home(self):
        self.assertEqual(self.fs.list("/../../..")["path"], "/")
        for bad in ("..\\..", "/Documentos\x00", 5):
            with self.assertRaises(FileError):
                self.fs.resolve(bad)
        outside = Path(self.tmp.name) / "secreto.txt"
        outside.write_text("no", encoding="utf-8")
        try:
            os.symlink(outside, self.root / "enlace")
        except (OSError, NotImplementedError):
            self.skipTest("sin permisos para crear enlaces simbólicos")
        with self.assertRaises(FileError) as ctx:
            self.fs.read("/enlace")
        self.assertEqual(ctx.exception.code, "outside_home")

    def test_mkdir_rename_trash(self):
        self.fs.mkdir("/Documentos", "Nueva")
        with self.assertRaises(FileError):
            self.fs.mkdir("/Documentos", "Nueva")
        for bad in ("a/b", "..", "", "x" * 300):
            with self.assertRaises(FileError):
                self.fs.mkdir("/", bad)
        self.fs.rename("/Documentos/Nueva", "Renombrada")
        self.fs.trash("/Documentos/Renombrada")
        trash = self.root / ".local" / "share" / "Trash"
        self.assertTrue((trash / "files" / "Renombrada").is_dir())
        info = (trash / "info" / "Renombrada.trashinfo").read_text(encoding="utf-8")
        self.assertIn("[Trash Info]", info)
        self.assertIn("DeletionDate=", info)

    def test_text_preview(self):
        res = self.fs.read("/Documentos/Bienvenida.md")
        self.assertIn("Oscar OS", res["text"])
        self.assertFalse(res["truncated"])


class SettingsTests(unittest.TestCase):
    def test_persistence_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            store = SettingsStore(path)
            store.update({"theme": "light", "dockPinned": ["files", "files", "org.gimp.GIMP.desktop"]})
            self.assertEqual(SettingsStore(path).get("theme"), "light")
            self.assertEqual(SettingsStore(path).get("dockPinned"), ["files", "org.gimp.GIMP.desktop"])
            for bad in ({"theme": "neón"}, {"blur": True}, {"dockPinned": ["a b"]}, {"gaps": 100}):
                with self.assertRaises(SettingsError):
                    store.update(bad)


class WebSocketFramingTests(unittest.TestCase):
    def test_masked_fragmented_ping_close(self):
        a, b = socket.socketpair()
        try:
            ws = WebSocket(b.makefile("rb"), b)
            mask = os.urandom(4)
            a.sendall(encode_frame(0x1, "Hola ".encode(), fin=False, mask=mask))
            a.sendall(encode_frame(0x9, b"p", mask=mask))                 # ping en medio
            a.sendall(encode_frame(0x0, "Oscar 🌙".encode(), fin=True, mask=mask))
            self.assertEqual(ws.receive(), (OP_TEXT, "Hola Oscar 🌙"))
            pong = a.recv(16)
            self.assertEqual(pong[0] & 0x0F, 0xA)
            big = os.urandom(70000)
            a.sendall(encode_frame(0x2, big, mask=mask))
            self.assertEqual(ws.receive(), (0x2, big))
            a.sendall(encode_frame(0x1, b"sin mascara"))                  # el RFC exige máscara
            self.assertIsNone(ws.receive())
        finally:
            a.close()
            b.close()


if __name__ == "__main__":
    unittest.main()
