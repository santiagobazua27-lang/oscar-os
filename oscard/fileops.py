"""Copiar y mover archivos en segundo plano, con progreso, cancelación y comprobación.

* Nunca se sobrescribe nada: si el destino ya tiene un elemento con ese nombre, el nuevo
  se llama «x (2).txt» (o «x (copia).txt» al duplicar en la misma carpeta) y se informa.
* Cada archivo copiado se comprueba (tamaño en disco igual al del original) antes de darlo
  por bueno. Al mover entre unidades distintas, el original solo se borra cuando la copia
  completa se ha comprobado.
* Los enlaces simbólicos se copian como enlaces (no se sigue su destino), así una copia no
  puede sacar archivos de fuera de las carpetas permitidas.
* Cancelar detiene la operación y borra el archivo a medio copiar; lo ya terminado se queda.
"""

from __future__ import annotations

import itertools
import os
import shutil
import stat
import threading
import time
from pathlib import Path

from .files import FileError, FileService, remove_tree, unique_name

MAX_SOURCES = 1000
MAX_SCAN = 500_000
CHUNK = 1 << 20
KEEP_FINISHED = 20


class Cancelled(Exception):
    pass


class JobFailed(Exception):
    pass


def _friendly(exc: OSError, name: str) -> str:
    import errno
    if isinstance(exc, PermissionError):
        return f"No tienes permiso para escribir «{name}» en el destino."
    if exc.errno == errno.ENOSPC:
        return "No queda espacio libre en el destino."
    if exc.errno == errno.EROFS:
        return "El destino es de solo lectura."
    if exc.errno in (errno.ENAMETOOLONG,):
        return f"El nombre «{name}» es demasiado largo para el destino."
    if exc.errno == errno.EINVAL:
        return f"El destino no admite el nombre «{name}» (por ejemplo, una memoria FAT con «:» o «?»)."
    return f"No se pudo copiar «{name}»: {exc.strerror or exc}"


class Job:
    _ids = itertools.count(1)

    def __init__(self, op: str, sources: list[Path], dest: Path, dest_rel: str):
        self.id = f"j{next(self._ids)}"
        self.op, self.sources, self.dest, self.dest_rel = op, sources, dest, dest_rel
        self.state = "running"
        self.total_bytes = self.done_bytes = 0
        self.total_items = self.done_items = 0
        self.current = ""
        self.renamed: list[list[str]] = []
        self.skipped = 0
        self.kept: list[str] = []   # originales que no se borraron al mover (el destino no admitía algo)
        self.error: str | None = None
        self.message = ""
        self.started = time.time()
        self.finished: float | None = None
        self.cancel = threading.Event()
        self.touched: set[str] = set()   # carpetas que hay que refrescar en el shell

    def public(self) -> dict:
        return {
            "id": self.id, "op": self.op, "state": self.state, "count": len(self.sources),
            "dest": self.dest_rel, "dest_name": self.dest.name or str(self.dest),
            "total_bytes": self.total_bytes, "done_bytes": self.done_bytes,
            "total_items": self.total_items, "done_items": self.done_items,
            "current": self.current, "renamed": self.renamed[:20], "skipped": self.skipped,
            "error": self.error, "message": self.message, "started": self.started, "finished": self.finished,
        }


class FileJobs:
    def __init__(self, files: FileService, publish=None):
        self.files = files
        self.publish = publish or (lambda *_a: None)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self.clipboard = {"op": None, "paths": []}

    # --- portapapeles de archivos (compartido entre ventanas) --------------------
    def set_clipboard(self, op, paths) -> dict:
        if op is None:
            self.clipboard = {"op": None, "paths": []}
        else:
            if op not in ("copy", "cut"):
                raise FileError(400, "bad_op", "Operación no válida")
            reals = self._sources(paths)
            self.clipboard = {"op": op, "paths": [self.files.rel(p) for p in reals]}
        data = self.get_clipboard()
        self.publish("files.clipboard", data)
        return data

    def get_clipboard(self) -> dict:
        return {"op": self.clipboard["op"], "paths": list(self.clipboard["paths"]), "count": len(self.clipboard["paths"])}

    # --- trabajos ------------------------------------------------------------------
    def _sources(self, paths) -> list[Path]:
        if not isinstance(paths, list) or not paths or len(paths) > MAX_SOURCES:
            raise FileError(400, "bad_sources", f"Elige entre 1 y {MAX_SOURCES} elementos")
        out, seen = [], set()
        for rel in paths:
            real = self.files.resolve(rel)
            if self.files.is_root(real):
                raise FileError(400, "bad_path", "No se puede copiar ni mover una carpeta raíz entera")
            if str(real) not in seen:
                seen.add(str(real))
                out.append(real)
        return out

    def submit(self, op, paths, dest_rel) -> dict:
        if op not in ("copy", "move"):
            raise FileError(400, "bad_op", "Operación no válida (copy o move)")
        sources = self._sources(paths)
        dest = self.files.resolve(dest_rel)
        if not dest.is_dir():
            raise FileError(400, "not_a_folder", "El destino no es una carpeta")
        if self.files._trash_of_files_dir(dest) is not None:
            raise FileError(400, "into_trash", "Para tirar algo a la papelera usa «Mover a la papelera»")
        for src in sources:
            if src.is_dir() and not src.is_symlink() and FileService._within(src, dest):
                raise FileError(400, "into_itself", f"No se puede {'copiar' if op == 'copy' else 'mover'} "
                                                    f"«{src.name}» dentro de sí misma")
        if op == "move" and all(src.parent == dest for src in sources):
            raise FileError(400, "same_folder", "Ya está en esa carpeta")
        job = Job(op, sources, dest, self.files.rel(dest))
        with self._lock:
            self._jobs[job.id] = job
            finished = [j for j in self._jobs.values() if j.state != "running"]
            for old in sorted(finished, key=lambda j: j.finished or 0)[:-KEEP_FINISHED]:
                self._jobs.pop(old.id, None)
        threading.Thread(target=self._run, args=(job,), name=f"oscard-files-{job.id}", daemon=True).start()
        return job.public()

    def list(self) -> list[dict]:
        with self._lock:
            return [j.public() for j in self._jobs.values()]

    def get(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise FileError(404, "no_job", "Esa operación ya no existe")
        return job

    def cancel(self, job_id: str) -> dict:
        job = self.get(job_id)
        if job.state == "running":
            job.cancel.set()
        return job.public()

    def clear(self) -> dict:
        with self._lock:
            done = [k for k, j in self._jobs.items() if j.state != "running"]
            for k in done:
                del self._jobs[k]
        return {"removed": len(done)}

    def wait(self, job_id: str, timeout: float = 10.0) -> dict:
        """Para las pruebas: espera a que termine un trabajo."""
        job = self.get(job_id)
        end = time.monotonic() + timeout
        while job.state == "running" and time.monotonic() < end:
            time.sleep(0.01)
        return job.public()

    # --- ejecución ---------------------------------------------------------------
    def _emit(self, job: Job, force: bool = False) -> None:
        now = time.monotonic()
        if force or now - getattr(job, "_last", 0) > 0.25:
            job._last = now
            self.publish("files.job", job.public())

    def _scan(self, job: Job) -> None:
        count = 0
        for src in job.sources:
            for item in self._walk(src):
                count += 1
                if count > MAX_SCAN:
                    raise JobFailed("Demasiados elementos para una sola operación")
                if job.cancel.is_set():
                    raise Cancelled()
                job.total_items += 1
                try:
                    st = os.lstat(item)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    job.total_bytes += st.st_size

    @staticmethod
    def _walk(path: Path):
        yield path
        if path.is_dir() and not path.is_symlink():
            stack = [path]
            while stack:
                d = stack.pop()
                try:
                    entries = list(os.scandir(d))
                except OSError:
                    continue
                for e in entries:
                    yield Path(e.path)
                    if e.is_dir(follow_symlinks=False):
                        stack.append(Path(e.path))

    def _run(self, job: Job) -> None:
        self._emit(job, force=True)
        done_names = []
        try:
            self._scan(job)
            self._emit(job, force=True)
            for src in job.sources:
                if job.cancel.is_set():
                    raise Cancelled()
                same_folder = src.parent == job.dest
                name = unique_name(job.dest, src.name, copy=same_folder and job.op == "copy")
                if name != src.name and not same_folder:
                    job.renamed.append([src.name, name])
                target = job.dest / name
                job.current = src.name
                if job.op == "move" and self._same_device(src, job.dest):
                    self._rename(job, src, target)
                else:
                    before = job.skipped
                    self._copy_any(job, src, target)
                    if job.op == "move":
                        if job.skipped > before:
                            job.kept.append(src.name)
                        else:
                            self._verify_tree(src, target)
                            remove_tree(src)
                self._after_move_out_of_trash(job, src)
                if job.op == "move":
                    job.touched.add(self._rel_or_none(src.parent))
                done_names.append(name)
            job.state = "done"
            job.message = self._summary(job, done_names)
        except Cancelled:
            job.state = "cancelled"
            job.message = (f"Cancelado. {'Se copiaron' if job.op == 'copy' else 'Se movieron'} "
                           f"{len(done_names)} de {len(job.sources)} elementos.")
        except JobFailed as exc:
            job.state, job.error = "error", str(exc)
        except FileError as exc:
            job.state, job.error = "error", exc.message
        except OSError as exc:
            job.state, job.error = "error", _friendly(exc, job.current or "?")
        except Exception as exc:  # pragma: no cover - defensa: nunca dejar un trabajo «en curso»
            job.state, job.error = "error", f"Error inesperado: {exc}"
        finally:
            job.finished = time.time()
            job.current = ""
            job.touched.add(job.dest_rel)
            self._emit(job, force=True)
            self.publish("files.changed", {"dirs": sorted(d for d in job.touched if d)})

    def _rel_or_none(self, path: Path):
        try:
            return self.files.rel(path)
        except FileError:
            return None

    @staticmethod
    def _same_device(src: Path, dest: Path) -> bool:
        try:
            return os.lstat(src).st_dev == os.stat(dest).st_dev
        except OSError:
            return False

    def _rename(self, job: Job, src: Path, target: Path) -> None:
        if os.path.lexists(target):   # unique_name lo evita; por si alguien lo creó justo ahora
            raise JobFailed(f"Ya existe «{target.name}» en el destino")
        os.rename(src, target)
        if not os.path.lexists(target) or os.path.lexists(src):
            raise JobFailed(f"No se pudo comprobar que «{src.name}» se movió")
        moved = sum(1 for _ in self._walk(target))
        job.done_items += moved
        try:
            job.done_bytes += sum(os.lstat(p).st_size for p in self._walk(target) if p.is_file() and not p.is_symlink())
        except OSError:
            pass
        self._emit(job)

    def _copy_any(self, job: Job, src: Path, target: Path) -> None:
        if job.cancel.is_set():
            raise Cancelled()
        st = os.lstat(src)
        job.current = src.name
        if stat.S_ISLNK(st.st_mode):
            try:
                os.symlink(os.readlink(src), target)
            except (OSError, NotImplementedError):
                job.skipped += 1   # p. ej. memorias FAT, que no admiten enlaces
            job.done_items += 1
        elif stat.S_ISDIR(st.st_mode):
            os.mkdir(target)
            job.done_items += 1
            for entry in sorted(os.scandir(src), key=lambda e: e.name):
                self._copy_any(job, Path(entry.path), target / entry.name)
            try:
                shutil.copystat(src, target, follow_symlinks=False)
            except OSError:
                pass
        elif stat.S_ISREG(st.st_mode):
            self._copy_file(job, src, target, st.st_size)
            job.done_items += 1
        else:
            job.skipped += 1   # tuberías, sockets o dispositivos: no se copian
            job.done_items += 1
        self._emit(job)

    def _copy_file(self, job: Job, src: Path, target: Path, size: int) -> None:
        written = 0
        try:
            with open(src, "rb") as fi, open(target, "xb") as fo:
                while True:
                    if job.cancel.is_set():
                        raise Cancelled()
                    chunk = fi.read(CHUNK)
                    if not chunk:
                        break
                    fo.write(chunk)
                    written += len(chunk)
                    job.done_bytes += len(chunk)
                    self._emit(job)
                fo.flush()
                os.fsync(fo.fileno())
        except BaseException:
            try:
                os.unlink(target)
            except OSError:
                pass
            raise
        try:
            shutil.copystat(src, target, follow_symlinks=False)
        except OSError:
            pass
        if os.stat(target).st_size != written or written != size:
            os.unlink(target)
            raise JobFailed(f"La copia de «{src.name}» no coincide con el original (¿cambió mientras se copiaba?)")

    def _verify_tree(self, src: Path, target: Path) -> None:
        """Antes de borrar el original al mover entre unidades: todo está en el destino."""
        for item in self._walk(src):
            rel = item.relative_to(src)
            copy = target / rel if str(rel) != "." else target
            if not os.path.lexists(copy):
                raise JobFailed(f"Falta «{rel}» en el destino: no se borra el original")
            if item.is_file() and not item.is_symlink() and os.stat(copy).st_size != os.stat(item).st_size:
                raise JobFailed(f"«{rel}» no coincide en el destino: no se borra el original")

    def _after_move_out_of_trash(self, job: Job, src: Path) -> None:
        """Si se sacó algo de la papelera arrastrándolo, su ficha .trashinfo sobra."""
        if job.op != "move":
            return
        found = self.files._trash_of_files_dir(src.parent)
        if found is not None:
            (found[0] / "info" / (src.name + ".trashinfo")).unlink(missing_ok=True)

    @staticmethod
    def _summary(job: Job, names: list[str]) -> str:
        verb = "Copiado" if job.op == "copy" else "Movido"
        what = f"«{names[0]}»" if len(names) == 1 else f"{len(names)} elementos"
        if len(names) != 1:
            verb += "s"
        text = f"{verb} {what} a «{job.dest.name or job.dest}»."
        if job.renamed:
            text += f" {len(job.renamed)} con otro nombre porque ya existía uno igual."
        if job.skipped:
            text += f" Se omitieron {job.skipped} elementos especiales (enlaces o dispositivos) que el destino no admite."
        if job.kept:
            text += " Por eso no se borró el original de: " + ", ".join(f"«{n}»" for n in job.kept[:5]) + "."
        return text
