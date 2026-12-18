"""Punto de entrada: ``python3 -m oscard``."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import warnings
import webbrowser
from pathlib import Path

from . import CODENAME, __version__
from .config import Paths
from .files import seed_dev_home
from .server import Context, OscarServer

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="oscard", description="Demonio local de Oscar OS")
    parser.add_argument("--port", type=int, default=int(os.environ.get("OSCAR_PORT", "7171")),
                        help="puerto en 127.0.0.1 (0 = aleatorio). Por defecto 7171")
    parser.add_argument("--dev", action="store_true",
                        help="modo desarrollo: usa una carpeta personal de pruebas (.dev-home) en vez de $HOME")
    parser.add_argument("--home", help="carpeta raíz de la app Archivos (por defecto $HOME, o .dev-home con --dev)")
    parser.add_argument("--store", choices=("auto", "flatpak", "browse", "demo"),
                        default=os.environ.get("OSCAR_STORE", "auto"),
                        help="modo de la tienda (auto: libflatpak si existe; si no, explorar Flathub + demo)")
    parser.add_argument("--url-file", help="escribe aquí la URL de acceso (permisos 0600) para el lanzador de sesión")
    parser.add_argument("--compositor", choices=("auto", "hyprland", "simulated", "none"),
                        default=os.environ.get("OSCAR_COMPOSITOR", "auto"),
                        help="fase 2: mosaico nativo en el compositor (auto: Hyprland si la sesión es de Hyprland)")
    parser.add_argument("--notifications", choices=("auto", "on", "off"), default="auto",
                        help="servidor de notificaciones de las apps por D-Bus (auto: dentro de una sesión de Oscar OS)")
    parser.add_argument("--open", action="store_true", help="abre la URL en el navegador predeterminado")
    parser.add_argument("--verbose", action="store_true", help="registra cada petición HTTP")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):  # consolas sin UTF-8 (p. ej. Windows)
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    # forkpty() en un proceso con hilos es seguro aquí: el hijo solo hace exec.
    warnings.filterwarnings("ignore", message=".*fork.*", category=DeprecationWarning)

    if args.home:
        home = Path(args.home).expanduser()
    elif args.dev:
        home = ROOT / ".dev-home"
    else:
        home = Path.home()
    if args.dev:
        seed_dev_home(home)
    if not home.is_dir():
        print(f"oscard: la carpeta {home} no existe", file=sys.stderr)
        return 2

    paths = Paths.for_home(home, dev=args.dev)
    if args.compositor == "hyprland" and not args.url_file and os.environ.get("XDG_RUNTIME_DIR"):
        rundir = Path(os.environ["XDG_RUNTIME_DIR"]) / "oscar-os"
        rundir.mkdir(mode=0o700, parents=True, exist_ok=True)
        args.url_file = str(rundir / "url")
    try:
        ctx = Context(paths, dev=args.dev, store_mode=args.store, verbose=args.verbose,
                      token=os.environ.get("OSCAR_TOKEN") if len(os.environ.get("OSCAR_TOKEN", "")) >= 24 else None,
                      compositor_mode=args.compositor, notifications_mode=args.notifications,
                      url_file=os.path.abspath(args.url_file) if args.url_file else None)
        server = OscarServer(args.port, ctx)
        ctx.start_background()
    except OSError as exc:
        print(f"oscard: no se pudo abrir el puerto {args.port}: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"oscard: {exc}", file=sys.stderr)
        return 1

    url = f"http://127.0.0.1:{ctx.port}/?token={ctx.token}"
    store = ctx.store
    print(f"Oscar OS {__version__} «{CODENAME}» — oscard escuchando en 127.0.0.1:{ctx.port}")
    print(f"  Carpeta de Archivos: {paths.home}{'  (pruebas)' if args.dev else ''}")
    mode_text = {"flatpak": "Flatpak real (libflatpak) + catálogo de Flathub",
                 "browse": "explorar Flathub (Flatpak no disponible: sin instalaciones reales) + catálogo de demostración",
                 "demo": "solo catálogo de demostración (simulado)"}[store.mode]
    print(f"  Tienda: {mode_text}")
    if store.flatpak_error and store.mode != "flatpak":
        print(f"  (libflatpak: {store.flatpak_error})")
    print(f"  Terminal: {'PTY disponible' if ctx.terminal.available else 'no disponible en este sistema'}")
    comp_text = {"hyprland": "Hyprland (mosaico nativo, fase 2)", "simulated": "simulado (pruebas de las superficies)"}
    print(f"  Compositor: {comp_text.get(ctx.compositor.backend) if ctx.compositor else 'ninguno (el shell gestiona sus ventanas)'}")
    lock = ctx.lock.info()
    print(f"  Bloqueo: {'hyprlock' if lock['available'] else lock['reason']}")
    if args.url_file:
        # En una sesión la salida acaba en un registro: el token no se escribe ahí, solo en el archivo 0600.
        print(f"  Acceso: la dirección con el token está en {os.path.abspath(args.url_file)} (solo la puede leer tu usuario)\n",
              flush=True)
    else:
        if ctx.compositor:
            print(f"  Superficies: {url.replace('/?token=', '/?next=%2F%3Fsurface%3Dpreview&token=')}")
        print(f"\n  Abre: {url}\n", flush=True)

    if args.url_file:
        fd = os.open(args.url_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(url + "\n")
    if args.open:
        webbrowser.open(url)

    def stop(*_):
        ctx.request_shutdown()

    signal.signal(signal.SIGINT, stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        ctx.hub.stop()
        if ctx.compositor:
            ctx.compositor.stop()
        ctx.idle.stop()
        if args.url_file:
            try:
                os.unlink(args.url_file)
            except OSError:
                pass
    print("oscard: detenido")
    return 0


if __name__ == "__main__":
    sys.exit(main())
