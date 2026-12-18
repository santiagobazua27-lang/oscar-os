"""Tienda: validación, catálogo de Flathub (sin red), demo y cola de operaciones."""

import io
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path

from oscard.store import StoreService, validate
from oscard.store.backend_demo import DemoBackend
from oscard.store.catalog_demo import DemoCatalog
from oscard.store.catalog_flathub import FlathubCatalog, html_to_blocks, normalize_details, summarize_permissions
from oscard.store.ops import Conflict, OperationManager, OpError

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "flathub-gimp.json").read_text(encoding="utf-8"))


class ValidateTests(unittest.TestCase):
    def test_app_ids(self):
        for good in ("org.gimp.GIMP", "com.github.tchx84.Flatseal", "io.github.some_dev.App-Name", "org.oscaros.Demo.Lienzo"):
            self.assertEqual(validate.app_id(good), good)
        for bad in ("--help", "-org.x.y", "org.gimp", "org..gimp.GIMP", "org/gimp/GIMP", "../etc/passwd", "org.gimp.GIMP ",
                    "org.gimp.GIMP;rm -rf ~", "", None, 42, "a" * 300):
            with self.assertRaises(validate.StoreInputError, msg=repr(bad)):
                validate.app_id(bad)

    def test_query_and_category(self):
        self.assertEqual(validate.query("  editor\x00 de fotos "), "editor de fotos")
        with self.assertRaises(validate.StoreInputError):
            validate.query("   ")
        self.assertEqual(validate.category("graphics"), "graphics")
        with self.assertRaises(validate.StoreInputError):
            validate.category("Graphics; DROP")


class FlathubNormalizationTests(unittest.TestCase):
    def test_details_from_fixture(self):
        d = normalize_details(FIXTURE["appstream"], FIXTURE["summary"])
        self.assertEqual(d["id"], "org.gimp.GIMP")
        self.assertIn("graphics", d["categories"])
        self.assertTrue(d["screenshots"])
        self.assertTrue(all(s["thumb"].startswith("https://") for s in d["screenshots"]))
        self.assertTrue(d["description"] and d["description"][0]["type"] == "p")
        self.assertEqual(d["download_size"], FIXTURE["summary"]["download_size"])
        self.assertIn("x86_64", d["arches"])
        self.assertTrue(any(p["level"] == "high" for p in d["permissions"]))  # GIMP pide acceso a «host»

    def test_html_to_blocks_never_keeps_markup(self):
        blocks = html_to_blocks('<p>Hola <em>mundo</em></p><ul><li>uno</li><li><script>x</script>dos</li></ul><p>fin<br/>bien</p>')
        self.assertEqual(blocks[0], {"type": "p", "text": "Hola mundo"})
        self.assertEqual(blocks[1]["type"], "ul")
        self.assertEqual(blocks[2]["text"], "fin bien")
        self.assertNotIn("<", json.dumps(blocks))

    def test_permissions_summary(self):
        perms = summarize_permissions({"shared": ["network"], "filesystems": ["home", "/run/udev", "xdg-download"],
                                       "session-bus": {"talk": ["org.freedesktop.Flatpak"]}})
        texts = [p["text"] for p in perms]
        self.assertEqual(perms[0]["level"], "high")
        self.assertIn("Puede ejecutar órdenes fuera del aislamiento", texts)
        self.assertFalse(any("/run/udev" in t for t in texts))

    def test_catalog_requests_and_errors_without_network(self):
        sent = []

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout):
            sent.append((req.get_method(), req.full_url, req.data))
            if "/appstream/org.nope.Nope" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
            if "/collection/trending" in req.full_url:
                raise urllib.error.URLError("sin red")
            return FakeResponse(json.dumps({"hits": [{"app_id": "org.gimp.GIMP", "name": "GIMP", "summary": "s",
                                                      "main_categories": "graphics"}],
                                            "page": 1, "totalPages": 1, "totalHits": 1}).encode())

        cat = FlathubCatalog(opener=opener)
        res = cat.search("editor", category="graphics")
        method, url, body = sent[-1]
        self.assertEqual(method, "POST")
        self.assertIn("/search?locale=es", url)
        self.assertEqual(json.loads(body)["filters"], [{"filterType": "main_categories", "value": "Graphics"}])
        self.assertEqual(res["apps"][0]["categories"], ["graphics"])
        cat.search("editor", category="graphics")
        self.assertEqual(len(sent), 1)  # caché
        with self.assertRaises(OpError) as ctx:
            cat.details("org.nope.Nope")
        self.assertEqual(ctx.exception.code, "not_found")
        with self.assertRaises(OpError) as ctx:
            cat.collection("trending")
        self.assertEqual(ctx.exception.code, "offline")
        home = cat.home()  # una sección falla, las demás se muestran
        self.assertEqual({s["id"] for s in home["sections"]}, {"popular", "recently-updated"})


class DemoAndQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.catalog = DemoCatalog()
        self.backend = DemoBackend(self.catalog, Path(self.tmp.name) / "demo.json", speed=40.0, tick=0.01)
        self.events = []
        self.finished = {}
        self.cv = threading.Condition()

        def publish(kind, data):
            with self.cv:
                self.events.append((kind, data))
                if kind == "store.op" and data["state"] in ("succeeded", "failed", "cancelled"):
                    self.finished[data["id"]] = data
                self.cv.notify_all()

        self.manager = OperationManager(publish, {"demo": self.backend})

    def tearDown(self):
        self.tmp.cleanup()

    def wait_final(self, op_id, timeout=10):
        with self.cv:
            self.cv.wait_for(lambda: op_id in self.finished, timeout)
        return self.finished.get(op_id)

    def test_demo_catalog_is_clearly_marked(self):
        home = self.catalog.home()
        self.assertTrue(all(a["demo"] for s in home["sections"] for a in s["apps"]))
        self.assertTrue(all(a["id"].startswith("org.oscaros.Demo.") for s in home["sections"] for a in s["apps"]))
        d = self.catalog.details("org.oscaros.Demo.Lienzo")
        self.assertTrue(d["screenshots"] and "demo" in d["screenshots"][0]["caption"])
        self.assertEqual(self.catalog.search("lienzo")["apps"][0]["id"], "org.oscaros.Demo.Lienzo")

    def test_install_success_is_verified(self):
        op = self.manager.submit("install", "org.oscaros.Demo.Lienzo", "demo", "Lienzo")
        final = self.wait_final(op["id"])
        self.assertEqual(final["state"], "succeeded")
        self.assertTrue(final["verified"] and final["simulated"])
        self.assertIn("org.oscaros.Demo.Lienzo", self.backend.installed())
        progress = [d["progress"] for k, d in self.events if k == "store.op" and d["id"] == op["id"]]
        self.assertTrue(any(0 < p < 100 for p in progress))

    def test_failure_is_reported_and_not_installed(self):
        op = self.manager.submit("install", "org.oscaros.Demo.Fallo", "demo", None)
        final = self.wait_final(op["id"])
        self.assertEqual(final["state"], "failed")
        self.assertEqual(final["error"]["code"], "network")
        self.assertFalse(final["verified"])
        self.assertNotIn("org.oscaros.Demo.Fallo", self.backend.installed())

    def test_cancel_running_and_queued(self):
        slow = self.manager.submit("install", "org.oscaros.Demo.Lento", "demo", None)
        queued = self.manager.submit("install", "org.oscaros.Demo.Orbita", "demo", None)
        with self.cv:
            self.cv.wait_for(lambda: any(k == "store.op" and d["id"] == slow["id"] and d["progress"] > 1 for k, d in self.events), 5)
        self.assertEqual(self.manager.cancel(queued["id"])["state"], "cancelled")
        self.assertEqual(self.manager.cancel(slow["id"])["state"], "cancelling")
        self.assertEqual(self.wait_final(slow["id"])["state"], "cancelled")
        self.assertNotIn("org.oscaros.Demo.Lento", self.backend.installed())
        self.assertNotIn("org.oscaros.Demo.Orbita", self.backend.installed())

    def test_conflicting_operations_are_rejected(self):
        self.manager.submit("install", "org.oscaros.Demo.Lento", "demo", None)
        with self.assertRaises(Conflict):
            self.manager.submit("install", "org.oscaros.Demo.Lento", "demo", None)

    def test_update_and_uninstall(self):
        self.assertTrue(self.backend.installed()["org.oscaros.Demo.Notas"]["update"])
        up = self.manager.submit("update", "org.oscaros.Demo.Notas", "demo", None)
        self.assertEqual(self.wait_final(up["id"])["state"], "succeeded")
        self.assertFalse(self.backend.installed()["org.oscaros.Demo.Notas"]["update"])
        rm = self.manager.submit("uninstall", "org.oscaros.Demo.Ritmo", "demo", None)
        self.assertEqual(self.wait_final(rm["id"])["state"], "succeeded")
        self.assertNotIn("org.oscaros.Demo.Ritmo", self.backend.installed())

    def test_success_without_verification_is_a_failure(self):
        class Liar:
            def run(self, op, report):
                report(progress=100, phase="hecho")

            def verify(self, op):
                return False

            def cancel(self, op):
                pass

        events = []
        done = threading.Event()
        manager = OperationManager(lambda k, d: (events.append((k, d)), k == "store.changed" and done.set()), {"flathub": Liar()})
        manager.submit("install", "org.example.App", "flathub", None)
        self.assertTrue(done.wait(5))
        final = [d for k, d in events if k == "store.op"][-1]
        self.assertEqual(final["state"], "failed")
        self.assertEqual(final["error"]["code"], "verification_failed")


class StoreServiceTests(unittest.TestCase):
    def test_browse_mode_cannot_install_real_apps(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = StoreService(lambda *a: None, Path(tmp), lambda: "user", mode="browse", flathub=FlathubCatalog(opener=lambda *a, **k: None))
            self.assertEqual(svc.mode, "browse")
            self.assertEqual(svc.sources(), ["flathub", "demo"])
            status = svc.status()
            self.assertFalse(status["can_install"]["flathub"])
            self.assertTrue(status["can_install"]["demo"])
            with self.assertRaises(OpError) as ctx:
                svc.submit("flathub", "install", "org.gimp.GIMP", "GIMP")
            self.assertEqual(ctx.exception.code, "unavailable")
            with self.assertRaises(OpError):
                svc.submit("demo", "install", "org.gimp.GIMP", "GIMP")  # no está en la demo


if __name__ == "__main__":
    unittest.main()
