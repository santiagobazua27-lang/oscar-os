"""Agente de emparejamiento Bluetooth: respuestas a BlueZ, validación de PIN y caducidad."""

import time
import unittest

from oscard.devices.bt_agent import AgentRequests, BluezAgent
from oscard.devices.common import DeviceError


class V:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value


class FakeGLib:
    Variant = V


class FakeBT:
    GLib = FakeGLib
    Gio = None

    def _call(self, path, iface, method, params=None, reply=None, timeout=10000, dest="org.bluez"):
        return V("(v)", ("Teclado K380",))


class Invocation:
    def __init__(self):
        self.value = self.error = None

    def return_value(self, v):
        self.value = ("ok", v.value if v is not None else None)

    def return_dbus_error(self, name, msg):
        self.error = name


class Loop:
    @staticmethod
    def call_soon(fn):
        fn()


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.req = AgentRequests(lambda t, d: self.events.append(d), timeout=0.3)
        self.agent = BluezAgent(FakeBT(), self.req)
        self.agent.loop = Loop()

    def call(self, method, *args):
        inv = Invocation()
        self.agent._handle(None, None, None, None, method, V("", args), inv)
        return inv

    def test_confirmation_accepted_and_rejected(self):
        inv = self.call("RequestConfirmation", "/org/bluez/hci0/dev_X", 4821)
        ask = self.events[-1]
        self.assertEqual((ask["kind"], ask["device"], ask["code"]), ("confirm", "Teclado K380", "004821"))
        self.req.answer(ask["id"], True)
        self.assertEqual(inv.value, ("ok", None))
        inv = self.call("RequestConfirmation", "/org/bluez/hci0/dev_X", 1)
        self.req.answer(self.events[-1]["id"], False)
        self.assertEqual(inv.error, "org.bluez.Error.Rejected")

    def test_pin_and_passkey_are_validated(self):
        inv = self.call("RequestPinCode", "/dev")
        rid = self.events[-1]["id"]
        for bad in ("", "con espacio", "x" * 17, None):
            with self.assertRaises(DeviceError):
                self.req.answer(rid, True, bad)
        self.req.answer(rid, True, "0000")
        self.assertEqual(inv.value, ("ok", ("0000",)))
        inv = self.call("RequestPasskey", "/dev")
        with self.assertRaises(DeviceError):
            self.req.answer(self.events[-1]["id"], True, "1234567")
        self.req.answer(self.events[-1]["id"], True, "001234")
        self.assertEqual(inv.value, ("ok", (1234,)))

    def test_display_cancel_and_timeout(self):
        inv = self.call("DisplayPasskey", "/dev", 99, 0)
        self.assertEqual(self.events[-1]["code"], "000099")
        self.assertEqual(inv.value, ("ok", None))
        inv = self.call("RequestAuthorization", "/dev")
        time.sleep(0.5)                                  # nadie responde: se rechaza solo
        self.assertEqual(inv.error, "org.bluez.Error.Rejected")
        self.assertTrue(self.events[-1].get("expired"))
        with self.assertRaises(DeviceError):
            self.req.answer(self.events[-2]["id"], True)
        inv = self.call("AuthorizeService", "/dev", "0000110b-0000-1000-8000-00805f9b34fb")
        self.assertEqual(self.events[-1]["service"], "audio")
        self.call("Cancel")
        self.assertEqual(inv.error, "org.bluez.Error.Rejected")


if __name__ == "__main__":
    unittest.main()
