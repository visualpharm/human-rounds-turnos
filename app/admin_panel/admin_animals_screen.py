"""admin_animals_screen.py — `/admin/animales`: Zoonosis' table of animals (name, species, breed, age, sex,
neutered, owner, visits) and, for its admin, the questions asked before a castration is booked.

Gate: the `animales` permission through `core.permissions._PREFIXES` (the Zoonosis presets and the admin);
the manifest entry declares no `roles`, so the nav follows the permission catalog.
"""

from fastapi import APIRouter, Depends

from app.core import deps
from app.core import screen_page

_SECTION_ID = "animales"
_TEMPLATE = "admin/animales.html"

router = APIRouter(dependencies=[Depends(deps.require_module_enabled("turnos"))])
screen_router = router


@router.get("/admin/animales")  # == module.json's admin_sections[].screen.path
async def animals_screen(
    identity: dict = Depends(deps.require_admin_screen(permitir_admisionista=True)),
):
    return screen_page.admin_page(identity, _TEMPLATE, _SECTION_ID)
