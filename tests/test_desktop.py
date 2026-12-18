"""Pantallas (con confirmación), luz nocturna con horario y opciones de teclado y ratón."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from oscard.compositor.hyprland import ClassicDialect, LuaDialect
from oscard.config import SettingsStore
from oscard.displays import DisplayError, Displays, parse_mode, suggested_scale
from oscard.inputs import input_options
from oscard.nightlight import NightLight, in_window


class Settings(SettingsStore):
    def __init__(self, tmp):
        super().__init__(Path(tmp) / "settings.json")


class DisplaysTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(self.tmp.name)
        self.events = []
        self.d = Displays(None, self.settings, lambda t, x: self.events.append((t, x)), dev=True)
        import oscard.displays as mod
        self._old = mod.REVERT_SECONDS
        mod.REVERT_SECONDS = 60

    def tearDown(self):
        import oscard.displays as mod
        mod.REVERT_SECONDS = self._old
        if self.d._pending:
            self.d._pending[1].cancel()
        self.tmp.cleanup()

    def cfg(self, **over):
        base = {"eDP-1": {"enabled": True, "mode": "1920x1200@60", "position": [0, 0], "scale": 1.2, "transform": 0},
                "HDMI-A-1": {"enabled": True, "mode": "2560x1440@75", "position": [1536, 0], "scale": 1.0, "transform": 0}}
        base.update(over)
        return base

    def test_state_is_simulated_with_suggested_scales(self):
        st = self.d.state()
        self.assertTrue(st["available"] and st["simulated"])
        names = [m["name"] for m in st["monitors"]]
        self.assertEqual(names, ["eDP-1", "HDMI-A-1"])
        self.assertEqual(st["monitors"][0]["logical"], [1600, 1000])   # 2560x1600 a 160 %
        self.assertEqual(st["monitors"][0]["scales"], [1.0, 1.25, 1.6, 2.0, 2.5])

    def test_apply_then_confirm_saves(self):
        st = self.d.apply(self.cfg())
        self.assertTrue(st["pending"])
        self.assertEqual(st["monitors"][0]["width"], 1920)
        self.d.confirm()
        saved = self.settings.get("monitors")
        self.assertEqual(saved["HDMI-A-1"]["mode"], "2560x1440@75")
        self.assertEqual(saved["eDP-1"]["scale"], 1.2)
        self.assertIn(("displays.changed", {"pending": False, "confirmed": True}), self.events)

    def test_revert_restores_the_previous_mode(self):
        self.d.apply(self.cfg())
        st = self.d.revert()
        self.assertFalse(st["pending"])
        self.assertEqual(st["monitors"][0]["width"], 2560)
        self.assertEqual(self.settings.get("monitors"), {})   # nada guardado

    def test_refuses_unknown_modes_monitors_and_all_off(self):
        with self.assertRaises(DisplayError) as cm:
            self.d.apply(self.cfg(**{"eDP-1": {"enabled": True, "mode": "1234x567@60", "position": [0, 0], "scale": 1.0, "transform": 0}}))
        self.assertEqual(cm.exception.code, "bad_mode")
        with self.assertRaises(DisplayError) as cm:
            self.d.apply({"DP-9": {"enabled": True, "mode": "preferred", "position": [0, 0], "scale": 1.0, "transform": 0}})
        self.assertEqual(cm.exception.code, "unknown_monitor")
        off = {n: dict(c, enabled=False) for n, c in self.cfg().items()}
        with self.assertRaises(DisplayError) as cm:
            self.d.apply(off)
        self.assertEqual(cm.exception.code, "all_off")
        from oscard.config import SettingsError
        with self.assertRaises(SettingsError):
            self.d.apply({"eDP-1; rm": {}})

    def test_helpers(self):
        self.assertEqual(parse_mode("2560x1440@59.95Hz"), (2560, 1440, 59.95))
        self.assertIsNone(parse_mode("grande"))
        self.assertEqual(suggested_scale({"width": 2560, "height": 1600, "physical_width": 300}), 1.6)
        self.assertEqual(suggested_scale({"width": 1920, "height": 1080, "physical_width": 600}), 1.0)
        from oscard.displays import valid_scales
        self.assertEqual(valid_scales(2560, 1600), [1.0, 1.25, 1.6, 2.0, 2.5])
        self.assertEqual(valid_scales(1920, 1080), [1.0, 1.2, 1.25, 1.5, 1.6, 2.0, 2.4, 2.5, 3.0])   # 1920/1,6 = 1200

    def test_scale_must_fit_the_resolution(self):
        with self.assertRaises(DisplayError) as cm:
            self.d.apply(self.cfg(**{"eDP-1": {"enabled": True, "mode": "2560x1600@120", "position": [0, 0], "scale": 1.5, "transform": 0}}))
        self.assertEqual(cm.exception.code, "bad_scale")

    def test_without_compositor_outside_dev_it_is_unavailable(self):
        d = Displays(None, self.settings, None, dev=False)
        st = d.state()
        self.assertFalse(st["available"])
        self.assertIn("Hyprland", st["reason"])


class DialectTests(unittest.TestCase):
    CFG = {"enabled": True, "mode": "2560x1440@75", "position": [1920, 0], "scale": 1.25, "transform": 1}

    def test_monitor_commands(self):
        self.assertEqual(ClassicDialect().set_monitor("DP-1", self.CFG), ["keyword monitor DP-1,2560x1440@75,1920x0,1.25,transform,1"])
        self.assertEqual(ClassicDialect().set_monitor("DP-1", dict(self.CFG, enabled=False)), ["keyword monitor DP-1,disable"])
        self.assertEqual(LuaDialect().set_monitor("DP-1", self.CFG),
                         ['eval hl.monitor({ output = "DP-1", mode = "2560x1440@75", position = "1920x0", scale = 1.25, transform = 1 })'])
        self.assertEqual(LuaDialect().set_monitor("DP-1", dict(self.CFG, enabled=False)),
                         ['eval hl.monitor({ output = "DP-1", disabled = true })'])

    def test_input_commands(self):
        self.assertEqual(ClassicDialect().set_option("touchpad.tap_to_click", True), ["keyword input:touchpad:tap-to-click true"])
        self.assertEqual(LuaDialect().set_option("kb_layout", "es,us"), ['eval hl.config({ ["input.kb_layout"] = "es,us" })'])
        self.assertEqual(LuaDialect().set_option("sensitivity", -0.5), ['eval hl.config({ ["input.sensitivity"] = -0.50 })'])


class InputTests(unittest.TestCase):
    def test_layouts_variants_and_switch(self):
        opts = input_options({"kbLayouts": ["es", "us:intl"], "kbSwitch": "caps", "pointerSpeed": 0.3}, "es")
        self.assertEqual((opts["kb_layout"], opts["kb_variant"], opts["kb_options"]), ("es,us", ",intl", "grp:caps_toggle"))
        one = input_options({"kbLayouts": []}, "latam")
        self.assertEqual((one["kb_layout"], one["kb_variant"], one["kb_options"]), ("latam", "", ""))


class NightLightTests(unittest.TestCase):
    def test_windows_across_midnight(self):
        t = lambda h, m=0: dt.time(h, m)
        self.assertTrue(in_window(t(22), "21:00", "07:00"))
        self.assertTrue(in_window(t(3), "21:00", "07:00"))
        self.assertFalse(in_window(t(7), "21:00", "07:00"))
        self.assertTrue(in_window(t(14, 30), "14:00", "15:00"))
        self.assertFalse(in_window(t(15), "14:00", "15:00"))
        self.assertFalse(in_window(t(10), "08:00", "08:00"))

    def test_schedule_flips_only_at_the_edges_and_drives_hyprsunset(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(tmp)
            settings.update({"nightLightAuto": True, "nightLightFrom": "21:00", "nightLightTo": "07:00", "nightLightTemp": 3500})
            now = {"t": dt.time(20, 59)}
            calls = []
            nl = NightLight(settings, None, session_hyprland=True, runner=lambda a: calls.append(a) or True,
                            which=lambda n: "/usr/bin/" + n, clock=lambda: now["t"])
            nl.tick()
            self.assertFalse(settings.get("nightLight"))
            self.assertEqual(calls[-1], ["hyprctl", "hyprsunset", "identity"])
            now["t"] = dt.time(21, 0)
            nl.tick()
            self.assertTrue(settings.get("nightLight"))
            self.assertEqual(calls[-1], ["hyprctl", "hyprsunset", "temperature", "3500"])
            settings.update({"nightLight": False})   # la persona la apaga a mano a las 22:00
            now["t"] = dt.time(22, 0)
            nl.tick()
            self.assertFalse(settings.get("nightLight"))   # no se vuelve a encender hasta el próximo tramo

    def test_without_hyprsunset_the_shell_draws_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            nl = NightLight(Settings(tmp), None, session_hyprland=True, runner=lambda a: self.fail(a), which=lambda n: None)
            self.assertEqual(nl.info(), {"backend": "overlay"})
            self.assertTrue(nl.apply({"nightLight": True}))


if __name__ == "__main__":
    unittest.main()
