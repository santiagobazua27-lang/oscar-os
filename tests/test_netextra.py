"""Redes 802.1X por la API D-Bus de NetworkManager y VPN con nmcli (con dobles)."""

import tempfile
import unittest
from pathlib import Path

from oscard.devices.common import DeviceError
from oscard.devices.netextra import NmEnterprise, NmcliVpn, enterprise_settings, find_vpn_files, validate_enterprise
from oscard.files import FileService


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


class FakeNM:
    def __init__(self, states):
        self.states = list(states)
        self.calls = []

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancel):
        self.calls.append((path, method, params))
        if method == "AddConnection":
            return V("(o)", ("/org/freedesktop/NetworkManager/Settings/7",))
        if method == "ActivateConnection":
            return V("(o)", ("/org/freedesktop/NetworkManager/ActiveConnection/3",))
        if method == "Get":
            return V("(v)", (self.states.pop(0) if len(self.states) > 1 else self.states[0],))
        return V("()", ())


OPTS = {"identity": "ana@uni.es", "password": "s3creta-larga", "domain": "uni.es"}


class EnterpriseTests(unittest.TestCase):
    def test_validation(self):
        o = validate_enterprise(dict(OPTS, eap="ttls"))
        self.assertEqual((o["eap"], o["phase2"], o["domain"]), ("ttls", "pap", "uni.es"))
        for bad in ({}, dict(OPTS, eap="md5"), dict(OPTS, domain="uni.es; rm -rf"), dict(OPTS, identity="a\nb")):
            with self.assertRaises(DeviceError):
                validate_enterprise(bad)

    def test_settings_keep_the_password_out_of_argv_and_check_the_server(self):
        s = enterprise_settings("eduroam", validate_enterprise(OPTS), V)
        x = s["802-1x"]
        self.assertEqual(x["eap"].value, ["peap"])
        self.assertTrue(x["system-ca-certs"].value)
        self.assertEqual(x["domain-suffix-match"].value, "uni.es")
        self.assertEqual(s["802-11-wireless"]["ssid"].value, b"eduroam")
        self.assertEqual(s["802-11-wireless-security"]["key-mgmt"].value, "wpa-eap")

    def test_connect_waits_until_activated(self):
        bus = FakeNM([1, 1, 2])
        nm = NmEnterprise(bus=bus, modules=(FakeGio, FakeGLib), wait_seconds=5)
        self.assertEqual(nm.connect("eduroam", OPTS), {"ok": True, "ssid": "eduroam"})
        self.assertNotIn("Delete", [c[1] for c in bus.calls])

    def test_failed_activation_removes_the_half_made_profile(self):
        bus = FakeNM([1, 4])
        nm = NmEnterprise(bus=bus, modules=(FakeGio, FakeGLib), wait_seconds=5)
        with self.assertRaises(DeviceError) as cm:
            nm.connect("eduroam", OPTS)
        self.assertEqual(cm.exception.code, "auth_failed")
        self.assertIn(("/org/freedesktop/NetworkManager/Settings/7", "Delete", None), bus.calls)


WG = "[Interface]\nPrivateKey = abc\nAddress = 10.0.0.2/32\n[Peer]\nPublicKey = def\n"
LIST = ("Casa:11111111-2222-3333-4444-555555555555:wireguard:no\n"
        "Wi‑Fi de casa:aaaaaaaa-2222-3333-4444-555555555555:802-11-wireless:yes\n"
        "Trabajo\\: oficina:bbbbbbbb-2222-3333-4444-555555555555:vpn:yes\n")


class VpnTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.active = False

        def run(args, timeout=5.0):
            self.calls.append(args)
            if args[:2] == ["nmcli", "-t"]:
                return 0, LIST.replace("wireguard:no", f"wireguard:{'yes' if self.active else 'no'}"), ""
            if args[1:3] == ["connection", "up"]:
                self.active = True
            return 0, "", ""
        self.vpn = NmcliVpn(run=run, which=lambda n: "/usr/bin/nmcli")

    def test_lists_only_vpns_with_escaped_names(self):
        conns = self.vpn.state()["connections"]
        self.assertEqual([(c["name"], c["kind"]) for c in conns], [("Casa", "WireGuard"), ("Trabajo: oficina", "VPN")])

    def test_import_by_extension_and_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            wg, other, ovpn = Path(tmp) / "casa.conf", Path(tmp) / "nginx.conf", Path(tmp) / "uni.ovpn"
            wg.write_text(WG, encoding="utf-8")
            other.write_text("server { listen 80; }", encoding="utf-8")
            ovpn.write_text("client\nremote vpn.uni.es 1194\n", encoding="utf-8")
            self.vpn.import_file(wg)
            self.assertEqual(self.calls[-2], ["nmcli", "connection", "import", "type", "wireguard", "file", str(wg)])
            self.vpn.import_file(ovpn)
            self.assertIn("openvpn", self.calls[-2])
            with self.assertRaises(DeviceError):
                self.vpn.import_file(other)

    def test_up_is_verified_and_uuids_are_checked(self):
        st = self.vpn.action("11111111-2222-3333-4444-555555555555", "up")
        self.assertTrue(st["connections"][0]["active"])
        for bad in ("../../x", "11111111-2222-3333-4444-999999999999"):
            with self.assertRaises(DeviceError):
                self.vpn.action(bad, "up")

    def test_finds_vpn_files_in_downloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "Descargas" / "vpn").mkdir(parents=True)
            (home / "Descargas" / "vpn" / "casa.conf").write_text(WG, encoding="utf-8")
            (home / "Descargas" / "otra.conf").write_text("[general]\n", encoding="utf-8")
            (home / "Documentos").mkdir()
            (home / "Documentos" / "uni.ovpn").write_text("client\n", encoding="utf-8")
            found = find_vpn_files(FileService(home))
            self.assertEqual(sorted(f["path"] for f in found), ["/Descargas/vpn/casa.conf", "/Documentos/uni.ovpn"])


if __name__ == "__main__":
    unittest.main()
