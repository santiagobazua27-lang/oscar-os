"""Genera la configuración de Hyprland para la sesión de Oscar OS.

Una sola especificación (aspecto, atajos, reglas, arranque) se escribe en el
formato que entiende la versión instalada:

  * Hyprland ≥ 0.56: Lua (``hyprland.lua``; el formato .conf está obsoleto desde 0.56.1).
  * Hyprland < 0.56: hyprlang clásico (``hyprland.conf``).

Uso:  python3 -m oscard.compositor.hyprconf --out DIR [--format auto|conf|lua] [--libdir RUTA]
Imprime la ruta del archivo generado (la usa session/oscar-hyprland-session).

NOTA: la sintaxis Lua sigue la documentación de wiki.hypr.land (Hyprland 0.57);
ninguno de los dos formatos se ha podido probar con un Hyprland real todavía.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

# --- especificación -----------------------------------------------------------------
ACCENT = ("2f8cff", "41ade4")      # degradado del borde activo (azul del logo)
INACTIVE = "ffffff1a"
SHADOW = "030a1e66"                 # RRGGBBAA
BLUR_LAYERS = r"^(oscar-(topbar|dock|overlay))$"
INTERNAL_RULES = [  # clase, flotante, tamaño
    (r"^(org\.oscaros\.About)$", True, (560, 520)),
    (r"^(org\.oscaros\.Welcome)$", True, (760, 560)),
]
OSCARCTL = "oscarctl"

# Atajos: (modificadores, tecla, acción). Acciones: ("oscar", "args de oscarctl") o ("wm", nombre).
BINDS = [
    ("SUPER", "space", ("oscar", "panel command")),
    ("SUPER", "a", ("oscar", "panel control")),
    ("SUPER", "v", ("oscar", "panel clipboard")),
    ("SUPER", "F1", ("oscar", "panel shortcuts")),
    ("SUPER", "Return", ("oscar", "open terminal")),
    ("SUPER", "e", ("oscar", "open files")),
    ("SUPER", "s", ("oscar", "open store")),
    ("SUPER", "i", ("oscar", "open settings")),
    ("SUPER", "m", ("oscar", "minimize")),
    ("SUPER", "d", ("oscar", "layout next")),
    ("SUPER", "q", ("wm", "close")),
    ("SUPER", "f", ("wm", "maximize")),
    ("SUPER", "t", ("wm", "float")),
    ("SUPER", "j", ("wm", "next")),
    ("SUPER", "Right", ("wm", "next")),
    ("SUPER", "k", ("wm", "prev")),
    ("SUPER", "Left", ("wm", "prev")),
    ("SUPER SHIFT", "j", ("wm", "swapnext")),
    ("SUPER SHIFT", "k", ("wm", "swapprev")),
    ("SUPER SHIFT", "Return", ("wm", "promote")),
    ("SUPER", "l", ("oscar", "lock")),
    ("SUPER SHIFT", "h", ("wm", "shrink")),
    ("SUPER SHIFT", "l", ("wm", "grow")),
    ("SUPER", "Tab", ("wm", "ws_next")),
    ("SUPER SHIFT", "Tab", ("wm", "ws_prev")),
    ("ALT", "Tab", ("oscar", "switcher next")),
    ("ALT SHIFT", "Tab", ("oscar", "switcher prev")),
    ("", "Print", ("oscar", "screenshot full")),
    ("ALT", "Print", ("oscar", "screenshot window")),
    ("SUPER SHIFT", "s", ("oscar", "screenshot region")),
]
# Teclas multimedia: oscarctl cambia el valor y Oscar muestra el indicador en pantalla (si oscard no
# responde, oscarctl usa wpctl / brightnessctl / playerctl directamente). (tecla, acción, repetible)
MEDIA_BINDS = [
    ("XF86AudioRaiseVolume", "volume-up", True),
    ("XF86AudioLowerVolume", "volume-down", True),
    ("XF86AudioMute", "volume-mute", False),
    ("XF86AudioMicMute", "mic-mute", False),
    ("XF86MonBrightnessUp", "brightness-up", True),
    ("XF86MonBrightnessDown", "brightness-down", True),
    ("XF86AudioPlay", "play-pause", False),
    ("XF86AudioPause", "play-pause", False),
    ("XF86AudioNext", "next", False),
    ("XF86AudioPrev", "prev", False),
]

CLASSIC_WM = {
    "close": "killactive,", "maximize": "fullscreen, 1", "float": "togglefloating,",
    "next": "cyclenext,", "prev": "cyclenext, prev", "swapnext": "swapnext,", "swapprev": "swapnext, prev",
    "promote": "layoutmsg, swapwithmaster master", "shrink": "layoutmsg, mfact -0.05", "grow": "layoutmsg, mfact +0.05",
    "ws_next": "workspace, e+1", "ws_prev": "workspace, e-1",
}
LUA_WM = {
    "close": "hl.dsp.window.close({})",
    "maximize": 'hl.dsp.window.fullscreen({ mode = "maximized", action = "toggle" })',
    "float": 'hl.dsp.window.float({ action = "toggle" })',
    "next": "hl.dsp.window.cycle_next({ next = true })",
    "prev": "hl.dsp.window.cycle_next({ next = false })",
    "swapnext": "hl.dsp.window.swap({ next = true })",
    "swapprev": "hl.dsp.window.swap({ prev = true })",
    "promote": 'hl.dsp.layout("swapwithmaster master")',
    "shrink": 'hl.dsp.layout("mfact -0.05")',
    "grow": 'hl.dsp.layout("mfact +0.05")',
    "ws_next": 'hl.dsp.focus({ workspace = "e+1" })',
    "ws_prev": 'hl.dsp.focus({ workspace = "e-1" })',
}


def detect_kb_layout(paths=("/etc/default/keyboard", "/etc/vconsole.conf")) -> str:
    """Distribución de teclado del sistema (Debian: /etc/default/keyboard; systemd: /etc/vconsole.conf).
    Admite nombres largos como «latam» (español de Latinoamérica)."""
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError:
            continue
        m = re.search(r'^XKBLAYOUT="?([a-z]{2,8}(?:,[a-z]{2,8})*)"?', text, re.M)
        if m:
            return m.group(1)
    return "us"


def hyprland_version():
    exe = shutil.which("Hyprland") or shutil.which("hyprland")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", out)
    return tuple(int(x or 0) for x in m.groups()) if m else None


def choose_format(version) -> str:
    return "lua" if version and version >= (0, 56) else "conf"


def _lua_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _quote_sh(path: str) -> str:
    return "'" + path.replace("'", "'\\''") + "'"


def _monitor_specs(settings) -> list[tuple[str, dict]]:
    """Pantallas guardadas en Ajustes (ya validadas por el esquema)."""
    from ..displays import validate_monitor_config
    try:
        return sorted(validate_monitor_config((settings or {}).get("monitors") or {}).items())
    except Exception:
        return []


def _input(settings, kb_layout: str) -> dict:
    from ..inputs import input_options
    return input_options(settings or {}, kb_layout)


def render_conf(libdir: str, kb_layout: str, version=None, settings=None) -> str:
    from ..inputs import KEYS, classic_value
    start = _quote_sh(f"{libdir}/session/oscar-hyprland-start")
    old_shadow = version is not None and version < (0, 45)
    monitors = []
    for name, cfg in _monitor_specs(settings):
        if not cfg["enabled"]:
            monitors.append(f"monitor = {name}, disable")
        else:
            x, y = cfg["position"]
            monitors.append(f"monitor = {name}, {cfg['mode']}, {x}x{y}, {cfg['scale']:g}, transform, {cfg['transform']}")
    opts = _input(settings, kb_layout)
    touch = {k.split(".", 1)[1]: v for k, v in opts.items() if k.startswith("touchpad.")}
    lines = [
        "# Configuración de Hyprland para Oscar OS (formato clásico hyprlang).",
        "# Generada por oscard.compositor.hyprconf: los cambios a mano se pierden al iniciar sesión.",
        "",
        "monitor = , preferred, auto, 1",
        *monitors,
        "env = XDG_CURRENT_DESKTOP,Oscar",
        "env = XDG_SESSION_DESKTOP,oscar",
        "env = OSCAR_SESSION,1",
        "env = MOZ_ENABLE_WAYLAND,1",
        f"exec-once = {start}",
        "",
        "general {",
        "    gaps_in = 5",
        "    gaps_out = 10",
        "    border_size = 2",
        f"    col.active_border = rgba({ACCENT[0]}ee) rgba({ACCENT[1]}ee) 45deg",
        f"    col.inactive_border = rgba({INACTIVE})",
        "    layout = master",
        "    resize_on_border = true",
        "}",
        "",
        "decoration {",
        "    rounding = 14",
        "    active_opacity = 1.0",
        "    inactive_opacity = 0.96",
        "    blur {",
        "        enabled = true",
        "        size = 8",
        "        passes = 3",
        "        new_optimizations = true",
        "        vibrancy = 0.17",
        "    }",
    ]
    if old_shadow:
        lines += ["    drop_shadow = true", "    shadow_range = 24", "    shadow_render_power = 3",
                  f"    col.shadow = rgba({SHADOW})"]
    else:
        lines += ["    shadow {", "        enabled = true", "        range = 24", "        render_power = 3",
                  f"        color = rgba({SHADOW})", "    }"]
    lines += [
        "}",
        "",
        "animations {",
        "    enabled = true",
        "    bezier = oscar, 0.22, 0.9, 0.24, 1",
        "    animation = windows, 1, 4, oscar, popin 92%",
        "    animation = fade, 1, 4, oscar",
        "    animation = workspaces, 1, 4, oscar, slide",
        "    animation = layers, 1, 3, oscar, fade",
        "    animation = border, 1, 6, default",
        "}",
        "",
        "master {",
        "    new_status = slave",
        "    mfact = 0.55",
        "}",
        "",
        "misc {",
        "    disable_hyprland_logo = true",
        "    disable_splash_rendering = true",
        "    force_default_wallpaper = 0",
        "}",
        "",
        "input {",
        *[f"    {k} = {classic_value(v)}" for k, v in opts.items() if not k.startswith("touchpad.") and v != ""],
        "    follow_mouse = 1",
        "    touchpad {",
        *[f"        {KEYS['touchpad.' + k][0].rsplit(':', 1)[1]} = {classic_value(v)}" for k, v in touch.items()],
        "    }",
        "}",
        "",
        "# Superficies del shell: el compositor difumina lo que hay detrás.",
        f"layerrule = blur, {BLUR_LAYERS}",
        f"layerrule = ignorezero, {BLUR_LAYERS}",
        "layerrule = noanim, ^(oscar-wallpaper)$",
        "",
    ]
    for cls, floating, size in INTERNAL_RULES:
        if floating:
            lines.append(f"windowrulev2 = float, class:{cls}")
            lines.append(f"windowrulev2 = size {size[0]} {size[1]}, class:{cls}")
            lines.append(f"windowrulev2 = center, class:{cls}")
    lines += ["", "$mod = SUPER"]
    for mods, key, (kind, arg) in BINDS:
        mod = mods.replace("SUPER", "$mod")
        if kind == "oscar":
            lines.append(f"bind = {mod}, {key}, exec, {OSCARCTL} {arg}")
        else:
            lines.append(f"bind = {mod}, {key}, {CLASSIC_WM[arg]}")
    for n in range(1, 10):
        lines.append(f"bind = $mod, {n}, workspace, {n}")
        lines.append(f"bind = $mod SHIFT, {n}, movetoworkspacesilent, {n}")
    lines += ["bindm = $mod, mouse:272, movewindow", "bindm = $mod, mouse:273, resizewindow"]
    for key, action, repeat in MEDIA_BINDS:   # «l»: también con la pantalla bloqueada; «e»: se repite
        lines.append(f"bind{'el' if repeat else 'l'} = , {key}, exec, {OSCARCTL} key {action}")
    return "\n".join(lines) + "\n"


def render_lua(libdir: str, kb_layout: str, version=None, settings=None) -> str:
    from ..inputs import KEYS, lua_value
    start = f"{libdir}/session/oscar-hyprland-start"
    opts = _input(settings, kb_layout)

    def color(rrggbbaa: str) -> str:  # Lua: entero 0xAARRGGBB
        return f"0x{rrggbbaa[6:8]}{rrggbbaa[0:6]}"

    out = [
        "-- Configuración de Hyprland para Oscar OS (formato Lua, Hyprland ≥ 0.56).",
        "-- Generada por oscard.compositor.hyprconf: los cambios a mano se pierden al iniciar sesión.",
        "",
        'hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1 })',
        *[(f'hl.monitor({{ output = "{name}", disabled = true }})' if not cfg["enabled"] else
           f'hl.monitor({{ output = "{name}", mode = "{cfg["mode"]}", position = "{cfg["position"][0]}x{cfg["position"][1]}", '
           f'scale = {cfg["scale"]:g}, transform = {cfg["transform"]} }})') for name, cfg in _monitor_specs(settings)],
        'hl.env("XDG_CURRENT_DESKTOP", "Oscar")',
        'hl.env("XDG_SESSION_DESKTOP", "oscar")',
        'hl.env("OSCAR_SESSION", "1")',
        'hl.env("MOZ_ENABLE_WAYLAND", "1")',
        "",
        "hl.config({",
        '  ["general.gaps_in"] = 5,',
        '  ["general.gaps_out"] = 10,',
        '  ["general.border_size"] = 2,',
        f'  ["general.col.active_border"] = {color(ACCENT[0] + "ee")},',
        f'  ["general.col.inactive_border"] = {color(INACTIVE)},',
        '  ["general.layout"] = "master",',
        '  ["general.resize_on_border"] = true,',
        '  ["decoration.rounding"] = 14,',
        '  ["decoration.active_opacity"] = 1.0,',
        '  ["decoration.inactive_opacity"] = 0.96,',
        '  ["decoration.blur.enabled"] = true,',
        '  ["decoration.blur.size"] = 8,',
        '  ["decoration.blur.passes"] = 3,',
        '  ["decoration.blur.new_optimizations"] = true,',
        '  ["decoration.blur.vibrancy"] = 0.17,',
        '  ["decoration.shadow.enabled"] = true,',
        '  ["decoration.shadow.range"] = 24,',
        '  ["decoration.shadow.render_power"] = 3,',
        f'  ["decoration.shadow.color"] = {color(SHADOW)},',
        '  ["master.new_status"] = "slave",',
        '  ["master.mfact"] = 0.55,',
        '  ["misc.disable_hyprland_logo"] = true,',
        '  ["misc.disable_splash_rendering"] = true,',
        '  ["misc.force_default_wallpaper"] = 0,',
        *[f'  ["{KEYS[k][1]}"] = {lua_value(v)},' for k, v in opts.items() if v != ""],
        '  ["input.follow_mouse"] = 1,',
        "})",
        "",
        'hl.curve("oscar", { type = "bezier", points = { { 0.22, 0.9 }, { 0.24, 1 } } })',
        'hl.animation({ leaf = "windows", enabled = true, speed = 4, curve = "oscar", style = "popin" })',
        'hl.animation({ leaf = "fade", enabled = true, speed = 4, curve = "oscar" })',
        'hl.animation({ leaf = "workspaces", enabled = true, speed = 4, curve = "oscar", style = "slide" })',
        'hl.animation({ leaf = "layers", enabled = true, speed = 3, curve = "oscar", style = "fade" })',
        "",
        "-- Superficies del shell: el compositor difumina lo que hay detrás.",
        f'hl.layer_rule({{ name = "oscar-blur", match = {{ namespace = {_lua_str(BLUR_LAYERS)} }}, blur = true, ignore_alpha = 0.01 }})',
        'hl.layer_rule({ name = "oscar-wallpaper", match = { namespace = "^(oscar-wallpaper)$" }, no_anim = true })',
        "",
    ]
    for i, (cls, floating, size) in enumerate(INTERNAL_RULES):
        if floating:
            out.append(f'hl.window_rule({{ name = "oscar-float-{i}", match = {{ class = {_lua_str(cls)} }}, '
                       f"float = true, size = {{ {size[0]}, {size[1]} }}, center = true }})")
    out.append("")
    for mods, key, (kind, arg) in BINDS:
        combo = " + ".join(mods.split() + [key])
        action = f'hl.dsp.exec_cmd({_lua_str(OSCARCTL + " " + arg)})' if kind == "oscar" else LUA_WM[arg]
        out.append(f"hl.bind({_lua_str(combo)}, {action})")
    for n in range(1, 10):
        out.append(f'hl.bind("SUPER + {n}", hl.dsp.focus({{ workspace = "{n}" }}))')
        out.append(f'hl.bind("SUPER + SHIFT + {n}", hl.dsp.window.move({{ workspace = "{n}", follow = false }}))')
    for key, action, repeat in MEDIA_BINDS:
        opts = ", { repeating = true }" if repeat else ""
        out.append(f"hl.bind({_lua_str(key)}, hl.dsp.exec_cmd({_lua_str(f'{OSCARCTL} key {action}')}){opts})")
    out += [
        "",
        "-- Arranque de oscard y de las superficies del shell",
        f'hl.on("hyprland.start", function() hl.exec_cmd({_lua_str(_quote_sh(start))}) end)',
    ]
    return "\n".join(out) + "\n"


# --- bloqueo de pantalla (hyprlock) y reposo (hypridle) --------------------------------
def render_hyprlock(libdir: str) -> str:
    """Pantalla de bloqueo con la identidad de Oscar: fondo difuminado, logo, hora y contraseña."""
    logo = f"{libdir}/shell/assets/brand/oscar-mark-512.png"
    return f"""# Pantalla de bloqueo de Oscar OS (hyprlock). Generada por oscard.
general {{
    hide_cursor = true
    grace = 0
}}

background {{
    monitor =
    path = screenshot
    blur_passes = 3
    blur_size = 8
    brightness = 0.55
    color = rgba(062459ff)
}}

label {{
    monitor =
    text = $TIME
    font_size = 84
    font_family = Inter, Cantarell, Noto Sans, sans-serif
    color = rgba(f1f2f8ff)
    position = 0, 300
    halign = center
    valign = center
}}

label {{
    monitor =
    text = cmd[update:60000] date +"%A, %-d de %B"
    font_size = 20
    font_family = Inter, Cantarell, Noto Sans, sans-serif
    color = rgba(f1f2f8bb)
    position = 0, 215
    halign = center
    valign = center
}}

image {{
    monitor =
    path = {logo}
    size = 150
    rounding = -1
    border_size = 3
    border_color = rgba({ACCENT[0]}ee)
    position = 0, 40
    halign = center
    valign = center
}}

label {{
    monitor =
    text = Hola, $USER
    font_size = 18
    font_family = Inter, Cantarell, Noto Sans, sans-serif
    color = rgba(f1f2f8ee)
    position = 0, -65
    halign = center
    valign = center
}}

input-field {{
    monitor =
    size = 320, 56
    outline_thickness = 2
    rounding = 18
    outer_color = rgba({ACCENT[0]}ee) rgba({ACCENT[1]}ee) 45deg
    inner_color = rgba(11142399)
    font_color = rgba(f1f2f8ff)
    check_color = rgba({ACCENT[1]}ee)
    fail_color = rgba(ff5d6cee)
    placeholder_text = <i>Contraseña…</i>
    fail_text = <i>Contraseña incorrecta</i>
    fade_on_empty = false
    position = 0, -140
    halign = center
    valign = center
}}
"""


def render_hypridle(lock_after: int, suspend_after: int, lock_on_suspend: bool, hyprlock_conf: str,
                    dim: bool = True) -> str:
    """Reposo: atenuar, bloquear y suspender tras N minutos sin uso; bloquear antes de suspender."""
    lock_cmd = f"pidof hyprlock || hyprlock --config {_quote_sh(hyprlock_conf)}"
    lines = [
        "# Reposo de Oscar OS (hypridle). Generado por oscard a partir de Ajustes → Bloqueo y energía.",
        "general {",
        f"    lock_cmd = {lock_cmd}",
    ]
    if lock_on_suspend:
        lines.append("    before_sleep_cmd = loginctl lock-session")
    lines += ["    ignore_dbus_inhibit = false", "}", ""]
    if lock_after > 0:
        if dim:
            lines += ["listener {", f"    timeout = {max(30, lock_after * 60 - 30)}",
                      "    on-timeout = brightnessctl -s set 15%", "    on-resume = brightnessctl -r", "}", ""]
        lines += ["listener {", f"    timeout = {lock_after * 60}", "    on-timeout = loginctl lock-session", "}", ""]
    if suspend_after > 0:
        lines += ["listener {", f"    timeout = {suspend_after * 60}", "    on-timeout = systemctl suspend", "}", ""]
    return "\n".join(lines)


def load_settings() -> dict:
    """Ajustes de Oscar del usuario (pantallas, teclado, ratón) para incluirlos en la configuración."""
    try:
        from ..config import Paths, SettingsStore
        paths = Paths.for_home(Path.home(), dev=False)
        return SettingsStore(paths.config / "settings.json").all()
    except Exception:
        return {}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Genera la configuración de Hyprland de Oscar OS")
    parser.add_argument("--out", required=True, help="carpeta donde escribir el archivo")
    parser.add_argument("--format", choices=("auto", "conf", "lua"), default="auto")
    parser.add_argument("--libdir", default=str(ROOT), help="carpeta de instalación de Oscar OS")
    args = parser.parse_args(argv)
    version = hyprland_version()
    fmt = choose_format(version) if args.format == "auto" else args.format
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    kb = detect_kb_layout()
    settings = load_settings()
    if fmt == "lua":
        target, text = out / "hyprland.lua", render_lua(args.libdir, kb, version, settings)
    else:
        target, text = out / "hyprland.conf", render_conf(args.libdir, kb, version, settings)
    target.write_text(text, encoding="utf-8")
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
