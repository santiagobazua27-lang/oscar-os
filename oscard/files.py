"""Servicio de archivos: navegación segura dentro de la carpeta personal y de las unidades.

Las rutas que llegan del shell son relativas a una raíz:

* ``/Documentos/x.txt``: dentro de la carpeta personal (``/`` es la carpeta personal);
* ``drive:sdb1/Fotos``: dentro de una unidad extraíble montada (memoria USB, disco externo).

Se normalizan, se resuelven los enlaces simbólicos y se rechaza cualquier ruta que acabe
fuera de su raíz. La papelera sigue la especificación de freedesktop.org: la de la carpeta
personal en ``$XDG_DATA_HOME/Trash`` y la de cada unidad en ``.Trash-UID`` (en su raíz).
"""

from __future__ import annotations

import datetime as _dt
import mimetypes
import os
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

MAX_LIST = 5000
MAX_TEXT_PREVIEW = 512 * 1024
MAX_IMAGE_PREVIEW = 25 * 1024 * 1024

IMAGE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".svg": "image/svg+xml", ".bmp": "image/bmp", ".avif": "image/avif",
}
KINDS = [
    ("image", set(IMAGE_TYPES) | {".tif", ".tiff", ".heic", ".xcf", ".kra"}),
    ("audio", {".mp3", ".ogg", ".oga", ".flac", ".wav", ".m4a", ".opus", ".aac"}),
    ("video", {".mp4", ".mkv", ".webm", ".avi", ".mov", ".ogv"}),
    ("archive", {".zip", ".tar", ".gz", ".xz", ".bz2", ".zst", ".7z", ".rar", ".tgz", ".flatpakref", ".flatpak"}),
    ("pdf", {".pdf"}),
    ("document", {".odt", ".ods", ".odp", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf", ".epub"}),
    ("code", {".py", ".js", ".mjs", ".ts", ".c", ".h", ".cpp", ".rs", ".go", ".java", ".sh", ".json",
              ".toml", ".yaml", ".yml", ".css", ".html", ".xml", ".desktop", ".ini", ".conf"}),
    ("text", {".txt", ".md", ".log", ".csv", ".rst"}),
]

_BAD_NAME = re.compile(r"[\x00-\x1f/\\]")
DRIVE_RE = re.compile(r"^drive:([A-Za-z0-9_-]{1,64})(?:/(.*))?$", re.S)


class FileError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def kind_for(name: str, is_dir: bool) -> str:
    if is_dir:
        return "folder"
    ext = os.path.splitext(name)[1].lower()
    for kind, exts in KINDS:
        if ext in exts:
            return kind
    return "file"


def validate_name(name) -> str:
    if not isinstance(name, str):
        raise FileError(400, "bad_name", "El nombre no es válido")
    name = name.strip()
    if not name or name in (".", "..") or len(name.encode("utf-8")) > 255 or _BAD_NAME.search(name):
        raise FileError(400, "bad_name", "El nombre no es válido (sin «/», sin caracteres de control, máx. 255 bytes)")
    if sys.platform == "win32" and re.search(r'[<>:"|?*]', name):
        raise FileError(400, "bad_name", "El nombre contiene caracteres no permitidos en este sistema")
    return name


class FileService:
    def __init__(self, root: Path, data_home: Path | None = None, drive_roots=None):
        self.root = Path(os.path.realpath(root))
        self.data_home = data_home  # para la papelera (XDG_DATA_HOME)
        # id -> (etiqueta, punto de montaje) de las unidades montadas (las da el servicio de unidades)
        self.drive_roots = drive_roots or (lambda: {})

    # --- rutas ---------------------------------------------------------------
    @staticmethod
    def _within(base: Path, real: Path) -> bool:
        try:
            return os.path.commonpath([str(base), str(real)]) == str(base)
        except ValueError:  # otra unidad en Windows
            return False

    def _inside(self, real: Path) -> bool:
        return self._within(self.root, real)

    def _drives(self) -> dict:
        try:
            return {k: (label, Path(os.path.realpath(p))) for k, (label, p) in (self.drive_roots() or {}).items()}
        except Exception:
            return {}

    def _split(self, rel):
        """(prefijo, raíz, resto): prefijo «» para la carpeta personal o «drive:ID» para una unidad."""
        if not isinstance(rel, str) or "\x00" in rel or "\\" in rel or len(rel) > 4096:
            raise FileError(400, "bad_path", "Ruta no válida")
        if rel.startswith("drive:"):
            m = DRIVE_RE.match(rel)
            if not m:
                raise FileError(400, "bad_path", "Ruta no válida")
            drives = self._drives()
            if m.group(1) not in drives:
                raise FileError(404, "drive_gone", "Esa unidad no está conectada o no está montada")
            return f"drive:{m.group(1)}", drives[m.group(1)][1], m.group(2) or ""
        return "", self.root, rel

    def root_of(self, real: Path) -> tuple[str, Path] | None:
        """Raíz (prefijo, ruta) que contiene una ruta real; la carpeta personal tiene prioridad."""
        if self._inside(real):
            return "", self.root
        for key, (_label, base) in self._drives().items():
            if self._within(base, real):
                return f"drive:{key}", base
        return None

    def rel(self, path: Path) -> str:
        found = self.root_of(Path(path))
        if found is None:
            raise FileError(403, "outside_home", "La ruta está fuera de las carpetas permitidas")
        prefix, base = found
        r = os.path.relpath(path, base).replace(os.sep, "/")
        if prefix:
            return prefix if r == "." else f"{prefix}/{r}"
        return "/" if r == "." else "/" + r

    def display(self, rel: str) -> str:
        """Ruta para personas: «Carpeta personal › Documentos» u «OSCAR-USB › Fotos»."""
        if rel.startswith("drive:"):
            key, _, rest = rel.partition("/")
            parts = [self._drives().get(key[6:], ("Unidad", None))[0]]
        else:
            rest, parts = rel, ["Carpeta personal"]
        return " › ".join(parts + [p for p in rest.split("/") if p])

    def is_root(self, real: Path) -> bool:
        return real == self.root or any(real == base for _l, base in self._drives().values())

    def resolve(self, rel, must_exist: bool = True) -> Path:
        prefix, base, rest = self._split(rel)
        norm = posixpath.normpath("/" + rest.lstrip("/"))
        if norm.startswith("//"):
            norm = "/" + norm.lstrip("/")
        parts = [p for p in norm.split("/") if p]
        if any(p == ".." for p in parts):
            raise FileError(400, "bad_path", "Ruta fuera de la carpeta personal")
        candidate = base.joinpath(*parts) if parts else base
        real = Path(os.path.realpath(candidate))
        if not self._within(base, real):
            raise FileError(403, "outside_home", "La ruta apunta fuera de la carpeta personal"
                            if not prefix else "La ruta apunta fuera de la unidad")
        if must_exist and not os.path.lexists(real):
            raise FileError(404, "not_found", "No existe ese archivo o carpeta")
        return real

    # --- consultas -----------------------------------------------------------
    def places(self) -> list[dict]:
        names = self._user_dirs()
        places = [{"id": "home", "label": "Carpeta personal", "path": "/", "icon": "home"}]
        for key, icon, fallbacks in (
            ("DESKTOP", "desktop", ("Escritorio", "Desktop")),
            ("DOCUMENTS", "documents", ("Documentos", "Documents")),
            ("DOWNLOAD", "downloads", ("Descargas", "Downloads")),
            ("PICTURES", "pictures", ("Imágenes", "Pictures")),
            ("MUSIC", "music", ("Música", "Music")),
            ("VIDEOS", "videos", ("Vídeos", "Videos")),
        ):
            candidates = [names[key]] if key in names else []
            candidates += [self.root / f for f in fallbacks]
            for c in candidates:
                try:
                    real = Path(os.path.realpath(c))
                except OSError:
                    continue
                if real.is_dir() and real != self.root and self._inside(real):
                    places.append({"id": key.lower(), "label": real.name, "path": self.rel(real), "icon": icon})
                    break
        trash = Path(os.path.realpath(self._trash_dir() / "files"))
        if self._inside(trash) and trash.is_dir():
            places.append({"id": "trash", "label": "Papelera", "path": self.rel(trash), "icon": "trash"})
        return places

    def _user_dirs(self) -> dict:
        """Lee ``~/.config/user-dirs.dirs`` (formato xdg-user-dirs)."""
        out = {}
        cfg = self.root / ".config" / "user-dirs.dirs"
        try:
            text = cfg.read_text(encoding="utf-8")
        except OSError:
            return out
        for line in text.splitlines():
            m = re.match(r'^XDG_([A-Z]+)_DIR="(.*)"$', line.strip())
            if not m:
                continue
            value = m.group(2).replace("$HOME", str(self.root))
            if value.startswith("/") or value.startswith(str(self.root)):
                out[m.group(1)] = Path(value)
        return out

    def list(self, rel: str, show_hidden: bool = False) -> dict:
        path = self.resolve(rel)
        if not path.is_dir():
            raise FileError(400, "not_a_folder", "No es una carpeta")
        entries = []
        try:
            it = os.scandir(path)
        except PermissionError:
            raise FileError(403, "denied", "No tienes permiso para abrir esta carpeta")
        with it:
            for entry in it:
                if len(entries) >= MAX_LIST:
                    break
                hidden = entry.name.startswith(".")
                if hidden and not show_hidden:
                    continue
                try:
                    is_link = entry.is_symlink()
                    is_dir = entry.is_dir()
                    st = entry.stat(follow_symlinks=True) if not is_link or os.path.exists(entry.path) else entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                entries.append({
                    "name": entry.name,
                    "dir": is_dir,
                    "kind": kind_for(entry.name, is_dir),
                    "size": None if is_dir else st.st_size,
                    "mtime": int(st.st_mtime),
                    "hidden": hidden,
                    "link": is_link,
                })
        entries.sort(key=lambda e: (not e["dir"], e["name"].casefold()))
        rel_path = self.rel(path)
        if rel_path.startswith("drive:"):
            key, _, rest = rel_path.partition("/")
            label = self._drives().get(key[6:], ("Unidad", None))[0]
            crumbs, acc = [{"label": label, "path": key}], key
        else:
            crumbs, acc, rest = [{"label": "Inicio", "path": "/"}], "", rel_path
        for part in [p for p in rest.split("/") if p]:
            acc += "/" + part
            crumbs.append({"label": part, "path": acc})
        result = {"path": rel_path, "entries": entries, "breadcrumbs": crumbs, "truncated": len(entries) >= MAX_LIST}
        trash = self._trash_of_files_dir(path)
        if trash is not None:   # dentro de una papelera: de dónde viene cada elemento
            result["trash"] = {e["name"]: self._trash_entry(trash, e["name"]) for e in entries}
            label = "Papelera" if trash[1] is None else f"Papelera de {crumbs[0]['label']}"
            result["breadcrumbs"] = [{"label": label, "path": rel_path}]
            if trash[1] is None:   # la de la carpeta personal enlaza a las de las unidades montadas
                result["other_trashes"] = self._drive_trashes()
        return result

    def _drive_trashes(self) -> list[dict]:
        out = []
        for key, (label, base) in self._drives().items():
            files_dir = base / f".Trash-{self._uid()}" / "files"
            try:
                count = sum(1 for _ in os.scandir(files_dir))
            except OSError:
                continue
            if count:
                out.append({"label": label, "path": f"drive:{key}/.Trash-{self._uid()}/files", "count": count})
        return out

    def read(self, rel: str) -> dict | tuple[Path, str]:
        """Vista previa: texto (dict) o imagen ``(ruta, tipo MIME)``."""
        path = self.resolve(rel)
        if path.is_dir():
            raise FileError(400, "is_folder", "Es una carpeta")
        ext = path.suffix.lower()
        size = path.stat().st_size
        if ext in IMAGE_TYPES:
            if size > MAX_IMAGE_PREVIEW:
                raise FileError(413, "too_large", "La imagen es demasiado grande para previsualizarla")
            return path, IMAGE_TYPES[ext]
        with open(path, "rb") as fh:
            raw = fh.read(MAX_TEXT_PREVIEW + 1)
        if b"\x00" in raw[:4096]:
            raise FileError(415, "binary", "Este archivo no se puede previsualizar")
        truncated = len(raw) > MAX_TEXT_PREVIEW
        raw = raw[:MAX_TEXT_PREVIEW]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", errors="replace")
        guessed = mimetypes.guess_type(path.name)[0] or "text/plain"
        return {"name": path.name, "text": text, "truncated": truncated, "size": size, "mime": guessed}

    # --- cambios ---------------------------------------------------------------
    def mkdir(self, rel_dir: str, name) -> dict:
        parent = self.resolve(rel_dir)
        name = validate_name(name)
        if not parent.is_dir():
            raise FileError(400, "not_a_folder", "La ubicación no es una carpeta")
        target = parent / name
        if os.path.lexists(target):
            raise FileError(409, "exists", "Ya existe un elemento con ese nombre")
        try:
            target.mkdir()
        except PermissionError:
            raise FileError(403, "denied", "No tienes permiso para crear aquí")
        return {"path": self.rel(target)}

    def rename(self, rel: str, new_name) -> dict:
        src = self.resolve(rel)
        if self.is_root(src):
            raise FileError(400, "bad_path", "No se puede renombrar una carpeta raíz")
        new_name = validate_name(new_name)
        dst = src.parent / new_name
        if os.path.lexists(dst):
            raise FileError(409, "exists", "Ya existe un elemento con ese nombre")
        try:
            os.rename(src, dst)
        except PermissionError:
            raise FileError(403, "denied", "No tienes permiso para renombrar este elemento")
        return {"path": self.rel(dst)}

    # --- papelera (especificación freedesktop.org) -------------------------------
    def _uid(self) -> int:
        return os.getuid() if hasattr(os, "getuid") else 1000

    def _trash_dir(self) -> Path:
        base = self.data_home or (self.root / ".local" / "share")
        return Path(base) / "Trash"

    def _trash_for(self, real: Path) -> tuple[Path, Path | None]:
        """(papelera, raíz de la unidad o None) donde va un elemento según dónde está."""
        found = self.root_of(real)
        if found and found[0].startswith("drive:"):
            return found[1] / f".Trash-{self._uid()}", found[1]
        return self._trash_dir(), None

    def trash_dirs(self) -> list[tuple[Path, Path | None]]:
        dirs = [(self._trash_dir(), None)]
        dirs += [(base / f".Trash-{self._uid()}", base) for _l, base in self._drives().values()]
        return dirs

    def _trash_of_files_dir(self, real: Path):
        for trash, topdir in self.trash_dirs():
            if Path(os.path.realpath(trash / "files")) == real:
                return trash, topdir
        return None

    def _trash_item(self, real: Path):
        """Si ``real`` es un elemento (de primer nivel) de una papelera: (papelera, raíz de unidad)."""
        found = self._trash_of_files_dir(Path(os.path.realpath(real.parent)))
        return found

    def _trash_entry(self, trash, name: str) -> dict:
        trash_dir, topdir = trash
        info = {"original": None, "deleted": None}
        try:
            text = (trash_dir / "info" / (name + ".trashinfo")).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return info
        from urllib.parse import unquote
        for line in text.splitlines():
            if line.startswith("Path="):
                raw = unquote(line[5:].strip())
                original = Path(raw) if os.path.isabs(raw) or topdir is None else topdir / raw
                try:
                    info["original"] = self.rel(Path(os.path.realpath(original.parent)) / original.name)
                    parent = info["original"].rsplit("/", 1)[0] if "/" in info["original"] else info["original"]
                    info["where"] = self.display(parent or "/")
                except FileError:
                    info["original"] = None
            elif line.startswith("DeletionDate="):
                info["deleted"] = line[13:].strip()
        return info

    def trash(self, rel: str) -> dict:
        """Mueve a la papelera siguiendo la especificación freedesktop.org."""
        src = self.resolve(rel)
        if self.is_root(src):
            raise FileError(400, "bad_path", "No se puede mover a la papelera una carpeta raíz")
        trash, topdir = self._trash_for(src)
        files_dir, info_dir = trash / "files", trash / "info"
        if self._within(Path(os.path.realpath(files_dir)) if files_dir.exists() else files_dir, src):
            raise FileError(400, "in_trash", "El elemento ya está en la papelera")
        files_dir.mkdir(parents=True, exist_ok=True)
        info_dir.mkdir(parents=True, exist_ok=True)
        if topdir is not None:
            try:
                os.chmod(trash, 0o700)
            except OSError:
                pass
        base = src.name
        stem, ext = os.path.splitext(base)
        candidate, n = base, 1
        while os.path.lexists(files_dir / candidate) or os.path.lexists(info_dir / (candidate + ".trashinfo")):
            n += 1
            candidate = f"{stem}.{n}{ext}"
        from urllib.parse import quote
        original = str(src) if topdir is None else os.path.relpath(src, topdir).replace(os.sep, "/")
        info = ("[Trash Info]\nPath=" + quote(original) + "\nDeletionDate="
                + _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S") + "\n")
        info_path = info_dir / (candidate + ".trashinfo")
        with open(info_path, "x", encoding="utf-8") as fh:
            fh.write(info)
        try:
            shutil.move(str(src), str(files_dir / candidate))
        except OSError:
            info_path.unlink(missing_ok=True)
            raise FileError(500, "trash_failed", "No se pudo mover a la papelera")
        return {"trashed": candidate}

    def _require_trash_item(self, rel: str):
        real = self.resolve(rel)
        found = self._trash_item(real)
        if found is None:
            raise FileError(400, "not_in_trash", "Ese elemento no está en la papelera")
        return real, found

    def restore(self, rel: str) -> dict:
        """Devuelve un elemento de la papelera a su sitio (con otro nombre si allí ya hay uno igual)."""
        real, (trash, topdir) = self._require_trash_item(rel)
        entry = self._trash_entry((trash, topdir), real.name)
        if not entry["original"]:
            raise FileError(409, "no_origin", "No se sabe de dónde venía (falta su ficha .trashinfo)")
        target = self.resolve(entry["original"], must_exist=False)
        parent = target.parent
        if not os.path.isdir(parent):
            try:
                parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                raise FileError(409, "no_parent", "No se pudo recrear la carpeta de origen")
        target = parent / unique_name(parent, target.name)
        try:
            shutil.move(str(real), str(target))
        except OSError:
            raise FileError(500, "restore_failed", "No se pudo restaurar el elemento")
        (trash / "info" / (real.name + ".trashinfo")).unlink(missing_ok=True)
        return {"path": self.rel(target)}

    def delete_forever(self, rel: str) -> dict:
        """Borra para siempre un elemento que ya está en la papelera (solo desde la papelera)."""
        real, (trash, _top) = self._require_trash_item(rel)
        remove_tree(real)
        (trash / "info" / (real.name + ".trashinfo")).unlink(missing_ok=True)
        return {"deleted": real.name}

    def empty_trash(self) -> dict:
        """Vacía la papelera de la carpeta personal y las de las unidades montadas."""
        count = 0
        for trash, _top in self.trash_dirs():
            files_dir = trash / "files"
            if not files_dir.is_dir():
                continue
            for entry in list(os.scandir(files_dir)):
                remove_tree(Path(entry.path))
                (trash / "info" / (entry.name + ".trashinfo")).unlink(missing_ok=True)
                count += 1
            info_dir = trash / "info"
            if info_dir.is_dir():   # fichas huérfanas
                for entry in list(os.scandir(info_dir)):
                    if entry.name.endswith(".trashinfo") and not os.path.lexists(files_dir / entry.name[:-10]):
                        os.unlink(entry.path)
        return {"deleted": count}

    def trash_count(self) -> int:
        total = 0
        for trash, _top in self.trash_dirs():
            try:
                total += sum(1 for _ in os.scandir(trash / "files"))
            except OSError:
                pass
        return total

    def open_default(self, rel: str) -> dict:
        """Abre con la aplicación predeterminada (solo Linux, sin intérprete de órdenes)."""
        path = self.resolve(rel)
        if not sys.platform.startswith("linux"):
            raise FileError(501, "unsupported", "Abrir con aplicaciones externas solo está disponible en Linux")
        try:
            import gi  # type: ignore
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio  # type: ignore
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(str(path)).get_uri(), None)
            return {"ok": True}
        except Exception:
            pass
        opener = shutil.which("xdg-open")
        if not opener:
            raise FileError(501, "unsupported", "No hay ningún lanzador disponible (instala xdg-utils)")
        subprocess.Popen([opener, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True}


def unique_name(folder: Path, name: str, copy: bool = False) -> str:
    """Un nombre libre en ``folder``: «x.txt», «x (2).txt»… o «x (copia).txt» al duplicar."""
    if not os.path.lexists(folder / name):
        return name
    stem, ext = os.path.splitext(name)
    if not stem:  # «.bashrc»
        stem, ext = name, ""
    n = 1
    while True:
        n += 1
        if copy:
            candidate = f"{stem} (copia){ext}" if n == 2 else f"{stem} (copia {n - 1}){ext}"
        else:
            candidate = f"{stem} ({n}){ext}"
        if not os.path.lexists(folder / candidate):
            return candidate


def remove_tree(path: Path) -> None:
    """Borra un archivo, un enlace o una carpeta entera sin seguir enlaces simbólicos."""
    if os.path.islink(path) or not os.path.isdir(path):
        os.unlink(path)
        return

    def retry(func, p, _exc):  # archivos de solo lectura (sobre todo en Windows)
        os.chmod(p, 0o700)
        func(p)
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)


def seed_dev_home(root: Path) -> None:
    """Crea una carpeta personal de ejemplo para el modo desarrollo."""
    root.mkdir(parents=True, exist_ok=True)
    for d in ("Escritorio", "Documentos", "Descargas", "Imágenes", "Música", "Vídeos", "Proyectos"):
        (root / d).mkdir(exist_ok=True)
    samples = {
        "Documentos/Bienvenida.md": (
            "# Bienvenida a Oscar OS\n\n"
            "Esta es una carpeta personal de pruebas creada por `oscard --dev`.\n"
            "Nada de lo que hagas aquí afecta a tu carpeta personal real.\n\n"
            "- Super + Espacio abre la barra de comandos.\n"
            "- Super + 1…4 cambia de espacio de trabajo.\n"
            "- Super + Intro abre una terminal.\n"
        ),
        "Documentos/Ideas.txt": "Ideas para la próxima versión:\n- Integración con Hyprland\n- Instalador gráfico\n",
        "Proyectos/hola.py": "print('Hola desde Oscar OS')\n",
        "Proyectos/notas.json": '{\n  "proyecto": "oscar-os",\n  "estado": "prototipo"\n}\n',
        "Imágenes/Órbita.svg": (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200">'
            '<defs><linearGradient id="g" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#ff7a5c"/>'
            '<stop offset="1" stop-color="#7c6cff"/></linearGradient></defs>'
            '<rect width="320" height="200" fill="#0d1124"/>'
            '<circle cx="160" cy="100" r="58" fill="none" stroke="url(#g)" stroke-width="22"/>'
            '<circle cx="214" cy="46" r="10" fill="#22c3b5"/></svg>'
        ),
        "Escritorio/Léeme.txt": "Archivos del escritorio de pruebas.\n",
    }
    for rel, content in samples.items():
        p = root / rel
        if not p.exists():
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
