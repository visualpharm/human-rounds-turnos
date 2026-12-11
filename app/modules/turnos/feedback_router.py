"""feedback_router.py — native ASGI route of «Tu opinión» (`feedback.py`).

  POST /api/admin/opinion   a staff member's message (what is missing); the author is the session

Every staff role may write (permission ANY in `core/permissions`). There is no list route: the messages are
for us and arrive by mail; the panel never shows them back.
"""
from fastapi import APIRouter, Depends, HTTPException, Request

from app.core import api_body, db, deps, native_gate
from app.core.api_body import BodyModel, ResponseModel
from app.core.http_json import gzip_json_response as _json_response
from app.modules.turnos import api_models, feedback

router = APIRouter(dependencies=[Depends(deps.require_module_enabled("turnos"))])

_ROLE_FLAGS = dict(permitir_medico=True, permitir_admisionista=True, permitir_reportes=True)


class OpinionIn(BodyModel):
    message: str | None = None
    page: str | None = None
    screenshot: str | None = None


class OpinionSentOut(ResponseModel):
    ok: bool


def _fits(request: Request):
    """Refuse a body declared larger than a picture plus its words before it is read."""
    try:
        declared = int(request.headers.get("content-length") or 0)
    except (TypeError, ValueError):
        declared = 0
    if declared > feedback.MAX_BODY:
        raise HTTPException(status_code=413, detail="demasiado grande")


async def _submit(request: Request,
        _size: None = Depends(_fits),
        identity: dict = Depends(native_gate.staff(**_ROLE_FLAGS)),
        body: api_body.RawRead = Depends(api_body.raw(api_models.ADMIN, OpinionIn))):

    def _call():
        from app.core import i18n
        return feedback.build_submit(identity, body.raw, lang=i18n.active())

    try:
        status, payload = await api_body.run(body, _call)
    except db.DbUnavailable:
        return deps.answer_db_unavailable(request=request)
    return _json_response(request, payload, status)


router.add_api_route("/api/admin/opinion", _submit, methods=["POST"],
                     openapi_extra=api_body.docs(post=(OpinionIn, OpinionSentOut)) | deps.STAFF_GATE_DOCS)
