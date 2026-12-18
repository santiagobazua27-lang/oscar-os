"""Historial del portapapeles con cliphist (con dobles): listar, copiar, borrar y el vigilante."""

import tempfile
import unittest
from pathlib import Path

from oscard.clipboard import CliphistClipboard
from oscard.config import SettingsStore
from oscard.devices.common import DeviceError

LIST = "12\t¿Quedamos mañana?\n11\t[[ binary data 84 KiB png 1280x720 ]]\nbasura sin id\n9\thttps://flathub.org\n"


class FakeProc:
    def __init__(self):
        self.terminated = False

    def poll(self):
        return 0 if self.terminated else None

    def terminate(self):
        self.terminated = True


class ClipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = SettingsStore(Path(self.tmp.name) / "s.json")
        self.calls, self.spawned = [], []

        def runner(args, data=None, timeout=5.0):
            self.calls.append((args, data))
            if args == ["cliphist", "list"]:
                return 0, LIST.encode(), b""
            if args == ["cliphist", "decode"]:
                return 0, b"\x89PNG..." if data.startswith(b"11\t") else data.split(b"\t", 1)[1].rstrip(b"\n"), b""
            return 0, b"", b""

        def popen(args, **_k):
            self.spawned.append(args)
            return FakeProc()
        self.clip = CliphistClipboard(self.settings, runner=runner, which=lambda n: "/usr/bin/" + n, popen=popen)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_parses_text_and_images(self):
        st = self.clip.state()
        self.assertEqual([i["id"] for i in st["items"]], ["12", "11", "9"])
        self.assertEqual(st["items"][1], {"id": "11", "kind": "image", "text": "Imagen 1280×720 (84 KiB)", "format": "png"})

    def test_copy_goes_through_stdin_with_the_right_type(self):
        self.clip.state()
        self.clip.copy("12")
        decode = [c for c in self.calls if c[0] == ["cliphist", "decode"]][-1]
        self.assertEqual(decode[1], "12\t¿Quedamos mañana?\n".encode())
        self.assertEqual(self.calls[-1][0], ["wl-copy", "--type", "text/plain;charset=utf-8"])
        self.clip.copy("11")
        self.assertEqual(self.calls[-1][0], ["wl-copy", "--type", "image/png"])

    def test_ids_are_validated_and_must_exist(self):
        for bad in ("12; rm -rf ~", "", None, "-1"):
            with self.assertRaises(DeviceError):
                self.clip.copy(bad)
        with self.assertRaises(DeviceError) as cm:
            self.clip.delete("777")
        self.assertEqual(cm.exception.code, "gone")

    def test_watcher_follows_the_setting_and_wipes_when_disabled(self):
        import os
        os.environ["WAYLAND_DISPLAY"] = "wayland-1"
        try:
            self.clip.watch()
            self.assertEqual(self.spawned, [["wl-paste", "--watch", "cliphist", "store"]])
            self.clip.apply(self.settings.update({"clipboardHistory": False}))
            self.assertIn((["cliphist", "wipe"], None), self.calls)
            self.clip.apply(self.settings.update({"clipboardHistory": True}))
            self.assertEqual(len(self.spawned), 2)
        finally:
            del os.environ["WAYLAND_DISPLAY"]

    def test_unavailable_without_cliphist(self):
        clip = CliphistClipboard(self.settings, which=lambda n: None)
        st = clip.state()
        self.assertFalse(st["available"])
        self.assertIn("cliphist", st["reason"])


if __name__ == "__main__":
    unittest.main()
