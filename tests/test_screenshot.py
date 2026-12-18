"""Capturas de pantalla (grim/slurp con dobles), oscarctl y atajos de Hyprland nuevos."""

import tempfile
import threading
import unittest
from pathlib import Path

from oscard import ctl
from oscard.compositor import hyprconf
from oscard.files import FileService
from oscard.screenshot import PNG_SIGNATURE, ScreenshotError, Screenshots, simulated_png


class FakeTools:
    def __init__(self, slurp="10,20 300x200\n", slurp_code=0, grim_ok=True):
        self.calls = []
        self.slurp, self.slurp_code, self.grim_ok = slurp, slurp_code, grim_ok

    def __call__(self, args, timeout=60, stdin=None):
        self.calls.append(list(args))
        if args[0] == "slurp":
            return self.slurp_code, self.slurp.encode(), b""
        if args[0] == "grim":
            if self.grim_ok:
                Path(args[-1]).write_bytes(simulated_png(80, 40))
            else:
                Path(args[-1]).write_bytes(b"no soy un png" * 10)
            return 0, b"", b""
        if args[0] == "wl-copy":
            return 0, b"", b""
        return 127, b"", b"desconocida"


class ScreenshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "Imágenes").mkdir()
        self.files = FileService(self.home)
        self.events = []
        self.done = threading.Event()

    def tearDown(self):
        self.tmp.cleanup()

    def publish(self, kind, data):
        self.events.append((kind, data))
        if kind.startswith("screenshot."):
            self.done.set()

    def shots(self, tools, which=("grim", "slurp", "wl-copy"), dev=False, window=None):
        s = Screenshots(self.files, self.publish, dev, active_window=lambda: window, runner=tools,
                        which=lambda name: f"/usr/bin/{name}" if name in which else None)
        return s

    def take(self, s, mode):
        s.start(mode)
        self.assertTrue(self.done.wait(5), "la captura no terminó")
        return self.events[-1]

    def test_full_screen_saves_verifies_and_copies(self):
        tools = FakeTools()
        kind, data = self.take(self.shots(tools), "full")
        self.assertEqual(kind, "screenshot.taken")
        self.assertTrue(data["path"].startswith("/Imágenes/Capturas de pantalla/Captura de pantalla "))
        self.assertTrue(data["clipboard"])
        self.assertFalse(data["simulated"])
        grim = [c for c in tools.calls if c[0] == "grim"][0]
        self.assertEqual(len(grim), 2)   # sin -g: toda la pantalla
        saved = self.home / data["path"].lstrip("/")
        self.assertEqual(saved.read_bytes()[:8], PNG_SIGNATURE)
        self.assertNotIn(":", saved.name)
        self.assertIn(["wl-copy", "--type", "image/png"], tools.calls)

    def test_region_uses_slurp_geometry_and_cancel_is_silent(self):
        tools = FakeTools()
        self.take(self.shots(tools), "region")
        self.assertIn(["grim", "-g", "10,20 300x200"], [c[:3] for c in tools.calls if c[0] == "grim"])
        self.done.clear()
        kind, _ = self.take(self.shots(FakeTools(slurp_code=1)), "region")
        self.assertEqual(kind, "screenshot.cancelled")

    def test_bad_geometry_never_reaches_grim(self):
        tools = FakeTools(slurp="10,20 300x200; rm -rf ~\n")
        kind, data = self.take(self.shots(tools), "region")
        self.assertEqual(kind, "screenshot.failed")
        self.assertFalse(any(c[0] == "grim" for c in tools.calls))

    def test_window_uses_the_compositor_geometry(self):
        tools = FakeTools()
        self.take(self.shots(tools, window=(5, 40, 800, 600)), "window")
        self.assertIn(["grim", "-g", "5,40 800x600"], [c[:3] for c in tools.calls if c[0] == "grim"])
        self.done.clear()
        kind, data = self.take(self.shots(FakeTools(), window=None), "window")
        self.assertEqual(kind, "screenshot.failed")
        self.assertIn("ventana activa", data["message"])

    def test_a_broken_image_is_reported_and_removed(self):
        kind, data = self.take(self.shots(FakeTools(grim_ok=False)), "full")
        self.assertEqual(kind, "screenshot.failed")
        folder = self.home / "Imágenes" / "Capturas de pantalla"
        self.assertEqual(list(folder.iterdir()), [])

    def test_without_grim_dev_mode_is_simulated_and_marked(self):
        tools = FakeTools()
        kind, data = self.take(self.shots(tools, which=(), dev=True), "full")
        self.assertEqual(kind, "screenshot.taken")
        self.assertTrue(data["simulated"])
        self.assertEqual(tools.calls, [])

    def test_without_grim_outside_dev_is_unavailable(self):
        s = self.shots(FakeTools(), which=())
        with self.assertRaises(ScreenshotError) as cm:
            s.start("full")
        self.assertEqual(cm.exception.code, "unavailable")
        with self.assertRaises(ScreenshotError):
            self.shots(FakeTools()).start("todo")


class CtlAndBindsTests(unittest.TestCase):
    def test_oscarctl_new_commands(self):
        self.assertEqual(ctl.build_request(["switcher", "prev"]), ("POST", "/api/shell/switcher", {"dir": -1}))
        self.assertEqual(ctl.build_request(["screenshot", "region"]), ("POST", "/api/screenshot", {"mode": "region"}))
        with self.assertRaises(ctl.CtlError):
            ctl.build_request(["screenshot", "$(reboot)"])

    def test_hyprland_binds_for_alt_tab_and_print(self):
        conf = hyprconf.render_conf("/usr/lib/oscar-os", "es")
        self.assertIn("bind = ALT, Tab, exec, oscarctl switcher next", conf)
        self.assertIn("bind = , Print, exec, oscarctl screenshot full", conf)
        self.assertIn("bind = $mod SHIFT, s, exec, oscarctl screenshot region", conf)
        lua = hyprconf.render_lua("/usr/lib/oscar-os", "es")
        self.assertIn('hl.bind("ALT + SHIFT + Tab", hl.dsp.exec_cmd("oscarctl switcher prev"))', lua)
        self.assertIn('hl.bind("Print", hl.dsp.exec_cmd("oscarctl screenshot full"))', lua)


if __name__ == "__main__":
    unittest.main()
