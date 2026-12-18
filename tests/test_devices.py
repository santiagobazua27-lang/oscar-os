"""Wi‑Fi (nmcli), sonido (pactl) y Bluetooth (BlueZ) con órdenes y bus falsos: se comprueba qué se
ejecuta exactamente, que las contraseñas nunca van en la línea de órdenes y los mensajes de error."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from oscard import devices as devices_mod
from oscard.devices.audio import PactlAudio, SimulatedAudio
from oscard.devices.bluetooth import BluezBluetooth, SimulatedBluetooth, validate_address
from oscard.devices.common import DeviceError, percent
from oscard.devices.network import NmcliNetwork, SimulatedNetwork, split_terse, validate_password, validate_ssid


class FakeRunner:
    """Responde según el principio de la orden y anota cada llamada (y el archivo de secretos, al vuelo)."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []
        self.secret = None

    def __call__(self, args, timeout=5.0):
        self.calls.append(list(args))
        if "passwd-file" in args:
            path = Path(args[args.index("passwd-file") + 1])
            self.secret = (path, path.read_text(encoding="utf-8"), os.stat(path).st_mode & 0o777)
        for prefix, result in self.responses:
            if args[:len(prefix)] == list(prefix):
                return result(args) if callable(result) else result
        return 0, "", ""


NM = [
    (["nmcli", "-t", "-f", "RUNNING", "general"], (0, "running\n", "")),
    (["nmcli", "-t", "-f", "WIFI", "radio"], (0, "enabled\n", "")),
    (["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"], (0, "lo:loopback:unmanaged\nwlp2s0:wifi:connected\n", "")),
    (["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"],
     (0, "Casa:802-11-wireless\nWired connection 1:802-3-ethernet\nCafe\\:Bar:802-11-wireless\n", "")),
    (["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list"],
     (0, "*:Casa:92:WPA2\n :Cafe\\:Bar:40:WPA1 WPA2\n:Cafe\\:Bar:55:WPA1 WPA2\n ::70:WPA2\n :Biblioteca:60:\n"
         " :eduroam:30:WPA2 802.1X\n :Vecinos:45:WPA2\n", "")),
]


class NetworkTests(unittest.TestCase):
    def make(self, extra=()):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runner = FakeRunner(list(extra) + NM)
        return NmcliNetwork(run=runner, which=lambda name: "/usr/bin/nmcli", tmpdir=self.tmp.name), runner

    def test_terse_parsing(self):
        self.assertEqual(split_terse("a\\:b:c\\\\d:"), ["a:b", "c\\d", ""])

    def test_state(self):
        net, _ = self.make()
        st = net.state()
        self.assertTrue(st["enabled"])
        self.assertEqual(st["device"], "wlp2s0")
        self.assertEqual(st["current"], "Casa")
        self.assertEqual([n["ssid"] for n in st["networks"]], ["Casa", "Biblioteca", "Cafe:Bar", "Vecinos", "eduroam"])
        by = {n["ssid"]: n for n in st["networks"]}
        self.assertEqual(by["Cafe:Bar"]["signal"], 55)          # de dos puntos de acceso, el más fuerte
        self.assertTrue(by["Cafe:Bar"]["saved"])
        self.assertFalse(by["Biblioteca"]["secure"])
        self.assertTrue(by["eduroam"]["enterprise"])
        self.assertEqual(st["saved"], ["Cafe:Bar", "Casa"])

    def test_new_network_password_goes_through_a_private_file(self):
        net, runner = self.make()
        net.connect("Vecinos", "secreto123")
        self.assertIn(["nmcli", "connection", "add", "type", "wifi", "con-name", "Vecinos", "ifname", "wlp2s0",
                       "ssid", "Vecinos", "wifi-sec.key-mgmt", "wpa-psk"], runner.calls)
        up = next(c for c in runner.calls if c[:6] == ["nmcli", "--wait", "30", "connection", "up", "id"])
        self.assertEqual(up[6:8], ["Vecinos", "passwd-file"])
        path, content, mode = runner.secret
        self.assertEqual(content, "802-11-wireless-security.psk:secreto123\n")
        if os.name == "posix":
            self.assertEqual(mode, 0o600)
        self.assertEqual(path.parent, Path(self.tmp.name))
        self.assertFalse(path.exists())                         # se borra al terminar
        self.assertFalse(any("secreto123" in arg for call in runner.calls for arg in call))

    def test_wrong_password_removes_the_profile(self):
        fail = (["nmcli", "--wait", "30", "connection", "up"], (4, "", "Error: Secrets were required"))
        net, runner = self.make([fail])
        with self.assertRaises(DeviceError) as ctx:
            net.connect("Vecinos", "secreto123")
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("Contraseña incorrecta", ctx.exception.message)
        self.assertEqual(runner.calls[-1], ["nmcli", "connection", "delete", "id", "Vecinos"])
        self.assertFalse(runner.secret[0].exists())

    def test_saved_hidden_and_forget(self):
        net, runner = self.make()
        net.connect("Cafe:Bar")
        self.assertIn(["nmcli", "--wait", "30", "connection", "up", "id", "Cafe:Bar"], runner.calls)
        self.assertFalse(any(c[:3] == ["nmcli", "connection", "add"] for c in runner.calls))
        runner.calls.clear()
        net.connect("Casa", "nuevaclave1")                     # nueva contraseña para una red guardada
        self.assertEqual(runner.calls.index(["nmcli", "connection", "delete", "id", "Casa"]) <
                         next(i for i, c in enumerate(runner.calls) if c[:3] == ["nmcli", "connection", "add"]), True)
        runner.calls.clear()
        net.connect("Oculta", "clave1234", hidden=True)
        add = next(c for c in runner.calls if c[:3] == ["nmcli", "connection", "add"])
        self.assertIn("802-11-wireless.hidden", add)
        net.forget("Casa")
        self.assertIn(["nmcli", "connection", "delete", "id", "Casa"], runner.calls)
        with self.assertRaises(DeviceError) as ctx:
            net.forget("Biblioteca")
        self.assertEqual(ctx.exception.status, 404)

    def test_validation(self):
        for bad in ("", "x" * 33, "ñ" * 17, "uno\ndos", 42, None):
            with self.assertRaises(DeviceError):
                validate_ssid(bad)
        for bad in ("corta", "x" * 129, "con\ttab", None):
            with self.assertRaises(DeviceError):
                validate_password(bad)
        self.assertEqual(validate_password("una clave larga"), "una clave larga")

    def test_not_running(self):
        runner = FakeRunner([(["nmcli", "-t", "-f", "RUNNING", "general"], (0, "stopped\n", ""))])
        net = NmcliNetwork(run=runner, which=lambda name: "/usr/bin/nmcli")
        self.assertFalse(net.available)
        self.assertIn("NetworkManager", net.reason)

    def test_simulated(self):
        net = SimulatedNetwork(delay=0)
        with self.assertRaises(DeviceError):
            net.connect("Vecinos_5G", "malamala")
        self.assertEqual(net.connect("Vecinos_5G", SimulatedNetwork.PASSWORD)["current"], "Vecinos_5G")
        with self.assertRaises(DeviceError) as ctx:
            net.connect("eduroam", "loquesea1")
        self.assertEqual(ctx.exception.code, "enterprise")


def channel(p):
    return {"value": int(65536 * p / 100), "value_percent": f"{p}%", "db": "0 dB"}


SINKS = [
    {"name": "alsa_output.pci.analog-stereo", "description": "Altavoces", "mute": False,
     "volume": {"front-left": channel(40), "front-right": channel(42)}, "properties": {"device.form_factor": "internal"}},
    {"name": "bluez_output.AA_BB.1", "description": "Auriculares BT", "mute": True,
     "volume": {"mono": channel(70)}, "properties": {"device.bus": "bluetooth"}},
    {"name": "alsa_output.pci.hdmi-stereo", "description": "Monitor", "mute": False, "volume": {"mono": channel(90)},
     "properties": {}},
]
SOURCES = [
    {"name": "alsa_output.pci.analog-stereo.monitor", "description": "Monitor of Altavoces", "monitor_of_sink":
     "alsa_output.pci.analog-stereo", "mute": False, "volume": {"mono": channel(100)}},
    {"name": "alsa_input.pci.analog-stereo", "description": "Micrófono", "monitor_of_sink": "n/a", "mute": False,
     "volume": {"mono": channel(55)}},
]
INPUTS = [{"index": 51, "mute": False, "volume": {"front-left": channel(80)},
           "properties": {"application.name": "Firefox", "media.name": "Vídeo"}}]


class AudioTests(unittest.TestCase):
    def make(self):
        runner = FakeRunner([
            (["pactl", "info"], (0, "Server Name: PulseAudio (on PipeWire 1.2.7)\n", "")),
            (["pactl", "-f", "json", "list", "sinks"], (0, json.dumps(SINKS), "")),
            (["pactl", "-f", "json", "list", "sources"], (0, json.dumps(SOURCES), "")),
            (["pactl", "-f", "json", "list", "sink-inputs"], (0, json.dumps(INPUTS), "")),
            (["pactl", "get-default-sink"], (0, "alsa_output.pci.analog-stereo\n", "")),
            (["pactl", "get-default-source"], (0, "alsa_input.pci.analog-stereo\n", "")),
        ])
        return PactlAudio(run=runner, which=lambda name: "/usr/bin/pactl"), runner

    def test_state(self):
        audio, _ = self.make()
        st = audio.state()
        self.assertEqual([(o["name"], o["volume"], o["default"], o["icon"]) for o in st["outputs"]],
                         [("Altavoces", 42, True, "volume"), ("Auriculares BT", 70, False, "bluetooth"),
                          ("Monitor", 90, False, "desktop")])
        self.assertTrue(st["outputs"][1]["muted"])
        self.assertEqual([i["name"] for i in st["inputs"]], ["Micrófono"])    # sin los «monitor»
        self.assertEqual(st["apps"], [{"id": "51", "name": "Firefox", "detail": "Vídeo", "volume": 80, "muted": False}])

    def test_commands_and_validation(self):
        audio, runner = self.make()
        audio.set_volume("output", "bluez_output.AA_BB.1", 180)
        self.assertIn(["pactl", "set-sink-volume", "bluez_output.AA_BB.1", "150%"], runner.calls)
        audio.set_volume("app", "51", 30.4)
        self.assertIn(["pactl", "set-sink-input-volume", "51", "30%"], runner.calls)
        audio.set_default("input", "alsa_input.pci.analog-stereo")
        self.assertIn(["pactl", "set-default-source", "alsa_input.pci.analog-stereo"], runner.calls)
        audio.set_mute("input", "alsa_input.pci.analog-stereo", True)
        self.assertIn(["pactl", "set-source-mute", "alsa_input.pci.analog-stereo", "1"], runner.calls)
        before = len(runner.calls)
        for call, status in ((lambda: audio.set_volume("output", "-inventado", 10), 404),
                             (lambda: audio.set_default("app", "51"), 400),
                             (lambda: audio.set_mute("output", "alsa_output.pci.hdmi-stereo", "sí"), 400),
                             (lambda: audio.set_volume("altavoz", "x", 10), 400)):
            with self.assertRaises(DeviceError) as ctx:
                call()
            self.assertEqual(ctx.exception.status, status)
        self.assertFalse(any(c[1].startswith("set-") for c in runner.calls[before:]))
        with self.assertRaises(DeviceError):
            percent(True)

    def test_simulated(self):
        audio = SimulatedAudio()
        st = audio.set_default("output", "sim.hdmi")
        self.assertEqual([o["id"] for o in st["outputs"] if o["default"]], ["sim.hdmi"])
        self.assertEqual(audio.default_output()["id"], "sim.hdmi")


class Variant:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value

    def __eq__(self, other):
        return isinstance(other, Variant) and (self.sig, self.value) == (other.sig, other.value)

    def __repr__(self):
        return f"V({self.sig!r}, {self.value!r})"


class FakeGLib:
    Variant = Variant

    class VariantType:
        @staticmethod
        def new(sig):
            return sig


class FakeGio:
    class DBusCallFlags:
        NONE = 0


class FakeBus:
    def __init__(self, objects, fail=None):
        self.objects, self.fail, self.calls = objects, fail or {}, []

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancellable):
        self.calls.append((path, method, params.value if params is not None else None))
        if method in self.fail:
            raise Exception(self.fail[method])
        if method == "NameHasOwner":
            return Variant("(b)", (True,))
        if method == "GetManagedObjects":
            return Variant("(a{oa{sa{sv}}})", (self.objects,))
        return Variant("()", ())


HCI = "/org/bluez/hci0"
OBJECTS = {
    HCI: {"org.bluez.Adapter1": {"Powered": True, "Discovering": False, "Alias": "portatil"}},
    f"{HCI}/dev_01": {"org.bluez.Device1": {"Address": "AA:BB:CC:DD:EE:01", "Alias": "Auriculares", "Paired": True,
                                            "Connected": True, "Trusted": True, "Adapter": HCI, "Icon": "audio-headphones"},
                      "org.bluez.Battery1": {"Percentage": 77}},
    f"{HCI}/dev_02": {"org.bluez.Device1": {"Address": "AA:BB:CC:DD:EE:02", "Name": "Altavoz", "Paired": False, "Adapter": HCI}},
    f"{HCI}/dev_03": {"org.bluez.Device1": {"Address": "AA:BB:CC:DD:EE:03", "Adapter": HCI}},   # anónimo: se oculta
}


class BluetoothTests(unittest.TestCase):
    def make(self, objects=OBJECTS, fail=None):
        bus = FakeBus(objects, fail)
        return BluezBluetooth(bus=bus, modules=(FakeGio, FakeGLib)), bus

    def test_state(self):
        bt, _ = self.make()
        st = bt.state()
        self.assertTrue(st["adapter"] and st["powered"])
        self.assertEqual([(d["name"], d["connected"], d["battery"]) for d in st["devices"]],
                         [("Auriculares", True, 77), ("Altavoz", False, None)])

    def test_pair_trusts_and_connects(self):
        bt, bus = self.make()
        bt.device("pair", "aa:bb:cc:dd:ee:02")
        actions = [(path, method, params) for path, method, params in bus.calls if method not in ("GetManagedObjects", "NameHasOwner")]
        self.assertEqual(actions, [
            (f"{HCI}/dev_02", "Pair", None),
            (f"{HCI}/dev_02", "Set", ("org.bluez.Device1", "Trusted", Variant("b", True))),
            (f"{HCI}/dev_02", "Connect", None),
        ])

    def test_errors_are_explained(self):
        bt, _ = self.make(fail={"Pair": "GDBus.Error:org.bluez.Error.AuthenticationFailed: Authentication Failed"})
        with self.assertRaises(DeviceError) as ctx:
            bt.device("pair", "AA:BB:CC:DD:EE:02")
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("código no coincidía", ctx.exception.message)
        for address, status in (("AA:BB", 400), ("AA:BB:CC:DD:EE:99", 404), ("aa:bb:cc:dd:ee:0g", 400)):
            with self.assertRaises(DeviceError) as ctx:
                bt.device("connect", address)
            self.assertEqual(ctx.exception.status, status, address)
        with self.assertRaises(DeviceError):
            bt.device("formatear", "AA:BB:CC:DD:EE:01")

    def test_forget_power_and_scan(self):
        bt, bus = self.make()
        bt.device("forget", "AA:BB:CC:DD:EE:01")
        self.assertIn((HCI, "RemoveDevice", (f"{HCI}/dev_01",)), bus.calls)
        bt.set_powered(False)
        self.assertIn((HCI, "Set", ("org.bluez.Adapter1", "Powered", Variant("b", False))), bus.calls)
        bt.scan(True)
        self.assertIn((HCI, "StartDiscovery", None), bus.calls)
        self.assertIsNotNone(bt._timer)
        bt.scan(False)
        self.assertIsNone(bt._timer)
        self.assertIn((HCI, "StopDiscovery", None), bus.calls)

    def test_without_adapter(self):
        bt, _ = self.make(objects={})
        self.assertFalse(bt.state()["adapter"])
        with self.assertRaises(DeviceError) as ctx:
            bt.set_powered(True)
        self.assertEqual(ctx.exception.code, "no_adapter")

    def test_address_validation(self):
        self.assertEqual(validate_address("aa:bb:cc:dd:ee:ff"), "AA:BB:CC:DD:EE:FF")

    def test_simulated_discovery_and_devices_with_codes(self):
        from oscard.devices.bt_agent import AgentRequests
        import threading
        events = []
        bt = SimulatedBluetooth(delay=0)
        bt.agent = AgentRequests(lambda t, d: events.append(d), timeout=5)
        bt.type_delay = 0
        bt.scan(True)
        bt._scan_started = time.monotonic() - 5
        names = [d["name"] for d in bt.state()["devices"]]
        self.assertIn("Altavoz de la cocina", names)
        st = bt.device("pair", "A0:B1:C2:D3:E4:03")          # «Just Works»: sin preguntas
        self.assertTrue(next(d for d in st["devices"] if d["address"] == "A0:B1:C2:D3:E4:03")["connected"])
        bt.device("pair", "A0:B1:C2:D3:E4:04")                # teclado: muestra el número que hay que escribir
        self.assertEqual([e["kind"] for e in events[-2:]], ["display", "close"])
        self.assertRegex(events[-2]["code"], r"^\d{6}$")
        # móvil: hay que confirmar que el número coincide (la respuesta llega desde otro hilo, como la API)
        def answer(accept):
            for _ in range(200):
                asks = [e for e in events if e["kind"] == "confirm"]
                if asks:
                    bt.agent.answer(asks[-1]["id"], accept)
                    return
                time.sleep(0.01)
        t = threading.Thread(target=answer, args=(False,))
        t.start()
        with self.assertRaises(DeviceError):
            bt.device("pair", "A0:B1:C2:D3:E4:05")
        t.join()
        events.clear()
        t = threading.Thread(target=answer, args=(True,))
        t.start()
        st = bt.device("pair", "A0:B1:C2:D3:E4:05")
        t.join()
        self.assertTrue(next(d for d in st["devices"] if d["address"] == "A0:B1:C2:D3:E4:05")["paired"])


class CreateTests(unittest.TestCase):
    def test_simulated_in_dev_and_unavailable_otherwise(self):
        with mock.patch.object(devices_mod, "IS_LINUX", False):
            dev = devices_mod.create(True)
            self.assertTrue(dev.network.simulated and dev.audio.simulated and dev.bluetooth.simulated)
            prod = devices_mod.create(False)
        self.assertEqual(prod.network.state(), {"available": False, "simulated": False,
                                                "reason": "NetworkManager no está disponible"})
        with self.assertRaises(DeviceError) as ctx:
            prod.network.connect("Casa", "clave1234")
        self.assertEqual(ctx.exception.status, 501)


if __name__ == "__main__":
    unittest.main()
