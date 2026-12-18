"""Pantalla de inicio: protocolo de greetd (con un greetd falso), usuarios y sesiones."""

import json
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path

from oscard.greetd import GreetdClient, LoginFlow, list_sessions, list_users


class FakeGreetd(threading.Thread):
    """Habla el protocolo de greetd por el otro extremo de un socketpair."""

    def __init__(self, sock, script):
        super().__init__(daemon=True)
        self.sock, self.script, self.seen = sock, list(script), []

    def run(self):
        try:
            while self.script:
                (n,) = struct.unpack("=I", self._read(4))
                msg = json.loads(self._read(n))
                self.seen.append(msg)
                reply = self.script.pop(0)
                data = json.dumps(reply(msg) if callable(reply) else reply).encode()
                self.sock.sendall(struct.pack("=I", len(data)) + data)
        except (OSError, ValueError):
            pass

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OSError("cerrado")
            buf += chunk
        return buf


SECRET = {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password: "}
OK = {"type": "success"}


def session(script):
    a, b = socket.socketpair()
    fake = FakeGreetd(b, script)
    fake.start()
    return LoginFlow(GreetdClient(sock=a)), fake


class FlowTests(unittest.TestCase):
    def test_password_then_start_session(self):
        flow, fake = session([SECRET, OK, OK])
        res = flow.login("ana", "secreta", ["oscar-hyprland-session"])
        fake.join(2)
        self.assertEqual(res, {"state": "started"})
        self.assertEqual(fake.seen, [
            {"type": "create_session", "username": "ana"},
            {"type": "post_auth_message_response", "response": "secreta"},
            {"type": "start_session", "cmd": ["oscar-hyprland-session"]},
        ])

    def test_wrong_password_cancels(self):
        flow, fake = session([SECRET, {"type": "error", "error_type": "auth_error", "description": "pam"}, OK])
        res = flow.login("ana", "mala", ["x"])
        fake.join(2)
        self.assertEqual(res["state"], "failed")
        self.assertIn("Contraseña incorrecta", res["message"])
        self.assertEqual(fake.seen[-1], {"type": "cancel_session"})

    def test_info_messages_and_a_second_factor(self):
        info = {"type": "auth_message", "auth_message_type": "info", "auth_message": "Tu contraseña caduca en 3 días"}
        otp = {"type": "auth_message", "auth_message_type": "visible", "auth_message": "Código: "}
        flow, fake = session([SECRET, info, otp, OK, OK])
        res = flow.login("ana", "secreta", ["x"])
        self.assertEqual(res["state"], "prompt")
        self.assertFalse(res["secret"])
        self.assertEqual(res["notes"], ["Tu contraseña caduca en 3 días"])
        self.assertEqual(flow.answer("123456"), {"state": "started"})
        fake.join(2)
        self.assertEqual(fake.seen[2], {"type": "post_auth_message_response"})   # info: sin respuesta
        self.assertEqual(fake.seen[3], {"type": "post_auth_message_response", "response": "123456"})


class DiscoveryTests(unittest.TestCase):
    def test_users_skip_system_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            passwd = Path(tmp) / "passwd"
            passwd.write_text("root:x:0:0:root:/root:/bin/bash\n"
                              "greeter:x:964:964::/var/lib/greeter:/usr/bin/nologin\n"
                              "ana:x:1000:1000:Ana Pérez,,,:/home/ana:/bin/bash\n"
                              "invitado:x:1001:1001::/home/invitado:/usr/sbin/nologin\n"
                              "nobody:x:65534:65534:Nobody:/:/usr/bin/nologin\n", encoding="utf-8")
            defs = Path(tmp) / "login.defs"
            defs.write_text("UID_MIN 1000\nUID_MAX 60000\n", encoding="utf-8")
            self.assertEqual(list_users(str(passwd), str(defs)), [{"name": "ana", "display": "Ana Pérez"}])

    def test_sessions_put_oscar_first_and_drop_field_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "hyprland.desktop").write_text("[Desktop Entry]\nName=Hyprland\nExec=Hyprland\n", encoding="utf-8")
            (d / "oscar.desktop").write_text("[Desktop Entry]\nName=Oscar OS\nExec=/usr/bin/oscar-session %U\n", encoding="utf-8")
            (d / "oscar-hyprland.desktop").write_text("[Desktop Entry]\nName=Oscar OS (Hyprland)\nExec=oscar-hyprland-session\n", encoding="utf-8")
            (d / "oculta.desktop").write_text("[Desktop Entry]\nName=X\nExec=x\nHidden=true\n", encoding="utf-8")
            sessions = list_sessions([str(d)])
            self.assertEqual([s["id"] for s in sessions], ["oscar-hyprland.desktop", "oscar.desktop", "hyprland.desktop"])
            self.assertEqual(sessions[1]["cmd"], ["/usr/bin/oscar-session"])


if __name__ == "__main__":
    unittest.main()
