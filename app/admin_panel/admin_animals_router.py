"""admin_animals_router.py — the Zoonosis desk's Animales: the table of animals with their owners and visits,
and the questions a person answers before booking a castration (which the Zoonosis admin edits).

  GET /api/admin/animals
  GET/PUT /api/admin/animal-questions

Both sit under the `animales` permission (only the Zoonosis presets and the admin hold it); editing the
questions also needs `usuarios` (the Zoonosis admin, not its desk). A hospital account — scoped to centres
that serve people — gets an empty table: the hospital sees people only, Zoonosis animals only.
"""

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from app.admin_panel import api_models
from app.admin_panel._native_support import json_response
from app.auth import admin_auth
from app.core import api_body, db, db_animals, deps, native_gate
from app.modules.turnos import animal_questions

router = APIRouter(dependencies=[Depends(deps.require_module_enabled("turnos"))])


def _sees_animals(identity):
    """Zoonosis accounts and the unscoped admin; a hospital desk (scoped to human centres) never."""
    return not admin_auth.animals_hidden(identity)


@router.get("/api/admin/animals", openapi_extra=api_body.docs(
    get=(None, api_models.DeskAnimalsOut)) | deps.STAFF_GATE_DOCS)
async def get_animals(identity: dict = Depends(native_gate.staff(permitir_admisionista=True))):
    if not _sees_animals(identity):
        return json_response({"animales": []})
    try:
        rows = await run_in_threadpool(db_animals.desk_list)
    except db.DbUnavailable:
        return deps.answer_db_unavailable()
    from app.cuentas import animals as account_animals
    names = {}
    for row in rows:
        for visit in row["visitas"]:
            sid = visit["servicio"]
            if sid not in names:
                names[sid] = account_animals.service_label(sid) or sid
            visit["servicio"] = names[sid]
    return json_response({"animales": rows})


async def _questions(
        request: Request, identity: dict = Depends(native_gate.staff(permitir_admisionista=True)),
        body: api_body.Body = Depends(api_body.body(
            api_models.ADMIN, api_models.AnimalQuestionsIn, methods={"PUT"}))):
    can_edit = "usuarios" in admin_auth.active_permissions() and _sees_animals(identity)
    if request.method == "GET":
        return json_response({"preguntas": await run_in_threadpool(animal_questions.load),
                              "editable": can_edit})
    if not can_edit:
        return json_response({"error": "No tenés permiso para editar las preguntas."}, status=403)

    def _save():
        return animal_questions.save((body.value or {}).get("preguntas"))

    try:
        saved, err = await api_body.run(body, _save)
    except db.DbUnavailable:
        return deps.answer_db_unavailable()
    if err:
        return json_response({"error": err}, status=400)
    return json_response({"ok": True, "preguntas": saved})


router.add_api_route(
    "/api/admin/animal-questions", _questions, methods=["GET", "PUT"],
    openapi_extra=api_body.docs(get=(None, api_models.AnimalQuestionsOut),
                                put=(api_models.AnimalQuestionsIn, api_models.AnimalQuestionsOut))
    | deps.STAFF_GATE_DOCS)
