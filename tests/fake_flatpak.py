"""Doble de prueba de la API de libflatpak (PyGObject) para tests/test_flatpak_backend.py.

Reproduce solo la parte de la API que usa oscard/store/backend_flatpak.py,
según la documentación de libflatpak: instalaciones, remotos, refs instaladas,
FlatpakTransaction con sus señales y FlatpakTransactionProgress.
NO sustituye a una prueba contra Flatpak real.
"""

from __future__ import annotations

import types


class GLibError(Exception):
    def __init__(self, domain, code, message):
        super().__init__(message)
        self.domain, self.code, self.message = domain, code, message


class Bytes:
    def __init__(self, data):
        self.data = data

    @classmethod
    def new(cls, data):
        return cls(data)


GLib = types.SimpleNamespace(Error=GLibError, Bytes=Bytes)


class Cancellable:
    def __init__(self):
        self._c = False

    def cancel(self):
        self._c = True

    def is_cancelled(self):
        return self._c


Gio = types.SimpleNamespace(Cancellable=Cancellable,
                            IOErrorEnum=types.SimpleNamespace(CANCELLED=19, NO_SPACE=12, PERMISSION_DENIED=14))

RefKind = types.SimpleNamespace(APP=0, RUNTIME=1)
OpType = types.SimpleNamespace(INSTALL=0, UPDATE=1, INSTALL_BUNDLE=2, UNINSTALL=3)
ErrorCodes = types.SimpleNamespace(ALREADY_INSTALLED=0, NOT_INSTALLED=1, ABORTED=4, OUT_OF_SPACE=18, REF_NOT_FOUND=21,
                                   PERMISSION_DENIED=22, NOT_AUTHORIZED=24)


class Remote:
    def __init__(self, name, url, disabled=False):
        self._n, self._u, self._d = name, url, disabled

    def get_name(self):
        return self._n

    def get_url(self):
        return self._u

    def get_disabled(self):
        return self._d

    @classmethod
    def new_from_file(cls, name, data):
        return cls(name, "https://dl.flathub.org/repo/")


class InstalledRef:
    def __init__(self, name, arch="x86_64", branch="stable", version="1.0", commit="c1", latest="c1", kind=0):
        self.name, self.arch, self.branch, self.version, self.commit, self.latest, self.kind = name, arch, branch, version, commit, latest, kind

    def get_name(self): return self.name
    def get_arch(self): return self.arch
    def get_branch(self): return self.branch
    def get_kind(self): return self.kind
    def get_appdata_name(self): return self.name.rsplit(".", 1)[-1]
    def get_appdata_summary(self): return "resumen"
    def get_appdata_version(self): return self.version
    def get_origin(self): return "flathub"
    def get_installed_size(self): return 1234
    def get_deploy_dir(self): return None
    def get_commit(self): return self.commit
    def get_latest_commit(self): return self.latest
    def format_ref(self): return f"app/{self.name}/{self.arch}/{self.branch}"


class Installation:
    def __init__(self, kind, remotes=None, refs=None):
        self.kind = kind
        self.remotes = remotes if remotes is not None else [Remote("flathub", "https://dl.flathub.org/repo/")]
        self.refs = refs or []
        self.added_remotes = []
        self.launched = []

    def get_id(self): return "user" if self.kind == "user" else "default"
    def get_display_name(self): return "Usuario" if self.kind == "user" else "Sistema"

    def get_path(self):
        return types.SimpleNamespace(get_path=lambda: f"/fake/{self.kind}")

    def list_remotes(self, cancellable):
        return list(self.remotes)

    def list_installed_refs_by_kind(self, kind, cancellable):
        return [r for r in self.refs if r.kind == kind]

    def list_installed_refs_for_update(self, cancellable):
        return [r for r in self.refs if r.commit != r.latest]

    def add_remote(self, remote, if_needed, cancellable):
        self.added_remotes.append(remote)
        self.remotes.append(remote)

    def launch(self, name, arch, branch, commit, cancellable):
        self.launched.append(name)
        return True


class Progress:
    def __init__(self):
        self._handlers = []
        self.value = 0

    def set_update_frequency(self, ms): pass
    def connect(self, signal, handler): self._handlers.append(handler)
    def get_progress(self): return self.value
    def get_is_estimating(self): return False
    def get_status(self): return f"Descargando {self.value}%"
    def get_bytes_transferred(self): return self.value * 1000

    def set(self, value):
        self.value = value
        for h in self._handlers:
            h(self)


class TOp:
    def __init__(self, kind, ref):
        self.kind, self.ref = kind, ref

    def get_operation_type(self): return self.kind
    def get_ref(self): return self.ref


class Transaction:
    """Ejecuta las operaciones añadidas emitiendo las señales como libflatpak."""

    last = None
    fail_on = None        # subcadena de ref que provoca un error fatal
    cancel_at = None      # porcentaje en el que se cancela (simula al usuario)

    def __init__(self, inst):
        self.inst = inst
        self.handlers = {}
        self.ops: list[TOp] = []
        self.no_interaction = False
        self.calls = []
        Transaction.last = self

    @classmethod
    def new_for_installation(cls, inst, cancellable):
        return cls(inst)

    def set_no_interaction(self, value): self.no_interaction = value
    def add_default_dependency_sources(self): self.calls.append("deps")

    def connect(self, name, handler):
        self.handlers[name] = handler

    def emit(self, name, *args):
        h = self.handlers.get(name)
        return h(self, *args) if h else None

    def add_install(self, remote, ref, subpaths):
        self.calls.append(("install", remote, ref))
        self.ops.append(TOp(OpType.INSTALL, "runtime/org.fake.Platform/x86_64/1"))
        self.ops.append(TOp(OpType.INSTALL, ref))

    def add_uninstall(self, ref):
        self.calls.append(("uninstall", ref))
        self.ops.append(TOp(OpType.UNINSTALL, ref))

    def add_update(self, ref, subpaths, commit):
        self.calls.append(("update", ref))
        self.ops.append(TOp(OpType.UPDATE, ref))

    def get_operations(self):
        return list(self.ops)

    def run(self, cancellable):
        if self.emit("ready") is False:
            raise GLibError("flatpak-error-quark", ErrorCodes.ABORTED, "Aborted by user")
        for op in self.ops:
            progress = Progress()
            self.emit("new-operation", op, progress)
            for pct in (25, 50, 75, 100):
                if Transaction.cancel_at is not None and pct >= Transaction.cancel_at:
                    cancellable.cancel()
                if cancellable is not None and cancellable.is_cancelled():
                    raise GLibError("g-io-error-quark", Gio.IOErrorEnum.CANCELLED, "Operation was cancelled")
                progress.set(pct)
                if Transaction.fail_on and Transaction.fail_on in op.ref and pct == 50:
                    err = GLibError("flatpak-error-quark", ErrorCodes.OUT_OF_SPACE, "Not enough disk space")
                    keep_going = self.emit("operation-error", op, err, 0)
                    if not keep_going:
                        raise GLibError("flatpak-error-quark", ErrorCodes.ABORTED, "Transaction aborted")
            self._apply(op)
            self.emit("operation-done", op, "commit", 0)
        return True

    def _apply(self, op):
        parts = op.ref.split("/")
        if parts[0] != "app":
            return
        name = parts[1]
        if op.kind == OpType.INSTALL:
            self.inst.refs.append(InstalledRef(name, arch=parts[2], branch=parts[3]))
        elif op.kind == OpType.UNINSTALL:
            self.inst.refs = [r for r in self.inst.refs if r.name != name]
        elif op.kind == OpType.UPDATE:
            for r in self.inst.refs:
                if r.name == name:
                    r.commit = r.latest


def make_modules(user: Installation, system: Installation | None = None):
    flatpak = types.SimpleNamespace(
        get_default_arch=lambda: "x86_64",
        Installation=types.SimpleNamespace(new_user=lambda c: user),
        get_system_installations=lambda c: [system] if system else [],
        RefKind=RefKind,
        TransactionOperationType=OpType,
        TransactionErrorDetails=types.SimpleNamespace(NON_FATAL=1),
        Error=ErrorCodes,
        Transaction=Transaction,
        Remote=Remote,
        MAJOR_VERSION=1, MINOR_VERSION=16, MICRO_VERSION=0,
    )
    return flatpak, Gio, GLib
