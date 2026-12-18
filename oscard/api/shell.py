"""Rutas del shell compartidas entre superficies: avisos que llegan desde ventanas de app."""

from __future__ import annotations

from ..routing import ApiError, route

KINDS = ("info", "ok", "warn", "error")


def _text(value, limit):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError(400, "bad_value", "Texto no válido")
    return "".join(ch for ch in value if ch.isprintable() or ch == "\n")[:limit]


@route("POST", "/api/shell/toast")
def _toast(ctx, req):
    """Fase 2: una ventana de app no dibuja avisos; los reenvía a la superposición por oscard."""
    body = req.json()
    kind = body.get("kind") or "info"
    if kind not in KINDS:
        raise ApiError(400, "bad_value", "Tipo de aviso no válido")
    timeout = body.get("timeout", 5200)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 60000:
        raise ApiError(400, "bad_value", "Duración no válida")
    actions = []
    for a in (body.get("actions") or [])[:3]:
        if not isinstance(a, dict) or not isinstance(a.get("intent"), dict):
            continue
        actions.append({"label": _text(a.get("label"), 40), "intent": a["intent"]})
    data = {"title": _text(body.get("title"), 200), "body": _text(body.get("body"), 600), "kind": kind,
            "timeout": int(timeout), "actions": actions}
    ctx.hub.publish("shell.toast", data)
    return {"ok": True}


@route("POST", "/api/shell/switcher")
def _switcher(ctx, req):
    """Alt+Tab en Hyprland: oscarctl avisa a la superposición, que muestra el selector de ventanas."""
    direction = req.json().get("dir", 1)
    if direction not in (1, -1):
        raise ApiError(400, "bad_value", "«dir» debe ser 1 o -1")
    ctx.hub.publish("shell.switcher", {"dir": direction})
    return {"ok": True}


@route("GET", "/api/screenshot")
def _screenshot_info(ctx, req):
    return ctx.screenshots.info()


@route("POST", "/api/screenshot")
def _screenshot(ctx, req):
    body = req.json()
    return ctx.screenshots.start(body.get("mode", "full"), body.get("delay", 0))


# --- actualizaciones del sistema (PackageKit) ----------------------------------------------
@route("GET", "/api/sysupdates")
def _sysupdates(ctx, req):
    return ctx.sysupdates.state()


@route("POST", "/api/sysupdates/check")
def _sysupdates_check(ctx, req):
    return ctx.sysupdates.check(refresh=True)


@route("POST", "/api/sysupdates/update")
def _sysupdates_update(ctx, req):
    return ctx.sysupdates.update()


@route("POST", "/api/sysupdates/cancel")
def _sysupdates_cancel(ctx, req):
    return ctx.sysupdates.cancel()


@route("GET", "/api/system/keyring")
def _keyring(ctx, req):
    from ..keyring import keyring_state
    return keyring_state()
