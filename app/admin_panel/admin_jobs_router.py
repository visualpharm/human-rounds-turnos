"""admin_jobs_router.py — `GET /api/admin/trabajos/{lectura}`: the answer of a staff action that ran as a
background job (core/admin_jobs.py).

Platform-core, mounted in `routers/platform.py` like the other `/api/admin/*` routers. Every panel role may
ask; the job answers only the account that asked it (another's, or not a staff job: 404). While it runs:
`{"estado": "trabajando"}` with `Retry-After: 2`; then exactly the status and body the action's own route
answered before it was a job.

  GET /api/admin/trabajos/{lectura}"""

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from app.admin_panel import api_models
from app.admin_panel._native_support import json_response
from app.core import admin_jobs, api_body, deps, native_gate

router = APIRouter()

_ROLE_FLAGS = dict(permitir_medico=True, permitir_admisionista=True, permitir_reportes=True)


async def _staff_job(lectura: str, identity: dict = Depends(native_gate.staff(**_ROLE_FLAGS))):
    status, body = await run_in_threadpool(admin_jobs.state, lectura, identity)
    response = json_response(body, status)
    if body.get("estado") == "trabajando":
        response.headers["Retry-After"] = "2"
    return response


async def _staff_job_file(lectura: str, identity: dict = Depends(native_gate.staff(**_ROLE_FLAGS))):
    """The file a staff job left for its owner (the patient data zip `export.zip`, the door poster `door.pdf`),
    once: removed after it is sent. Not ready, not this account's or already taken: the job's own answer or
    404."""
    from starlette.background import BackgroundTask
    from starlette.responses import Response
    from app.core import file_store
    status, body = await run_in_threadpool(admin_jobs.state, lectura, identity)
    name = body.get("archivo") if status == 200 else None
    if not name:
        return json_response(body if status != 200 else {"error": "no_encontrado"}, status if status != 200 else 404)
    try:
        data, remove = await run_in_threadpool(admin_jobs.take_file, name)
    except file_store.Missing:
        return json_response({"error": "no_encontrado"}, 404)
    media_type = body.get("tipo") or "application/zip"
    return Response(data, media_type=media_type, background=BackgroundTask(remove), headers={
        "Content-Disposition": f'attachment; filename="{body.get("nombre") or "datos.zip"}"',
        "Cache-Control": "no-store"})


router.add_api_route("/api/admin/trabajos/{lectura}/archivo", _staff_job_file, methods=["GET"],
                     openapi_extra=deps.STAFF_GATE_DOCS)
router.add_api_route("/api/admin/trabajos/{lectura}", _staff_job, methods=["GET"],
                     openapi_extra=api_body.docs(get=(None, api_models.StaffJobOut)) | deps.STAFF_GATE_DOCS)
