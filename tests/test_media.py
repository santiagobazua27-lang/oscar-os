"""Música (MPRIS con un bus falso), carátulas locales seguras y teclas multimedia con indicador."""

import tempfile
import unittest
from pathlib import Path

from oscard.config import SettingsStore
from oscard.devices.audio import SimulatedAudio
from oscard.devices.common import DeviceError
from oscard.media import MediaKeys, MprisMedia, SimulatedMedia, art_for, image_type
from oscard.screenshot import simulated_png


class V:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value


class FakeGLib:
    Variant = V


class FakeGio:
    class BusType:
        SESSION = 2

    class DBusCallFlags:
        NONE = 0

    class DBusSignalFlags:
        NONE = 0


class FakeBus:
    def __init__(self, players):
        self.players = players
        self.calls = []

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancel):
        self.calls.append((dest, method))
        if method == "ListNames":
            return V("(as)", (["org.freedesktop.DBus", ":1.4"] + [f"org.mpris.MediaPlayer2.{n}" for n in self.players],))
        if method == "GetAll":
            name = dest.split(".", 3)[-1]
            iface_name = params.value[0]
            if iface_name.endswith(".Player"):
                return V("(a{sv})", (self.players[name],))
            return V("(a{sv})", ({"Identity": name.capitalize(), "DesktopEntry": name},))
        return V("()", ())


SPOTIFY = {"PlaybackStatus": "Paused", "CanGoNext": True, "CanGoPrevious": True,
           "Metadata": {"xesam:title": "Canción", "xesam:artist": ["Grupo", "Invitada"], "mpris:length": 215_000_000,
                        "mpris:artUrl": "https://i.scdn.co/image/abc"}}
VLC = {"PlaybackStatus": "Playing", "CanGoNext": False,
       "Metadata": {"xesam:title": "Película\x07", "mpris:artUrl": "file:///home/ana/.cache/vlc/art/cover.png"}}


class MprisTests(unittest.TestCase):
    def test_lists_players_playing_first_with_clean_metadata(self):
        media = MprisMedia(bus=FakeBus({"spotify": SPOTIFY, "vlc": VLC}), modules=(FakeGio, FakeGLib))
        st = media.state()
        self.assertEqual([p["id"] for p in st["players"]], ["vlc", "spotify"])
        self.assertEqual(st["active"], "vlc")
        spotify = st["players"][1]
        self.assertEqual((spotify["title"], spotify["artist"], spotify["length"]), ("Canción", "Grupo, Invitada", 215))
        self.assertEqual(spotify["art"], "https://i.scdn.co/image/abc")
        self.assertEqual(st["players"][0]["title"], "Película")          # sin caracteres de control
        self.assertEqual(st["players"][0]["art"], "/api/media/art?player=vlc")

    def test_control_calls_the_mpris_method_on_the_right_player(self):
        bus = FakeBus({"spotify": SPOTIFY})
        media = MprisMedia(bus=bus, modules=(FakeGio, FakeGLib))
        media.control(None, "next")
        self.assertIn(("org.mpris.MediaPlayer2.spotify", "Next"), bus.calls)
        with self.assertRaises(DeviceError):
            media.control("otro", "next")
        with self.assertRaises(DeviceError):
            media.control(None, "rm -rf")

    def test_local_art_must_really_be_an_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, fake = Path(tmp) / "a.png", Path(tmp) / "id_rsa.png"
            good.write_bytes(simulated_png(8, 8))
            fake.write_text("-----BEGIN OPENSSH PRIVATE KEY-----", encoding="utf-8")
            self.assertEqual(image_type(good), "image/png")
            self.assertIsNone(image_type(fake))
            self.assertIsNone(image_type(Path(tmp) / "no-existe.png"))
        self.assertEqual(art_for("x", "http://inseguro/a.png"), (None, None))
        self.assertEqual(art_for("x", "data:image/png;base64,AAAA"), (None, None))


class KeysTests(unittest.TestCase):
    def setUp(self):
        from oscard.system import Controls
        self.tmp = tempfile.TemporaryDirectory()
        self.events = []
        self.audio = SimulatedAudio()
        devices = type("D", (), {"audio": self.audio, "network": None, "bluetooth": None})()
        self.settings = SettingsStore(Path(self.tmp.name) / "s.json")
        self.keys = MediaKeys(Controls(devices), devices, SimulatedMedia(), self.settings,
                              lambda t, d: self.events.append((t, d)), dev=True)

    def tearDown(self):
        self.tmp.cleanup()

    def osd(self):
        return [d for t, d in self.events if t == "osd"][-1]

    def test_volume_steps_mute_and_osd(self):
        self.keys.press("volume-up")
        self.assertEqual(self.osd(), {"kind": "volume", "value": 65, "muted": False, "simulated": True})
        self.keys.press("volume-mute")
        self.assertTrue(self.osd()["muted"])
        self.keys.press("volume-up")   # subir el volumen quita el silencio
        self.assertEqual((self.osd()["value"], self.osd()["muted"]), (70, False))
        for _ in range(10):
            self.keys.press("volume-up")
        self.assertEqual(self.osd()["value"], 100)

    def test_mic_and_brightness_and_media(self):
        self.keys.press("mic-mute")
        self.assertEqual(self.osd()["kind"], "mic")
        self.assertTrue(self.osd()["muted"])
        self.keys.press("brightness-down")
        self.assertEqual(self.osd(), {"kind": "brightness", "value": 75, "simulated": True})
        self.assertEqual(self.settings.get("brightness"), 75)
        self.keys.press("next")
        self.assertEqual(self.osd()["kind"], "media")
        with self.assertRaises(DeviceError):
            self.keys.press("reboot")


if __name__ == "__main__":
    unittest.main()
