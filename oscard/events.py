"""Difusión de eventos del demonio al shell por WebSocket (/ws/events)."""

from __future__ import annotations

import json
import threading
import time

from .websocket import WebSocket, WebSocketClosed


class EventHub:
    def __init__(self, hello: dict | None = None, keepalive: float = 25.0):
        self._clients: set[WebSocket] = set()
        self._lock = threading.Lock()
        self._hello = hello or {}
        self._keepalive = keepalive
        self._stop = threading.Event()
        threading.Thread(target=self._ping_loop, name="oscard-events-ping", daemon=True).start()

    def serve(self, ws: WebSocket) -> None:
        """Atiende una conexión hasta que el cliente la cierre."""
        with self._lock:
            self._clients.add(ws)
        try:
            ws.send_text(json.dumps({"type": "hello", "data": self._hello}, ensure_ascii=False))
            while ws.receive() is not None:
                pass  # el cliente no necesita enviar nada; se ignoran los mensajes
        except WebSocketClosed:
            pass
        finally:
            with self._lock:
                self._clients.discard(ws)

    def publish(self, type_: str, data) -> None:
        message = json.dumps({"type": type_, "data": data}, ensure_ascii=False)
        with self._lock:
            clients = list(self._clients)
        for ws in clients:
            try:
                ws.send_text(message)
            except WebSocketClosed:
                with self._lock:
                    self._clients.discard(ws)

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    def stop(self) -> None:
        self._stop.set()

    def _ping_loop(self) -> None:
        while not self._stop.wait(self._keepalive):
            with self._lock:
                clients = list(self._clients)
            for ws in clients:
                try:
                    ws.ping()
                except WebSocketClosed:
                    with self._lock:
                        self._clients.discard(ws)
            time.sleep(0)
