"""Implementación mínima de WebSocket (RFC 6455) para oscard.

Cubre lo que necesita el shell: mensajes de texto y binarios, mensajes
fragmentados, ping/pong y cierre. Los marcos del cliente deben llegar
enmascarados, como exige el RFC.
"""

from __future__ import annotations

import base64
import hashlib
import struct
import threading

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

MAX_MESSAGE = 4 * 1024 * 1024


class WebSocketClosed(Exception):
    """La conexión se cerró o es inutilizable."""


def accept_key(key: str) -> str:
    digest = hashlib.sha1((key.strip() + GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def apply_mask(data: bytes, mask: bytes) -> bytes:
    if not data:
        return data
    n = len(data)
    repeated = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(repeated, "big")).to_bytes(n, "big")


def encode_frame(opcode: int, payload: bytes, fin: bool = True, mask: bytes | None = None) -> bytes:
    head = bytearray([(0x80 if fin else 0) | opcode])
    n = len(payload)
    mask_bit = 0x80 if mask else 0
    if n < 126:
        head.append(mask_bit | n)
    elif n < 65536:
        head.append(mask_bit | 126)
        head += struct.pack("!H", n)
    else:
        head.append(mask_bit | 127)
        head += struct.pack("!Q", n)
    if mask:
        head += mask
        payload = apply_mask(payload, mask)
    return bytes(head) + payload


class WebSocket:
    """Conexión WebSocket del lado servidor sobre un socket ya actualizado."""

    def __init__(self, rfile, sock):
        self._rfile = rfile
        self._sock = sock
        self._send_lock = threading.Lock()
        self.closed = False

    # --- lectura -----------------------------------------------------------
    def _read_exact(self, n: int) -> bytes:
        chunks = []
        remaining = n
        while remaining > 0:
            chunk = self._rfile.read(remaining)
            if not chunk:
                raise WebSocketClosed("el cliente cerró la conexión")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _read_frame(self):
        b1, b2 = self._read_exact(2)
        if b1 & 0x70:
            self.close(1002, "bits RSV no soportados")
            raise WebSocketClosed("RSV")
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._read_exact(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._read_exact(8))[0]
        if n > MAX_MESSAGE:
            self.close(1009, "mensaje demasiado grande")
            raise WebSocketClosed("demasiado grande")
        if not masked:
            self.close(1002, "marco sin máscara")
            raise WebSocketClosed("sin máscara")
        mask = self._read_exact(4)
        payload = apply_mask(self._read_exact(n), mask) if n else b""
        return fin, opcode, payload

    def receive(self):
        """Devuelve ``(opcode, datos)`` de un mensaje completo o ``None`` al cerrarse."""
        message_op = None
        parts: list[bytes] = []
        size = 0
        while True:
            try:
                fin, opcode, payload = self._read_frame()
            except (OSError, ValueError, WebSocketClosed):
                self.closed = True
                return None
            if opcode == OP_PING:
                try:
                    self._send(OP_PONG, payload[:125])
                except OSError:
                    self.closed = True
                    return None
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                if not self.closed:
                    self.closed = True
                    try:
                        self._send(OP_CLOSE, payload[:2])
                    except OSError:
                        pass
                return None
            if opcode in (OP_TEXT, OP_BINARY):
                if message_op is not None:
                    self.close(1002, "mensaje fragmentado incompleto")
                    return None
                message_op = opcode
                parts = [payload]
                size = len(payload)
            elif opcode == OP_CONT:
                if message_op is None:
                    self.close(1002, "continuación inesperada")
                    return None
                parts.append(payload)
                size += len(payload)
            else:
                self.close(1002, "código de operación desconocido")
                return None
            if size > MAX_MESSAGE:
                self.close(1009, "mensaje demasiado grande")
                return None
            if fin:
                data = b"".join(parts)
                if message_op == OP_TEXT:
                    try:
                        return OP_TEXT, data.decode("utf-8")
                    except UnicodeDecodeError:
                        self.close(1007, "UTF-8 no válido")
                        return None
                return OP_BINARY, data

    # --- escritura ---------------------------------------------------------
    def _send(self, opcode: int, payload: bytes) -> None:
        frame = encode_frame(opcode, payload)
        with self._send_lock:
            self._sock.sendall(frame)

    def _send_checked(self, opcode: int, payload: bytes) -> None:
        if self.closed:
            raise WebSocketClosed("conexión cerrada")
        try:
            self._send(opcode, payload)
        except OSError as exc:
            self.closed = True
            raise WebSocketClosed(str(exc)) from exc

    def send_text(self, text: str) -> None:
        self._send_checked(OP_TEXT, text.encode("utf-8"))

    def send_binary(self, data: bytes) -> None:
        self._send_checked(OP_BINARY, data)

    def ping(self) -> None:
        self._send_checked(OP_PING, b"oscar")

    def close(self, code: int = 1000, reason: str = "") -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self._send(OP_CLOSE, struct.pack("!H", code) + reason.encode("utf-8")[:120])
        except OSError:
            pass
