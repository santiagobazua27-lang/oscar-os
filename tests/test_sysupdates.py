"""Actualizaciones del sistema con PackageKit (bus D-Bus falso que emite las señales)."""

import tempfile
import time
import unittest
from pathlib import Path

from oscard.config import SettingsStore
from oscard.devices.common import DeviceError
from oscard.sysupdates import FILTER_NONE, FLAG_ONLY_TRUSTED, PackageKitUpdates, parse_package_id

PKGS = [(8, "firefox;133.0;x86_64;updates", "Navegador"), (6, "mesa;24.3;x86_64;updates", "Gráficos"),
        (9, "kernel;6.12;x86_64;updates", "Bloqueada")]


class V:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value


class FakeGLib:
    Variant = V


class FakeGio:
    class DBusCallFlags:
        NONE = 0
        ALLOW_INTERACTIVE_AUTHORIZATION = 2

    class DBusSignalFlags:
        NONE = 0


class Loop:
    @staticmethod
    def call_soon(fn):
        fn()


class FakePK:
    def __init__(self, exit_code=1, leave=()):
        self.exit_code, self.leave = exit_code, set(leave)
        self.subs, self.calls, self.n = {}, [], 0
        self.updated = False

    def signal_subscribe(self, sender, iface, member, path, arg0, flags, cb, data):
        self.subs[path] = cb
        return len(self.subs)

    def signal_unsubscribe(self, sub):
        pass

    def emit(self, path, name, *args):
        self.subs[path](None, None, path, None, name, V("", args))

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancel):
        self.calls.append((method, params.value if params is not None else None, flags))
        if method in ("NameHasOwner",):
            return V("(b)", (True,))
        if method == "CreateTransaction":
            self.n += 1
            return V("(o)", (f"/tx/{self.n}",))
        if method == "RefreshCache":
            self.emit(path, "Finished", 1, 10)
        elif method == "GetUpdates":
            for info, pid, summary in PKGS:
                if not self.updated or pid in self.leave:
                    self.emit(path, "Package", info, pid, summary)
            self.emit(path, "Finished", 1, 10)
        elif method == "UpdatePackages":
            self.updated = True
            self.emit(path, "RequireRestart", 4, "linux")
            self.emit(path, "Finished", self.exit_code, 2000)
        elif method == "Get":
            return V("(v)", (55,))
        return V("()", ())


class SysUpdatesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = SettingsStore(Path(self.tmp.name) / "s.json")
        self.events = []

    def tearDown(self):
        self.tmp.cleanup()

    def svc(self, bus):
        return PackageKitUpdates(self.settings, lambda t, d: self.events.append((t, d)), bus=bus,
                                 modules=(FakeGio, FakeGLib), loop=Loop())

    def wait_op(self, s):
        for _ in range(200):
            if s.op and s.op["state"] != "running":
                return s.op
            time.sleep(0.01)
        self.fail("la actualización no terminó")

    def test_check_lists_updates_except_blocked(self):
        bus = FakePK()
        st = self.svc(bus).check()
        self.assertEqual([(u["name"], u["severity"]) for u in st["updates"]], [("firefox", "security"), ("mesa", "bugfix")])
        self.assertIn(("GetUpdates", (FILTER_NONE,), 2), bus.calls)
        hints = [c for c in bus.calls if c[0] == "SetHints"][0][1][0]
        self.assertIn("interactive=true", hints)

    def test_update_is_verified_and_reports_restart(self):
        bus = FakePK()
        s = self.svc(bus)
        s.check()
        s.update()
        op = self.wait_op(s)
        self.assertEqual(op["state"], "done", op)
        self.assertTrue(op["restart"])
        self.assertIn("Reinicia", op["message"])
        upd = [c for c in bus.calls if c[0] == "UpdatePackages"][0]
        self.assertEqual(upd[1], (FLAG_ONLY_TRUSTED, ["firefox;133.0;x86_64;updates", "mesa;24.3;x86_64;updates"]))

    def test_packages_still_pending_are_an_error(self):
        s = self.svc(FakePK(leave={"mesa;24.3;x86_64;updates"}))
        s.check()
        s.update()
        op = self.wait_op(s)
        self.assertEqual(op["state"], "error")
        self.assertIn("1 paquetes", op["error"])

    def test_failure_and_nothing_to_do(self):
        s = self.svc(FakePK(exit_code=2))
        with self.assertRaises(DeviceError):
            s.update()                       # sin buscar antes no hay nada que actualizar
        s.check()
        s.update()
        self.assertEqual(self.wait_op(s)["state"], "error")

    def test_package_id(self):
        self.assertEqual(parse_package_id("vim;9.1;x86_64;arch")["name"], "vim")


if __name__ == "__main__":
    unittest.main()
