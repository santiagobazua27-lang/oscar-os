"""Archivos: raíces (carpeta personal y unidades), papelera, copiar/mover y unidades simuladas."""

import os
import tempfile
import threading
import unittest
from pathlib import Path

from oscard.drives import SimulatedDrives, UDisksDrives, size_label
from oscard.devices.common import DeviceError
from oscard.fileops import FileJobs
from oscard.files import FileError, FileService, unique_name


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home = base / "home"
        self.media = base / "media"
        (self.home / "Documentos").mkdir(parents=True)
        (self.home / "Documentos" / "nota.txt").write_text("hola", encoding="utf-8")
        (self.home / "Fotos").mkdir()
        (self.home / "Fotos" / "a.png").write_bytes(b"\x89PNG" + b"x" * 5000)
        self.usb = self.media / "USB"
        self.usb.mkdir(parents=True)
        (self.usb / "doc.txt").write_text("usb", encoding="utf-8")
        self.drives = {"sdb1": ("USB", self.usb)}
        self.events = []
        self.files = FileService(self.home, data_home=self.home / ".local" / "share", drive_roots=lambda: self.drives)
        self.jobs = FileJobs(self.files, lambda t, d: self.events.append((t, d)))

    def tearDown(self):
        self.tmp.cleanup()


class RootsTests(Base):
    def test_resolve_and_rel_for_home_and_drive(self):
        self.assertEqual(self.files.rel(self.files.resolve("/Documentos/nota.txt")), "/Documentos/nota.txt")
        real = self.files.resolve("drive:sdb1/doc.txt")
        self.assertEqual(real, Path(os.path.realpath(self.usb / "doc.txt")))
        self.assertEqual(self.files.rel(real), "drive:sdb1/doc.txt")
        self.assertEqual(self.files.rel(self.files.resolve("drive:sdb1")), "drive:sdb1")

    def test_listing_a_drive_has_its_own_breadcrumbs(self):
        res = self.files.list("drive:sdb1")
        self.assertEqual(res["breadcrumbs"][0], {"label": "USB", "path": "drive:sdb1"})
        self.assertEqual([e["name"] for e in res["entries"]], ["doc.txt"])

    def test_paths_cannot_escape_a_drive_or_name_unknown_drives(self):
        # «..» al principio se queda en la raíz de la unidad (como en la carpeta personal): no sale de ella
        with self.assertRaises(FileError) as cm:
            self.files.resolve("drive:sdb1/../../home/Documentos")
        self.assertEqual(cm.exception.code, "not_found")
        self.assertEqual(self.files.resolve("drive:sdb1/../doc.txt"), Path(os.path.realpath(self.usb / "doc.txt")))
        with self.assertRaises(FileError) as cm:
            self.files.resolve("drive:sdc1/x")
        self.assertEqual(cm.exception.code, "drive_gone")
        for bad in ("drive:../x", "drive:sd b1", "drive:", "drive:sdb1\\x"):
            with self.assertRaises(FileError):
                self.files.resolve(bad)

    def test_symlink_out_of_a_drive_is_refused(self):
        try:
            os.symlink(self.home, self.usb / "salida")
        except (OSError, NotImplementedError):
            self.skipTest("sin enlaces simbólicos en este sistema")
        with self.assertRaises(FileError) as cm:
            self.files.resolve("drive:sdb1/salida/Documentos")
        self.assertEqual(cm.exception.code, "outside_home")

    def test_unplugged_drive_disappears(self):
        self.drives = {}
        with self.assertRaises(FileError):
            self.files.resolve("drive:sdb1")

    def test_unique_names(self):
        folder = self.home / "Documentos"
        self.assertEqual(unique_name(folder, "otra.txt"), "otra.txt")
        self.assertEqual(unique_name(folder, "nota.txt"), "nota (2).txt")
        self.assertEqual(unique_name(folder, "nota.txt", copy=True), "nota (copia).txt")
        (folder / "nota (copia).txt").write_text("x", encoding="utf-8")
        self.assertEqual(unique_name(folder, "nota.txt", copy=True), "nota (copia 2).txt")


class TrashTests(Base):
    def test_trash_restore_roundtrip(self):
        self.files.trash("/Documentos/nota.txt")
        self.assertFalse((self.home / "Documentos" / "nota.txt").exists())
        listing = self.files.list("/.local/share/Trash/files")
        self.assertEqual(listing["trash"]["nota.txt"]["original"], "/Documentos/nota.txt")
        res = self.files.restore("/.local/share/Trash/files/nota.txt")
        self.assertEqual(res["path"], "/Documentos/nota.txt")
        self.assertEqual((self.home / "Documentos" / "nota.txt").read_text(encoding="utf-8"), "hola")
        self.assertFalse((self.home / ".local/share/Trash/info/nota.txt.trashinfo").exists())

    def test_restore_does_not_overwrite_and_recreates_folders(self):
        self.files.trash("/Documentos/nota.txt")
        (self.home / "Documentos" / "nota.txt").write_text("nueva", encoding="utf-8")
        res = self.files.restore("/.local/share/Trash/files/nota.txt")
        self.assertEqual(res["path"], "/Documentos/nota (2).txt")
        self.assertEqual((self.home / "Documentos" / "nota.txt").read_text(encoding="utf-8"), "nueva")
        self.files.trash("/Fotos")
        self.files.restore("/.local/share/Trash/files/Fotos")
        self.assertTrue((self.home / "Fotos" / "a.png").is_file())

    def test_drive_items_use_the_drive_trash_with_relative_paths(self):
        self.files.trash("drive:sdb1/doc.txt")
        uid = os.getuid() if hasattr(os, "getuid") else 1000
        info = (self.usb / f".Trash-{uid}" / "info" / "doc.txt.trashinfo").read_text(encoding="utf-8")
        self.assertIn("Path=doc.txt\n", info)
        listing = self.files.list(f"drive:sdb1/.Trash-{uid}/files")
        self.assertEqual(listing["trash"]["doc.txt"]["original"], "drive:sdb1/doc.txt")
        self.files.restore(f"drive:sdb1/.Trash-{uid}/files/doc.txt")
        self.assertTrue((self.usb / "doc.txt").is_file())

    def test_delete_forever_only_works_inside_the_trash(self):
        with self.assertRaises(FileError) as cm:
            self.files.delete_forever("/Documentos/nota.txt")
        self.assertEqual(cm.exception.code, "not_in_trash")
        self.assertTrue((self.home / "Documentos" / "nota.txt").exists())
        self.files.trash("/Documentos/nota.txt")
        self.files.delete_forever("/.local/share/Trash/files/nota.txt")
        self.assertEqual(self.files.trash_count(), 0)

    def test_empty_trash_covers_home_and_drives(self):
        self.files.trash("/Documentos/nota.txt")
        self.files.trash("/Fotos")
        self.files.trash("drive:sdb1/doc.txt")
        self.assertEqual(self.files.trash_count(), 3)
        self.assertEqual(self.files.empty_trash()["deleted"], 3)
        self.assertEqual(self.files.trash_count(), 0)

    def test_roots_cannot_be_renamed_or_trashed(self):
        for call in (lambda: self.files.trash("/"), lambda: self.files.trash("drive:sdb1"),
                     lambda: self.files.rename("drive:sdb1", "otro")):
            with self.assertRaises(FileError):
                call()


class JobTests(Base):
    def run_job(self, op, paths, dest):
        job = self.jobs.submit(op, paths, dest)
        return self.jobs.wait(job["id"])

    def test_copy_to_another_folder_and_verify(self):
        res = self.run_job("copy", ["/Documentos/nota.txt", "/Fotos"], "drive:sdb1")
        self.assertEqual(res["state"], "done", res)
        self.assertEqual((self.usb / "nota.txt").read_text(encoding="utf-8"), "hola")
        self.assertEqual((self.usb / "Fotos" / "a.png").stat().st_size, 5004)
        self.assertEqual(res["done_bytes"], res["total_bytes"])
        self.assertTrue((self.home / "Fotos" / "a.png").exists())   # copiar no borra el original
        self.assertIn(("files.changed", {"dirs": ["drive:sdb1"]}), self.events)   # copiar no cambia el origen

    def test_copy_in_the_same_folder_duplicates(self):
        res = self.run_job("copy", ["/Documentos/nota.txt"], "/Documentos")
        self.assertEqual(res["state"], "done")
        self.assertTrue((self.home / "Documentos" / "nota (copia).txt").exists())

    def test_conflicts_never_overwrite(self):
        (self.usb / "nota.txt").write_text("de la memoria", encoding="utf-8")
        res = self.run_job("copy", ["/Documentos/nota.txt"], "drive:sdb1")
        self.assertEqual(res["renamed"], [["nota.txt", "nota (2).txt"]])
        self.assertEqual((self.usb / "nota.txt").read_text(encoding="utf-8"), "de la memoria")
        self.assertIn("otro nombre", res["message"])

    def test_move_within_home_and_across_drives(self):
        res = self.run_job("move", ["/Documentos/nota.txt"], "/Fotos")
        self.assertEqual(res["state"], "done")
        self.assertTrue((self.home / "Fotos" / "nota.txt").exists())
        self.assertFalse((self.home / "Documentos" / "nota.txt").exists())
        res = self.run_job("move", ["/Fotos"], "drive:sdb1")
        self.assertEqual(res["state"], "done", res)
        self.assertTrue((self.usb / "Fotos" / "nota.txt").exists())
        self.assertFalse((self.home / "Fotos").exists())

    def test_refuses_into_itself_same_folder_trash_and_roots(self):
        cases = [
            (("copy", ["/Fotos"], "/Fotos"), "into_itself"),
            (("move", ["/Documentos/nota.txt"], "/Documentos"), "same_folder"),
            (("copy", ["/"], "drive:sdb1"), "bad_path"),
            (("copy", ["/Fotos/a.png"], "/Documentos/nota.txt"), "not_a_folder"),
            (("delete", ["/Fotos"], "/Documentos"), "bad_op"),
            (("copy", [], "/Documentos"), "bad_sources"),
        ]
        for args, code in cases:
            with self.assertRaises(FileError, msg=args) as cm:
                self.jobs.submit(*args)
            self.assertEqual(cm.exception.code, code, args)
        self.files.trash("/Fotos/a.png")
        with self.assertRaises(FileError) as cm:
            self.jobs.submit("copy", ["/Documentos/nota.txt"], "/.local/share/Trash/files")
        self.assertEqual(cm.exception.code, "into_trash")

    def test_cancel_removes_the_partial_file(self):
        big = self.home / "grande.bin"
        big.write_bytes(os.urandom(3 * 1024 * 1024))
        gate = threading.Event()
        original_emit = self.jobs._emit

        def slow_emit(job, force=False):
            original_emit(job, force)
            if job.done_bytes and not gate.is_set():
                gate.set()
                self.jobs.cancel(job.id)
        self.jobs._emit = slow_emit
        res = self.run_job("copy", ["/grande.bin"], "drive:sdb1")
        self.assertEqual(res["state"], "cancelled", res)
        self.assertFalse((self.usb / "grande.bin").exists())
        self.assertTrue(big.exists())

    def test_moving_out_of_the_trash_drops_its_info_file(self):
        self.files.trash("/Documentos/nota.txt")
        res = self.run_job("move", ["/.local/share/Trash/files/nota.txt"], "/Fotos")
        self.assertEqual(res["state"], "done")
        self.assertFalse((self.home / ".local/share/Trash/info/nota.txt.trashinfo").exists())

    def test_clipboard_is_validated_and_shared(self):
        data = self.jobs.set_clipboard("cut", ["/Documentos/nota.txt", "/Fotos"])
        self.assertEqual(data, {"op": "cut", "paths": ["/Documentos/nota.txt", "/Fotos"], "count": 2})
        self.assertEqual(self.events[-1][0], "files.clipboard")
        with self.assertRaises(FileError):
            self.jobs.set_clipboard("cut", ["/../etc"])
        self.assertEqual(self.jobs.set_clipboard(None, None)["count"], 0)


class SimulatedDrivesTests(unittest.TestCase):
    def test_mount_eject_and_plug(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = []
            drives = SimulatedDrives(Path(tmp), lambda t, d: events.append((t, d)))
            self.assertEqual(drives.roots(), {})
            item = drives.mount("sim_usb1")
            self.assertTrue(item["mounted"] and item["simulated"])
            self.assertEqual(item["path"], "drive:sim_usb1")
            self.assertTrue((Path(tmp) / "OSCAR-USB" / "Léeme.txt").exists())
            drives.unmount("sim_usb1", eject=True)
            self.assertEqual(drives.list()["drives"], [])
            self.assertEqual(events[-1], ("drives.changed", {"removed_safely": "OSCAR-USB"}))
            with self.assertRaises(DeviceError):
                drives.mount("sim_usb1")
            drives.plug()
            self.assertEqual(events[-1][1]["added"][0]["label"], "OSCAR-USB")

    def test_size_label(self):
        self.assertEqual(size_label(16_000_000_000), "16 GB")
        self.assertEqual(size_label(1_500_000_000), "1,5 GB")
        self.assertEqual(size_label(0), "")


class FakeVariant:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value


class FakeGLib:
    Variant = FakeVariant

    class VariantType:
        @staticmethod
        def new(s):
            return s


class FakeGio:
    class BusType:
        SYSTEM = 1

    class DBusCallFlags:
        NONE = 0
        ALLOW_INTERACTIVE_AUTHORIZATION = 2


class FakeBus:
    def __init__(self, objects):
        self.objects = objects
        self.calls = []

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancel):
        self.calls.append((path, iface, method, flags))
        if method == "NameHasOwner":
            return FakeVariant("(b)", (True,))
        if method == "GetManagedObjects":
            return FakeVariant("", (self.objects,))
        if method == "Mount":
            return FakeVariant("(s)", ("/run/media/ana/FOTOS",))
        return FakeVariant("()", ())


class UDisksTests(unittest.TestCase):
    OBJECTS = {
        "/org/freedesktop/UDisks2/block_devices/sdb1": {
            "org.freedesktop.UDisks2.Block": {"IdUsage": "filesystem", "IdLabel": "FOTOS", "IdType": "vfat",
                                              "HintIgnore": False, "HintSystem": True, "Size": 32_000_000_000,
                                              "Drive": "/org/freedesktop/UDisks2/drives/Kingston"},
            "org.freedesktop.UDisks2.Filesystem": {"MountPoints": [b"/run/media/ana/FOTOS\x00"]},
        },
        "/org/freedesktop/UDisks2/drives/Kingston": {
            "org.freedesktop.UDisks2.Drive": {"Removable": True, "CanPowerOff": True, "Ejectable": False,
                                              "ConnectionBus": "usb", "Vendor": "Kingston", "Model": "DataTraveler"}},
        "/org/freedesktop/UDisks2/block_devices/nvme0n1p2": {   # disco interno del sistema: no se muestra
            "org.freedesktop.UDisks2.Block": {"IdUsage": "filesystem", "HintSystem": True, "Size": 512_000_000_000,
                                              "Drive": "/org/freedesktop/UDisks2/drives/Samsung"},
            "org.freedesktop.UDisks2.Filesystem": {"MountPoints": [list(b"/\x00")]},
        },
        "/org/freedesktop/UDisks2/drives/Samsung": {"org.freedesktop.UDisks2.Drive": {"Removable": False}},
        "/org/freedesktop/UDisks2/block_devices/sdc1": {
            "org.freedesktop.UDisks2.Block": {"IdUsage": "crypto", "HintSystem": False, "Size": 1_000_000_000_000,
                                              "Drive": "/"}},
        "/org/freedesktop/UDisks2/block_devices/sdd": {"org.freedesktop.UDisks2.Block": {"IdUsage": "", "HintSystem": False}},
    }

    def setUp(self):
        self.bus = FakeBus(self.OBJECTS)
        self.drives = UDisksDrives(bus=self.bus, modules=(FakeGio, FakeGLib))

    def test_lists_removable_filesystems_and_encrypted_drives_only(self):
        drives = self.drives.list()["drives"]
        self.assertEqual([d["id"] for d in drives], ["sdb1", "sdc1"])   # por nombre: «FOTOS», «Unidad…»
        by_id = {d["id"]: d for d in drives}
        self.assertEqual(set(by_id), {"sdb1", "sdc1"})
        self.assertEqual(by_id["sdb1"]["label"], "FOTOS")
        self.assertEqual(by_id["sdb1"]["mount_point"], "/run/media/ana/FOTOS")
        self.assertEqual(by_id["sdb1"]["path"], "drive:sdb1")
        self.assertTrue(by_id["sdb1"]["can_eject"])
        self.assertEqual(by_id["sdc1"]["kind"], "encrypted")
        self.assertEqual(by_id["sdc1"]["label"], "Unidad de 1,0 TB")
        self.assertEqual(self.drives.roots(), {"sdb1": ("FOTOS", Path("/run/media/ana/FOTOS"))})

    def test_eject_unmounts_then_powers_off(self):
        self.drives.unmount("sdb1", eject=True)
        methods = [(c[0].rsplit("/", 1)[-1], c[2], c[3]) for c in self.bus.calls if c[2] in ("Unmount", "PowerOff")]
        self.assertEqual(methods, [("sdb1", "Unmount", 2), ("Kingston", "PowerOff", 2)])

    def test_encrypted_and_bad_ids_are_refused(self):
        with self.assertRaises(DeviceError) as cm:
            self.drives.mount("sdc1")
        self.assertEqual(cm.exception.code, "encrypted")
        with self.assertRaises(DeviceError) as cm:
            self.drives.mount("../sdb1")
        self.assertEqual(cm.exception.code, "bad_drive")


if __name__ == "__main__":
    unittest.main()
