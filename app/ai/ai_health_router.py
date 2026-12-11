"""ai_health_router.py — native-route migration (F8, 2026-08-26): the FastAPI
`router` twin of `ai_health.py` — the public `{"disponible": bool}` capability
probe the chat widget and the DNI-OCR form both poll before showing an
AI-backed card. It calls `ai_health.
available()` directly.

`ai_health` IS `turnos`-owned, so `Depends(deps.require_module_enabled(
"turnos"))` gates the router.

  GET /api/ai-status   no auth, always 200, body {"disponible": bool, "lectura_ordenes": bool}
                       (`lectura_ordenes` false also with TURNOS_AI_REFERRAL_READING=0)"""

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from app.ai import ai_health, api_models
from app.core import api_body, config, deps, wa_link
from app.core.http_json import json_response as _json_response

router = APIRouter(dependencies=[Depends(deps.require_module_enabled("turnos"))])


@router.get("/api/ai-status", openapi_extra=api_body.docs(get=(None, api_models.AiStatusOut)))
async def ai_status():
    return _json_response(await run_in_threadpool(_status_with_whatsapp))


def _status_with_whatsapp():
    """`public_status` plus, only where the installation has a WhatsApp line and the AI is up, `whatsapp`: the
    code-less wa.me link the header button draws. It rides on this answer, so a page without a line makes no
    request that ends in 404. The chat panel reads it from here too (usability round 31, J13)."""
    body = ai_health.public_status()
    if body.get("disponible"):
        datos = wa_link.open_link(config.get("TURNOS_WA_NUMERO", ""))
        if datos:
            body["whatsapp"] = datos["link"]
    return body
