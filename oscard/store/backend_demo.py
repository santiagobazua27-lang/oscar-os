"""Backend SIMULADO para el catálogo de demostración.

No instala nada: guarda en un JSON qué apps ficticias figuran como
«instaladas (simulación)» y reproduce fases, progreso, errores y
cancelación con tiempos realistas para poder probar la tienda.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

from .catalog_demo import DemoCatalog
from .ops import Cancelled, Operation, OpError


class DemoBackend:
    name = "demo"
    simulated = True

    def __init__(self, catalog: DemoCatalog, state_path: Path, speed: float = 1.0, tick: float = 0.1):
        self.catalog = catalog
        self.state_path = state_path
        self.speed = speed
        self.tick = tick
        self._lock = threading.Lock()
        self._cancel: dict[str, threading.Event] = {}
        self._state = self._load()

    # --- estado persistente -------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("installed"), dict):
                return data
        except (OSError, ValueError):
            pass
        installed = {}
        for app_id in self.catalog.ids():
            pre = self.catalog.raw(app_id).get("preinstalled")
            if pre:
                installed[app_id] = {"version": pre, "installed_at": time.time()}
        return {"installed": installed}

    def _save_locked(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".demo-", dir=str(self.state_path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self._state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.state_path)

    def reset(self) -> None:
        with self._lock:
            try:
                self.state_path.unlink()
            except OSError:
                pass
            self._state = self._load()

    # --- consultas -------------------------------------------------------------
    def installed(self) -> dict:
        with self._lock:
            items = dict(self._state["installed"])
        out = {}
        for app_id, info in items.items():
            raw = self.catalog.raw(app_id)
            if not raw:
                continue
            latest = raw.get("version")
            out[app_id] = {
                "id": app_id, "name": raw["name"], "summary": raw["summary"],
                "version": info["version"], "latest": latest, "update": info["version"] != latest,
                "installation": "demo", "origin": "demo", "size": raw.get("installed_size"),
                "icon": f"/assets/demo/icons/{app_id.rsplit('.', 1)[-1].lower()}.svg", "simulated": True,
            }
        return out

    def check_updates(self) -> dict:
        time.sleep(0.4 / self.speed)
        return self.installed()

    # --- operaciones -----------------------------------------------------------
    def cancel(self, op: Operation) -> None:
        ev = self._cancel.get(op.id)
        if ev:
            ev.set()

    def _sleep(self, ev: threading.Event, seconds: float) -> None:
        if ev.wait(seconds / self.speed):
            raise Cancelled()

    def run(self, op: Operation, report) -> None:
        raw = self.catalog.raw(op.app_id)
        if not raw:
            raise OpError("not_found", "Esa app no existe en el catálogo de demostración")
        ev = threading.Event()
        self._cancel[op.id] = ev
        try:
            with self._lock:
                current = self._state["installed"].get(op.app_id)
            if op.action == "install":
                if current:
                    raise OpError("already_installed", "La app ya figura como instalada (simulación)")
                self._simulate_install(op, raw, report, ev)
                with self._lock:
                    self._state["installed"][op.app_id] = {"version": raw["version"], "installed_at": time.time()}
                    self._save_locked()
            elif op.action == "uninstall":
                if not current:
                    raise OpError("not_installed", "La app no figura como instalada (simulación)")
                report(phase="Desinstalando (simulación)…", indeterminate=False, progress=5)
                for i in range(1, 11):
                    self._sleep(ev, 0.15)
                    report(progress=10 * i)
                with self._lock:
                    self._state["installed"].pop(op.app_id, None)
                    self._save_locked()
            elif op.action == "update":
                if not current:
                    raise OpError("not_installed", "La app no figura como instalada (simulación)")
                if current["version"] == raw["version"]:
                    raise OpError("no_update", "No hay ninguna actualización disponible")
                total = int(raw.get("download_size") or 10_000_000) // 4
                for i in range(1, 31):
                    self._sleep(ev, 0.1)
                    report(progress=i * 3, indeterminate=False,
                           phase=f"Descargando actualización {current['version']} → {raw['version']} (simulación)",
                           detail={"bytes": total * i // 30, "total": total})
                report(phase="Aplicando la actualización (simulación)…", progress=95, cancellable=False)
                time.sleep(0.4 / self.speed)
                with self._lock:
                    self._state["installed"][op.app_id] = {"version": raw["version"], "installed_at": time.time()}
                    self._save_locked()
        finally:
            self._cancel.pop(op.id, None)

    def _simulate_install(self, op, raw, report, ev) -> None:
        seconds = float(raw.get("demo_seconds", 6))
        size = int(raw.get("download_size") or 10_000_000)
        report(phase="Resolviendo dependencias (simulación)…", indeterminate=True, progress=0)
        self._sleep(ev, 0.6)
        steps = max(10, int(seconds / self.tick))
        runtime_steps = steps // 3
        for i in range(1, steps + 1):
            self._sleep(ev, seconds / steps)
            frac = i / steps
            if i <= runtime_steps:
                phase = "Descargando el runtime org.oscaros.DemoPlatform (1/2, simulación)"
            else:
                phase = f"Descargando {raw['name']} (2/2, simulación)"
            report(progress=frac * 90, indeterminate=False, phase=phase,
                   detail={"bytes": int(size * frac), "total": size})
            if raw.get("demo_fail") == "network" and frac >= 0.45:
                raise OpError("network", "Error de red simulado: se perdió la conexión con el repositorio durante la descarga.",
                              "Simulación de la demo: así se vería un fallo real de descarga de libflatpak.")
        report(phase="Instalando y exportando (simulación)…", progress=94, cancellable=False)
        time.sleep(0.5 / self.speed)

    def verify(self, op: Operation) -> bool:
        raw = self.catalog.raw(op.app_id) or {}
        with self._lock:
            current = self._state["installed"].get(op.app_id)
        if op.action == "install":
            return bool(current)
        if op.action == "uninstall":
            return current is None
        return bool(current) and current["version"] == raw.get("version")

    def launch(self, app_id: str) -> dict:
        raise OpError("simulated", "Las apps del catálogo de demostración son ficticias y no se pueden abrir.")
