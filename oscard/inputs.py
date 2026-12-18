"""Teclado y ratón: distribuciones XKB, cambio de distribución y opciones del panel táctil.

De los ajustes de Oscar (kbLayouts, kbSwitch, pointerSpeed, mouseNatural, touchpad*) salen
las opciones de ``input`` de Hyprland, tanto para la configuración que se genera al iniciar
sesión como para aplicarlas en vivo por IPC. Los valores ya están validados por el esquema
de ajustes (distribuciones con [a-z], opciones de una lista fija).
"""

from __future__ import annotations

SWITCH_OPTIONS = {"alt_shift": "grp:alt_shift_toggle", "ctrl_shift": "grp:ctrl_shift_toggle", "caps": "grp:caps_toggle"}

# Distribuciones más habituales, con nombre en español (código XKB «distribución[:variante]»).
LAYOUTS = [
    ("es", "Español (España)"), ("latam", "Español (Latinoamérica)"), ("es:cat", "Catalán"),
    ("us", "Inglés (EE. UU.)"), ("us:intl", "Inglés (EE. UU., internacional con teclas muertas)"),
    ("gb", "Inglés (Reino Unido)"), ("fr", "Francés"), ("de", "Alemán"), ("it", "Italiano"),
    ("pt", "Portugués (Portugal)"), ("br", "Portugués (Brasil)"), ("ru", "Ruso"), ("ua", "Ucraniano"),
    ("gr", "Griego"), ("ara", "Árabe"), ("il", "Hebreo"), ("tr", "Turco"), ("pl", "Polaco"),
    ("ro", "Rumano"), ("nl", "Neerlandés"), ("se", "Sueco"), ("no", "Noruego"), ("dk", "Danés"),
    ("fi", "Finés"), ("jp", "Japonés"), ("kr", "Coreano"), ("cn", "Chino"), ("in", "Indio (hindi)"),
]
LAYOUT_NAMES = dict(LAYOUTS)

# opción lógica -> (clave hyprlang, clave Lua)
KEYS = {
    "kb_layout": ("input:kb_layout", "input.kb_layout"),
    "kb_variant": ("input:kb_variant", "input.kb_variant"),
    "kb_options": ("input:kb_options", "input.kb_options"),
    "sensitivity": ("input:sensitivity", "input.sensitivity"),
    "natural_scroll": ("input:natural_scroll", "input.natural_scroll"),
    "touchpad.natural_scroll": ("input:touchpad:natural_scroll", "input.touchpad.natural_scroll"),
    "touchpad.tap_to_click": ("input:touchpad:tap-to-click", "input.touchpad.tap_to_click"),
    "touchpad.disable_while_typing": ("input:touchpad:disable_while_typing", "input.touchpad.disable_while_typing"),
}


def input_options(settings: dict, system_layout: str = "us") -> dict:
    layouts = settings.get("kbLayouts") or [system_layout or "us"]
    names = [x.split(":", 1)[0] for x in layouts]
    variants = [x.split(":", 1)[1] if ":" in x else "" for x in layouts]
    return {
        "kb_layout": ",".join(names),
        "kb_variant": ",".join(variants) if any(variants) else "",
        "kb_options": SWITCH_OPTIONS.get(settings.get("kbSwitch"), SWITCH_OPTIONS["alt_shift"]) if len(layouts) > 1 else "",
        "sensitivity": round(float(settings.get("pointerSpeed", 0.0)), 2),
        "natural_scroll": bool(settings.get("mouseNatural", False)),
        "touchpad.natural_scroll": bool(settings.get("touchpadNatural", True)),
        "touchpad.tap_to_click": bool(settings.get("touchpadTap", True)),
        "touchpad.disable_while_typing": bool(settings.get("touchpadDwt", True)),
    }


def classic_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def lua_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.2f}"
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


INPUT_KEYS = ("kbLayouts", "kbSwitch", "pointerSpeed", "mouseNatural", "touchpadTap", "touchpadNatural", "touchpadDwt")


def layout_label(code: str) -> str:
    return LAYOUT_NAMES.get(code, code)


def short_label(code: str) -> str:
    """Lo que se ve en la barra superior: «ES», «US», «LATAM»…"""
    return code.split(":", 1)[0].upper()[:5]


def main(argv=None) -> int:
    """Para la sesión clásica (cage): imprime XKB_DEFAULT_LAYOUT/VARIANT/OPTIONS desde los ajustes."""
    import sys
    from pathlib import Path
    from .config import Paths, SettingsStore
    argv = sys.argv[1:] if argv is None else argv
    which = argv[0] if argv else "layout"
    paths = Paths.for_home(Path.home(), dev=False)
    opts = input_options(SettingsStore(paths.config / "settings.json").all())
    print({"layout": opts["kb_layout"], "variant": opts["kb_variant"], "options": opts["kb_options"]}.get(which, ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
