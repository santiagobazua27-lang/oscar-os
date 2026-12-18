"""Catálogo de Flathub a través de su API pública v2 (https://flathub.org/api/v2).

Solo lectura: búsqueda, colecciones, categorías y fichas de apps con
capturas. Las respuestas se normalizan a un formato propio de Oscar y las
descripciones HTML se convierten en bloques de texto (el shell nunca
inserta HTML remoto).
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

from .. import net
from .ops import OpError
from .validate import CATEGORIES

API = "https://flathub.org/api/v2"
USER_AGENT = "OscarOS-Store/0.1 (+https://flathub.org)"


class CatalogError(OpError):
    pass


# --- HTML de AppStream -> bloques de texto -------------------------------------
class _BlockParser(HTMLParser):
    """Convierte el subconjunto HTML de AppStream (p, ul, ol, li, em, code) en bloques."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self._text: list[str] = []
        self._list: dict | None = None
        self._in_li = False

    def _flush_paragraph(self):
        text = " ".join("".join(self._text).split())
        self._text = []
        if text:
            self.blocks.append({"type": "p", "text": text})

    def handle_starttag(self, tag, attrs):
        if tag in ("ul", "ol"):
            self._flush_paragraph()
            self._list = {"type": tag, "items": []}
        elif tag == "li":
            self._text = []
            self._in_li = True
        elif tag == "p" and not self._in_li:
            self._flush_paragraph()
        elif tag == "br":
            self._text.append(" ")

    def handle_endtag(self, tag):
        if tag == "li":
            text = " ".join("".join(self._text).split())
            self._text = []
            self._in_li = False
            if text:
                if self._list is None:
                    self._list = {"type": "ul", "items": []}
                self._list["items"].append(text)
        elif tag in ("ul", "ol"):
            if self._list and self._list["items"]:
                self.blocks.append(self._list)
            self._list = None
        elif tag == "p" and not self._in_li:
            self._flush_paragraph()

    def handle_data(self, data):
        self._text.append(data)

    def close(self):
        super().close()
        if self._list and self._list["items"]:
            self.blocks.append(self._list)
            self._list = None
        self._flush_paragraph()


def html_to_blocks(html: str | None, limit: int = 40) -> list[dict]:
    if not html or not isinstance(html, str):
        return []
    parser = _BlockParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return [{"type": "p", "text": " ".join(html.split())[:2000]}]
    return parser.blocks[:limit]


# --- permisos ------------------------------------------------------------------
def summarize_permissions(perms: dict | None) -> list[dict]:
    """Traduce los permisos de Flatpak a frases con un nivel de riesgo."""
    if not isinstance(perms, dict):
        return []
    out: list[dict] = []

    def add(level, text):
        if not any(p["text"] == text for p in out):
            out.append({"level": level, "text": text})

    shared = perms.get("shared") or []
    sockets = perms.get("sockets") or []
    devices = perms.get("devices") or []
    filesystems = perms.get("filesystems") or []
    talk = (perms.get("session-bus") or {}).get("talk") or []
    if "network" in shared:
        add("low", "Acceso a la red")
    other_paths = []
    for fs in filesystems:
        base = fs.split(":")[0]
        read_only = fs.endswith(":ro")
        if base in ("host", "host-os", "host-etc", "/"):
            add("high", "Acceso a todos tus archivos y a archivos del sistema")
        elif base in ("home", "~"):
            add("high", "Acceso a tu carpeta personal" + (" (solo lectura)" if read_only else ""))
        elif base.startswith("xdg-download"):
            add("medium", "Acceso a la carpeta Descargas")
        elif base.startswith(("xdg-documents", "xdg-pictures", "xdg-music", "xdg-videos", "xdg-desktop")):
            add("medium", "Acceso a carpetas personales concretas")
        elif base.startswith(("xdg-config", "xdg-cache", "xdg-data", "xdg-run", "/run/", "/tmp")) or base in ("/run",):
            continue  # rutas técnicas habituales (sockets, cachés, configuración propia)
        elif base.startswith("~/"):
            other_paths.append(base)
        else:
            other_paths.append(base)
    if other_paths:
        shown = ", ".join(other_paths[:3]) + ("…" if len(other_paths) > 3 else "")
        add("medium", f"Acceso a otras rutas: {shown}")
    if "all" in devices:
        add("medium", "Acceso a todos los dispositivos (cámaras, USB…)")
    if "kvm" in devices:
        add("medium", "Acceso a virtualización (KVM)")
    if "x11" in sockets:
        add("medium", "Usa X11 (menos aislamiento entre ventanas)")
    if "pulseaudio" in sockets:
        add("low", "Reproducción y grabación de audio")
    if "cups" in sockets:
        add("low", "Impresión")
    if "ssh-auth" in sockets:
        add("medium", "Acceso a tus claves SSH")
    if any(t.startswith("org.freedesktop.Flatpak") for t in talk):
        add("high", "Puede ejecutar órdenes fuera del aislamiento")
    if "org.freedesktop.secrets" in talk:
        add("medium", "Acceso al llavero de contraseñas")
    if not out:
        add("low", "Sin permisos especiales destacados")
    order = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda p: order[p["level"]])
    return out


def _pick_image(sizes, target_width: int):
    """Elige la imagen más pequeña con ancho >= objetivo (o la mayor disponible)."""
    items = []
    if isinstance(sizes, list):
        for s in sizes:
            try:
                items.append((int(s.get("width")), s.get("src")))
            except (TypeError, ValueError, AttributeError):
                continue
    elif isinstance(sizes, dict):  # formato antiguo: {"624x351": url}
        for key, url in sizes.items():
            try:
                items.append((int(str(key).split("x")[0]), url))
            except ValueError:
                continue
    items = [(w, u) for w, u in items if isinstance(u, str) and u.startswith("https://")]
    if not items:
        return None
    items.sort()
    for w, u in items:
        if w >= target_width:
            return u
    return items[-1][1]


def normalize_hit(h: dict) -> dict:
    cats = h.get("main_categories") or []
    if isinstance(cats, str):
        cats = [cats]
    return {
        "id": h.get("app_id") or h.get("id"),
        "name": h.get("name") or h.get("app_id"),
        "summary": h.get("summary") or "",
        "icon": h.get("icon"),
        "developer": h.get("developer_name") or "",
        "categories": [str(c).lower() for c in cats],
        "verified": bool(h.get("verification_verified")),
        "installs": h.get("installs_last_month"),
        "license": h.get("project_license") or "",
        "free": h.get("is_free_license"),
        "arches": h.get("arches") or [],
    }


def normalize_details(d: dict, summary: dict | None) -> dict:
    summary = summary or {}
    meta = summary.get("metadata") or {}
    shots = []
    for s in d.get("screenshots") or []:
        if not isinstance(s, dict):
            continue
        sizes = s.get("sizes")
        thumb, full = _pick_image(sizes, 600), _pick_image(sizes, 1200)
        if thumb or full:
            shots.append({"thumb": thumb or full, "full": full or thumb, "caption": s.get("caption") or ""})
    releases = []
    for r in (d.get("releases") or [])[:5]:
        if not isinstance(r, dict):
            continue
        try:
            ts = int(r.get("timestamp")) if r.get("timestamp") else None
        except (TypeError, ValueError):
            ts = None
        releases.append({"version": r.get("version"), "date": ts, "notes": html_to_blocks(r.get("description"), 12)})
    urls = {k: v for k, v in (d.get("urls") or {}).items() if isinstance(v, str) and v.startswith(("https://", "http://"))}
    icon = d.get("icon")
    if not icon:
        for i in d.get("icons") or []:
            if isinstance(i, dict) and str(i.get("url", "")).startswith("https://"):
                icon = i["url"]
                break
    cats = []
    for c in d.get("categories") or []:
        c = str(c).lower()
        if c in CATEGORIES and c not in cats:
            cats.append(c)
    branding = {}
    for b in d.get("branding") or []:
        if isinstance(b, dict) and b.get("type") == "primary" and isinstance(b.get("value"), str):
            branding[b.get("scheme_preference") or "light"] = b["value"]
    developer = d.get("developer_name")
    if not developer and isinstance(d.get("developer"), dict):
        developer = d["developer"].get("name")
    return {
        "id": d.get("id"),
        "name": d.get("name") or d.get("id"),
        "summary": d.get("summary") or "",
        "icon": icon,
        "developer": developer or "",
        "license": d.get("project_license") or "",
        "free": d.get("is_free_license"),
        "categories": cats,
        "keywords": [k for k in (d.get("keywords") or []) if isinstance(k, str)][:20],
        "description": html_to_blocks(d.get("description")),
        "screenshots": shots[:10],
        "releases": releases,
        "version": releases[0]["version"] if releases else None,
        "urls": urls,
        "branding": branding,
        "download_size": summary.get("download_size"),
        "installed_size": summary.get("installed_size"),
        "arches": summary.get("arches") or [],
        "runtime": meta.get("runtime"),
        "permissions": summarize_permissions(meta.get("permissions")),
        "eol": bool(d.get("is_eol")),
        "type": d.get("type"),
    }


class FlathubCatalog:
    source = "flathub"

    def __init__(self, locale: str = "es", timeout: float = 15.0, opener=None):
        self.locale = locale
        self.timeout = timeout
        self._open = opener or net.urlopen
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()
        self.last_error: str | None = None
        self.last_ok: float | None = None

    # --- HTTP ----------------------------------------------------------------
    def _request(self, path: str, params: dict | None = None, body: dict | None = None, ttl: float = 600):
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
        url = f"{API}{path}" + (f"?{query}" if query else "")
        key = url + ("|" + json.dumps(body, sort_keys=True) if body is not None else "")
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                              **({"Content-Type": "application/json"} if body is not None else {})})
        try:
            with self._open(req, timeout=self.timeout) as res:
                payload = json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise CatalogError("not_found", "Flathub no tiene ninguna app con ese identificador")
            self.last_error = f"HTTP {exc.code}"
            raise CatalogError("flathub_http", f"Flathub respondió con un error ({exc.code})")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self.last_error = str(getattr(exc, "reason", exc))
            raise CatalogError("offline", "No se pudo conectar con Flathub. Comprueba la conexión a internet.",
                               self.last_error)
        except ValueError:
            self.last_error = "respuesta no válida"
            raise CatalogError("flathub_bad_response", "Flathub devolvió una respuesta no válida")
        self.last_error = None
        self.last_ok = time.time()
        with self._lock:
            self._cache[key] = (now + ttl, payload)
            if len(self._cache) > 400:
                for k in sorted(self._cache, key=lambda k: self._cache[k][0])[:100]:
                    self._cache.pop(k, None)
        return payload

    @staticmethod
    def _page(payload: dict) -> dict:
        hits = [normalize_hit(h) for h in (payload.get("hits") or []) if isinstance(h, dict)]
        return {"apps": [h for h in hits if h["id"]], "page": payload.get("page") or 1,
                "pages": payload.get("totalPages") or 1, "total": payload.get("totalHits") or len(hits)}

    # --- consultas -------------------------------------------------------------
    def collection(self, name: str, page: int = 1, per_page: int = 12) -> dict:
        if name not in ("popular", "trending", "recently-updated", "recently-added", "verified"):
            raise CatalogError("bad_collection", "Colección desconocida")
        payload = self._request(f"/collection/{name}", {"page": page, "per_page": per_page, "locale": self.locale}, ttl=900)
        return self._page(payload)

    def home(self) -> dict:
        names = [("popular", "Populares este mes"), ("trending", "En tendencia"), ("recently-updated", "Actualizadas recientemente")]
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [(key, title, pool.submit(self.collection, key, 1, 12)) for key, title in names]
            sections = []
            errors = []
            for key, title, fut in futures:
                try:
                    sections.append({"id": key, "title": title, "apps": fut.result()["apps"]})
                except OpError as exc:
                    errors.append(exc)
        if not sections and errors:
            raise errors[0]
        return {"sections": sections}

    def category(self, cat: str, page: int = 1, per_page: int = 24) -> dict:
        payload = self._request(f"/collection/category/{cat}",
                                {"page": page, "per_page": per_page, "locale": self.locale}, ttl=900)
        return self._page(payload)

    def search(self, query: str, page: int = 1, per_page: int = 24, category: str | None = None) -> dict:
        body = {"query": query, "hits_per_page": per_page, "page": page}
        if category:
            names = {"audiovideo": "AudioVideo", "development": "Development", "education": "Education",
                     "game": "Game", "graphics": "Graphics", "healthfitness": "HealthFitness",
                     "network": "Network", "office": "Office", "science": "Science", "system": "System",
                     "utility": "Utility"}
            body["filters"] = [{"filterType": "main_categories", "value": names[category]}]
        payload = self._request("/search", {"locale": self.locale}, body=body, ttl=300)
        return self._page(payload)

    def details(self, app_id: str) -> dict:
        appstream = self._request(f"/appstream/{urllib.parse.quote(app_id)}", {"locale": self.locale}, ttl=1800)
        if not isinstance(appstream, dict) or not appstream.get("id"):
            raise CatalogError("not_found", "Flathub no tiene ninguna app con ese identificador")
        try:
            summary = self._request(f"/summary/{urllib.parse.quote(app_id)}", ttl=1800)
        except OpError:
            summary = None  # los tamaños son opcionales
        return normalize_details(appstream, summary if isinstance(summary, dict) else None)
