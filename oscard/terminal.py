"""Terminal: un pseudoterminal (PTY) real por conexión WebSocket.

Protocolo (/ws/terminal?cols=80&rows=24):
  cliente -> servidor (texto JSON): {"t": "i", "d": "..."}  entrada del teclado
                                    {"t": "r", "c": 80, "r": 24}  cambio de tamaño
  servidor -> cliente: marcos binarios con la salida del PTY, y JSON
                       {"t": "ready", "shell": ...} / {"t": "exit", "code": n} /
                       {"t": "unavailable", "reason": ...}

Solo funciona en sistemas con PTY (Linux; también macOS). El intérprete es el
del usuario ($SHELL); la terminal es una herramienta del propio usuario, así
que ejecuta lo que este escriba, como cualquier emulador de terminal.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import struct
import sys
import threading
import time
from pathlib import Path

from .websocket import WebSocket, WebSocketClosed

AVAILABLE = sys.platform.startswith("linux") or sys.platform == "darwin"


def _clamp(value, lo, hi, default):
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _pick_shell() -> str:
    for candidate in (os.environ.get("SHELL"), "/bin/bash", "/usr/bin/bash", "/bin/sh"):
        if candidate and os.path.isabs(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return shutil.which("sh") or "/bin/sh"


class TerminalService:
    def __init__(self, cwd: Path):
        self.cwd = cwd
        self.available = AVAILABLE

    def info(self) -> dict:
        if not self.available:
            return {"available": False, "reason": "Este sistema no ofrece pseudoterminales POSIX (la terminal requiere Linux)."}
        return {"available": True, "shell": _pick_shell()}

    def serve(self, ws: WebSocket, query: dict) -> None:
        if not self.available:
            try:
                ws.send_text(json.dumps({"t": "unavailable", "reason": self.info()["reason"]}, ensure_ascii=False))
            except WebSocketClosed:
                pass
            return
        _PtySession(ws, self.cwd,
                    _clamp(query.get("cols"), 10, 500, 80),
                    _clamp(query.get("rows"), 4, 200, 24)).run()


class _PtySession:
    def __init__(self, ws: WebSocket, cwd: Path, cols: int, rows: int):
        self.ws, self.cwd, self.cols, self.rows = ws, cwd, cols, rows
        self.pid = -1
        self.fd = -1

    def _set_size(self, cols: int, rows: int) -> None:
        import fcntl
        import termios
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def run(self) -> None:
        shell = _pick_shell()
        env = dict(os.environ)
        env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor", "TERM_PROGRAM": "OscarTerminal"})
        argv = [shell, "-l"]
        cwd = str(self.cwd)
        # Todo se prepara antes de fork(): el hijo solo hace chdir + exec.
        pid, fd = os.forkpty()
        if pid == 0:  # proceso hijo
            try:
                os.chdir(cwd)
            except OSError:
                pass
            try:
                os.execve(shell, argv, env)
            finally:
                os._exit(127)
        self.pid, self.fd = pid, fd
        try:
            self._set_size(self.cols, self.rows)
        except OSError:
            pass
        reader = threading.Thread(target=self._pump_output, name="oscard-pty-reader", daemon=True)
        reader.start()
        try:
            self.ws.send_text(json.dumps({"t": "ready", "shell": os.path.basename(shell)}))
            while True:
                msg = self.ws.receive()
                if msg is None:
                    break
                _op, data = msg
                if isinstance(data, bytes):
                    self._write(data)
                    continue
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get("t") == "i" and isinstance(obj.get("d"), str):
                    self._write(obj["d"].encode("utf-8"))
                elif obj.get("t") == "r":
                    try:
                        self._set_size(_clamp(obj.get("c"), 10, 500, 80), _clamp(obj.get("r"), 4, 200, 24))
                    except OSError:
                        pass
        except WebSocketClosed:
            pass
        finally:
            self._terminate()

    def _write(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            try:
                n = os.write(self.fd, view)
            except OSError:
                return
            view = view[n:]

    def _pump_output(self) -> None:
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break  # EIO: el proceso terminó
            if not data:
                break
            try:
                self.ws.send_binary(data)
            except WebSocketClosed:
                break
        code = self._reap(timeout=0.5)
        try:
            self.ws.send_text(json.dumps({"t": "exit", "code": code}))
            self.ws.close(1000, "fin del proceso")
        except WebSocketClosed:
            pass

    def _reap(self, timeout: float):
        deadline = time.monotonic() + timeout
        while True:
            try:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
            except ChildProcessError:
                return None
            if pid:
                return os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else status
            if time.monotonic() > deadline:
                return None
            time.sleep(0.05)

    def _terminate(self) -> None:
        if self.pid > 0:
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(self.pid, sig)
                except (ProcessLookupError, PermissionError):
                    break
                if self._reap(timeout=0.4) is not None:
                    break
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1
