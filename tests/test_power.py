"""Batería (UPower), modos de energía (power-profiles-daemon) y avisos de batería baja."""

import tempfile
import unittest
from pathlib import Path

from oscard.config import SettingsStore
from oscard.devices.common import DeviceError
from oscard.power import Power, low_battery_level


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


class FakeBus:
    def __init__(self, battery=None, ppd=True, legacy=False):
        self.battery = battery or {"IsPresent": True, "Type": 2, "Percentage": 47.6, "State": 2, "TimeToEmpty": 5400}
        self.ppd, self.legacy = ppd, legacy
        self.active = "balanced"
        self.calls = []

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancel):
        self.calls.append((dest, method, flags))
        if method == "GetAll":
            target = params.value[0]
            if target == "org.freedesktop.UPower.Device":
                return V("", (self.battery,))
            if self.ppd and ((target == "net.hadess.PowerProfiles") == self.legacy):
                return V("", ({"ActiveProfile": self.active, "PerformanceDegraded": "",
                               "Profiles": [{"Profile": "power-saver"}, {"Profile": "balanced"}]},))
            raise RuntimeError("no existe")
        if method == "Set":
            self.active = params.value[2].value
            return V("", ())
        raise RuntimeError(method)


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = SettingsStore(Path(self.tmp.name) / "s.json")
        self.sent = []

    def tearDown(self):
        self.tmp.cleanup()

    def power(self, bus):
        return Power(self.settings, lambda *a: self.sent.append(a), dev=False, bus=bus, modules=(FakeGio, FakeGLib))

    def test_battery_from_upower(self):
        b = self.power(FakeBus()).battery()
        self.assertEqual((b["percent"], b["state"], b["charging"], b["time_to_empty"]), (48, "discharging", False, 5400))

    def test_profiles_and_switching_with_polkit(self):
        bus = FakeBus()
        p = self.power(bus)
        st = p.profiles()
        self.assertEqual((st["active"], st["choices"]), ("balanced", ["power-saver", "balanced"]))
        p.set_profile("power-saver")
        self.assertEqual(bus.active, "power-saver")
        self.assertEqual([c for c in bus.calls if c[1] == "Set"][0][2], 2)   # autorización interactiva
        with self.assertRaises(DeviceError) as cm:
            p.set_profile("performance")     # este equipo no lo ofrece
        self.assertEqual(cm.exception.code, "not_supported")
        with self.assertRaises(DeviceError):
            p.set_profile("turbo; reboot")

    def test_legacy_name_and_missing_daemon(self):
        self.assertTrue(self.power(FakeBus(legacy=True)).profiles()["available"])
        st = self.power(FakeBus(ppd=False)).profiles()
        self.assertFalse(st["available"])
        self.assertIn("power-profiles-daemon", st["reason"])

    def test_low_battery_warns_once_per_threshold_and_rearms_when_charging(self):
        self.assertEqual([low_battery_level(p, False) for p in (50, 20, 11, 10, 3)], [None, 20, 20, 10, 10])
        self.assertIsNone(low_battery_level(5, True))
        bus = FakeBus(battery={"IsPresent": True, "Type": 2, "Percentage": 19, "State": 2, "TimeToEmpty": 1800})
        p = self.power(bus)
        self.assertEqual(p.check_battery(), 20)
        self.assertIsNone(p.check_battery())                      # no se repite
        bus.battery["Percentage"] = 9
        self.assertEqual(p.check_battery(), 10)
        self.assertEqual([s[2] for s in self.sent], [1, 2])       # normal y crítico
        self.assertIn("30 minutos", self.sent[0][1])
        bus.battery["State"] = 1                                  # se enchufa
        p.check_battery()
        bus.battery.update(State=2, Percentage=18)
        self.assertEqual(p.check_battery(), 20)

    def test_warning_can_be_turned_off(self):
        self.settings.update({"lowBatteryWarn": False})
        p = self.power(FakeBus(battery={"IsPresent": True, "Type": 2, "Percentage": 5, "State": 2}))
        self.assertEqual(p.check_battery(), 10)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
