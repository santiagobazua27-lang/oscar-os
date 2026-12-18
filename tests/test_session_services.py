"""Bloqueo (hyprlock) y reposo (hypridle): configuraciones generadas y procesos que se lanzan."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from oscard import session_services
from oscard.compositor.hyprconf import render_hypridle, render_hyprlock
from oscard.session_services import IdleService, LockService
from oscard.system import SystemError_


class FakeProc:
    def __init__(self, args):
        self.args, self.running, self.terminated = args, True, False

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        self.running, self.terminated = False, True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.running = False


class Popen:
    def __init__(self):
        self.procs = []

    def __call__(self, args):
        proc = FakeProc(args)
        self.procs.append(proc)
        return proc


def which(name):
    return f"/usr/bin/{name}"


SETTINGS = {"lockAfter": 5, "suspendAfter": 20, "lockOnSuspend": True}


class LockIdleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rundir = Path(self.tmp.name) / "oscar-os"
        patcher = mock.patch.object(session_services, "IS_LINUX", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def services(self, backend="hyprland"):
        popen = Popen()
        lock = LockService(self.rundir, Path("/usr/local/lib/oscar-os"), backend, which=which, popen=popen)
        return lock, IdleService(self.rundir, lock, which=which, popen=popen), popen

    def test_lock_outside_hyprland_is_refused_with_a_reason(self):
        lock, idle, popen = self.services(backend=None)
        self.assertFalse(lock.info()["available"])
        with self.assertRaises(SystemError_) as ctx:
            lock.lock()
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("Hyprland", ctx.exception.message)
        idle.apply(SETTINGS)
        self.assertEqual(popen.procs, [])

    def test_lock_runs_hyprlock_with_generated_config(self):
        lock, _, popen = self.services()
        lock.lock()
        self.assertEqual(popen.procs[0].args, ["/usr/bin/hyprlock", "--config", str(self.rundir / "hyprlock.conf")])
        conf = (self.rundir / "hyprlock.conf").read_text(encoding="utf-8")
        self.assertIn("/usr/local/lib/oscar-os/shell/assets/brand/oscar-mark-512.png", conf)

    def test_idle_restarts_only_when_settings_change(self):
        _, idle, popen = self.services()
        idle.apply(SETTINGS)
        idle.apply(dict(SETTINGS))
        self.assertEqual(len(popen.procs), 1)
        self.assertEqual(popen.procs[0].args, ["/usr/bin/hypridle", "--config", str(self.rundir / "hypridle.conf")])
        idle.apply(dict(SETTINGS, lockAfter=1))
        self.assertEqual(len(popen.procs), 2)
        self.assertTrue(popen.procs[0].terminated)
        self.assertIn("timeout = 60", (self.rundir / "hypridle.conf").read_text(encoding="utf-8"))
        idle.stop()
        self.assertTrue(popen.procs[1].terminated)


class ConfigTextTests(unittest.TestCase):
    def test_hypridle_timeouts(self):
        text = render_hypridle(5, 20, True, "/run/user/1000/oscar-os/hyprlock.conf", dim=True)
        self.assertIn("lock_cmd = pidof hyprlock || hyprlock --config '/run/user/1000/oscar-os/hyprlock.conf'", text)
        self.assertIn("before_sleep_cmd = loginctl lock-session", text)
        for seconds, command in ((270, "brightnessctl -s set 15%"), (300, "loginctl lock-session"), (1200, "systemctl suspend")):
            self.assertRegex(text, rf"timeout = {seconds}\n\s+on-timeout = {command}")

    def test_hypridle_never(self):
        text = render_hypridle(0, 0, False, "/tmp/h.conf", dim=True)
        self.assertNotIn("listener", text)
        self.assertNotIn("before_sleep_cmd", text)

    def test_paths_are_quoted(self):
        text = render_hypridle(1, 0, True, "/tmp/con espacio/'raro'.conf", dim=False)
        self.assertIn("""hyprlock --config '/tmp/con espacio/'\\''raro'\\''.conf'""", text)
        self.assertNotIn("brightnessctl", text)

    def test_hyprlock_text(self):
        text = render_hyprlock("/opt/oscar")
        self.assertIn("path = /opt/oscar/shell/assets/brand/oscar-mark-512.png", text)
        self.assertIn("input-field", text)


if __name__ == "__main__":
    unittest.main()
