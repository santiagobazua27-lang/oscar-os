"""Rutas de Archivos: copiar y mover, portapapeles, papelera, «Abrir con…» y unidades extraíbles."""

from __future__ import annotations

from ..routing import ApiError, dev_only, route


@route("GET", "/api/files/jobs")
def _jobs(ctx, req):
    return {"jobs": ctx.file_jobs.list()}


@route("POST", "/api/files/jobs")
def _job_submit(ctx, req):
    body = req.json()
    return ctx.file_jobs.submit(body.get("op"), body.get("paths"), body.get("dest"))


@route("POST", "/api/files/jobs/(?P<job_id>j[0-9]{1,9})/cancel")
def _job_cancel(ctx, req):
    return ctx.file_jobs.cancel(req.params["job_id"])


@route("POST", "/api/files/jobs/clear")
def _jobs_clear(ctx, req):
    return ctx.file_jobs.clear()


@route("GET", "/api/files/clipboard")
def _clip_get(ctx, req):
    return ctx.file_jobs.get_clipboard()


@route("POST", "/api/files/clipboard")
def _clip_set(ctx, req):
    body = req.json()
    return ctx.file_jobs.set_clipboard(body.get("op"), body.get("paths"))


def _changed(ctx, *rels):
    ctx.hub.publish("files.changed", {"dirs": [r for r in rels if r]})


def _parent(rel: str) -> str:
    if rel.startswith("drive:"):
        return rel.rsplit("/", 1)[0] if "/" in rel else rel
    return rel.rstrip("/").rsplit("/", 1)[0] or "/"


@route("POST", "/api/files/trash/restore")
def _trash_restore(ctx, req):
    path = req.json().get("path") or ""
    result = ctx.files.restore(path)
    _changed(ctx, _parent(path), _parent(result["path"]))
    return result


@route("POST", "/api/files/trash/delete")
def _trash_delete(ctx, req):
    path = req.json().get("path") or ""
    result = ctx.files.delete_forever(path)
    _changed(ctx, _parent(path))
    return result


@route("POST", "/api/files/trash/empty")
def _trash_empty(ctx, req):
    result = ctx.files.empty_trash()
    ctx.hub.publish("files.changed", {"dirs": [], "trash": True})
    return result


@route("GET", "/api/files/openwith")
def _openwith_get(ctx, req):
    return ctx.openwith.for_file(ctx.files.resolve(req.arg("path") or ""))


@route("POST", "/api/files/openwith")
def _openwith_open(ctx, req):
    body = req.json()
    return ctx.openwith.open(ctx.files.resolve(body.get("path") or ""), body.get("app"), bool(body.get("remember")))


@route("GET", "/api/defaults")
def _defaults(ctx, req):
    return ctx.openwith.defaults()


@route("POST", "/api/defaults")
def _defaults_set(ctx, req):
    body = req.json()
    return ctx.openwith.set_default(body.get("group"), body.get("app"))


# --- unidades extraíbles ---------------------------------------------------------------
@route("GET", "/api/drives")
def _drives(ctx, req):
    return ctx.drives.list()


@route("POST", "/api/drives/(?P<drive_id>[A-Za-z0-9_-]{1,64})/mount")
def _drive_mount(ctx, req):
    return ctx.drives.mount(req.params["drive_id"])


@route("POST", "/api/drives/(?P<drive_id>[A-Za-z0-9_-]{1,64})/unmount")
def _drive_unmount(ctx, req):
    eject = req.json().get("eject", False)
    if not isinstance(eject, bool):
        raise ApiError(400, "bad_value", "«eject» debe ser verdadero o falso")
    return ctx.drives.unmount(req.params["drive_id"], eject)


@route("POST", "/api/drives/simulate-plug")
def _drive_plug(ctx, req):
    dev_only(ctx)
    if not getattr(ctx.drives, "simulated", False):
        raise ApiError(409, "not_simulated", "Solo con la memoria USB simulada")
    return ctx.drives.plug()
