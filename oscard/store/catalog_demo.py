"""Catálogo de DEMOSTRACIÓN: apps ficticias empaquetadas con Oscar OS.

Se usa cuando Flatpak no está disponible (o con ``--store demo``) para
probar la interfaz de la tienda. Todo lo que devuelve lleva ``demo: true``.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from .catalog_flathub import CatalogError

DATA = Path(__file__).resolve().parent.parent / "data" / "demo-catalog.json"


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


class DemoCatalog:
    source = "demo"

    def __init__(self, path: Path = DATA):
        raw = json.loads(path.read_text(encoding="utf-8"))
        self._apps = {a["id"]: a for a in raw["apps"]}
        self._sections = raw.get("sections", [])

    def ids(self):
        return list(self._apps)

    def raw(self, app_id: str) -> dict | None:
        return self._apps.get(app_id)

    def _card(self, a: dict) -> dict:
        slug = a["id"].rsplit(".", 1)[-1].lower()
        return {
            "id": a["id"], "name": a["name"], "summary": a["summary"],
            "icon": f"/assets/demo/icons/{slug}.svg", "developer": a["developer"],
            "categories": list(a["categories"]), "verified": False, "installs": None,
            "license": a["license"], "free": a["free"], "arches": ["x86_64", "aarch64"], "demo": True,
        }

    def home(self) -> dict:
        sections = []
        for s in self._sections:
            apps = [self._card(self._apps[i]) for i in s["apps"] if i in self._apps]
            sections.append({"id": s["id"], "title": s["title"], "apps": apps})
        return {"sections": sections}

    def category(self, cat: str, page: int = 1, per_page: int = 24) -> dict:
        apps = [self._card(a) for a in self._apps.values() if cat in a["categories"]]
        return self._paginate(apps, page, per_page)

    def search(self, query: str, page: int = 1, per_page: int = 24, category: str | None = None) -> dict:
        q = _norm(query)
        scored = []
        for a in self._apps.values():
            if category and category not in a["categories"]:
                continue
            name, summary = _norm(a["name"]), _norm(a["summary"])
            if q in name:
                score = 3 + (1 if name.startswith(q) else 0)
            elif q in summary or q in _norm(a["id"]) or q in _norm(a["developer"]):
                score = 1
            else:
                continue
            scored.append((-score, a["name"], a))
        scored.sort(key=lambda t: (t[0], t[1]))
        return self._paginate([self._card(t[2]) for t in scored], page, per_page)

    @staticmethod
    def _paginate(apps, page, per_page):
        pages = max(1, -(-len(apps) // per_page))
        start = (page - 1) * per_page
        return {"apps": apps[start:start + per_page], "page": page, "pages": pages, "total": len(apps)}

    def details(self, app_id: str) -> dict:
        a = self._apps.get(app_id)
        if not a:
            raise CatalogError("not_found", "Esa app no está en el catálogo de demostración")
        slug = a["id"].rsplit(".", 1)[-1].lower()
        shots = [{"thumb": f"/assets/demo/shots/{slug}-{n}.svg", "full": f"/assets/demo/shots/{slug}-{n}.svg",
                  "caption": "Captura ilustrativa generada para la demo"} for n in range(1, a.get("screens", 0) + 1)]
        card = self._card(a)
        card.update({
            "description": a.get("description", []),
            "screenshots": shots,
            "releases": a.get("releases", []),
            "version": a.get("version"),
            "urls": {},
            "branding": {"dark": a["colors"][0], "light": a["colors"][0]},
            "download_size": a.get("download_size"),
            "installed_size": a.get("installed_size"),
            "runtime": "org.oscaros.DemoPlatform/x86_64/1 (ficticio)",
            "permissions": a.get("permissions", []),
            "eol": False,
            "keywords": [],
        })
        return card
