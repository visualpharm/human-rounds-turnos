"""animals_router.py — native FastAPI routes of the account's animals (`animals.py`).

  GET  /api/account/animals          the signed-in account's animals
  POST /api/account/animals          add one, or edit the account's own (`id`)
  POST /api/account/animals/delete   take one off the list

Identity is the session's owner (`account_deps.current_account`, 401 without one); `turnos`-owned, so
the module gate applies like the photo's.
"""

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from app.core import api_body, deps
from app.cuentas import account_deps, accounts, animals, api_models

router = APIRouter(dependencies=[Depends(deps.require_module_enabled("turnos"))])


async def _animals_endpoint(
        request: Request, usuario: dict = Depends(account_deps.current_account),
        body: api_body.Body = Depends(api_body.body(api_models.BODY, api_models.AnimalIn, methods={"POST"}))):
    if request.method == "GET":
        result = await run_in_threadpool(accounts._guarded, animals._animals_core, usuario)
        return result.to_response()
    result = await api_body.run(body, accounts._guarded, animals._save_animal_core, usuario, body.value)
    return result.to_response()


async def _delete_animal_endpoint(
        usuario: dict = Depends(account_deps.current_account),
        body: api_body.Body = Depends(api_body.body(api_models.BODY, api_models.AnimalRefIn))):
    result = await api_body.run(body, accounts._guarded, animals._delete_animal_core, usuario, body.value)
    return result.to_response()


router.add_api_route(
    "/api/account/animals", _animals_endpoint, methods=["GET", "POST"],
    openapi_extra=api_body.docs(get=(None, api_models.AnimalsOut),
                                post=(api_models.AnimalIn, api_models.AnimalOut)) | deps.PATIENT_SESSION_DOCS)
router.add_api_route(
    "/api/account/animals/delete", _delete_animal_endpoint, methods=["POST"],
    openapi_extra=api_body.docs(post=(api_models.AnimalRefIn, api_models.OkOut)) | deps.PATIENT_SESSION_DOCS)
