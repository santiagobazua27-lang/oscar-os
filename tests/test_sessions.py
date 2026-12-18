"""Lanzadores de sesión sin aceleración 3D: oscar-cage repite dibujando por software y
oscar-hyprland-session pasa a la sesión clásica si Hyprland no arranca. cage, Hyprland y el
generador de configuración son falsos que solo anotan lo que se les pide. También el quiosco
WebKitGTK de la sesión clásica (la parte que no necesita pantalla)."""
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from shellhost import oscar_kiosk

ROOT = Path(__file__).resolve().parent.parent
BASH = shutil.which("bash")
if BASH and "system32" in BASH.lower():   # el «bash» de WSL no sirve aquí
    BASH = None

FAKES = {
    # Sin WLR_RENDERER es el intento con la tarjeta gráfica; con él, el dibujo por software.
    "cage": ('echo "cage renderer=${WLR_RENDERER:-gpu} software=${OSCAR_SOFTWARE_RENDER:-0} '
             'dmabuf_off=${WEBKIT_DISABLE_DMABUF_RENDERER:-0} hyprland_failed=${OSCAR_HYPRLAND_FAILED:-0} $*" >> "$FAKE_LOG"\n'
             'if [[ -z ${WLR_RENDERER:-} ]]; then exit "${FAKE_CAGE_GPU:-0}"; fi\n'
             'exit "${FAKE_CAGE_SOFTWARE:-0}"'),
    "Hyprland": 'echo "Hyprland $*" >> "$FAKE_LOG"; exit "${FAKE_HYPRLAND:-0}"',
    # OSCAR_PYTHON: «python -m oscard.compositor.hyprconf …» solo devuelve la ruta de la configuración.
    "fake-python": 'echo "$FAKE_CONFIG"',
}


@unittest.skipUnless(BASH, "hace falta bash")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oscar-sesion-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        for name, body in FAKES.items():
            (bindir / name).write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8", newline="\n")
            os.chmod(bindir / name, 0o755)
        self.bindir = bindir
        self.log = self.tmp / "log.txt"
        self.log.write_text("", encoding="utf-8")

    def run_script(self, script, *args, without=(), **fake):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("WLR_", "OSCAR_", "WEBKIT_", "LIBGL_")) and k not in ("FAKE_LOG",)}
        env.update(FAKE_LOG=str(self.log), FAKE_CONFIG=str(self.tmp / "hyprland.conf"), HOME=str(self.tmp),
                   XDG_RUNTIME_DIR=str(self.tmp), OSCAR_PYTHON=str(self.bindir / "fake-python"),
                   PATH=str(self.bindir) + os.pathsep + env.get("PATH", ""))
        env.update({k: str(v) for k, v in fake.items()})
        for name in without:
            (self.bindir / name).unlink()
        proc = subprocess.run([BASH, f"session/{script}", *args], cwd=ROOT, env=env, capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        return proc, self.log.read_text(encoding="utf-8").splitlines()

    # --- oscar-cage -------------------------------------------------------------------
    def test_cage_retries_without_3d_when_the_graphics_card_fails(self):
        proc, log = self.run_script("oscar-cage", "-s", "--", "programa", FAKE_CAGE_GPU=1)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(log, [
            "cage renderer=gpu software=0 dmabuf_off=0 hyprland_failed=0 -s -- programa",
            "cage renderer=pixman software=1 dmabuf_off=1 hyprland_failed=0 -s -- programa",
        ])
        self.assertIn("sin aceleración 3D", proc.stderr)

    def test_cage_runs_once_when_it_works(self):
        proc, log = self.run_script("oscar-cage", "--", "programa")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(log), 1)

    def test_cage_respects_a_renderer_chosen_by_the_user(self):
        proc, log = self.run_script("oscar-cage", "--", "programa", WLR_RENDERER="vulkan", FAKE_CAGE_SOFTWARE=1)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(log, ["cage renderer=vulkan software=0 dmabuf_off=0 hyprland_failed=0 -- programa"])

    # --- oscar-hyprland-session ---------------------------------------------------------
    def test_hyprland_failure_opens_the_classic_session_without_3d(self):
        proc, log = self.run_script("oscar-hyprland-session", FAKE_HYPRLAND=1, FAKE_CAGE_GPU=1)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(log[0], f"Hyprland --config {self.tmp / 'hyprland.conf'}")
        self.assertEqual(len(log), 3)
        # (la ruta de oscar-session-inner se escribe distinto en Windows y en Linux: se mira el final)
        self.assertTrue(log[1].startswith("cage renderer=gpu software=0 dmabuf_off=0 hyprland_failed=1 -d -s -- "))
        self.assertTrue(log[2].startswith("cage renderer=pixman software=1 dmabuf_off=1 hyprland_failed=1 -d -s -- "))
        for line in log[1:]:
            self.assertTrue(line.endswith("/session/oscar-session-inner"), line)
        self.assertIn("Hyprland no pudo arrancar", proc.stderr)

    def test_hyprland_that_ends_well_does_not_open_anything_else(self):
        proc, log = self.run_script("oscar-hyprland-session")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(log, [f"Hyprland --config {self.tmp / 'hyprland.conf'}"])

    @unittest.skipIf(shutil.which("Hyprland") or shutil.which("hyprland"), "este equipo tiene Hyprland de verdad")
    def test_without_hyprland_the_classic_session_opens(self):
        proc, log = self.run_script("oscar-hyprland-session", without=("Hyprland",))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(log), 1)
        self.assertIn("hyprland_failed=1 -d -s --", log[0])
        self.assertIn("falta Hyprland", proc.stderr)


class KioskTests(unittest.TestCase):
    def write(self, text):
        tmp = Path(tempfile.mkdtemp(prefix="oscar-quiosco-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "url").write_text(text, encoding="utf-8")
        return str(tmp / "url")

    def test_reads_only_a_local_oscard_address(self):
        url = "http://127.0.0.1:41234/?token=abc"
        self.assertEqual(oscar_kiosk.read_access(self.write(url + "\n")), (url, "http://127.0.0.1:41234"))
        for bad in ("https://127.0.0.1:41234/", "http://localhost:41234/", "http://127.0.0.1/",
                    "http://usuario@127.0.0.1:41234/", "http://127.0.0.1:99999/", "http://ejemplo.org:80/", ""):
            with self.assertRaises(ValueError, msg=bad):
                oscar_kiosk.read_access(self.write(bad))
        with self.assertRaises(ValueError):
            oscar_kiosk.read_access(str(Path(tempfile.gettempdir()) / "no-existe-oscar" / "url"))

    def test_only_navigates_inside_oscard(self):
        origin = "http://127.0.0.1:41234"
        for uri in ("http://127.0.0.1:41234/?app=files", "http://127.0.0.1:41234", "about:blank",
                    "blob:http://127.0.0.1:41234/3f2a"):
            self.assertTrue(oscar_kiosk.allowed(uri, origin), uri)
        for uri in ("https://flathub.org/", "http://127.0.0.1:41235/", "http://127.0.0.1:41234@malo.example/",
                    "file:///etc/passwd", "data:text/html,hola", "blob:https://malo.example/1", ""):
            self.assertFalse(oscar_kiosk.allowed(uri, origin), uri)

    def test_command_line(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(oscar_kiosk.main([]), 2)
            self.assertEqual(oscar_kiosk.main([self.write("http://malo.example/")]), 1)
        self.assertIn("127.0.0.1", err.getvalue())


if __name__ == "__main__":
    unittest.main()
