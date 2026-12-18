"""oscard.doctor: comprobación del sistema y listas de paquetes del instalador."""
import contextlib
import io
import re
import unittest
from pathlib import Path

from oscard import doctor
from oscard.doctor import FAMILIES, GROUPS, PACKAGES, PACKAGE_NAME, family_of, package_lines, run_checks

ROOT = Path(__file__).resolve().parent.parent
EVERYTHING = {"make", "Hyprland", "hyprlock", "hypridle", "dbus-update-activation-environment", "cage", "chromium",
              "nmcli", "pactl", "brightnessctl", "upower", "flatpak", "fc-list", "oscar-hyprland-session",
              "powerprofilesctl", "udisksctl", "grim", "slurp", "wl-copy", "cliphist", "hyprsunset", "playerctl",
              "pkcon", "gnome-keyring-daemon", "greetd"}


class FakeEnv(doctor.Env):
    platform = "linux"

    def __init__(self, missing=(), gi_missing=(), processes=(), services=None, family="debian", nm="running"):
        self.missing, self.gi_missing, self.procs = set(missing), set(gi_missing), set(processes)
        self.services = services or {}
        self.family, self.nm = family, nm

    def which(self, name):
        return None if name in self.missing or name not in EVERYTHING else f"/usr/bin/{name}"

    def exists(self, path):
        if path == "/usr/sbin/bluetoothd":
            return "bluetoothd" not in self.missing
        if path.endswith("/wayland-sessions/oscar-hyprland.desktop"):
            return path.startswith("/usr/share") and "oscar-hyprland-session" not in self.missing
        if path == "/usr/libexec/polkit-mate-authentication-agent-1":
            return "polkit" not in self.missing
        if path == "/usr/lib/NetworkManager/VPN/nm-openvpn-service.name":
            return "openvpn" not in self.missing
        return False

    def run(self, args, timeout=6):
        if args[1:] == ["--version"]:
            return 0, "Hyprland 0.57.2 built from branch"
        if args[0].endswith("nmcli"):
            return 0, self.nm + "\n"
        if args[0].endswith("pactl"):
            return (1 if "pipewire" in self.missing else 0), ""
        if args[:2] == ["systemctl", "is-active"]:
            return 0, "inactive\n" if "bluetooth.service" in self.missing else "active\n"
        if args[0].endswith("flatpak"):
            return 0, "" if "flathub" in self.missing else "flathub\nfedora\n"
        if args[0].endswith("fc-list"):
            return 0, "Inter,Inter Display\nNoto Color Emoji\nJetBrains Mono\n"
        return 127, ""

    def gi(self, namespace, version):
        return namespace not in self.gi_missing and not (namespace == "WebKit2" and version == "4.1" and "WebKit2-4.1" in self.gi_missing)

    def os_release(self):
        return {"debian": {"ID": "debian", "PRETTY_NAME": "Debian GNU/Linux 13 (trixie)"},
                "fedora": {"ID": "fedora", "PRETTY_NAME": "Fedora Linux 44"},
                "arch": {"ID": "arch", "PRETTY_NAME": "Arch Linux"}}[self.family]

    def processes(self):
        return self.procs

    def listdir(self, path):
        if path.endswith("xdg-desktop-portal/portals") and path.startswith("/usr/share"):
            return [p for p in ("hyprland.portal", "gtk.portal") if p not in self.missing]
        if path == "/usr/share/dbus-1/services" and "mako-service" in self.procs:
            return ["fr.emersion.mako.service"]
        return []

    def read(self, path):
        return "[D-BUS Service]\nName=org.freedesktop.Notifications\nExec=/usr/bin/mako\n" if "mako" in path else ""


def by_id(checks):
    return {c.id: c for c in checks}


class PackageListTests(unittest.TestCase):
    def test_every_entry_has_valid_names_for_every_family(self):
        for logical, names in PACKAGES.items():
            self.assertEqual(len(names), len(FAMILIES), logical)
            for per_family in names:
                for item in per_family.split():
                    for alt in item.split("|"):
                        self.assertRegex(alt, PACKAGE_NAME, f"{logical}: {alt}")
        for group, (_title, logicals) in GROUPS.items():
            for logical in logicals:
                self.assertIn(logical, PACKAGES, group)

    def test_package_lines_keep_alternatives_and_skip_repeats(self):
        lines = package_lines("debian", ["base", "hyprland", "base"])
        self.assertEqual(lines[:3], ["python3", "make", "python3-gi"])
        self.assertIn("gir1.2-webkit2-4.1|gir1.2-webkit2-4.0", lines)
        self.assertEqual(len(lines), len(set(lines)))
        self.assertIn("bluez-utils", package_lines("arch", ["dispositivos"]))
        with self.assertRaises(ValueError):
            package_lines("gentoo", ["base"])
        with self.assertRaises(ValueError):
            package_lines("arch", ["todo"])

    def test_family_detection(self):
        cases = [({"ID": "ubuntu", "ID_LIKE": "debian"}, "debian"), ({"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}, "debian"),
                 ({"ID": "fedora"}, "fedora"), ({"ID": "almalinux", "ID_LIKE": "rhel centos fedora"}, "fedora"),
                 ({"ID": "endeavouros", "ID_LIKE": "arch"}, "arch"), ({"ID": "cachyos"}, "arch"), ({"ID": "gentoo"}, None)]
        for release, expected in cases:
            self.assertEqual(family_of(release), expected, release)

    def test_polkit_agents_match_the_session_script(self):
        script = (ROOT / "session" / "oscar-hyprland-start").read_text(encoding="utf-8")
        block = script[script.index("for agent in"):script.index("; do", script.index("for agent in"))]
        self.assertEqual(set(re.findall(r"/[\w./-]+", block)), set(doctor.POLKIT_AGENTS))

    def test_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(doctor.main(["--paquetes", "fedora", "--grupos", "tienda"]), 0)
        self.assertEqual(out.getvalue().split(), ["flatpak", "flatpak-libs"])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(doctor.main(["--paquetes", "arch", "--grupos", "nada"]), 2)


class CheckTests(unittest.TestCase):
    def test_complete_system_is_ready(self):
        checks, summary = run_checks(FakeEnv())
        bad = [(c.id, c.status) for c in checks if c.status != "ok"]
        self.assertEqual(bad, [])
        self.assertTrue(summary["sessions"]["hyprland"]["ready"])
        self.assertTrue(summary["sessions"]["cage"]["ready"])
        self.assertEqual(by_id(checks)["hyprland"].detail, "versión 0.57.2")
        self.assertIn("lista para usar", doctor.render(checks, summary))

    def test_missing_hyprland_blocks_only_that_session(self):
        checks, summary = run_checks(FakeEnv(missing={"Hyprland"}, family="fedora"))
        self.assertFalse(summary["sessions"]["hyprland"]["ready"])
        self.assertEqual(summary["sessions"]["hyprland"]["missing"], ["Hyprland"])
        self.assertTrue(summary["sessions"]["cage"]["ready"])
        self.assertEqual(by_id(checks)["hyprland"].fix, "instala: hyprland")

    def test_classic_session_uses_the_webkit_kiosk_without_a_browser(self):
        checks, summary = run_checks(FakeEnv(missing={"chromium"}))
        self.assertTrue(summary["sessions"]["cage"]["ready"])
        self.assertEqual(by_id(checks)["browser"].detail, "quiosco de Oscar (WebKit2 4.1)")
        checks, summary = run_checks(FakeEnv(missing={"chromium"}, gi_missing={"WebKit2"}))
        self.assertFalse(summary["sessions"]["cage"]["ready"])
        self.assertEqual(by_id(checks)["browser"].status, "falta")

    def test_hints_use_the_family_package_names(self):
        checks, _ = run_checks(FakeEnv(gi_missing={"GtkLayerShell", "WebKit2-4.1"}, family="arch"))
        c = by_id(checks)
        self.assertEqual(c["layershell"].status, "falta")
        self.assertEqual(c["layershell"].fix, "instala: gtk-layer-shell")
        self.assertEqual(c["webkit"].detail, "WebKit2 4.0")   # la 4.1 falta pero la 4.0 vale

    def test_optional_pieces_are_warnings_with_fixes(self):
        env = FakeEnv(missing={"hyprlock", "flathub", "bluetooth.service", "polkit", "gtk.portal"}, nm="asleep")
        checks, summary = run_checks(env)
        c = by_id(checks)
        for cid in ("hyprlock", "flathub", "bluetooth", "polkit", "portal-gtk", "network"):
            self.assertEqual(c[cid].status, "aviso", cid)
        self.assertIn("flatpak remote-add --user --if-not-exists flathub", c["flathub"].fix)
        self.assertEqual(c["bluetooth"].fix, "sudo systemctl enable --now bluetooth")
        self.assertEqual(c["network"].fix, "sudo systemctl enable --now NetworkManager")
        self.assertTrue(summary["sessions"]["hyprland"]["ready"])   # avisos: la sesión arranca igual

    def test_other_notification_servers_are_reported(self):
        checks, _ = run_checks(FakeEnv(processes={"mako"}))
        self.assertEqual(by_id(checks)["notifier"].status, "aviso")
        self.assertIn("mako", by_id(checks)["notifier"].detail)
        checks, _ = run_checks(FakeEnv(processes={"mako-service"}))
        self.assertEqual(by_id(checks)["notifier"].status, "ok")
        self.assertIn("fr.emersion.mako.service", by_id(checks)["notifier"].detail)

    def test_not_linux(self):
        env = FakeEnv()
        env.platform = "win32"
        checks, summary = run_checks(env)
        self.assertEqual(by_id(checks)["linux"].status, "falta")
        self.assertFalse(any(s["ready"] for s in summary["sessions"].values()))


if __name__ == "__main__":
    unittest.main()
