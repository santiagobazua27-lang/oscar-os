"""Backend REAL de la tienda: libflatpak a través de PyGObject.

Usa la API documentada de libflatpak (FlatpakInstallation, FlatpakTransaction,
FlatpakTransactionProgress) en lugar de construir órdenes de shell:
  * instalar    -> FlatpakTransaction.add_install(remote, "app/<id>/<arch>/stable")
  * desinstalar -> FlatpakTransaction.add_uninstall(ref instalada)
  * actualizar  -> FlatpakTransaction.add_update(ref instalada)
El progreso llega con la señal «changed» de FlatpakTransactionProgress, los
errores con «operation-error» y la cancelación con un GCancellable. Al acabar,
``verify()`` consulta de nuevo las refs instaladas: la tienda no da nada por
hecho sin esa comprobación.

Requisitos en la distribución: flatpak, python3-gi y el typelib Flatpak-1.0
(Debian/Ubuntu: gir1.2-flatpak-1.0; Fedora: flatpak-libs; Arch: flatpak).

NOTA: este módulo no se ha podido ejecutar contra un Flatpak real en el
entorno donde se escribió (Windows sin WSL); se ha probado con un doble de
la API (tests/test_flatpak_backend.py).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from .ops import Cancelled, Operation, OpError

FLATHUB_REPO_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"
FLATHUB_URLS = ("https://dl.flathub.org/repo", "https://flathub.org/repo")

_FRIENDLY = {
    "already_installed": "La app ya estaba instalada.",
    "not_installed": "La app no está instalada.",
    "out_of_space": "No hay espacio suficiente en el disco.",
    "permission_denied": "Permiso denegado. Prueba a instalar solo para tu usuario (Ajustes → Tienda).",
    "not_found": "La app no está disponible en Flathub para esta arquitectura ({arch}).",
    "remote_not_found": "No se encontró el repositorio Flathub en esta instalación.",
    "runtime_not_found": "No se encontró el runtime que necesita la app.",
    "network": "Error de red durante la descarga. Comprueba la conexión e inténtalo de nuevo.",
    "untrusted": "La firma del repositorio no es de confianza; se ha detenido la operación.",
    "need_new_flatpak": "La app necesita una versión más reciente de Flatpak.",
    "runtime_used": "No se puede quitar: otra app usa este runtime.",
    "auth": "La operación necesita autorización y no se pudo obtener.",
}

_FLATPAK_CODES = {
    "ALREADY_INSTALLED": "already_installed", "NOT_INSTALLED": "not_installed",
    "OUT_OF_SPACE": "out_of_space", "PERMISSION_DENIED": "permission_denied",
    "NOT_AUTHORIZED": "permission_denied", "WRONG_USER": "permission_denied",
    "REF_NOT_FOUND": "not_found", "INVALID_REF": "not_found", "INVALID_NAME": "not_found",
    "REMOTE_NOT_FOUND": "remote_not_found", "RUNTIME_NOT_FOUND": "runtime_not_found",
    "UNTRUSTED": "untrusted", "NEED_NEW_FLATPAK": "need_new_flatpak", "RUNTIME_USED": "runtime_used",
    "AUTHENTICATION_FAILED": "auth",
}


def load_gi():
    """Carga libflatpak por introspección. Lanza una excepción si no está disponible."""
    import gi  # type: ignore
    gi.require_version("Flatpak", "1.0")
    from gi.repository import Flatpak, Gio, GLib  # type: ignore
    return Flatpak, Gio, GLib


def _fetch(url: str) -> bytes:
    from .. import net
    req = urllib.request.Request(url, headers={"User-Agent": "OscarOS-Store/0.1"})
    with net.urlopen(req, timeout=20) as res:
        data = res.read(256 * 1024)
    return data


def _call(fn, *args, default=None):
    try:
        return fn(*args)
    except Exception:
        return default


class FlatpakBackend:
    name = "flatpak"
    simulated = False

    def __init__(self, scope_getter, modules=None, fetch=_fetch):
        self.Flatpak, self.Gio, self.GLib = modules or load_gi()
        self.arch = self.Flatpak.get_default_arch()
        self._scope = scope_getter
        self._fetch = fetch
        self._cancellables: dict[str, object] = {}
        self._lock = threading.Lock()
        self._updates: set[str] = set()
        self._updates_checked: float | None = None
        self._updates_error: str | None = None
        # Comprobación temprana: si esto falla, el demonio usa otro modo.
        self._installations()

    # --- instalaciones y remotos ----------------------------------------------
    def _installations(self) -> list[tuple[str, object]]:
        """Instalaciones nuevas en cada llamada (evita cachés obsoletas)."""
        F, GLib = self.Flatpak, self.GLib
        out = []
        try:
            out.append(("user", F.Installation.new_user(None)))
        except GLib.Error:
            pass
        try:
            for inst in F.get_system_installations(None):
                out.append(("system", inst))
        except GLib.Error:
            pass
        return out

    def _flathub_remote(self, inst) -> str | None:
        try:
            remotes = inst.list_remotes(None)
        except self.GLib.Error:
            return None
        for remote in remotes:
            if _call(remote.get_disabled, default=False):
                continue
            url = (_call(remote.get_url, default="") or "").rstrip("/")
            if remote.get_name() == "flathub" or url in FLATHUB_URLS:
                return remote.get_name()
        return None

    def version(self) -> str | None:
        parts = [getattr(self.Flatpak, n, None) for n in ("MAJOR_VERSION", "MINOR_VERSION", "MICRO_VERSION")]
        if all(isinstance(p, int) for p in parts):
            return ".".join(str(p) for p in parts)
        exe = shutil.which("flatpak")
        if exe:
            try:
                out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=5).stdout
                return out.strip().replace("Flatpak ", "") or None
            except (OSError, subprocess.SubprocessError):
                return None
        return None

    def status(self) -> dict:
        insts = []
        for kind, inst in self._installations():
            path = _call(lambda: inst.get_path().get_path())
            insts.append({
                "kind": kind,
                "id": _call(inst.get_id, default=kind) or kind,
                "name": _call(inst.get_display_name, default=None) or ("Usuario" if kind == "user" else "Sistema"),
                "path": path,
                "flathub": self._flathub_remote(inst),
            })
        return {
            "available": True, "version": self.version(), "arch": self.arch, "installations": insts,
            "flathub_configured": any(i["flathub"] for i in insts), "scope": self._scope(),
            "updates_checked": self._updates_checked, "updates_error": self._updates_error,
        }

    # --- consultas -------------------------------------------------------------
    def _find_installed(self, app_id: str):
        F = self.Flatpak
        fallback = None
        for kind, inst in self._installations():
            try:
                refs = inst.list_installed_refs_by_kind(F.RefKind.APP, None)
            except self.GLib.Error:
                continue
            for ref in refs:
                if ref.get_name() != app_id:
                    continue
                if ref.get_arch() == self.arch:
                    return kind, inst, ref
                fallback = fallback or (kind, inst, ref)
        return fallback

    def installed(self) -> dict:
        F = self.Flatpak
        out = {}
        for kind, inst in self._installations():
            try:
                refs = inst.list_installed_refs_by_kind(F.RefKind.APP, None)
            except self.GLib.Error:
                continue
            for ref in refs:
                name = ref.get_name()
                if name in out:
                    continue
                out[name] = {
                    "id": name,
                    "name": _call(ref.get_appdata_name) or name,
                    "summary": _call(ref.get_appdata_summary) or "",
                    "version": _call(ref.get_appdata_version),
                    "latest": None,
                    "update": name in self._updates,
                    "installation": kind,
                    "origin": _call(ref.get_origin),
                    "branch": _call(ref.get_branch),
                    "size": _call(ref.get_installed_size),
                    "icon": f"/api/store/icon/{name}",
                    "simulated": False,
                }
        return out

    def check_updates(self) -> dict:
        """Consulta los remotos (requiere red) y actualiza la caché de actualizaciones."""
        F = self.Flatpak
        names, errors = set(), []
        for kind, inst in self._installations():
            try:
                refs = inst.list_installed_refs_for_update(None)
            except self.GLib.Error as exc:
                errors.append(f"{kind}: {exc.message}")
                continue
            for ref in refs:
                if ref.get_kind() == F.RefKind.APP:
                    names.add(ref.get_name())
        with self._lock:
            self._updates = names
            self._updates_checked = time.time()
            self._updates_error = "; ".join(errors) or None
        return self.installed()

    def icon_path(self, app_id: str) -> Path | None:
        found = self._find_installed(app_id)
        if not found:
            return None
        deploy = _call(found[2].get_deploy_dir)
        if not deploy:
            return None
        base = Path(deploy) / "export" / "share" / "icons" / "hicolor"
        for size in ("128x128", "256x256", "scalable", "512x512", "64x64", "48x48"):
            for ext in (".png", ".svg"):
                p = base / size / "apps" / (app_id + ext)
                if p.is_file():
                    return p
        return None

    # --- operaciones -------------------------------------------------------------
    def cancel(self, op: Operation) -> None:
        cancellable = self._cancellables.get(op.id)
        if cancellable is not None:
            cancellable.cancel()  # GCancellable es seguro entre hilos

    def _target_for_install(self):
        scope = self._scope() or "user"
        candidates = [(k, i) for k, i in self._installations() if k == scope]
        for kind, inst in candidates:
            remote = self._flathub_remote(inst)
            if remote:
                return kind, inst, remote
        where = "tu usuario" if scope == "user" else "el sistema"
        raise OpError("flathub_missing", f"Flathub no está configurado para {where}.",
                      "Usa «Configurar Flathub» en la tienda o cambia el destino en Ajustes → Tienda.")

    def run(self, op: Operation, report) -> None:
        F, Gio, GLib = self.Flatpak, self.Gio, self.GLib
        if op.action == "install":
            if self._find_installed(op.app_id):
                raise OpError("already_installed", _FRIENDLY["already_installed"])
            _kind, inst, remote = self._target_for_install()
        else:
            found = self._find_installed(op.app_id)
            if not found:
                raise OpError("not_installed", _FRIENDLY["not_installed"])
            _kind, inst, installed_ref = found

        tx = F.Transaction.new_for_installation(inst, None)
        if hasattr(tx, "set_no_interaction"):
            tx.set_no_interaction(True)
        if hasattr(tx, "add_default_dependency_sources"):
            tx.add_default_dependency_sources()

        state = {"ops": [], "errors": [], "warnings": []}
        verbs = {"INSTALL": "Instalando", "UPDATE": "Actualizando", "UNINSTALL": "Desinstalando",
                 "INSTALL_BUNDLE": "Instalando"}

        def op_kind_name(t_op) -> str:
            kind = t_op.get_operation_type()
            for name in verbs:
                if getattr(F.TransactionOperationType, name, object()) == kind:
                    return name
            return "INSTALL"

        def label(ref: str) -> str:
            parts = (ref or "").split("/")
            return parts[1] if len(parts) > 1 else ref

        def on_ready(t):
            state["ops"] = list(t.get_operations())
            report(phase=f"Preparando {len(state['ops'])} operación(es)…", indeterminate=True)
            return True

        def on_new_operation(t, t_op, progress):
            ops = state["ops"] or list(t.get_operations())
            refs = [o.get_ref() for o in ops]
            ref = t_op.get_ref()
            idx = refs.index(ref) if ref in refs else 0
            total = max(1, len(ops))
            verb = verbs[op_kind_name(t_op)]
            text = f"{verb} {label(ref)} ({idx + 1}/{total})"
            if hasattr(progress, "set_update_frequency"):
                progress.set_update_frequency(200)

            def on_changed(p):
                pct = max(0, min(100, int(p.get_progress())))
                report(progress=(idx + pct / 100.0) / total * 100.0, phase=text,
                       indeterminate=bool(_call(p.get_is_estimating, default=False)),
                       detail={"status": _call(p.get_status), "bytes": _call(p.get_bytes_transferred),
                               "ref": ref, "step": idx + 1, "steps": total})

            progress.connect("changed", on_changed)
            on_changed(progress)

        def on_operation_error(t, t_op, error, details):
            non_fatal = bool(int(details) & int(getattr(F.TransactionErrorDetails, "NON_FATAL", 1)))
            entry = {"ref": t_op.get_ref(), "error": error, "non_fatal": non_fatal}
            if non_fatal:
                state["warnings"].append(entry)
                report(warning=f"{label(t_op.get_ref())}: {error.message}")
                return True   # continuar con el resto de la transacción
            state["errors"].append(entry)
            return False      # abortar

        def on_add_new_remote(t, reason, from_id, suggested_name, url):
            return False      # nunca se añaden remotos nuevos sin intervención del usuario

        def on_choose_remote(t, for_ref, runtime_ref, remotes):
            for i, name in enumerate(remotes or []):
                if name == "flathub":
                    return i
            return 0

        def on_eol(t, ref, reason, rebase):
            report(warning=f"{label(ref)} ya no recibe mantenimiento: {reason or rebase}")

        def on_eol_rebase(t, remote, ref, reason, rebased_to_ref, previous_ids):
            report(warning=f"{label(ref)} ya no recibe mantenimiento; sustituta: {rebased_to_ref}")
            return False

        handlers = [("ready", on_ready), ("new-operation", on_new_operation),
                    ("operation-error", on_operation_error), ("add-new-remote", on_add_new_remote),
                    ("choose-remote-for-ref", on_choose_remote), ("end-of-lifed", on_eol),
                    ("end-of-lifed-with-rebase", on_eol_rebase)]
        for signal_name, handler in handlers:
            try:
                tx.connect(signal_name, handler)
            except TypeError:
                pass  # señal inexistente en versiones antiguas de libflatpak

        if op.action == "install":
            tx.add_install(remote, f"app/{op.app_id}/{self.arch}/stable", None)
        elif op.action == "uninstall":
            tx.add_uninstall(installed_ref.format_ref())
        else:
            tx.add_update(installed_ref.format_ref(), None, None)

        cancellable = Gio.Cancellable()
        self._cancellables[op.id] = cancellable
        report(phase="Resolviendo dependencias…", indeterminate=True, cancellable=True)
        try:
            tx.run(cancellable)
        except GLib.Error as exc:
            if cancellable.is_cancelled() or (exc.domain == "g-io-error-quark"
                                              and exc.code == int(Gio.IOErrorEnum.CANCELLED)):
                raise Cancelled()
            source = state["errors"][0]["error"] if state["errors"] else exc
            code = self._code(source)
            message = _FRIENDLY.get(code, "La operación de Flatpak falló.").format(arch=self.arch)
            raise OpError(code, message, source.message)
        finally:
            self._cancellables.pop(op.id, None)
        if op.action == "update":
            with self._lock:
                self._updates.discard(op.app_id)

    def _code(self, error) -> str:
        domain = getattr(error, "domain", "") or ""
        code = getattr(error, "code", None)
        if domain == "flatpak-error-quark":
            for attr, name in _FLATPAK_CODES.items():
                value = getattr(self.Flatpak.Error, attr, None)
                if value is not None and int(value) == code:
                    return name
            return "flatpak"
        message = (getattr(error, "message", "") or "").lower()
        if domain == "g-resolver-error-quark" or any(w in message for w in (
                "network", "fetch", "timed out", "timeout", "could not resolve", "connection", "http")):
            return "network"
        if domain == "g-io-error-quark" and code == int(getattr(self.Gio.IOErrorEnum, "NO_SPACE", -999)):
            return "out_of_space"
        if domain == "g-io-error-quark" and code == int(getattr(self.Gio.IOErrorEnum, "PERMISSION_DENIED", -999)):
            return "permission_denied"
        return "flatpak"

    def verify(self, op: Operation) -> bool:
        found = self._find_installed(op.app_id)
        if op.action == "install":
            if not found:
                return False
            deploy = _call(found[2].get_deploy_dir)
            return deploy is None or os.path.isdir(deploy)
        if op.action == "uninstall":
            return found is None
        if not found:
            return False
        ref = found[2]
        latest = _call(ref.get_latest_commit)
        if latest:
            return latest == _call(ref.get_commit)
        # Sin commit en caché: se consulta el remoto.
        self.check_updates()
        return op.app_id not in self._updates

    def launch(self, app_id: str) -> dict:
        found = self._find_installed(app_id)
        if not found:
            raise OpError("not_installed", _FRIENDLY["not_installed"])
        _kind, inst, ref = found
        try:
            inst.launch(app_id, ref.get_arch(), ref.get_branch(), None, None)
        except self.GLib.Error as exc:
            raise OpError("launch_failed", "No se pudo abrir la app.", exc.message)
        return {"ok": True}

    def setup_flathub_user(self) -> dict:
        """Añade Flathub a la instalación del usuario desde la URL oficial (fija)."""
        F, GLib = self.Flatpak, self.GLib
        inst = F.Installation.new_user(None)
        if self._flathub_remote(inst):
            return self.status()
        try:
            data = self._fetch(FLATHUB_REPO_URL)
        except Exception as exc:
            raise OpError("network", "No se pudo descargar la configuración oficial de Flathub.", str(exc))
        if b"[Flatpak Repo]" not in data:
            raise OpError("bad_repo_file", "El archivo de configuración de Flathub no es válido.")
        try:
            remote = F.Remote.new_from_file("flathub", GLib.Bytes.new(data))
            inst.add_remote(remote, True, None)
        except GLib.Error as exc:
            raise OpError("setup_failed", "No se pudo añadir Flathub.", exc.message)
        return self.status()
