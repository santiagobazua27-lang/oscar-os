"""Backend libflatpak contra el doble de API de tests/fake_flatpak.py.

Comprueba la lógica de oscard (refs, señales, progreso, errores, cancelación y
verificación). No prueba libflatpak real: eso queda pendiente en Linux.
"""

import threading
import time
import unittest

from oscard.store.backend_flatpak import FlatpakBackend
from oscard.store.ops import Cancelled, Operation, OperationManager, OpError
from tests import fake_flatpak as ff


def make_backend(user=None, system=None, scope="user"):
    user = user or ff.Installation("user")
    modules = ff.make_modules(user, system)
    return FlatpakBackend(lambda: scope, modules=modules, fetch=lambda url: b"[Flatpak Repo]\nUrl=https://dl.flathub.org/repo/\n"), user


class Reporter:
    def __init__(self):
        self.calls = []

    def __call__(self, **kw):
        self.calls.append(kw)


class FlatpakBackendTests(unittest.TestCase):
    def setUp(self):
        ff.Transaction.fail_on = None
        ff.Transaction.cancel_at = None

    def test_install_uses_documented_ref_and_reports_progress(self):
        backend, user = make_backend()
        op = Operation("install", "org.example.Editor", "flathub", "Editor")
        rep = Reporter()
        backend.run(op, rep)
        tx = ff.Transaction.last
        self.assertIn(("install", "flathub", "app/org.example.Editor/x86_64/stable"), tx.calls)
        self.assertTrue(tx.no_interaction)
        progresses = [c["progress"] for c in rep.calls if "progress" in c]
        self.assertEqual(progresses, sorted(progresses))      # el progreso global no retrocede
        self.assertAlmostEqual(progresses[-1], 100.0)
        phases = [c.get("phase", "") for c in rep.calls]
        self.assertTrue(any("Instalando org.example.Editor (2/2)" in p for p in phases))
        self.assertTrue(backend.verify(op))

    def test_new_remotes_are_never_added_automatically(self):
        backend, _ = make_backend()
        backend.run(Operation("install", "org.example.Editor", "flathub", None), Reporter())
        handler = ff.Transaction.last.handlers["add-new-remote"]
        self.assertFalse(handler(None, 0, "org.example.Editor", "otro", "https://ejemplo.invalid/repo"))

    def test_fatal_error_is_reported_with_friendly_message(self):
        backend, _ = make_backend()
        ff.Transaction.fail_on = "org.example.Big"
        op = Operation("install", "org.example.Big", "flathub", None)
        with self.assertRaises(OpError) as ctx:
            backend.run(op, Reporter())
        self.assertEqual(ctx.exception.code, "out_of_space")
        self.assertIn("espacio", ctx.exception.message)
        self.assertEqual(ctx.exception.detail, "Not enough disk space")
        self.assertFalse(backend.verify(op))

    def test_cancel_raises_cancelled_and_nothing_is_installed(self):
        backend, _ = make_backend()
        ff.Transaction.cancel_at = 50
        op = Operation("install", "org.example.Editor", "flathub", None)
        with self.assertRaises(Cancelled):
            backend.run(op, Reporter())
        self.assertFalse(backend.verify(op))

    def test_uninstall_and_update_use_installed_ref(self):
        user = ff.Installation("user", refs=[ff.InstalledRef("org.example.Notes", commit="old", latest="new")])
        backend, _ = make_backend(user)
        self.assertTrue(backend.installed()["org.example.Notes"]["id"])
        backend.check_updates()
        self.assertTrue(backend.installed()["org.example.Notes"]["update"])
        up = Operation("update", "org.example.Notes", "flathub", None)
        backend.run(up, Reporter())
        self.assertIn(("update", "app/org.example.Notes/x86_64/stable"), ff.Transaction.last.calls)
        self.assertTrue(backend.verify(up))
        rm = Operation("uninstall", "org.example.Notes", "flathub", None)
        backend.run(rm, Reporter())
        self.assertTrue(backend.verify(rm))
        self.assertNotIn("org.example.Notes", backend.installed())

    def test_install_without_flathub_in_scope_fails_clearly(self):
        user = ff.Installation("user", remotes=[])
        system = ff.Installation("system")
        backend, _ = make_backend(user, system, scope="user")
        with self.assertRaises(OpError) as ctx:
            backend.run(Operation("install", "org.example.Editor", "flathub", None), Reporter())
        self.assertEqual(ctx.exception.code, "flathub_missing")
        status = backend.status()
        self.assertTrue(status["flathub_configured"])  # el sistema sí lo tiene
        backend.setup_flathub_user()
        self.assertEqual(user.added_remotes[0].get_name(), "flathub")

    def test_already_installed_and_not_installed(self):
        user = ff.Installation("user", refs=[ff.InstalledRef("org.example.Notes")])
        backend, _ = make_backend(user)
        with self.assertRaises(OpError) as ctx:
            backend.run(Operation("install", "org.example.Notes", "flathub", None), Reporter())
        self.assertEqual(ctx.exception.code, "already_installed")
        with self.assertRaises(OpError) as ctx:
            backend.run(Operation("uninstall", "org.example.Missing", "flathub", None), Reporter())
        self.assertEqual(ctx.exception.code, "not_installed")

    def test_full_flow_through_operation_manager(self):
        backend, _ = make_backend()
        events = []
        done = threading.Event()

        def publish(kind, data):
            events.append((kind, data))
            if kind == "store.changed":
                done.set()

        manager = OperationManager(publish, {"flathub": backend})
        manager.submit("install", "org.example.Editor", "flathub", "Editor")
        self.assertTrue(done.wait(5))
        final = [d for k, d in events if k == "store.op"][-1]
        self.assertEqual(final["state"], "succeeded")
        self.assertTrue(final["verified"])
        revs = [d["rev"] for k, d in events if k == "store.op"]
        self.assertEqual(revs, sorted(revs))
        self.assertEqual(backend.version(), "1.16.0")


if __name__ == "__main__":
    unittest.main()
