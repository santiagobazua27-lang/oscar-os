"""Cliente HTTPS con «Happy Eyeballs» (RFC 8305, versión simplificada).

``socket.create_connection`` prueba las direcciones de una en una: si el IPv6
de la red está roto, cada petición espera el tiempo de espera completo antes de
probar IPv4. Aquí se intercalan familias y se lanza el siguiente intento a los
250 ms sin esperar a que falle el anterior; gana la primera conexión que entra.
"""

from __future__ import annotations

import http.client
import queue
import socket
import threading
import time
import urllib.request


def happy_connect(host: str, port: int, timeout: float = 15.0, delay: float = 0.25) -> socket.socket:
    infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    families: dict[int, list] = {}
    for info in infos:
        families.setdefault(info[0], []).append(info)
    lists = list(families.values())
    order = []
    while any(lists):
        for lst in lists:
            if lst:
                order.append(lst.pop(0))
    results: "queue.Queue[object]" = queue.Queue()

    def attempt(info):
        family, socktype, proto, _canon, addr = info
        sock = socket.socket(family, socktype, proto)
        sock.settimeout(timeout)
        try:
            sock.connect(addr)
        except OSError as exc:
            sock.close()
            results.put(exc)
            return
        results.put(sock)

    started = pending = 0
    last_error: OSError | None = None
    deadline = time.monotonic() + timeout
    while True:
        if started < len(order):
            threading.Thread(target=attempt, args=(order[started],), name="oscard-connect", daemon=True).start()
            started += 1
            pending += 1
            wait = delay
        elif pending == 0:
            break
        else:
            wait = max(0.0, deadline - time.monotonic())
        try:
            item = results.get(timeout=wait)
        except queue.Empty:
            if started >= len(order) and time.monotonic() >= deadline:
                break
            continue
        pending -= 1
        if isinstance(item, socket.socket):
            if pending:  # cierra en segundo plano las conexiones que lleguen tarde
                def drain(n=pending):
                    for _ in range(n):
                        try:
                            other = results.get(timeout=timeout)
                        except queue.Empty:
                            return
                        if isinstance(other, socket.socket):
                            other.close()
                threading.Thread(target=drain, daemon=True).start()
            return item
        last_error = item  # type: ignore[assignment]
    raise last_error or OSError(f"No se pudo conectar con {host}:{port}")


class HappyHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        def create(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):  # noqa: SLF001
            t = timeout if isinstance(timeout, (int, float)) else 15.0
            sock = happy_connect(address[0], address[1], t)
            sock.settimeout(t)
            return sock

        self._create_connection = create


class HappyHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(HappyHTTPSConnection, req, context=self._context)


_opener = urllib.request.build_opener(HappyHTTPSHandler)


def urlopen(req, timeout: float = 15.0):
    """Igual que ``urllib.request.urlopen`` pero con conexión rápida IPv4/IPv6."""
    return _opener.open(req, timeout=timeout)
