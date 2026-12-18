"""Comprobación del sistema para Oscar OS: qué hay instalado, qué falta y cómo instalarlo.

    python3 -m oscard.doctor                    informe legible
    python3 -m oscard.doctor --json             el mismo informe para otros programas
    python3 -m oscard.doctor --paquetes debian --grupos base,hyprland
                                                paquetes que instala scripts/instalar.sh

Solo lee el estado del sistema: no instala ni cambia nada. Las órdenes que ejecuta son fijas
(nmcli, pactl, flatpak, fc-list…), nunca construidas a partir de lo que escriba el usuario.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

FAMILIES = ("debian", "fedora", "arch")

# Nombre lógico → paquetes en (Debian/Ubuntu, Fedora, Arch). Varios paquetes separados por
# espacios; «a|b» = el primero de ellos que exista en los repositorios de la distribución.
# Comprobados el 16-12-2026 con tools/comprobar_paquetes.py en Debian 13, Ubuntu 24.04 y 26.04,
# Fedora 44, 45 y rawhide y Arch. Hyprland y sus piezas (hyprlock, hypridle, su portal y
# hyprpolkitagent) solo están en Arch y en Ubuntu 26.04: en el resto el instalador elige la
# sesión con cage. Las variantes «-4.0» de WebKit solo existen en versiones anteriores.
PACKAGES: dict[str, tuple[str, str, str]] = {
    "python": ("python3", "python3", "python"),
    "make": ("make", "make", "make"),
    "pygobject": ("python3-gi python3-gi-cairo", "python3-gobject", "python-gobject"),
    "fontconfig": ("fontconfig", "fontconfig", "fontconfig"),
    "gtk3": ("gir1.2-gtk-3.0", "gtk3", "gtk3"),
    "webkit": ("gir1.2-webkit2-4.1|gir1.2-webkit2-4.0", "webkit2gtk4.1|webkit2gtk4.0", "webkit2gtk-4.1"),
    "layershell": ("gir1.2-gtklayershell-0.1", "gtk-layer-shell", "gtk-layer-shell"),
    "hyprland": ("hyprland", "hyprland", "hyprland"),
    "hyprlock": ("hyprlock", "hyprlock", "hyprlock"),
    "hypridle": ("hypridle", "hypridle", "hypridle"),
    "portal-hyprland": ("xdg-desktop-portal-hyprland", "xdg-desktop-portal-hyprland", "xdg-desktop-portal-hyprland"),
    "portal-gtk": ("xdg-desktop-portal-gtk", "xdg-desktop-portal-gtk", "xdg-desktop-portal-gtk"),
    "polkit-agent": ("hyprpolkitagent|mate-polkit|lxpolkit|polkit-kde-agent-1",
                     "hyprpolkitagent|mate-polkit|lxpolkit|polkit-kde",
                     "hyprpolkitagent|polkit-gnome|lxqt-policykit"),
    "dbus-tools": ("dbus-bin|dbus", "dbus-tools", "dbus"),
    "cage": ("cage", "cage", "cage"),
    "browser": ("chromium|firefox-esr|firefox", "chromium|firefox", "chromium|firefox"),
    "networkmanager": ("network-manager", "NetworkManager NetworkManager-wifi", "networkmanager"),
    # pactl (de pulseaudio-utils/libpulse) es lo que usa oscard para hablar con PipeWire
    "pipewire": ("pipewire pipewire-pulse wireplumber pulseaudio-utils", "pipewire pipewire-pulseaudio wireplumber pulseaudio-utils",
                 "pipewire pipewire-pulse wireplumber libpulse"),
    "bluez": ("bluez", "bluez", "bluez bluez-utils"),
    "brightnessctl": ("brightnessctl", "brightnessctl", "brightnessctl"),
    "upower": ("upower", "upower", "upower"),
    "flatpak": ("flatpak gir1.2-flatpak-1.0", "flatpak flatpak-libs", "flatpak"),
    # Uso diario (bloques 2 y 3). Comprobados el 17-12-2026: todos existen en Debian 13, Ubuntu 24.04
    # y 26.04, Fedora 44/45/rawhide y Arch, salvo hyprsunset (solo Arch; sin él, Oscar pone su filtro).
    "hyprsunset": ("hyprsunset", "hyprsunset", "hyprsunset"),
    "screenshot": ("grim slurp", "grim slurp", "grim slurp"),
    "wl-clipboard": ("wl-clipboard", "wl-clipboard", "wl-clipboard"),
    "cliphist": ("cliphist", "cliphist", "cliphist"),
    "playerctl": ("playerctl", "playerctl", "playerctl"),
    "udisks": ("udisks2", "udisks2", "udisks2"),
    "ppd": ("power-profiles-daemon|tuned-ppd", "tuned-ppd|power-profiles-daemon", "power-profiles-daemon"),
    "packagekit": ("packagekit", "PackageKit", "packagekit"),
    "keyring": ("gnome-keyring libpam-gnome-keyring", "gnome-keyring gnome-keyring-pam", "gnome-keyring"),
    "openvpn": ("network-manager-openvpn", "NetworkManager-openvpn", "networkmanager-openvpn"),
    "greetd": ("greetd", "greetd", "greetd"),
    "font-inter": ("fonts-inter", "rsms-inter-fonts", "inter-font"),
    "font-emoji": ("fonts-noto-color-emoji", "google-noto-color-emoji-fonts", "noto-fonts-emoji"),
    "font-mono": ("fonts-jetbrains-mono", "jetbrains-mono-fonts", "ttf-jetbrains-mono"),
}

GROUPS: dict[str, tuple[str, list[str]]] = {
    "base": ("Imprescindible: oscard, avisos de las apps y Bluetooth", ["python", "make", "pygobject", "fontconfig"]),
    "hyprland": ("Sesión «Oscar OS (Hyprland)»: mosaico nativo, bloqueo, portales y polkit",
                 ["gtk3", "webkit", "layershell", "hyprland", "hyprlock", "hypridle", "portal-hyprland",
                  "portal-gtk", "polkit-agent", "dbus-tools", "hyprsunset"]),
    "cage": ("Sesión «Oscar OS» clásica (cage y un navegador en modo quiosco)", ["cage", "browser"]),
    "dispositivos": ("Wi‑Fi, VPN, sonido, Bluetooth, brillo, batería y memorias USB",
                     ["networkmanager", "openvpn", "pipewire", "bluez", "brightnessctl", "upower", "ppd", "udisks"]),
    "escritorio": ("Capturas de pantalla, portapapeles y música", ["screenshot", "wl-clipboard", "cliphist", "playerctl"]),
    "sistema": ("Actualizaciones del sistema y llavero de contraseñas", ["packagekit", "keyring"]),
    "inicio": ("Pantalla de inicio de sesión de Oscar (greetd)", ["greetd", "cage", "gtk3", "webkit", "keyring"]),
    "tienda": ("Tienda de aplicaciones (Flatpak)", ["flatpak"]),
    "fuentes": ("Tipografías de la interfaz", ["font-inter", "font-emoji", "font-mono"]),
}

# Agentes de polkit que conoce session/oscar-hyprland-start (las pruebas comprueban que coinciden).
POLKIT_AGENTS = (
    "/usr/lib/hyprpolkitagent/hyprpolkitagent", "/usr/libexec/hyprpolkitagent",
    "/usr/libexec/polkit-mate-authentication-agent-1", "/usr/lib/mate-polkit/polkit-mate-authentication-agent-1",
    "/usr/libexec/polkit-gnome-authentication-agent-1", "/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1",
    "/usr/lib/x86_64-linux-gnu/libexec/polkit-kde-authentication-agent-1", "/usr/libexec/kf6/polkit-kde-authentication-agent-1",
    "/usr/bin/lxpolkit", "/usr/bin/lxqt-policykit-agent",
)
SBIN_DIRS = ("/usr/local/sbin", "/usr/sbin", "/sbin")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "brave-browser", "microsoft-edge-stable", "firefox")
OTHER_NOTIFIERS = ("mako", "dunst", "swaync", "xfce4-notifyd", "fnott", "notification-daemon", "notify-osd")
DATA_DIRS = ("/usr/share", "/usr/local/share")
PACKAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._-]*$")


def family_of(os_release: dict) -> str | None:
    ids = {os_release.get("ID", "")} | set(os_release.get("ID_LIKE", "").split())
    if ids & {"debian", "ubuntu"}:
        return "debian"
    if ids & {"fedora", "rhel", "centos"}:
        return "fedora"
    if ids & {"arch", "archlinux", "manjaro", "endeavouros", "cachyos"}:
        return "arch"
    return None


def package_lines(family: str, groups: list[str]) -> list[str]:
    """Una línea por paquete a instalar; «a|b» si hay alternativas. Sin repeticiones."""
    if family not in FAMILIES:
        raise ValueError(f"familia desconocida: {family}")
    index = FAMILIES.index(family)
    out: list[str] = []
    for group in groups:
        if group not in GROUPS:
            raise ValueError(f"grupo desconocido: {group}")
        for logical in GROUPS[group][1]:
            for item in PACKAGES[logical][index].split():
                if not all(PACKAGE_NAME.match(name) for name in item.split("|")):
                    raise ValueError(f"nombre de paquete no válido: {item}")
                if item not in out:
                    out.append(item)
    return out


def hint(logical: str, family: str | None) -> str:
    if family in FAMILIES:
        return PACKAGES[logical][FAMILIES.index(family)].replace("|", " o ")
    return " / ".join(f"{fam}: {names.replace('|', ' o ')}" for fam, names in zip(FAMILIES, PACKAGES[logical]))


class Env:
    """Acceso de solo lectura al sistema. Las pruebas lo sustituyen por uno falso."""

    platform = sys.platform

    def which(self, name: str) -> str | None:
        # También en sbin: en Debian y Raspberry Pi OS greetd está en /usr/sbin, fuera del PATH de un usuario normal.
        return shutil.which(name) or shutil.which(name, path=os.pathsep.join(SBIN_DIRS))

    def exists(self, path: str) -> bool:
        return os.path.exists(path)

    def run(self, args: list[str], timeout: float = 6) -> tuple[int, str]:
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return 127, ""
        return proc.returncode, proc.stdout

    def gi(self, namespace: str, version: str) -> bool:
        """¿Se puede importar gi.repository.<namespace> en esa versión? (en otro proceso)."""
        code = ("import importlib, sys, gi; gi.require_version(sys.argv[1], sys.argv[2]); "
                "importlib.import_module('gi.repository.' + sys.argv[1])")
        rc, _ = self.run([sys.executable, "-c", code, namespace, version], timeout=20)
        return rc == 0

    def os_release(self) -> dict:
        for path in ("/etc/os-release", "/usr/lib/os-release"):
            try:
                text = Path(path).read_text(encoding="utf-8")
            except OSError:
                continue
            out = {}
            for line in text.splitlines():
                key, sep, value = line.partition("=")
                if sep:
                    out[key.strip()] = value.strip().strip('"').strip("'")
            return out
        return {}

    def processes(self) -> set[str]:
        names = set()
        for comm in Path("/proc").glob("[0-9]*/comm"):
            try:
                names.add(comm.read_text(encoding="utf-8").strip())
            except OSError:
                pass
        return names

    def read(self, path: str) -> str:
        try:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def listdir(self, path: str) -> list[str]:
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []


@dataclass
class Check:
    group: str
    id: str
    title: str
    status: str               # ok | falta | aviso
    detail: str = ""
    fix: str = ""
    needed_by: list[str] = field(default_factory=list)   # sesiones que no arrancan sin esto


def run_checks(env: Env | None = None) -> tuple[list[Check], dict]:
    env = env or Env()
    rel = env.os_release() if env.platform.startswith("linux") else {}
    fam = family_of(rel)
    checks: list[Check] = []

    def add(group, cid, title, ok, detail="", logical=None, needed_by=(), warn=False, fix=""):
        status = "ok" if ok else ("aviso" if warn else "falta")
        if not ok and logical and not fix:
            fix = f"instala: {hint(logical, fam)}"
        checks.append(Check(group, cid, title, status, detail, "" if ok else fix, list(needed_by)))

    both = ("hyprland", "cage")
    linux = env.platform.startswith("linux")
    add("base", "linux", "Linux", linux, rel.get("PRETTY_NAME", "") if linux else
        "Aquí solo funciona el modo de desarrollo (python -m oscard --dev): las sesiones necesitan Linux.",
        needed_by=both, fix="usa una distribución Linux")
    py_ok = sys.version_info >= (3, 10)
    add("base", "python", "Python 3.10 o posterior", py_ok, f"Python {sys.version.split()[0]}", "python", both)
    gi_ok = env.gi("GLib", "2.0")
    add("base", "pygobject", "PyGObject (avisos de las apps, Bluetooth, Flatpak)", gi_ok,
        "" if gi_ok else "Sin él no hay avisos de las apps ni Bluetooth, y la tienda solo explora Flathub.",
        "pygobject", ("hyprland",))
    add("base", "make", "make (para instalar)", bool(env.which("make")), "", "make", warn=True)
    installed = [d for d in DATA_DIRS if env.exists(f"{d}/wayland-sessions/oscar-hyprland.desktop")]
    add("base", "instalado", "Oscar OS instalado", bool(env.which("oscar-hyprland-session")) and bool(installed),
        f"sesiones en {installed[0]}/wayland-sessions" if installed else "",
        warn=True, fix="ejecuta scripts/instalar.sh (o make install SESSIONDIR=/usr/share/wayland-sessions)")

    # --- sesión Hyprland ---
    hypr = env.which("Hyprland") or env.which("hyprland")
    version = ""
    if hypr:
        rc, out = env.run([hypr, "--version"])
        match = re.search(r"Hyprland\s+v?(\d+\.\d+(?:\.\d+)?)", out or "")
        version = f"versión {match.group(1)}" if match else ""
    add("hyprland", "hyprland", "Hyprland", bool(hypr), version, "hyprland", ("hyprland",))
    add("hyprland", "gtk3", "GTK 3 (PyGObject)", gi_ok and env.gi("Gtk", "3.0"), "", "gtk3", ("hyprland",))
    webkit = next((v for v in ("4.1", "4.0") if gi_ok and env.gi("WebKit2", v)), None)
    add("hyprland", "webkit", "WebKitGTK (dibuja el shell)", bool(webkit), f"WebKit2 {webkit}" if webkit else "",
        "webkit", ("hyprland",))
    add("hyprland", "layershell", "gtk-layer-shell (barra, dock y fondo)", gi_ok and env.gi("GtkLayerShell", "0.1"),
        "", "layershell", ("hyprland",))
    add("hyprland", "hyprlock", "hyprlock (pantalla de bloqueo)", bool(env.which("hyprlock")),
        "" if env.which("hyprlock") else "Sin él, Super+L y el bloqueo automático no funcionan.", "hyprlock", warn=True)
    add("hyprland", "hypridle", "hypridle (bloqueo y suspensión por inactividad)", bool(env.which("hypridle")),
        "", "hypridle", warn=True)
    portals = {name for d in DATA_DIRS for name in env.listdir(f"{d}/xdg-desktop-portal/portals")}
    add("hyprland", "portal-hyprland", "Portal de Hyprland (capturas, compartir pantalla)", "hyprland.portal" in portals,
        "", "portal-hyprland", warn=True)
    add("hyprland", "portal-gtk", "Portal GTK (selector de archivos de las apps Flatpak)", "gtk.portal" in portals,
        "", "portal-gtk", warn=True)
    agent = next((p for p in POLKIT_AGENTS if env.exists(p)), None) or (
        "hyprpolkitagent.service" if env.exists("/usr/lib/systemd/user/hyprpolkitagent.service") else None)
    add("hyprland", "polkit", "Agente de polkit (pide la contraseña de administrador)", bool(agent),
        os.path.basename(agent) if agent else "Sin él, lo que pide permisos de administrador falla sin preguntar.",
        "polkit-agent", warn=True)
    add("hyprland", "dbus-env", "dbus-update-activation-environment", bool(env.which("dbus-update-activation-environment")),
        "", "dbus-tools", warn=True)

    # --- sesión clásica (cage) ---
    add("cage", "cage", "cage", bool(env.which("cage")), "", "cage", ("cage",))
    browser = next((b for b in BROWSERS if env.which(b)), None)
    # Sin Chromium ni Firefox sirve el quiosco de Oscar (shellhost/oscar_kiosk.py), que usa WebKitGTK.
    kiosk = f"quiosco de Oscar (WebKit2 {webkit})" if webkit and gi_ok and env.gi("Gtk", "3.0") else ""
    add("cage", "browser", "Navegador para el modo quiosco", bool(browser or kiosk), browser or kiosk, "browser",
        ("cage",))

    # --- dispositivos ---
    nm = env.which("nmcli")
    nm_running = bool(nm) and env.run([nm, "-t", "-f", "RUNNING", "general"])[1].strip() == "running"
    add("dispositivos", "network", "NetworkManager (Wi‑Fi)", nm_running,
        "instalado pero parado" if nm and not nm_running else "", "networkmanager", warn=True,
        fix="sudo systemctl enable --now NetworkManager" if nm and not nm_running else "")
    pactl = env.which("pactl")
    audio = bool(pactl) and env.run([pactl, "info"])[0] == 0
    if not pactl:
        audio_fix = f"instala: {hint('pipewire', fam)}"
    else:
        audio_fix = "comprueba: systemctl --user status pipewire pipewire-pulse wireplumber"
    add("dispositivos", "audio", "Sonido (PipeWire con pactl)", audio,
        "pactl no encuentra el servidor de sonido" if pactl and not audio else "", warn=True, fix=audio_fix)
    bluetoothd = any(env.exists(p) for p in ("/usr/lib/bluetooth/bluetoothd", "/usr/libexec/bluetooth/bluetoothd",
                                             "/usr/libexec/bluetoothd", "/usr/sbin/bluetoothd"))
    bt_active = bluetoothd and env.run(["systemctl", "is-active", "bluetooth.service"])[1].strip() == "active"
    add("dispositivos", "bluetooth", "Bluetooth (BlueZ)", bt_active,
        "instalado pero parado" if bluetoothd and not bt_active else "", "bluez", warn=True,
        fix="sudo systemctl enable --now bluetooth" if bluetoothd and not bt_active else "")
    add("dispositivos", "brightness", "brightnessctl (brillo)", bool(env.which("brightnessctl")), "", "brightnessctl", warn=True)
    add("dispositivos", "upower", "UPower (batería)", bool(env.which("upower")), "", "upower", warn=True)
    ppd = env.which("powerprofilesctl") or env.which("tuned-adm")
    add("dispositivos", "ppd", "Modos de energía (power-profiles-daemon o tuned-ppd)", bool(ppd), "", "ppd", warn=True)
    add("dispositivos", "udisks", "UDisks2 (memorias USB y discos externos)", bool(env.which("udisksctl")), "", "udisks", warn=True)
    add("dispositivos", "openvpn", "Complemento OpenVPN de NetworkManager (VPN .ovpn)",
        any(env.exists(f"{d}/NetworkManager/VPN/nm-openvpn-service.name") for d in ("/usr/lib", "/etc", "/usr/lib64")),
        "WireGuard funciona sin él", "openvpn", warn=True)

    # --- escritorio (uso diario) ---
    add("escritorio", "grim", "grim y slurp (capturas de pantalla)", bool(env.which("grim")) and bool(env.which("slurp")),
        "", "screenshot", warn=True)
    add("escritorio", "wl-clipboard", "wl-clipboard (copiar capturas, historial)", bool(env.which("wl-copy")), "",
        "wl-clipboard", warn=True)
    add("escritorio", "cliphist", "cliphist (historial del portapapeles, Super+V)", bool(env.which("cliphist")), "",
        "cliphist", warn=True)
    add("escritorio", "hyprsunset", "hyprsunset (luz nocturna en toda la pantalla)", bool(env.which("hyprsunset")),
        "sin él, Oscar pone un filtro cálido propio", "hyprsunset", warn=True)
    add("escritorio", "playerctl", "playerctl (teclas de música si oscard no responde)", bool(env.which("playerctl")),
        "", "playerctl", warn=True)

    # --- sistema ---
    pk = env.which("pkcon") or any(env.exists(p) for p in ("/usr/libexec/packagekitd", "/usr/lib/packagekitd",
                                                             "/usr/lib/packagekit/packagekitd"))
    add("sistema", "packagekit", "PackageKit (actualizar el sistema desde la Tienda)", bool(pk), "", "packagekit", warn=True)
    add("sistema", "keyring", "gnome-keyring (llavero de contraseñas)", bool(env.which("gnome-keyring-daemon")), "",
        "keyring", warn=True)
    greetd = env.which("greetd")
    add("sistema", "greetd", "greetd (pantalla de inicio de Oscar, opcional)", bool(greetd),
        "actívala con scripts/instalar.sh --pantalla-de-inicio" if greetd else "", "greetd", warn=True)

    # --- tienda ---
    flatpak = env.which("flatpak")
    add("tienda", "flatpak", "Flatpak", bool(flatpak), "", "flatpak", warn=True)
    add("tienda", "libflatpak", "libflatpak para Python (instalar desde la tienda)", gi_ok and env.gi("Flatpak", "1.0"),
        "", "flatpak", warn=True)
    if flatpak:
        rc, out = env.run([flatpak, "remotes", "--columns=name"])
        has_flathub = "flathub" in out.split()
        add("tienda", "flathub", "Repositorio Flathub", has_flathub, "", warn=True,
            fix="flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo")

    # --- integración ---
    running = env.processes() if linux else set()
    others = sorted(n for n in OTHER_NOTIFIERS if n in running)
    activatable = []
    for d in DATA_DIRS:
        for name in env.listdir(f"{d}/dbus-1/services"):
            text = env.read(f"{d}/dbus-1/services/{name}")
            if re.search(r"^Name=org\.freedesktop\.Notifications\s*$", text, re.M):
                activatable.append(name)
    add("integracion", "notifier", "Sin otro servidor de avisos en marcha", not others,
        f"en marcha: {', '.join(others)}" if others else (
            f"se activa solo si Oscar no está: {', '.join(activatable)}" if activatable else ""),
        warn=True, fix="ciérralo: dentro de la sesión de Oscar, los avisos los muestra Oscar")

    # --- tipografías ---
    fc = env.which("fc-list")
    families = env.run([fc, ":", "family"])[1] if fc else ""
    for cid, title, logical, needle in (("inter", "Tipografía Inter", "font-inter", "Inter"),
                                        ("emoji", "Emoji en color (Noto)", "font-emoji", "Noto Color Emoji"),
                                        ("mono", "JetBrains Mono (terminal)", "font-mono", "JetBrains Mono")):
        add("fuentes", cid, title, needle.lower() in families.lower(), "" if fc else "falta fontconfig (fc-list)",
            logical, warn=True)

    sessions = {}
    for session in both:
        missing = [c.title for c in checks if session in c.needed_by and c.status != "ok"]
        sessions[session] = {"ready": not missing, "missing": missing}
    summary = {
        "family": fam, "system": rel.get("PRETTY_NAME", env.platform),
        "ok": sum(c.status == "ok" for c in checks), "aviso": sum(c.status == "aviso" for c in checks),
        "falta": sum(c.status == "falta" for c in checks), "sessions": sessions,
    }
    return checks, summary


GROUP_TITLES = {
    "base": "Imprescindible", "hyprland": "Sesión «Oscar OS (Hyprland)»", "cage": "Sesión «Oscar OS» clásica (cage)",
    "dispositivos": "Dispositivos", "escritorio": "Escritorio", "sistema": "Sistema", "tienda": "Tienda",
    "integracion": "Integración", "fuentes": "Tipografías",
}
SYMBOLS = {"ok": "✔", "aviso": "!", "falta": "✖"}


def render(checks: list[Check], summary: dict) -> str:
    lines = [f"Oscar OS — comprobación del sistema ({summary['system']}"
             + (f", familia {summary['family']})" if summary["family"] else ")"), ""]
    for group, title in GROUP_TITLES.items():
        items = [c for c in checks if c.group == group]
        if not items:
            continue
        lines.append(title)
        for c in items:
            lines.append(f"  {SYMBOLS[c.status]} {c.title}" + (f" — {c.detail}" if c.detail else ""))
            if c.fix:
                lines.append(f"      → {c.fix}")
        lines.append("")
    names = {"hyprland": "«Oscar OS (Hyprland)»", "cage": "«Oscar OS» clásica"}
    for session, state in summary["sessions"].items():
        lines.append(f"Sesión {names[session]}: " + ("lista para usar" if state["ready"]
                                                    else "no arranca, falta: " + ", ".join(state["missing"])))
    lines.append(f"Resumen: {summary['ok']} bien, {summary['aviso']} avisos, {summary['falta']} imprescindibles que faltan.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m oscard.doctor", description="Comprueba si este sistema puede ejecutar Oscar OS.")
    parser.add_argument("--json", action="store_true", help="informe en JSON")
    parser.add_argument("--paquetes", choices=FAMILIES, help="lista los paquetes de esa familia de distribuciones")
    parser.add_argument("--grupos", default=",".join(GROUPS), help=f"grupos para --paquetes ({', '.join(GROUPS)})")
    parser.add_argument("--familia", action="store_true", help="muestra la familia de esta distribución (debian, fedora, arch)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.familia:
        fam = family_of(Env().os_release())
        print(fam or "")
        return 0 if fam else 1
    if args.paquetes:
        try:
            print("\n".join(package_lines(args.paquetes, [g for g in args.grupos.split(",") if g])))
        except ValueError as err:
            print(err, file=sys.stderr)
            return 2
        return 0
    checks, summary = run_checks()
    if args.json:
        print(json.dumps({"checks": [asdict(c) for c in checks], "summary": summary}, ensure_ascii=False, indent=1))
    else:
        print(render(checks, summary))
    return 0 if any(s["ready"] for s in summary["sessions"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
