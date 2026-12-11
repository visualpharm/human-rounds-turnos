"""Server-routed ``/admin/novedades`` screen: «Novedades», what changed for the people it touches (every role).

Opening it marks what the person can see as read, so the menu badge goes out on this very page."""

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from app.admin_panel import staff_news
from app.core import deps
from app.core import screen_page

_SECTION_ID = "novedades"
_TEMPLATE = "admin/novedades.html"

router = APIRouter()
screen_router = router  # Alias for the manifest's screen.router_attr


def _rows_and_mark(identity):
    try:
        entries = staff_news.visible(identity)
        rows = staff_news.view(identity, entries)
    except Exception:  # noqa: BLE001  (a news list never stops the screen from opening)
        return []
    try:
        staff_news.mark_read(identity, entries)
    except Exception:  # noqa: BLE001  (an unsaved read mark only leaves the badge on; the list still shows)
        pass
    return rows


@router.get("/admin/novedades")
async def novedades_screen(
    identity: dict = Depends(deps.require_admin_screen(
        permitir_medico=True, permitir_admisionista=True,
        permitir_reportes=True,
    )),
):
    rows = await run_in_threadpool(_rows_and_mark, identity)
    return screen_page.admin_page(
        identity, _TEMPLATE, _SECTION_ID,
        entries=rows,
    )
