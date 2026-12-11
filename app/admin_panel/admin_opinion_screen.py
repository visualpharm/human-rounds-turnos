"""Server-routed ``/admin/opinion`` screen: «Tu opinión», the staff's one-field form (every role)."""

from fastapi import APIRouter, Depends

from app.core import deps
from app.core import screen_page

_SECTION_ID = "opinion"
_TEMPLATE = "admin/opinion.html"

router = APIRouter()
screen_router = router  # Alias for the manifest's screen.router_attr


@router.get("/admin/opinion")
async def opinion_screen(
    identity: dict = Depends(deps.require_admin_screen(
        permitir_medico=True, permitir_admisionista=True,
        permitir_reportes=True,
    )),
):
    return screen_page.admin_page(
        identity, _TEMPLATE, _SECTION_ID,
        current_user=identity.get("usuario") or "",
        identity=identity,
    )
