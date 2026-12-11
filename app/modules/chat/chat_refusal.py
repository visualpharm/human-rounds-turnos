"""The ONE mapping from a refusal of the booking POST to what the chat says.

`booking_create.create_request` refuses in three shapes: a code with the
server's own remedy (`detalle` + `accion`: the active-turno limit, the age
range, the booking horizon, the full day, the animal steps...), a bare code
about the TIME (`turno_tomado`, `turno_medico_tomado`, `turno_ya_paso`), and a
sentence (`_catalog_error`, a malformed slot). The wizard shows the first as
its explanation and its link and sends the second back to the grid
(`service.mjs`). The chat does the same here, for every code, in the
conversation's language — a code nobody mapped gets the generic remedy, the
service's own booking page — and never prints a code (usability round 33, J1:
«limite_turnos_activos» reached the patient).

The result is the tool's: `{"error": <sentence>, "accion": {"texto", "url"}}`
(`chat_tools._enlaces_de_cuenta` turns `accion` into the answer's link) or,
for a time that went, `{"error", "horario_no_disponible", "turnos_disponibles"}`
(`chat_agent._confirmed_turn` writes `chat_tools.slot_gone_remedy` from it).
"""
import re
from urllib.parse import quote

from app.core import i18n

# The refusals about the TIME picked: the chat answers with the next free
# times of the same service (`slot_gone_remedy`), as the wizard goes back to
# its grid. Everything else is answered with the server's own remedy.
SLOT_GONE = frozenset(("turno_tomado", "turno_medico_tomado", "turno_ya_paso"))

_RE_CODE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")


def is_code(valor):
    """True for a machine code («limite_turnos_activos»), never a sentence."""
    return bool(_RE_CODE.match(str(valor or "").strip()))


def _service_link(sid):
    return "/service/" + quote(str(sid or ""), safe="") + "/book"


def _action(accion):
    """The server's next step as a link of the site, or None."""
    if not isinstance(accion, dict):
        return None
    texto = str(accion.get("texto") or "").strip()
    url = str(accion.get("url") or "").strip()
    if texto and url.startswith("/") and not is_code(texto):
        return {"texto": texto, "url": url}
    return None


def booking_refusal(respuesta, sid, nombre, slot_gone, lang=None):
    """The chat's answer to a refusal `respuesta` of the booking POST for
    service `sid` (named `nombre` in the conversation's language).
    `slot_gone()` builds the time-gone shape. Never returns a code."""
    respuesta = respuesta if isinstance(respuesta, dict) else {}
    codigo = str(respuesta.get("codigo") or respuesta.get("error") or "").strip()
    detalle = str(respuesta.get("detalle") or "").strip()
    if codigo in SLOT_GONE:
        return slot_gone()
    generico = {"texto": nombre or str(sid or ""), "url": _service_link(sid)}
    if detalle and not is_code(detalle):
        out = {"error": detalle, "remedio": True}
        out["accion"] = _action(respuesta.get("accion")) or generico
        return out
    error = str(respuesta.get("error") or "").strip()
    if error and not is_code(error):
        # already a sentence of the server's (`_catalog_error`, a malformed slot)
        return {"error": error, "remedio": True, "accion": generico}
    return {"error": i18n.t_or("ai.booking.refused_generic",
                               "No se pudo pedir este turno desde el chat. Pedilo en la página de {service}.",
                               lang, service=nombre or sid),
            "remedio": True, "accion": generico}
