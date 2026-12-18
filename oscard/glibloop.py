"""Hilo con su propio bucle de GLib para recibir señales D-Bus sin bloquear el servidor HTTP.

Las señales que se suscriben dentro de ``setup`` se entregan en ese hilo (es el contexto
«por defecto del hilo» cuando se suscriben). Lo usan las unidades (UDisks2), el reproductor
(MPRIS), el agente de Bluetooth y otros servicios de oscard.
"""

from __future__ import annotations

import threading


class LoopThread:
    def __init__(self, GLib, name: str):
        self.GLib = GLib
        self.name = name
        self.context = None
        self.error: Exception | None = None

    def start(self, setup, timeout: float = 5.0) -> bool:
        ready = threading.Event()

        def run():
            ctx = self.GLib.MainContext.new()
            ctx.push_thread_default()
            self.context = ctx
            loop = self.GLib.MainLoop.new(ctx, False)
            try:
                setup()
            except Exception as exc:  # se informa a quien arrancó el hilo
                self.error = exc
                ready.set()
                return
            ready.set()
            loop.run()

        threading.Thread(target=run, name=self.name, daemon=True).start()
        ready.wait(timeout)
        return self.error is None

    def call_soon(self, fn) -> None:
        """Ejecuta ``fn`` dentro del hilo del bucle (para responder a D-Bus desde otros hilos)."""
        if self.context is None:
            fn()
            return

        def once():
            fn()
            return False
        self.context.invoke_full(self.GLib.PRIORITY_DEFAULT, once)


class Debouncer:
    """Agrupa ráfagas de señales en una sola llamada (p. ej. al enchufar una memoria USB)."""

    def __init__(self, delay: float, fn):
        self.delay, self.fn = delay, fn
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def __call__(self, *_args) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.delay, self.fn)
            self._timer.daemon = True
            self._timer.start()
