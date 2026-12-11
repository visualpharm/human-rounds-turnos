"""The page the site's chat is opened on (usability round 39, D1).

The widget lives on every page of the patient site, but before this round it
sent only the message: opened on a service page after a conversation about
another service, «¿y el jueves 10?» was answered with the saved
conversation's service — the patient on the Kinesiología page got Cardiología
cards.

Now the widget sends the page it is on with each message
(`pagina: {servicio_id, solicitud_id}` — the service of the page, and the
request just created on it, when there is one), read once by the API
(`from_body`) and kept for the turn (`turn`). For that message:

- the page's service is the subject of the slot search whenever it differs
  from the conversation's (`subject`): a search the model made for the
  conversation's service, or one with no service at all, is the page's
  service — unless the message itself names another service, which always
  wins; a date the message names is read by the search as always, now over
  the page service's slots;
- the model is told the page (`prompt_block`), and the request just created
  there only when it is the account's own or of one in its care;
- a service the patient chose on this page (named in a message written on
  it) stays the subject of the next messages there: the slot search keeps
  the page it was made on (`chat_slot_state`), and the page stops
  redirecting after that choice (code review of round 39, finding 1). A
  code-made search of a fixed service is never redirected (finding 2).

Round 40 (J1): the redirect held only while the conversation's search was
fresh and only over a model that searched. The conversation's service is now
also the one of the last cards it showed, however old, and of the proposal
waiting (`_conversation_services`); and the first message written on a page
after a conversation about another service, when it names a day or a date
and no other service, is answered by the code over the page's service
(`switched`, `chat_agent._page_day_turn`) — the model that repeated the cards
it had shown answered for the other service, the date ignored. A proposal of
the other service waiting is retired by that answer.

Code review of round 40 (1): the choice made on a page held only while its
search was fresh, while the cards counted however old — twelve minutes later
the page took the choice back. The cards shown keep the page they were shown
on, and the one service they showed there is the choice, with no time limit
(`_chosen_by_the_cards`).

No page (WhatsApp, the MCP, an old widget) changes nothing.
"""
import contextlib
import contextvars
import re

# the page of the turn being answered
_PAGE = contextvars.ContextVar("chat_page", default=None)

_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,119}$")


def from_body(body):
    """`{servicio_id, solicitud_id}` of the request body's `pagina`, only the
    well-formed fields, or None when nothing usable came (an unknown service
    is dropped later, by `turn`)."""
    raw = (body or {}).get("pagina") if isinstance(body, dict) else None
    if not isinstance(raw, dict):
        return None
    out = {}
    sid = raw.get("servicio_id")
    if isinstance(sid, str) and _ID.match(sid):
        out["servicio_id"] = sid
    rid = raw.get("solicitud_id")
    if isinstance(rid, int) and not isinstance(rid, bool) and 0 < rid < 2 ** 31:
        out["solicitud_id"] = rid
    return out or None


@contextlib.contextmanager
def turn(pagina, canal=None, clave=None):
    """The block of one chat turn opened on `pagina` (`from_body`'s shape):
    a service the catalog does not know is no page service. A service the
    patient chose on this same page before (the conversation's slot search,
    made on it for another service, `chat_slot_state.save(pagina=)`) is kept
    as `elegido`: the page stops redirecting after that choice (code review
    of round 39, finding 1); so is the one service of the last cards shown
    on this page, once that search expired (`_chosen_by_the_cards`, code
    review of round 40, 1)."""
    page = {k: v for k, v in (pagina.items() if isinstance(pagina, dict) else ()) if k != "elegido"}
    if page.get("servicio_id"):
        try:
            from app.patient_web import site_catalog
            if not site_catalog._service_by_id(page["servicio_id"]):
                page.pop("servicio_id")
        except Exception:  # noqa: BLE001 — an unread catalog: no page service
            page.pop("servicio_id")
    if page.get("servicio_id") and canal and clave:
        from app.modules.chat import chat_slot_state
        estado = chat_slot_state.load(canal, clave)
        elegido = str(estado.get("servicio_id") or "")
        if elegido and elegido != page["servicio_id"] and estado.get("pagina") == page["servicio_id"]:
            page["elegido"] = elegido
        else:
            page.update(_chosen_by_the_cards(canal, clave, page["servicio_id"]))
    token = _PAGE.set(page or None)
    try:
        yield
    finally:
        _PAGE.reset(token)


def _chosen_by_the_cards(canal, clave, pagina):
    """`{"elegido": sid}` when the conversation's last answer with slot cards
    was given on this same page and showed one other service only: the
    choice the cards show stands with them, however old — the search it came
    from expires in minutes, the cards do not (code review of round 40, 1).
    {} otherwise."""
    from app.modules.chat import chat_store
    try:
        respuestas = chat_store.chat_shown_slots(canal, clave, 1) or []
    except Exception:  # noqa: BLE001 — unknown: nothing shown
        return {}
    if not respuestas or respuestas[0].get("pagina") != pagina:
        return {}
    servicios = {_card_service(c) for c in respuestas[0].get("slots") or [] if isinstance(c, dict)}
    servicios.discard("")
    if len(servicios) != 1 or pagina in servicios:
        return {}
    return {"elegido": servicios.pop()}


def service():
    """The id of the service page the turn's message was written on, or ""."""
    return str((_PAGE.get() or {}).get("servicio_id") or "")


def _card_service(card):
    """The service id of a slot card shown: its own, else read off its link."""
    if card.get("servicio_id"):
        return str(card["servicio_id"])
    m = re.match(r"/service/([^/?#]+)/book", re.sub(r"^https?://[^/]+", "", str(card.get("href") or "")))
    return m.group(1) if m else ""


def _conversation_services(canal, clave):
    """The services the saved conversation is about: its fresh slot search,
    the booking proposal waiting, and the services of the slot cards of its
    last answer that showed any, however old (usability round 40, J1: the
    cards shown on the home page ten minutes before, or an hours answer the
    model only repeats, are still the conversation's service). Empty when
    none or off a conversation."""
    from app.modules.chat import chat_slot_state, chat_store
    if not canal or not clave:
        return set()
    servicios = {str(chat_slot_state.load(canal, clave).get("servicio_id") or "")}
    try:
        propuesta = chat_store.chat_metadata_get(canal, clave, "booking_proposal") or {}
    except Exception:  # noqa: BLE001 — unknown: no proposal
        propuesta = {}
    servicios.add(str((propuesta.get("args") or {}).get("service_id") or ""))
    try:
        respuestas = chat_store.chat_shown_slots(canal, clave, 1)
    except Exception:  # noqa: BLE001 — unknown: nothing shown
        respuestas = []
    for respuesta in respuestas or []:
        servicios |= {_card_service(c) for c in respuesta.get("slots") or [] if isinstance(c, dict)}
    servicios.discard("")
    return servicios


def switched(canal, clave, mensaje):
    """The page's service when this message is the first one written on its
    page after a conversation about another service: the turn has a page
    service, the patient did not choose another one on this page (`turn`'s
    `elegido`), the conversation is about other services only
    (`_conversation_services`), and the message names no other service.
    "" otherwise. A day named in such a message is answered by the code over
    the page's service (`chat_agent._page_day_turn`, usability round 40, J1)."""
    pagina = service()
    if not pagina or (_PAGE.get() or {}).get("elegido"):
        return ""
    servicios = _conversation_services(canal, clave)
    if not servicios or pagina in servicios:
        return ""
    from app.modules.chat import chat_tools
    if chat_tools.names_another_service(mensaje, {"args": {"service_id": pagina}}):
        return ""
    return pagina


def subject(sid, canal, clave, mensaje, fijo=False):
    """The service a slot search of this turn is for: the page's service when
    the turn has one that differs from the conversation's, and the search
    asked for no service or for the conversation's own; `sid` otherwise, and
    always when the message names another service than the page's. Never
    the page's (code review of round 39):

    - `fijo`: a code-made search of a service the code fixed (finding 2);
    - after the patient chose another service on this page (`turn`'s
      `elegido`): a search with no service is that one (finding 1)."""
    pagina = service()
    sid = str(sid or "")
    if not pagina or sid == pagina or (fijo and sid):
        return sid
    elegido = str((_PAGE.get() or {}).get("elegido") or "")
    if elegido:
        return sid or elegido
    from app.modules.chat import chat_tools
    if chat_tools.names_another_service(mensaje, {"args": {"service_id": pagina}}):
        return sid
    if not sid:
        return pagina
    # the conversation's service, even once its search expired or when it
    # was only shown (usability round 40, J1)
    return pagina if sid in _conversation_services(canal, clave) else sid


def _own_request(usuario, rid):
    """The request `rid` when it is the signed-in account's own or of one in
    its care (`chat_tools._person_of_the_account`), else None."""
    from app.core import ids as _ids
    from app.modules.chat import chat_store, chat_tools
    titular = _ids.dni((usuario or {}).get("dni"))
    if not titular or not rid:
        return None
    try:
        fila = chat_store.get_booking_request(rid)
    except Exception:  # noqa: BLE001 — unread: not named
        return None
    if not fila:
        return None
    dni = _ids.dni(fila.get("dni"))
    if dni == titular or _ids.dni(fila.get("solicitante_dni")) == titular:
        return fila
    return fila if chat_tools._person_of_the_account(titular, dni) is not None else None


def prompt_block(usuario):
    """The system note naming the page the message was written on, or ""."""
    page = _PAGE.get() or {}
    sid = page.get("servicio_id")
    if not sid:
        return ""
    from app.modules.chat import chat_tools
    from app.patient_web import site_catalog
    s = site_catalog._service_by_id(sid) or {}
    idioma = chat_tools._idioma_activo()
    nombre = chat_tools.nombre_servicio(s, idioma) or sid
    elegido = page.get("elegido")
    if elegido:
        # the patient already chose another service on this page: that choice
        # stands (code review of round 39, finding 1)
        otro = chat_tools.nombre_servicio(site_catalog._service_by_id(elegido) or {}, idioma) or elegido
        nota = ("\n\nThe patient wrote this message on the page of the service "
                f"{nombre} (service_id {sid}), but on this page they already asked "
                f"about {otro} (service_id {elegido}). Unless the message names "
                f"another service, it is still about {otro}: search its slots "
                f"(available_appointments with service_id {elegido}).")
    else:
        nota = ("\n\nThe patient wrote this message on the page of the service "
                f"{nombre} (service_id {sid}). Unless the message names another "
                "service, this message is about that service, even when the "
                "conversation so far was about another one: search its slots "
                f"(available_appointments with service_id {sid}) when the message "
                "asks for appointments. A message that only tells something — a "
                "symptom, what happened on a day — asks for no slots: answer it, "
                "do not search.")
    if page.get("solicitud_id") and _own_request(usuario, page["solicitud_id"]):
        nota += (f" On that page the patient has just made request #{page['solicitud_id']}: "
                 "a question about «the turno» or «my request» is about that one "
                 "(look it up with my_requests).")
    return nota
