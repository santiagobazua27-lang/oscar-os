"""Servidor HTTP + WebSocket de oscard.

Seguridad:
  * Solo escucha en 127.0.0.1.
  * Cada arranque genera un token aleatorio. Se entrega una vez en la URL
    (``/?token=…``) y se convierte en una cookie HttpOnly + SameSite=Strict.
  * La API y los WebSocket exigen esa cookie (o ``Authorization: Bearer``).
  * Se comprueba la cabecera Host (contra DNS rebinding) y la cabecera Origin
    en peticiones que cambian estado y en los WebSocket.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import secrets
import subprocess
import sys
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import CODENAME, __version__
from .apps import AppError, AppRegistry, public as public_apps
from . import compositor as compositor_mod
from . import devices as devices_mod
from .devices import DeviceError
from .compositor.state import INTERNAL_IDS, WMError
from .config import Paths, SettingsError, SettingsStore
from .events import EventHub
from .notifications import DBusNotificationServer, NotificationCenter
from .session_services import IDLE_KEYS, IdleService, LockService, runtime_dir
from .files import FileError, FileService
from .fileops import FileJobs
from .screenshot import Screenshots
from .displays import Displays
from .nightlight import NightLight
from . import media as media_mod
from . import clipboard as clipboard_mod
from .power import Power
from .devices.bt_agent import AgentRequests, BluezAgent, NoAgent
from .devices.bluetooth import BluezBluetooth
from .devices import netextra
from . import sysupdates as sysupdates_mod
from .inputs import INPUT_KEYS
from . import drives as drives_mod
from . import openwith as openwith_mod
from .store import StoreService
from .store.ops import Conflict, NotFound, OpError
from .store.validate import StoreInputError
from . import system as system_mod
from .terminal import TerminalService
from .websocket import WebSocket, accept_key
from .routing import MIME, ROUTES, ApiError, FileResponse, dev_only, flag as _flag, route
from . import api as _api_routes  # noqa: F401  (registra las rutas por tema)

SHELL_DIR = Path(__file__).resolve().parent.parent / "shell"
SHELL_HOST = Path(__file__).resolve().parent.parent / "shellhost" / "oscar_shell_host.py"
PANELS = (None, "command", "control", "oscar", "shortcuts", "switcher", "calendar", "clipboard")
MAX_BODY = 1_000_000

class Context:
    """Estado compartido del demonio."""

    def __init__(self, paths: Paths, dev: bool, store_mode: str, verbose: bool = False, token: str | None = None,
                 store: StoreService | None = None, compositor_mode: str = "none", url_file: str | None = None,
                 notifications_mode: str = "auto", devices=None, rundir: Path | None = None, drives=None):
        self.paths = paths
        self.url_file = url_file
        self.shell_panel: str | None = None
        self.dev = dev
        self.verbose = verbose
        self.token = token or secrets.token_urlsafe(32)
        self.port = 0
        self.shutdown_hook = None
        paths.ensure()
        self.settings = SettingsStore(paths.config / "settings.json")
        self.hub = EventHub(hello={"version": __version__, "codename": CODENAME})
        self.drives = drives or drives_mod.create(dev, self.hub.publish, paths.home.parent / ".dev-media")
        self.files = FileService(paths.home, data_home=paths.home / ".local" / "share" if dev else
                                 Path(os.environ.get("XDG_DATA_HOME") or paths.home / ".local" / "share"),
                                 drive_roots=self.drives.roots)
        self.file_jobs = FileJobs(self.files, self.hub.publish)
        self.screenshots = Screenshots(self.files, self.hub.publish, dev, close_panels=self.close_panels,
                                       active_window=self.active_window_box)
        self.terminal = TerminalService(paths.home)
        self.apps = AppRegistry()
        self.openwith = openwith_mod.create(dev, self.apps)
        self.devices = devices or devices_mod.create(dev, self.hub.publish)
        self.controls = system_mod.Controls(self.devices)
        self.enterprise, self.vpn = self._network_extras(dev)
        # Agente de emparejamiento Bluetooth (códigos de teclados y móviles)
        self.bt_requests = AgentRequests(self.hub.publish)
        bt = getattr(self.devices, "bluetooth", None)
        if isinstance(bt, BluezBluetooth):
            self.bt_agent = BluezAgent(bt, self.bt_requests)
        else:
            self.bt_agent = NoAgent()
            if getattr(bt, "simulated", False):
                bt.agent = self.bt_requests
        self.store = store or StoreService(self.hub.publish, paths.data, lambda: self.settings.get("storeScope"),
                                           mode=store_mode)
        self.compositor = compositor_mod.create(
            compositor_mode, self.hub.publish, compositor_mod.AppResolver(self.apps.list), self.spawn_internal,
            lambda: self.settings.get("workspaces"))
        self.displays = Displays(self.compositor, self.settings, self.hub.publish, dev)
        self.media = media_mod.create(dev, self.hub.publish)
        self.keys = media_mod.MediaKeys(self.controls, self.devices, self.media, self.settings, self.hub.publish, dev)
        self.clipboard = clipboard_mod.create(dev, self.settings, self.hub.publish)
        self.power = Power(self.settings, self._power_notify, dev, controls=self.controls)
        self.sysupdates = sysupdates_mod.create(dev, self.settings, self.hub.publish)
        self.nightlight = NightLight(self.settings, self.hub.publish,
                                     session_hyprland=bool(self.compositor and self.compositor.backend == "hyprland"))
        # Notificaciones de las apps (D-Bus) — dentro de una sesión de Oscar OS en Linux, o si se pide.
        self.notifications = NotificationCenter(self.hub.publish, paths.cache / "notifications",
                                                resolve_icon=self.apps.icon_for_name,
                                                resolve_desktop=self.apps.desktop_entry)
        want = notifications_mode == "on" or (notifications_mode == "auto" and sys.platform.startswith("linux")
                                               and bool(os.environ.get("OSCAR_SESSION")))
        if want:
            try:
                DBusNotificationServer(self.notifications).start()
            except Exception as exc:
                self.notifications.server = {"status": "error", "error": f"No se pudo iniciar el servicio D-Bus: {exc}"}
        # Bloqueo de pantalla y reposo (sesión Hyprland)
        rundir = rundir or runtime_dir()
        self.lock = LockService(rundir, SHELL_DIR.parent, self.compositor.backend if self.compositor else None)
        self.idle = IdleService(rundir, self.lock)
        self.idle.apply(self.settings.all())

    def _network_extras(self, dev: bool):
        """Redes 802.1X (API D-Bus de NetworkManager) y VPN (nmcli), reales o simuladas."""
        net = getattr(self.devices, "network", None)
        enterprise = vpn = None
        if getattr(net, "simulated", False):
            enterprise, vpn = netextra.SimulatedEnterprise(net), netextra.SimulatedVpn()
        elif getattr(net, "available", False):
            try:
                enterprise = netextra.NmEnterprise()
            except Exception:
                enterprise = None
            vpn = netextra.NmcliVpn()
        return enterprise, vpn

    def close_panels(self) -> None:
        self.shell_panel = None
        self.hub.publish("shell.panel", {"panel": None, "query": ""})

    def active_window_box(self):
        comp = self.compositor
        return comp.active_geometry() if comp is not None and hasattr(comp, "active_geometry") else None

    def start_background(self) -> None:
        """Vigilancias en segundo plano (señales D-Bus y temporizadores). Las pruebas no las arrancan."""
        for name in self.BACKGROUND:
            svc = getattr(self, name, None)
            try:
                if svc is not None:
                    svc.watch()
            except Exception as exc:
                print(f"oscard: no se pudo vigilar «{name}»: {exc}", file=sys.stderr)

    BACKGROUND = ("drives", "nightlight", "media", "clipboard", "power", "bt_agent", "sysupdates")

    def _power_notify(self, summary: str, body: str, urgency: int) -> None:
        """Avisos de batería: entran como los de cualquier app (con urgencia 2 pasan «No molestar»)."""
        self.notifications.notify("Energía", 0, "battery-caution", summary, body, [], {"urgency": urgency}, -1)

    def request_shutdown(self, delay: float = 0.0) -> None:
        if self.compositor is not None:
            try:
                self.compositor.exit_session()   # en Hyprland, cerrar sesión termina el compositor
            except Exception:
                pass
        if self.shutdown_hook:
            threading.Timer(delay, self.shutdown_hook).start()

    def spawn_internal(self, app_id: str, query: str) -> None:
        """Abre una app de Oscar como ventana propia del compositor (anfitrión GTK)."""
        if not self.url_file:
            raise WMError(409, "no_url_file", "oscard necesita --url-file para abrir ventanas en el compositor")
        args = [sys.executable, str(SHELL_HOST), "--app", app_id]
        if query:
            args += ["--query", query]
        env = dict(os.environ, OSCAR_URL_FILE=self.url_file)
        subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


# --- rutas ----------------------------------------------------------------------
@route("GET", "/api/session")
def _session(ctx: Context, req):
    return {
        "ok": True, "version": __version__, "codename": CODENAME, "dev": ctx.dev,
        "platform": sys.platform, "session": bool(os.environ.get("OSCAR_SESSION")),
        # modos de reserva que ponen los lanzadores de sesión (oscar-cage, oscar-hyprland-session)
        "software_render": bool(os.environ.get("OSCAR_SOFTWARE_RENDER")),
        "hyprland_failed": bool(os.environ.get("OSCAR_HYPRLAND_FAILED")),
        "user": os.environ.get("USER") or os.environ.get("USERNAME") or "",
        "terminal": ctx.terminal.info(), "apps_backend": ctx.apps.backend(),
        "store_mode": ctx.store.mode,
        "compositor": ctx.compositor.backend if ctx.compositor else None,
        "lock": ctx.lock.info(), "idle": ctx.idle.info(), "notifications": ctx.notifications.server,
        "nightlight": ctx.nightlight.info(),
    }


@route("GET", "/api/settings")
def _settings_get(ctx, req):
    return ctx.settings.all()


@route("PUT", "/api/settings")
def _settings_put(ctx, req):
    body = req.json()
    values = ctx.settings.update(body)
    ctx.hub.publish("settings.changed", values)
    if any(k in body for k in IDLE_KEYS):
        ctx.idle.apply(values)
    ctx.nightlight.on_settings(body, values)
    if "clipboardHistory" in body:
        ctx.clipboard.apply(values)
    if any(k in body for k in INPUT_KEYS):
        from .api.desktop import apply_input
        try:
            apply_input(ctx, values)
        except (OSError, WMError) as exc:
            raise ApiError(502, "input_failed", f"Guardado, pero el compositor no lo aplicó: {exc}")
    return ctx.settings.all()


@route("GET", "/api/apps")
def _apps(ctx, req):
    return {"apps": public_apps(ctx.apps.list(refresh=req.arg("refresh") == "1")), "backend": ctx.apps.backend()}


@route("GET", "/api/apps/icon")
def _app_icon(ctx, req):
    path = ctx.apps.icon_path(req.arg("id") or "")
    if not path:
        raise ApiError(404, "no_icon", "Sin icono")
    return FileResponse(path, MIME.get(path.suffix.lower(), "application/octet-stream"),
                        {"Cache-Control": "max-age=3600", "Content-Security-Policy": "sandbox"})


@route("POST", "/api/apps/launch")
def _app_launch(ctx, req):
    return ctx.apps.launch(req.json().get("id"))


@route("GET", "/api/files/places")
def _places(ctx, req):
    return {"places": ctx.files.places(), "dev": ctx.dev}


@route("GET", "/api/files/list")
def _files_list(ctx, req):
    return ctx.files.list(req.arg("path") or "/", show_hidden=req.arg("hidden") == "1")


@route("GET", "/api/files/content")
def _files_content(ctx, req):
    result = ctx.files.read(req.arg("path") or "")
    if isinstance(result, tuple):
        path, ctype = result
        return FileResponse(path, ctype, {"Content-Security-Policy": "sandbox", "Cache-Control": "no-store"})
    return result


@route("POST", "/api/files/mkdir")
def _files_mkdir(ctx, req):
    body = req.json()
    return ctx.files.mkdir(body.get("path") or "/", body.get("name"))


@route("POST", "/api/files/rename")
def _files_rename(ctx, req):
    body = req.json()
    return ctx.files.rename(body.get("path") or "", body.get("name"))


@route("POST", "/api/files/trash")
def _files_trash(ctx, req):
    return ctx.files.trash(req.json().get("path") or "")


@route("POST", "/api/files/open")
def _files_open(ctx, req):
    return ctx.files.open_default(req.json().get("path") or "")


@route("GET", "/api/system/info")
def _sysinfo(ctx, req):
    status = ctx.store.status()
    return system_mod.info({"flatpak": status["flatpak"].get("version") if status["flatpak"].get("available") else None,
                            "store_mode": ctx.store.mode, "dev": ctx.dev})


@route("GET", "/api/system/controls")
def _controls(ctx, req):
    return ctx.controls.state()


@route("POST", "/api/system/controls")
def _controls_set(ctx, req):
    body = req.json()
    return ctx.controls.set(body.get("name"), body.get("value"))


@route("POST", "/api/system/power")
def _power(ctx, req):
    return system_mod.power(req.json().get("action"), ctx.request_shutdown)


@route("GET", "/api/store/status")
def _store_status(ctx, req):
    return ctx.store.status()


@route("GET", "/api/store/home")
def _store_home(ctx, req):
    return ctx.store.home(ctx.store.source(req.arg("source")))


@route("GET", "/api/store/category/(?P<cat>[a-z]+)")
def _store_category(ctx, req):
    return ctx.store.category(ctx.store.source(req.arg("source")), req.params["cat"], req.arg("page") or 1)


@route("GET", "/api/store/search")
def _store_search(ctx, req):
    return ctx.store.search(ctx.store.source(req.arg("source")), req.arg("q") or "", req.arg("page") or 1,
                            req.arg("category") or None)


@route("GET", "/api/store/app/(?P<app_id>[A-Za-z0-9_.-]+)")
def _store_app(ctx, req):
    return ctx.store.details(ctx.store.source(req.arg("source")), req.params["app_id"])


@route("GET", "/api/store/icon/(?P<app_id>[A-Za-z0-9_.-]+)")
def _store_icon(ctx, req):
    path = ctx.store.icon_path(req.params["app_id"])
    if not path:
        raise ApiError(404, "no_icon", "Sin icono")
    return FileResponse(path, MIME.get(path.suffix.lower(), "application/octet-stream"),
                        {"Cache-Control": "max-age=3600", "Content-Security-Policy": "sandbox"})


@route("GET", "/api/store/installed")
def _store_installed(ctx, req):
    return ctx.store.installed(ctx.store.source(req.arg("source")))


@route("POST", "/api/store/updates/check")
def _store_updates(ctx, req):
    return ctx.store.check_updates(ctx.store.source(req.json().get("source")))


@route("GET", "/api/store/ops")
def _store_ops(ctx, req):
    return {"ops": ctx.store.ops.list()}


@route("POST", "/api/store/ops")
def _store_submit(ctx, req):
    body = req.json()
    return ctx.store.submit(ctx.store.source(body.get("source")), body.get("action"), body.get("app_id"),
                            body.get("name"))


@route("POST", "/api/store/ops/(?P<op_id>[a-z0-9]+)/cancel")
def _store_cancel(ctx, req):
    return ctx.store.ops.cancel(req.params["op_id"])


@route("POST", "/api/store/ops/clear")
def _store_clear(ctx, req):
    return {"removed": ctx.store.ops.clear_finished()}


@route("POST", "/api/store/launch")
def _store_launch(ctx, req):
    body = req.json()
    return ctx.store.launch(ctx.store.source(body.get("source")), body.get("app_id"))


@route("POST", "/api/store/setup-flathub")
def _store_setup(ctx, req):
    return ctx.store.setup_flathub()


@route("POST", "/api/store/demo/reset")
def _store_demo_reset(ctx, req):
    if "demo" not in ctx.store.sources():
        raise ApiError(404, "unavailable", "La demo no está activa")
    ctx.store.demo.reset()
    ctx.hub.publish("store.changed", {"source": "demo"})
    return {"ok": True}


# --- bloqueo y notificaciones -------------------------------------------------------------
@route("POST", "/api/system/lock")
def _lock(ctx, req):
    return ctx.lock.lock()


@route("GET", "/api/notifications")
def _notifications(ctx, req):
    return {"items": ctx.notifications.list(), "server": ctx.notifications.server}


def _nid(req) -> int:
    try:
        return int(req.params["nid"])
    except (KeyError, ValueError):
        raise ApiError(400, "bad_id", "Aviso no válido")


@route("POST", "/api/notifications/(?P<nid>[0-9]{1,9})/close")
def _notification_close(ctx, req):
    # 1 = caducó (aviso «transient» que ya se mostró), 2 = lo descartó el usuario
    reason = 1 if req.json().get("reason") == "expired" else 2
    return {"ok": ctx.notifications.close(_nid(req), reason)}


@route("POST", "/api/notifications/(?P<nid>[0-9]{1,9})/action")
def _notification_action(ctx, req):
    key = req.json().get("key")
    if not isinstance(key, str) or not ctx.notifications.invoke(_nid(req), key):
        raise ApiError(404, "unknown_action", "Esa acción ya no está disponible")
    return {"ok": True}


@route("POST", "/api/notifications/clear")
def _notifications_clear(ctx, req):
    return {"closed": ctx.notifications.clear()}


@route("GET", "/api/notifications/(?P<nid>[0-9]{1,9})/icon")
def _notification_icon(ctx, req):
    path = ctx.notifications.icon_path(_nid(req))
    if not path or not path.is_file():
        raise ApiError(404, "no_icon", "Sin icono")
    return FileResponse(path, MIME.get(path.suffix.lower(), "application/octet-stream"),
                        {"Cache-Control": "max-age=600", "Content-Security-Policy": "sandbox"})


@route("POST", "/api/notifications/test")
def _notification_test(ctx, req):
    """Solo en desarrollo: simula el aviso de una app (como haría notify-send por D-Bus)."""
    if not ctx.dev:
        raise ApiError(404, "not_found", "Ruta de la API desconocida")
    kind = req.json().get("kind", "mail")
    samples = {
        "mail": ("Correo (prueba)", "Nuevo mensaje de Lucía", "¿Quedamos mañana para el proyecto de ciencias?",
                 ["reply", "Responder", "archive", "Archivar"], {"urgency": 1}),
        "battery": ("Energía (prueba)", "Batería baja", "Queda un 10 %. Conecta el cargador.", [], {"urgency": 2}),
        "download": ("Firefox (prueba)", "Descarga completada", "fotos-excursion.zip (24 MB)", ["default", "Abrir"],
                     {"urgency": 0}),
    }
    app, summary, body, actions, hints = samples.get(kind, samples["mail"])
    if kind == "mail":   # como las apps de mensajería: la foto del remitente llega en «image-data»
        hints = dict(hints, **{"image-data": _sample_avatar()})
    nid = ctx.notifications.notify(app, 0, "", summary, body, actions, hints, -1)
    return {"id": nid}


def _sample_avatar(size=48):
    """Círculo con degradado (RGBA) para probar la conversión image-data → PNG."""
    pixels = bytearray()
    c = (size - 1) / 2
    for y in range(size):
        for x in range(size):
            d = ((x - c) ** 2 + (y - c) ** 2) ** 0.5
            inside = d <= c
            pixels += bytes((40 + int(150 * y / size), 120 + int(80 * x / size), 255, 255 if inside else 0))
    return (size, size, size * 4, True, 8, 4, bytes(pixels))


# --- dispositivos: Wi‑Fi, sonido y Bluetooth ----------------------------------------
def _changed(ctx, kind, state):
    ctx.hub.publish("devices.changed", {"kind": kind})
    return state




@route("GET", "/api/network")
def _network(ctx, req):
    return ctx.devices.network.state()


@route("POST", "/api/network/wifi")
def _network_wifi(ctx, req):
    return _changed(ctx, "network", ctx.devices.network.set_enabled(_flag(req.json(), "on")))


@route("POST", "/api/network/scan")
def _network_scan(ctx, req):
    return ctx.devices.network.scan()


@route("POST", "/api/network/connect")
def _network_connect(ctx, req):
    body = req.json()
    password = body.get("password") if body.get("password") not in (None, "") else None
    return _changed(ctx, "network", ctx.devices.network.connect(body.get("ssid"), password, bool(body.get("hidden"))))


@route("POST", "/api/network/connect-enterprise")
def _network_enterprise(ctx, req):
    if ctx.enterprise is None:
        raise ApiError(501, "unavailable", "Las redes de empresa necesitan NetworkManager con PyGObject (D-Bus)")
    body = req.json()
    return _changed(ctx, "network", (ctx.enterprise.connect(body.get("ssid"), body), ctx.devices.network.state())[1])


@route("GET", "/api/vpn")
def _vpn(ctx, req):
    if ctx.vpn is None:
        return {"available": False, "simulated": False, "reason": "NetworkManager no está disponible", "connections": []}
    return ctx.vpn.state()


@route("GET", "/api/vpn/candidates")
def _vpn_candidates(ctx, req):
    return {"files": netextra.find_vpn_files(ctx.files)}


@route("POST", "/api/vpn/import")
def _vpn_import(ctx, req):
    if ctx.vpn is None:
        raise ApiError(501, "unavailable", "NetworkManager no está disponible")
    return ctx.vpn.import_file(ctx.files.resolve(req.json().get("path") or ""))


@route("POST", "/api/vpn/(?P<uuid>[0-9a-fA-F-]{36})/(?P<action>up|down|delete)")
def _vpn_action(ctx, req):
    if ctx.vpn is None:
        raise ApiError(501, "unavailable", "NetworkManager no está disponible")
    return _changed(ctx, "vpn", ctx.vpn.action(req.params["uuid"], req.params["action"]))


@route("POST", "/api/network/disconnect")
def _network_disconnect(ctx, req):
    return _changed(ctx, "network", ctx.devices.network.disconnect())


@route("POST", "/api/network/forget")
def _network_forget(ctx, req):
    return _changed(ctx, "network", ctx.devices.network.forget(req.json().get("ssid")))


@route("GET", "/api/audio")
def _audio(ctx, req):
    return ctx.devices.audio.state()


@route("POST", "/api/audio/default")
def _audio_default(ctx, req):
    body = req.json()
    return _changed(ctx, "audio", ctx.devices.audio.set_default(body.get("kind"), body.get("id")))


@route("POST", "/api/audio/volume")
def _audio_volume(ctx, req):
    body = req.json()
    return _changed(ctx, "audio", ctx.devices.audio.set_volume(body.get("kind"), body.get("id"), body.get("value")))


@route("POST", "/api/audio/mute")
def _audio_mute(ctx, req):
    body = req.json()
    return _changed(ctx, "audio", ctx.devices.audio.set_mute(body.get("kind"), body.get("id"), body.get("value")))


@route("GET", "/api/bluetooth")
def _bluetooth(ctx, req):
    return ctx.devices.bluetooth.state()


@route("POST", "/api/bluetooth/power")
def _bluetooth_power(ctx, req):
    return _changed(ctx, "bluetooth", ctx.devices.bluetooth.set_powered(_flag(req.json(), "on")))


@route("POST", "/api/bluetooth/scan")
def _bluetooth_scan(ctx, req):
    return ctx.devices.bluetooth.scan(_flag(req.json(), "on"))


@route("POST", "/api/bluetooth/agent")
def _bluetooth_agent(ctx, req):
    body = req.json()
    return ctx.bt_requests.answer(body.get("id"), body.get("accept"), body.get("value"))


@route("POST", "/api/bluetooth/device")
def _bluetooth_device(ctx, req):
    body = req.json()
    action = body.get("action")
    if action not in ("pair", "connect", "disconnect", "forget"):
        raise ApiError(400, "bad_action", "Acción de Bluetooth no válida")
    return _changed(ctx, "bluetooth", ctx.devices.bluetooth.device(action, body.get("address")))


# --- compositor (fase 2) -------------------------------------------------------------
def _compositor(ctx):
    if ctx.compositor is None:
        raise ApiError(409, "no_compositor", "oscard no está conectado a ningún compositor (usa --compositor)")
    return ctx.compositor


@route("GET", "/api/wm/state")
def _wm_state(ctx, req):
    return _compositor(ctx).state()


@route("POST", "/api/wm/action")
def _wm_action(ctx, req):
    return _compositor(ctx).action(req.json())


@route("POST", "/api/wm/open")
def _wm_open(ctx, req):
    body = req.json()
    app_id = body.get("app")
    comp = _compositor(ctx)
    if isinstance(app_id, str) and app_id in INTERNAL_IDS:
        return comp.open_internal(app_id, body.get("props"))
    if not isinstance(app_id, str) or not ctx.apps.get(app_id):
        if comp.simulated and isinstance(app_id, str) and app_id.endswith(".desktop"):
            comp.launch_native({"id": app_id, "name": app_id[:-8].rsplit(".", 1)[-1]})
            return comp.state()
        raise ApiError(404, "unknown_app", "Esa aplicación no existe")
    if not comp.launch_native(ctx.apps.get(app_id)):
        ctx.apps.launch(app_id)
    return comp.state()


@route("POST", "/api/shell/panel")
def _shell_panel(ctx, req):
    """Paneles compartidos entre superficies (barra, dock y superposición son páginas distintas)."""
    body = req.json()
    panel = body.get("panel")
    if body.get("toggle"):
        panel = None if ctx.shell_panel == panel else panel
    if panel not in PANELS:
        raise ApiError(400, "bad_panel", "Panel desconocido")
    query = body.get("query") if isinstance(body.get("query"), str) else ""
    ctx.shell_panel = panel
    data = {"panel": panel, "query": "".join(ch for ch in query if ch.isprintable())[:200]}
    ctx.hub.publish("shell.panel", data)
    return data


@route("GET", "/api/shell/panel")
def _shell_panel_get(ctx, req):
    return {"panel": ctx.shell_panel, "query": ""}


# --- petición ----------------------------------------------------------------------
class Request:
    def __init__(self, handler: "Handler", query: dict, params: dict, body: bytes):
        self.handler, self.query, self.params, self._body = handler, query, params, body

    def arg(self, name: str):
        return self.query.get(name)

    def json(self) -> dict:
        if not self._body:
            return {}
        ctype = self.handler.headers.get("Content-Type", "")
        if "application/json" not in ctype:
            raise ApiError(415, "bad_content_type", "Se esperaba JSON")
        try:
            data = json.loads(self._body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "bad_json", "JSON no válido")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "Se esperaba un objeto JSON")
        return data


def _error_status(exc: OpError) -> int:
    return {"not_found": 404, "offline": 503, "flathub_http": 502, "flathub_bad_response": 502,
            "unavailable": 409, "not_cancellable": 409, "simulated": 409, "flathub_missing": 409,
            "already_installed": 409, "not_installed": 409, "bad_collection": 400}.get(exc.code, 400)


class Handler(BaseHTTPRequestHandler):
    server_version = f"oscard/{__version__}"
    protocol_version = "HTTP/1.1"
    timeout = 120

    @property
    def ctx(self) -> Context:
        return self.server.ctx  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):
        if self.ctx.verbose:
            super().log_message(fmt, *args)

    # --- utilidades ------------------------------------------------------------
    def _allowed_hosts(self):
        p = self.ctx.port
        return {f"127.0.0.1:{p}", f"localhost:{p}", f"[::1]:{p}"}

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").lower() in self._allowed_hosts()

    def _origin_ok(self, required: bool) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return not required
        return origin.lower() in {f"http://{h}" for h in self._allowed_hosts()}

    def _cookie_name(self) -> str:
        return f"oscar_session_{self.ctx.port}"

    def _authorized(self) -> bool:
        token = self.ctx.token
        auth = self.headers.get("Authorization") or ""
        if auth.startswith("Bearer ") and secrets.compare_digest(auth[7:].strip(), token):
            return True
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == self._cookie_name() and secrets.compare_digest(value, token):
                return True
        return False

    def _send(self, status: int, body: bytes, ctype: str, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, obj, headers: dict | None = None):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        h = {"Cache-Control": "no-store"}
        h.update(headers or {})
        self._send(status, body, "application/json; charset=utf-8", h)

    def _error(self, status: int, code: str, message: str, detail=None):
        self._json(status, {"error": {"code": code, "message": message, "detail": detail}})

    def _send_file(self, path: Path, ctype: str, headers: dict | None = None):
        try:
            st = path.stat()
            fh = open(path, "rb")
        except OSError:
            return self._error(404, "not_found", "No encontrado")
        with fh:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(st.st_size))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            while True:
                chunk = fh.read(256 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)

    # --- despacho ------------------------------------------------------------------
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _read_body(self) -> bytes | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            self._error(413, "too_large", "Cuerpo de la petición demasiado grande")
            return None
        return self.rfile.read(length) if length else b""

    def _dispatch(self, method: str):
        try:
            body = self._read_body() if method in ("POST", "PUT", "DELETE") else b""
            if body is None:
                return
            if not self._host_ok():
                return self._error(400, "bad_host", "Cabecera Host no permitida")
            parts = urllib.parse.urlsplit(self.path)
            path = urllib.parse.unquote(parts.path)
            query = {k: v[-1] for k, v in urllib.parse.parse_qs(parts.query, keep_blank_values=True).items()}
            if path.startswith("/api/"):
                return self._api(method, path, query, body)
            if path in ("/ws/events", "/ws/terminal"):
                return self._websocket(path, query)
            if method != "GET":
                return self._error(405, "method", "Método no permitido")
            if path == "/" and "token" in query:
                return self._login(query["token"], query.get("next", "/"))
            return self._static(path)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            try:
                self._error(500, "internal", "Error interno de oscard")
            except OSError:
                pass

    @staticmethod
    def _safe_next(target: str) -> str:
        """Solo rutas locales del shell (/?surface=…, /?app=…): evita redirecciones abiertas."""
        if (not isinstance(target, str) or not target.startswith("/") or target.startswith("//")
                or "\\" in target or len(target) > 400 or any(ord(c) < 32 for c in target)):
            return "/"
        return target

    def _login(self, token: str, target: str = "/"):
        if not secrets.compare_digest(token, self.ctx.token):
            body = ("<!doctype html><meta charset=utf-8><title>Oscar OS</title>"
                    "<p style='font-family:sans-serif'>Enlace de acceso no válido o caducado. "
                    "Usa la URL que muestra <code>oscard</code> al arrancar.</p>").encode("utf-8")
            return self._send(403, body, "text/html; charset=utf-8", {"Cache-Control": "no-store"})
        cookie = f"{self._cookie_name()}={self.ctx.token}; Path=/; HttpOnly; SameSite=Strict"
        self.send_response(303)
        self.send_header("Location", self._safe_next(target))
        self.send_header("Set-Cookie", cookie)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _api(self, method: str, path: str, query: dict, body: bytes):
        if not self._authorized():
            return self._error(401, "unauthorized", "Sesión no autorizada: abre Oscar OS con el enlace que muestra oscard")
        if method != "GET" and not self._origin_ok(required=False):
            return self._error(403, "bad_origin", "Origen no permitido")
        allowed = False
        for m, rx, fn in ROUTES:
            match = rx.match(path)
            if not match:
                continue
            if m != method:
                allowed = True
                continue
            req = Request(self, query, match.groupdict(), body)
            try:
                result = fn(self.ctx, req)
            except ApiError as exc:
                return self._error(exc.status, exc.code, exc.message, exc.detail)
            except (FileError, AppError, system_mod.SystemError_, WMError) as exc:
                return self._error(exc.status, exc.code, exc.message)
            except DeviceError as exc:
                return self._error(exc.status, exc.code, exc.message, exc.detail)
            except OSError as exc:  # IPC del compositor no disponible, etc.
                return self._error(503, "unavailable", f"Servicio no disponible: {exc}")
            except SettingsError as exc:
                return self._error(400, "bad_setting", str(exc))
            except StoreInputError as exc:
                return self._error(400, "bad_input", str(exc))
            except Conflict as exc:
                return self._error(409, "conflict", str(exc))
            except NotFound as exc:
                return self._error(404, "not_found", str(exc))
            except OpError as exc:
                return self._error(_error_status(exc), exc.code, exc.message, exc.detail)
            except Exception as exc:
                # Errores de los servicios con la forma (status, code, message): se devuelven tal cual.
                if all(hasattr(exc, a) for a in ("status", "code", "message")) and isinstance(exc.status, int):
                    return self._error(exc.status, exc.code, exc.message, getattr(exc, "detail", None))
                raise
            if isinstance(result, FileResponse):
                return self._send_file(result.path, result.ctype, result.extra)
            return self._json(200, result)
        if allowed:
            return self._error(405, "method", "Método no permitido")
        return self._error(404, "not_found", "Ruta de la API desconocida")

    def _websocket(self, path: str, query: dict):
        if not self._authorized():
            return self._error(401, "unauthorized", "Sesión no autorizada")
        if not self._origin_ok(required=True):
            return self._error(403, "bad_origin", "Origen no permitido")
        if (self.headers.get("Upgrade") or "").lower() != "websocket" or not self.headers.get("Sec-WebSocket-Key"):
            return self._error(400, "not_websocket", "Se esperaba una conexión WebSocket")
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept_key(self.headers["Sec-WebSocket-Key"]))
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(None)
        ws = WebSocket(self.rfile, self.connection)
        try:
            if path == "/ws/events":
                self.ctx.hub.serve(ws)
            else:
                self.ctx.terminal.serve(ws, query)
        finally:
            ws.close()

    def _static(self, path: str):
        if path == "/":
            path = "/index.html"
        norm = posixpath.normpath(path)
        if "\\" in path or "\x00" in path or ".." in norm.split("/"):
            return self._error(400, "bad_path", "Ruta no válida")
        target = (SHELL_DIR / norm.lstrip("/")).resolve()
        try:
            target.relative_to(SHELL_DIR)
        except ValueError:
            return self._error(404, "not_found", "No encontrado")
        if not target.is_file():
            return self._error(404, "not_found", "No encontrado")
        ctype = MIME.get(target.suffix.lower(), "application/octet-stream")
        st = target.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        headers = {"Cache-Control": "no-cache", "ETag": etag}
        if target.suffix == ".html":
            p = self.ctx.port
            headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob: https:; font-src 'self' data:; "
                f"connect-src 'self' ws://127.0.0.1:{p} ws://localhost:{p}; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        return self._send_file(target, ctype, headers)


class OscarServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, ctx: Context):
        self.ctx = ctx
        super().__init__(("127.0.0.1", port), Handler)
        ctx.port = self.server_address[1]
        ctx.shutdown_hook = lambda: threading.Thread(target=self.shutdown, daemon=True).start()

    def handle_error(self, request, client_address):
        # Un cliente que cierra la conexión de golpe (pestaña cerrada) no es un error del demonio.
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)
