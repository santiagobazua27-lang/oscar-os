"""Utilidades comunes de los dispositivos (red, sonido, Bluetooth)."""

from __future__ import annotations

import subprocess


class DeviceError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.detail = status, code, message, detail


class Runner:
    """Ejecuta una orden con argumentos fijos (sin intérprete). Devuelve (código, salida, error)."""

    def __call__(self, args: list[str], timeout: float = 5.0) -> tuple[int, str, str]:
        try:
            res = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False,
                                 stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 124, "", "tiempo de espera agotado"
        except OSError as exc:
            return 127, "", str(exc)
        return res.returncode, res.stdout, res.stderr


class Unavailable:
    """Backend vacío cuando el sistema no ofrece el servicio y no estamos en modo desarrollo."""

    simulated = False
    available = False

    def __init__(self, reason: str):
        self.reason = reason

    def state(self) -> dict:
        return {"available": False, "simulated": False, "reason": self.reason}

    def __getattr__(self, name):
        def fail(*_a, **_k):
            raise DeviceError(501, "unavailable", self.reason)
        return fail


def clean_text(value, limit: int, what: str) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or any(ord(c) < 32 or c == "\x7f" for c in value):
        raise DeviceError(400, "bad_value", f"{what} no válido")
    return value


def percent(value, lo: int = 0, hi: int = 150) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DeviceError(400, "bad_value", "Se esperaba un número")
    return int(max(lo, min(hi, round(value))))
