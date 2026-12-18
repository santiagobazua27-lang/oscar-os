"""Rutas del escritorio: pantallas, teclado y ratón."""

from __future__ import annotations

from .. import inputs
from ..compositor.hyprconf import detect_kb_layout
from ..routing import ApiError, FileResponse, dev_only, route

KEY_ACTIONS = ("volume-up", "volume-down", "volume-mute", "mic-mute", "brightness-up", "brightness-down",
               "play-pause", "next", "prev")


@route("GET", "/api/displays")
def _displays(ctx, req):
    return ctx.displays.state()


@route("POST", "/api/displays/apply")
def _displays_apply(ctx, req):
    return ctx.displays.apply(req.json().get("monitors"))


@route("POST", "/api/displays/confirm")
def _displays_confirm(ctx, req):
    return ctx.displays.confirm()


@route("POST", "/api/displays/revert")
def _displays_revert(ctx, req):
    return ctx.displays.revert()


def _live_input(ctx) -> bool:
    return ctx.compositor is not None and hasattr(ctx.compositor, "set_input")


@route("GET", "/api/input")
def _input(ctx, req):
    active = None
    if ctx.compositor is not None and hasattr(ctx.compositor, "kb_layout_active"):
        try:
            active = ctx.compositor.kb_layout_active()
        except OSError:
            active = None
    values = ctx.settings.all()
    layouts = values["kbLayouts"] or [detect_kb_layout()]
    if active and isinstance(active.get("index"), int) and 0 <= active["index"] < len(layouts):
        current = layouts[active["index"]]
    else:
        current = layouts[0]
    return {
        "catalog": [{"code": c, "label": label} for c, label in inputs.LAYOUTS],
        "layouts": [{"code": c, "label": inputs.layout_label(c), "short": inputs.short_label(c)} for c in layouts],
        "current": {"code": current, "short": inputs.short_label(current)},
        "system_layout": detect_kb_layout(),
        "live": _live_input(ctx),
        "can_switch": ctx.compositor is not None and hasattr(ctx.compositor, "switch_kb_layout"),
    }


@route("POST", "/api/input/switch-layout")
def _input_switch(ctx, req):
    if ctx.compositor is None or not hasattr(ctx.compositor, "switch_kb_layout"):
        raise ApiError(501, "unavailable", "Cambiar de distribución desde aquí necesita la sesión «Oscar OS (Hyprland)». "
                                          "Mientras, usa el atajo de teclado.")
    ctx.compositor.switch_kb_layout()
    return _input(ctx, req)


def apply_input(ctx, values: dict) -> None:
    """Tras cambiar ajustes de teclado o ratón: en Hyprland se aplican al momento."""
    if _live_input(ctx):
        ctx.compositor.set_input(inputs.input_options(values, detect_kb_layout()))


# --- música (MPRIS) y teclas multimedia ---------------------------------------------------
@route("GET", "/api/media")
def _media(ctx, req):
    return ctx.media.state()


@route("POST", "/api/media/control")
def _media_control(ctx, req):
    body = req.json()
    return ctx.media.control(body.get("player"), body.get("action"))


@route("GET", "/api/media/art")
def _media_art(ctx, req):
    path, ctype = ctx.media.art(req.arg("player"))
    return FileResponse(path, ctype, {"Content-Security-Policy": "sandbox", "Cache-Control": "max-age=60"})


@route("POST", "/api/keys/(?P<action>[a-z-]{2,20})")
def _key(ctx, req):
    action = req.params["action"]
    if action not in KEY_ACTIONS:
        raise ApiError(404, "bad_key", "Tecla desconocida")
    return ctx.keys.press(action)


# --- historial del portapapeles (Super+V) ------------------------------------------------
@route("GET", "/api/clipboard")
def _clipboard(ctx, req):
    return ctx.clipboard.state()


@route("POST", "/api/clipboard/copy")
def _clipboard_copy(ctx, req):
    return ctx.clipboard.copy(req.json().get("id"))


@route("POST", "/api/clipboard/delete")
def _clipboard_delete(ctx, req):
    return ctx.clipboard.delete(req.json().get("id"))


@route("POST", "/api/clipboard/wipe")
def _clipboard_wipe(ctx, req):
    return ctx.clipboard.wipe()


@route("GET", "/api/clipboard/image")
def _clipboard_image(ctx, req):
    """Miniatura de una imagen del historial (solo si de verdad es una imagen)."""
    from ..media import image_type
    item_id = req.arg("id")
    data = ctx.clipboard.decode(item_id)
    folder = ctx.paths.cache / "clipboard"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        import os
        os.chmod(folder, 0o700)
    except OSError:
        pass
    target = folder / "vista.img"
    target.write_bytes(data[:10 * 1024 * 1024])
    ctype = image_type(target)
    if not ctype:
        raise ApiError(415, "not_image", "No es una imagen")
    return FileResponse(target, ctype, {"Content-Security-Policy": "sandbox", "Cache-Control": "no-store"})


# --- batería y modos de energía -------------------------------------------------------------
@route("GET", "/api/power")
def _power(ctx, req):
    return ctx.power.state()


@route("POST", "/api/power/profile")
def _power_profile(ctx, req):
    return ctx.power.set_profile(req.json().get("profile"))


@route("POST", "/api/power/simulate")
def _power_simulate(ctx, req):
    """Solo en desarrollo: cambia la batería simulada para probar los avisos."""
    dev_only(ctx)
    if ctx.power.sim is None:
        raise ApiError(409, "not_simulated", "La batería no es simulada")
    body = req.json()
    pct, charging = body.get("percent", 76), body.get("charging", False)
    if isinstance(pct, bool) or not isinstance(pct, int) or not 0 <= pct <= 100 or not isinstance(charging, bool):
        raise ApiError(400, "bad_value", "Valores no válidos")
    ctx.power.sim.update(percent=pct, charging=charging)
    return {"warned": ctx.power.check_battery(), **ctx.power.state()}
