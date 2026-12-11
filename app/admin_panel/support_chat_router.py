"""support_chat_router.py — `GET /api/admin/support-chat`: what the panel's
«Ayuda» button hands Chatwoot (admin_panel/support_chat.py).

Platform-core, mounted in `routers/platform.py` like the other `/api/admin/*`
routers. Every panel role may call it (the button is on every screen); the
browser asks only on the first press of the button, so no Chatwoot contact is
created for a staff member who never asks anything. Off on this installation
→ `{"enabled": false}`.

  GET /api/admin/support-chat"""

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from app.admin_panel import api_models, support_chat
from app.admin_panel._native_support import json_response
from app.core import api_body, deps, native_gate

router = APIRouter()

_ROLE_FLAGS = dict(permitir_medico=True, permitir_admisionista=True, permitir_reportes=True)


async def _support_chat(request: Request,
                        identity: dict = Depends(native_gate.staff(**_ROLE_FLAGS))):
    data = await run_in_threadpool(support_chat.payload, identity, request.headers.get("host", ""))
    if not data:
        return json_response({"enabled": False})
    return json_response({"enabled": True, **data})


router.add_api_route("/api/admin/support-chat", _support_chat, methods=["GET"],
                     openapi_extra=api_body.docs(get=(None, api_models.SupportChatOut))
                     | deps.STAFF_GATE_DOCS)
