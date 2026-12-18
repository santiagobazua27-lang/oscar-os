"""Integración con el compositor (fase 2): el mosaico lo hace el compositor y el
shell solo refleja su estado y le envía órdenes.

Modos de ``oscard --compositor``:
  * ``auto``      - Hyprland si hay una sesión de Hyprland; si no, ninguno (fase 1).
  * ``hyprland``  - exige Hyprland (falla si no encuentra su IPC).
  * ``simulated`` - compositor en memoria para probar las superficies en un navegador.
  * ``none``      - sin compositor: el shell gestiona sus propias ventanas (cage).
"""

from __future__ import annotations

import socket

from .base import Compositor
from .state import AppResolver, WMError

__all__ = ["create", "Compositor", "AppResolver", "WMError"]


def create(mode: str, publish, resolver: AppResolver, spawn_internal, workspace_count) -> Compositor | None:
    if mode == "none":
        return None
    if mode == "simulated":
        from .simulated import SimulatedCompositor
        return SimulatedCompositor(publish, resolver, spawn_internal, workspace_count)
    from .hyprland import HyprlandCompositor, UnixTransport, socket_dir
    directory = socket_dir() if hasattr(socket, "AF_UNIX") else None
    if directory is None:
        if mode == "hyprland":
            raise RuntimeError("No se encontró el IPC de Hyprland: ¿se está ejecutando dentro de una sesión de Hyprland "
                               "(variable HYPRLAND_INSTANCE_SIGNATURE)?")
        return None
    return HyprlandCompositor(publish, resolver, spawn_internal, workspace_count, UnixTransport(directory))
