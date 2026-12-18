"""scripts/instalar.sh contra un sistema falso: apt/dnf/pacman, sudo, make y flatpak solo anotan
lo que se les pide, así que se comprueba el plan y las órdenes exactas sin instalar nada."""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from oscard.doctor import FAMILIES, PACKAGES

ROOT = Path(__file__).resolve().parent.parent
BASH = shutil.which("bash")
if BASH and "system32" in BASH.lower():   # el «bash» de WSL no sirve aquí
    BASH = None

# El instalador se niega a seguir si lo ejecuta root, a propósito: pide sudo solo para lo que lo
# necesita. Si las pruebas corren como root (en un contenedor, por ejemplo), las que recorren una
# instalación no pueden pasar: se omiten avisando y se comprueba la negativa en su lugar.
AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
needs_normal_user = unittest.skipIf(
    AS_ROOT, "como root el instalador se niega a seguir (a propósito): ejecuta las pruebas con un usuario normal")


def all_names(family: str) -> set[str]:
    i = FAMILIES.index(family)
    return {alt for v in PACKAGES.values() for item in v[i].split() for alt in item.split("|")}


FAKES = {
    "uname": 'echo Linux',
    "sudo": 'echo "sudo $*" >> "$FAKE_LOG"; exec "$@"',
    "apt-get": 'echo "apt-get $*" >> "$FAKE_LOG"',
    "apt-cache": 'pkg="${@: -1}"; for p in $FAKE_AVAILABLE; do [[ $p == "$pkg" ]] && exit 0; done; exit 100',
    "dpkg-query": ('pkg="${@: -1}"; for p in $FAKE_INSTALLED; do [[ $p == "$pkg" ]] && { printf "install ok installed"; exit 0; }; done; '
                   'exit 1'),
    "rpm": 'pkg="${@: -1}"; for p in $FAKE_INSTALLED; do [[ $p == "$pkg" ]] && exit 0; done; exit 1',
    "dnf": ('if [[ $1 == install ]]; then echo "dnf $*" >> "$FAKE_LOG"; exit 0; fi; '
            'pkg="${@: -1}"; for p in $FAKE_AVAILABLE; do [[ $p == "$pkg" ]] && exit 0; done; exit 1'),
    "pacman": ('case "$1" in -Qi) list=$FAKE_INSTALLED;; -Si) list=$FAKE_AVAILABLE;; *) echo "pacman $*" >> "$FAKE_LOG"; exit 0;; esac; '
               'for p in $list; do [[ $p == "$2" ]] && exit 0; done; exit 1'),
    "make": 'echo "make $*" >> "$FAKE_LOG"',
    "flatpak": 'echo "flatpak $*" >> "$FAKE_LOG"',
    "systemctl": 'echo "systemctl $*" >> "$FAKE_LOG"',
}


@unittest.skipUnless(BASH, "hace falta bash")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oscar-inst-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        fakes = dict(FAKES, python3=f'exec "{Path(sys.executable).as_posix()}" "$@"')
        for name, body in fakes.items():
            (bindir / name).write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8", newline="\n")
            os.chmod(bindir / name, 0o755)
        self.bindir = bindir
        self.log = self.tmp / "log.txt"
        self.log.write_text("", encoding="utf-8")

    def run_installer(self, *args, family_id="debian", installed=(), available=None, stdin="", like=""):
        osr = self.tmp / "os-release"
        osr.write_text(f'ID={family_id}\nID_LIKE="{like}"\nPRETTY_NAME="Prueba {family_id}"\n', encoding="utf-8", newline="\n")
        env = dict(os.environ, FAKE_LOG=str(self.log), FAKE_INSTALLED=" ".join(installed),
                   FAKE_AVAILABLE=" ".join(available or ()), OSCAR_OS_RELEASE=str(osr), HOME=str(self.tmp),
                   PATH=str(self.bindir) + os.pathsep + os.environ.get("PATH", ""), PYTHONIOENCODING="utf-8")
        proc = subprocess.run([BASH, "scripts/instalar.sh", *args], cwd=ROOT, env=env, input=stdin, capture_output=True,
                              text=True, encoding="utf-8", timeout=180)
        return proc, self.log.read_text(encoding="utf-8")

    @unittest.skipUnless(AS_ROOT, "solo cuando las pruebas se ejecutan como root")
    def test_refuses_to_run_as_root(self):
        proc, log = self.run_installer("--si", available=all_names("debian"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("sin sudo", proc.stderr)
        self.assertEqual(log, "")

    @needs_normal_user
    def test_debian_resolves_alternatives_and_reports_missing(self):
        missing = {"hyprlock", "hypridle", "hyprpolkitagent", "xdg-desktop-portal-hyprland", "gir1.2-webkit2-4.1"}
        proc, log = self.run_installer("--si", installed=("python3", "make", "fontconfig"),
                                       available=all_names("debian") - missing)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("sudo apt-get update -qq", log)
        install = next(line for line in log.splitlines() if line.startswith("apt-get install"))
        self.assertTrue(install.startswith("apt-get install -y "))
        names = install.split()[3:]
        self.assertIn("gir1.2-webkit2-4.0", names)          # la 4.1 no está: segunda alternativa
        self.assertIn("mate-polkit", names)                 # hyprpolkitagent no está
        self.assertIn("hyprland", names)
        for absent in ("hyprlock", "python3", "make", "cage"):
            self.assertNotIn(absent, names)
        self.assertIn("No están en tus repositorios: hyprlock hypridle xdg-desktop-portal-hyprland", proc.stdout)
        self.assertIn("sudo make install PREFIX=/usr/local SESSIONDIR=/usr/share/wayland-sessions", log)
        self.assertIn("flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo", log)

    @needs_normal_user
    def test_without_hyprland_falls_back_to_cage(self):
        proc, log = self.run_installer("--si", "--sin-flathub", available=all_names("debian") - {"hyprland"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("instalo la sesión clásica (cage)", proc.stdout)
        install = next(line for line in log.splitlines() if line.startswith("apt-get install")).split()
        self.assertIn("cage", install)
        self.assertIn("chromium", install)
        self.assertNotIn("gir1.2-gtklayershell-0.1", install)
        self.assertNotIn("flatpak remote-add", log)

    @needs_normal_user
    def test_fedora_and_arch_use_their_package_managers(self):
        proc, log = self.run_installer("--si", family_id="fedora", available=all_names("fedora"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        install = next(line for line in log.splitlines() if line.startswith("dnf install")).split()
        self.assertEqual(install[:3], ["dnf", "install", "-y"])
        self.assertIn("webkit2gtk4.1", install)
        self.assertIn("NetworkManager-wifi", install)
        self.log.write_text("", encoding="utf-8")
        proc, log = self.run_installer("--si", "--sesion", "ambas", family_id="endeavouros", like="arch",
                                       available=all_names("arch"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        install = next(line for line in log.splitlines() if line.startswith("pacman -S")).split()
        self.assertEqual(install[:4], ["pacman", "-S", "--needed", "--noconfirm"])
        self.assertIn("hyprland", install)
        self.assertIn("cage", install)
        self.assertIn("bluez-utils", install)

    def test_rejects_unknown_values_without_running_anything(self):
        for args in (["--sesion", "rm -rf /"], ["--prefijo", "/usr/local; rm -rf /"], ["--prefijo", "/opt/../etc"],
                     ["--prefijo", "relativa"], ["--borrar-todo"], ["--sesion"]):
            proc, log = self.run_installer(*args, available=all_names("debian"))
            self.assertNotEqual(proc.returncode, 0, args)
            self.assertEqual(log, "", args)

    @needs_normal_user
    def test_unknown_distro_needs_manual_packages(self):
        proc, log = self.run_installer("--si", family_id="gentoo")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--sin-paquetes", proc.stderr)
        proc, log = self.run_installer("--si", "--sin-paquetes", "--sin-flathub", family_id="gentoo")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("make install PREFIX=/usr/local", log)

    @needs_normal_user
    def test_answering_no_changes_nothing(self):
        proc, log = self.run_installer(available=all_names("debian"), stdin="n\n")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Cancelado", proc.stdout)
        self.assertNotIn("apt-get install", log)
        self.assertNotIn("make", log)

    @needs_normal_user
    def test_uninstall(self):
        proc, log = self.run_installer("--desinstalar", "--prefijo", "/opt/oscar")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("sudo make uninstall PREFIX=/opt/oscar SESSIONDIR=/usr/share/wayland-sessions", log)


    @needs_normal_user
    def test_undo_greeter_without_backups_only_disables_greetd(self):
        proc, log = self.run_installer("--quitar-pantalla-de-inicio")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("systemctl disable greetd.service", log)
        self.assertIn("activa el tuyo", proc.stdout)

    @needs_normal_user
    def test_greeter_option_adds_the_login_packages(self):
        proc, log = self.run_installer("--si", "--pantalla-de-inicio", "--sin-flathub", family_id="arch",
                                       installed=("python", "make"), available=all_names("arch"))
        install = next((line for line in log.splitlines() if line.startswith("pacman -S")), "")
        self.assertIn("greetd", install.split())
        self.assertIn("gnome-keyring", install.split())


if __name__ == "__main__":
    unittest.main()
