"""Genera los iconos y las capturas ilustrativas del catálogo de DEMOSTRACIÓN.

Uso: python3 tools/gen_demo_assets.py
Lee oscard/data/demo-catalog.json y escribe SVG en shell/assets/demo/.
Las capturas llevan una marca visible: «Captura ilustrativa · catálogo de demostración».
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "oscard" / "data" / "demo-catalog.json"
OUT = ROOT / "shell" / "assets" / "demo"

GLYPHS = {
    "brush": '<path d="M38 14l12 12-17 17-9 2 2-9Z" fill="#fff"/><path d="M20 44c-3 0-6 2-6 6h8c2 0 3-2 3-3" fill="#fff" fill-opacity=".85"/>',
    "note": '<rect x="18" y="14" width="28" height="36" rx="5" fill="#fff"/><path d="M24 24h16M24 31h16M24 38h10" stroke="#ff9a6a" stroke-width="3" stroke-linecap="round"/>',
    "music": '<path d="M26 42V20l18-4v22" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="21.5" cy="42" r="5.5" fill="#fff"/><circle cx="39.5" cy="38" r="5.5" fill="#fff"/>',
    "planet": '<circle cx="32" cy="32" r="12" fill="#fff"/><ellipse cx="32" cy="32" rx="22" ry="7" fill="none" stroke="#fff" stroke-width="3" transform="rotate(-20 32 32)"/>',
    "code": '<path d="M24 22l-10 10 10 10M40 22l10 10-10 10M35 18l-6 28" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>',
    "mail": '<rect x="13" y="19" width="38" height="27" rx="5" fill="#fff"/><path d="M15 22l17 13 17-13" fill="none" stroke="#5b6cff" stroke-width="3" stroke-linejoin="round"/>',
    "game": '<rect x="12" y="22" width="40" height="22" rx="11" fill="#fff"/><path d="M22 29v8M18 33h8" stroke="#f2609e" stroke-width="3" stroke-linecap="round"/><circle cx="41" cy="30" r="2.6" fill="#f5a524"/><circle cx="45" cy="36" r="2.6" fill="#f5a524"/>',
    "chess": '<path d="M24 48h18l-2-6c4-3 5-9 1-15l2-5-6 1c-5-4-11-1-12 5l5 3-3 6c2 3 2 6-1 11Z" fill="#fff"/>',
    "pulse": '<path d="M12 33h9l5-11 7 20 5-12 4 3h10" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>',
    "cards": '<rect x="16" y="20" width="26" height="30" rx="5" fill="#fff" fill-opacity=".55" transform="rotate(-10 29 35)"/><rect x="22" y="15" width="26" height="30" rx="5" fill="#fff"/>',
    "grid": '<rect x="15" y="16" width="34" height="32" rx="5" fill="#fff"/><path d="M15 27h34M15 37h34M27 16v32M38 16v32" stroke="#2fbf9b" stroke-width="2.4"/>',
    "steps": '<ellipse cx="25" cy="25" rx="6" ry="9" fill="#fff"/><ellipse cx="39" cy="39" rx="6" ry="9" fill="#fff"/><circle cx="25" cy="37" r="3.5" fill="#fff"/><circle cx="39" cy="51" r="3.5" fill="#fff" fill-opacity="0"/>',
    "warning": '<path d="M32 14l20 34H12Z" fill="#fff"/><path d="M32 27v10M32 42v.5" stroke="#d6455c" stroke-width="4" stroke-linecap="round"/>',
    "box": '<path d="M32 13l19 9v21l-19 9-19-9V22Z" fill="#fff"/><path d="M13 22l19 9 19-9M32 31v21" fill="none" stroke="#a06cff" stroke-width="2.6" stroke-linejoin="round"/>',
}


def icon_svg(app: dict) -> str:
    c1, c2 = app["colors"]
    glyph = GLYPHS.get(app.get("glyph"), GLYPHS["box"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs><linearGradient id="g" x1="0" y1="64" x2="64" y2="0" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient>
  <linearGradient id="h" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".25"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>
  <rect x="2" y="2" width="60" height="60" rx="16" fill="url(#g)"/><rect x="2" y="2" width="60" height="60" rx="16" fill="url(#h)"/>
  {glyph}
</svg>
"""


def shot_svg(app: dict, n: int) -> str:
    rnd = random.Random(f"{app['id']}-{n}")
    c1, c2 = app["colors"]
    w, h = 1248, 702
    dark = n % 2 == 1
    bg, panel, text, muted = ("#11152a", "#1a1f38", "#eef0f8", "#8a91b4") if dark else ("#f4f5fa", "#ffffff", "#1b1f33", "#8088a6")
    parts = [f'<rect width="{w}" height="{h}" fill="{bg}"/>']
    # barra de título y barra lateral de la «app»
    parts.append(f'<rect x="0" y="0" width="{w}" height="64" fill="{panel}"/>')
    parts.append(f'<circle cx="40" cy="32" r="14" fill="{c1}"/><text x="66" y="40" font-family="sans-serif" font-size="22" font-weight="700" fill="{text}">{escape(app["name"])}</text>')
    parts.append(f'<rect x="0" y="64" width="250" height="{h - 64}" fill="{panel}" opacity=".7"/>')
    for i in range(6):
        y = 100 + i * 52
        parts.append(f'<rect x="24" y="{y}" width="{rnd.randint(120, 190)}" height="22" rx="8" fill="{c1 if i == 0 else muted}" opacity="{1 if i == 0 else .35}"/>')
    layout = app.get("layout", "list")
    x0, y0 = 282, 96
    if layout in ("canvas", "sky", "game"):
        grad = f'<defs><linearGradient id="a" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient></defs>'
        parts.insert(0, grad)
        parts.append(f'<rect x="{x0}" y="{y0}" width="{w - x0 - 32}" height="{h - y0 - 32}" rx="18" fill="url(#a)" opacity=".9"/>')
        for _ in range(26 if layout == "sky" else 8):
            r = rnd.randint(3, 9) if layout == "sky" else rnd.randint(30, 90)
            parts.append(f'<circle cx="{rnd.randint(x0 + 40, w - 70)}" cy="{rnd.randint(y0 + 40, h - 70)}" r="{r}" fill="#fff" opacity="{rnd.uniform(.25, .8):.2f}"/>')
    elif layout in ("player", "monitor"):
        for i in range(3):
            y = y0 + i * 190
            parts.append(f'<rect x="{x0}" y="{y}" width="{w - x0 - 32}" height="170" rx="18" fill="{panel}"/>')
            pts = " ".join(f"{x0 + 30 + k * 30},{y + 120 - rnd.randint(10, 90)}" for k in range(30))
            parts.append(f'<polyline points="{pts}" fill="none" stroke="{c1 if i % 2 == 0 else c2}" stroke-width="5" stroke-linejoin="round"/>')
    elif layout == "editor":
        parts.append(f'<rect x="{x0}" y="{y0}" width="{w - x0 - 32}" height="{h - y0 - 32}" rx="18" fill="{panel}"/>')
        for i in range(14):
            y = y0 + 34 + i * 38
            indent = rnd.choice([0, 0, 40, 80])
            parts.append(f'<rect x="{x0 + 30 + indent}" y="{y}" width="{rnd.randint(140, 520)}" height="16" rx="6" fill="{rnd.choice([c1, c2, muted])}" opacity=".8"/>')
    else:  # list, mail, cards
        for i in range(6):
            y = y0 + i * 96
            parts.append(f'<rect x="{x0}" y="{y}" width="{w - x0 - 32}" height="80" rx="16" fill="{panel}"/>')
            parts.append(f'<circle cx="{x0 + 42}" cy="{y + 40}" r="20" fill="{c1 if i % 2 else c2}"/>')
            parts.append(f'<rect x="{x0 + 80}" y="{y + 22}" width="{rnd.randint(220, 480)}" height="14" rx="6" fill="{text}" opacity=".8"/>')
            parts.append(f'<rect x="{x0 + 80}" y="{y + 46}" width="{rnd.randint(160, 380)}" height="12" rx="6" fill="{muted}" opacity=".6"/>')
    # marca de agua obligatoria
    parts.append(f'<rect x="{w - 486}" y="{h - 58}" width="462" height="40" rx="20" fill="#000" opacity=".55"/>')
    parts.append(f'<text x="{w - 255}" y="{h - 32}" text-anchor="middle" font-family="sans-serif" font-size="18" font-weight="600" fill="#ffd27a">Captura ilustrativa · catálogo de demostración</text>')
    body = "\n  ".join(parts)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n  {body}\n</svg>\n'


def main() -> None:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    (OUT / "icons").mkdir(parents=True, exist_ok=True)
    (OUT / "shots").mkdir(parents=True, exist_ok=True)
    count = 0
    for app in catalog["apps"]:
        slug = app["id"].rsplit(".", 1)[-1].lower()
        (OUT / "icons" / f"{slug}.svg").write_text(icon_svg(app), encoding="utf-8")
        for n in range(1, app.get("screens", 0) + 1):
            (OUT / "shots" / f"{slug}-{n}.svg").write_text(shot_svg(app, n), encoding="utf-8")
            count += 1
    print(f"{len(catalog['apps'])} iconos y {count} capturas en {OUT}")


if __name__ == "__main__":
    main()
