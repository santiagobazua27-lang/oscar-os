"""Cola de operaciones de la tienda (instalar, desinstalar, actualizar).

Cada origen (``flathub`` o ``demo``) tiene un trabajador que ejecuta sus
operaciones de una en una: libflatpak bloquea la instalación durante una
transacción, así que serializar evita esperas y conflictos.

Una operación solo termina como ``succeeded`` cuando el backend confirma
el resultado con ``verify()``: si la transacción dice haber terminado pero
la comprobación falla, la operación queda como ``failed``.
"""

from __future__ import annotations

import collections
import itertools
import threading
import time
import traceback

ACTIVE = ("queued", "running", "cancelling")
FINAL = ("succeeded", "failed", "cancelled")
VERB = {"install": "Instalación", "uninstall": "Desinstalación", "update": "Actualización"}
DONE_TEXT = {"install": "Instalada y verificada", "uninstall": "Desinstalada y verificada",
             "update": "Actualizada y verificada"}


class Cancelled(Exception):
    """El usuario canceló la operación."""


class OpError(Exception):
    def __init__(self, code: str, message: str, detail: str | None = None):
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "detail": self.detail}


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


_ids = itertools.count(1)


class Operation:
    def __init__(self, action: str, app_id: str, source: str, name: str | None):
        self.id = f"op{next(_ids)}{int(time.time() * 1000) % 100000:05d}"
        self.action = action
        self.app_id = app_id
        self.source = source
        self.name = name or app_id
        self.state = "queued"
        self.progress = 0.0
        self.indeterminate = True
        self.phase = "En cola"
        self.detail: dict | None = None
        self.cancellable = True
        self.error: dict | None = None
        self.warnings: list[str] = []
        self.verified = False
        self.simulated = source == "demo"
        self.created = time.time()
        self.started: float | None = None
        self.finished: float | None = None
        self.rev = 1  # crece con cada cambio: el shell descarta instantáneas más antiguas
        self._last_emit = 0.0
        self._last_phase = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id, "rev": self.rev, "action": self.action, "app_id": self.app_id, "source": self.source,
            "name": self.name, "state": self.state, "progress": round(self.progress, 1),
            "indeterminate": self.indeterminate, "phase": self.phase, "detail": self.detail,
            "cancellable": self.cancellable and self.state in ("queued", "running"),
            "error": self.error, "warnings": list(self.warnings), "verified": self.verified,
            "simulated": self.simulated, "created": self.created, "started": self.started,
            "finished": self.finished,
        }


class OperationManager:
    def __init__(self, publish, backends: dict):
        self._publish = publish
        self._backends = backends
        self._ops: "collections.OrderedDict[str, Operation]" = collections.OrderedDict()
        self._queues = {name: collections.deque() for name in backends}
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._workers: dict[str, threading.Thread] = {}

    # --- API ---------------------------------------------------------------
    def submit(self, action: str, app_id: str, source: str, name: str | None = None) -> dict:
        backend = self._backends.get(source)
        if backend is None:
            raise OpError("unavailable", "Las operaciones no están disponibles para este origen")
        with self._cv:
            for op in self._ops.values():
                if op.source == source and op.app_id == app_id and op.state in ACTIVE:
                    raise Conflict(f"Ya hay una operación en curso para {op.name}")
            op = Operation(action, app_id, source, name)
            self._ops[op.id] = op
            self._trim_locked()
            self._queues[source].append(op)
            self._ensure_worker_locked(source)
            self._cv.notify_all()
            snapshot = op.to_dict()
        self._publish("store.op", snapshot)
        return snapshot

    def cancel(self, op_id: str) -> dict:
        with self._cv:
            op = self._ops.get(op_id)
            if op is None:
                raise NotFound("Operación desconocida")
            if op.state == "queued":
                try:
                    self._queues[op.source].remove(op)
                except ValueError:
                    pass
                op.state = "cancelled"
                op.phase = "Cancelada antes de empezar"
                op.finished = time.time()
                backend = None
            elif op.state == "running":
                if not op.cancellable:
                    raise OpError("not_cancellable", "Esta fase de la operación ya no se puede cancelar")
                op.state = "cancelling"
                op.phase = "Cancelando…"
                backend = self._backends.get(op.source)
            else:
                return op.to_dict()
            op.rev += 1
            snapshot = op.to_dict()
        # Se publica «cancelando» antes de pedir la cancelación: así el estado
        # final (que emite el trabajador) siempre llega después.
        self._publish("store.op", snapshot)
        if backend is not None:
            backend.cancel(op)
        return snapshot

    def list(self) -> list[dict]:
        with self._lock:
            return [op.to_dict() for op in reversed(self._ops.values())]

    def active_for(self, source: str, app_id: str) -> dict | None:
        with self._lock:
            for op in self._ops.values():
                if op.source == source and op.app_id == app_id and op.state in ACTIVE:
                    return op.to_dict()
        return None

    def clear_finished(self) -> int:
        with self._lock:
            ids = [i for i, op in self._ops.items() if op.state in FINAL]
            for i in ids:
                del self._ops[i]
        return len(ids)

    # --- interno -------------------------------------------------------------
    def _trim_locked(self) -> None:
        while len(self._ops) > 120:
            for key, op in self._ops.items():
                if op.state in FINAL:
                    del self._ops[key]
                    break
            else:
                break

    def _ensure_worker_locked(self, source: str) -> None:
        t = self._workers.get(source)
        if t is None or not t.is_alive():
            t = threading.Thread(target=self._worker, args=(source,), name=f"oscard-store-{source}", daemon=True)
            self._workers[source] = t
            t.start()

    def _emit(self, op: Operation, force: bool = False) -> None:
        now = time.monotonic()
        with self._lock:
            if not force and op.phase == op._last_phase and now - op._last_emit < 0.12:
                return
            op._last_emit, op._last_phase = now, op.phase
            op.rev += 1
            snapshot = op.to_dict()
        self._publish("store.op", snapshot)

    def _worker(self, source: str) -> None:
        backend = self._backends[source]
        while True:
            with self._cv:
                while not self._queues[source]:
                    self._cv.wait()
                op = self._queues[source].popleft()
                op.state = "running"
                op.started = time.time()
                op.phase = "Preparando…"
            self._emit(op, force=True)
            self._run_one(backend, op)

    def _run_one(self, backend, op: Operation) -> None:
        def report(progress=None, phase=None, indeterminate=None, cancellable=None, detail=None, warning=None):
            with self._lock:
                if progress is not None:
                    op.progress = max(0.0, min(100.0, float(progress)))
                if indeterminate is not None:
                    op.indeterminate = bool(indeterminate)
                if cancellable is not None:
                    op.cancellable = bool(cancellable)
                if detail is not None:
                    op.detail = detail
                if warning:
                    op.warnings.append(str(warning))
                if phase is not None and op.state != "cancelling":
                    op.phase = phase
            self._emit(op)

        final, error = None, None
        try:
            backend.run(op, report)
        except Cancelled:
            final = "cancelled"
        except OpError as exc:
            final, error = "failed", exc.to_dict()
        except Exception as exc:  # error inesperado del backend
            traceback.print_exc()
            final = "failed"
            error = {"code": "internal", "message": "Error inesperado durante la operación", "detail": repr(exc)}

        if final in (None, "cancelled"):
            # Se comprueba el estado real antes de dar nada por hecho.
            report(phase="Verificando el resultado…", indeterminate=True, cancellable=False)
            try:
                ok = bool(backend.verify(op))
                verify_error = None
            except Exception as exc:
                ok, verify_error = False, repr(exc)
            if final is None:
                if ok:
                    final = "succeeded"
                else:
                    final = "failed"
                    error = {"code": "verification_failed",
                             "message": "La operación terminó, pero no se pudo comprobar el resultado; no se da por completada.",
                             "detail": verify_error}
            elif ok:
                # La cancelación llegó tarde: la operación ya se había completado.
                final = "succeeded"
                op.warnings.append("La cancelación llegó cuando la operación ya había terminado.")

        with self._lock:
            op.state = final
            op.finished = time.time()
            op.cancellable = False
            op.indeterminate = False
            if final == "succeeded":
                op.verified = True
                op.progress = 100.0
                op.phase = DONE_TEXT[op.action] + (" (simulación)" if op.simulated else "")
            elif final == "cancelled":
                op.phase = f"{VERB[op.action]} cancelada"
            else:
                op.error = error
                op.phase = f"{VERB[op.action]} fallida"
        self._emit(op, force=True)
        self._publish("store.changed", {"source": op.source, "app_id": op.app_id, "action": op.action,
                                        "state": final})
