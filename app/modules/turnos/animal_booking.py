"""turnos/animal_booking.py — the animal of a patient's booking at a «mascotas» center (Zoonosis).

`resolve(b)` is the `_step_animal` of `booking_create`: it takes the account's animal named by
`animal_id`, refuses the bookings that make no sense (an animal of another species than the service's,
an animal that is already neutered booked for the castration service, a second open booking of the same
animal and service) with the next concrete step,
and returns the copy the request keeps. `after_visit(row)` marks an animal neutered once its castration
visit happened. A service is the castration one when its catalog entry says `"castracion": true`.
"""
from urllib.parse import quote

from app.core import db_animals
from app.core import i18n
from app.modules.turnos import animal_questions
from app.modules.turnos import booking_requests as bkr
from app.modules.turnos import prep_model

_ACCOUNT_ANIMALS = "/account#animales"


def is_animal_service(servicio):
    from app.patient_web import catalog
    return bool(catalog.center_animals((servicio or {}).get("centro")))


def is_castration(servicio):
    return bool((servicio or {}).get("castracion"))


def snapshot(animal, owner_dni=None):
    """The copy a request keeps of the account's animal (the account's own row may change later). The age
    is kept as a number: the desk reads it in its own language, never the patient's."""
    out = {"animal_id": animal["id"], "especie": animal["especie"].capitalize(), "nombre": animal["nombre"]}
    if owner_dni:
        out["owner_dni"] = owner_dni
    if animal.get("raza"):
        out["raza"] = animal["raza"]
    if animal.get("sexo"):
        out["sexo"] = animal["sexo"]
    if animal.get("edad_anios") is not None:
        out["edad_anios"] = animal["edad_anios"]
    if animal.get("edad_meses") is not None:
        out["edad_meses"] = animal["edad_meses"]
    if animal.get("peso_kg") is not None:
        out["peso_kg"] = animal["peso_kg"]
    if animal.get("altura_cm") is not None:
        out["altura_cm"] = animal["altura_cm"]
    return out


def _refusal(code, detail, action_text, action_url, status=409):
    return status, {"error": code, "detalle": detail, "accion": {"texto": action_text, "url": action_url}}


def _service_species(servicio):
    """The species a service is for, from its catalog field `especie` and nothing else; "" when the
    catalog does not say (then any animal may book it)."""
    especie = str((servicio or {}).get("especie") or "").strip().lower()
    return especie if especie in prep_model.ESPECIES else ""


def _service_for_species(servicio, especie):
    """The same center's service of the same kind for `especie` (castration for castration), or None."""
    from app.patient_web import catalog
    for otro in catalog.services() or []:
        if (isinstance(otro, dict) and otro.get("centro") == servicio.get("centro")
                and otro.get("id") != servicio.get("id")
                and is_castration(otro) == is_castration(servicio)
                and _service_species(otro) == especie):
            return otro
    return None


def _wrong_species(servicio, animal, servicio_id, lang):
    """«Castración de gato no es para Rocky.» — one short sentence (the wizard never offers an animal of
    another species, so this answers a direct POST) and one action: the same kind of service for the
    animal's species at the same center when there is one, else back to this service's step."""
    detail = i18n.t_or("booking.error.animal_wrong_species", "{servicio} no es para {nombre}.", lang,
                       servicio=servicio.get("nombre") or "", nombre=animal["nombre"])
    # A neutered animal sent from one castration to the other would only meet a second refusal there.
    otro = (None if is_castration(servicio) and animal.get("castrado")
            else _service_for_species(servicio, animal["especie"]))
    if otro:
        return _refusal("animal_otra_especie", detail,
                        i18n.t_or("booking.error.animal_wrong_species_action", "Pedir {servicio}", lang,
                                  servicio=otro.get("nombre") or ""),
                        f"/service/{quote(str(otro['id']), safe='')}", 400)
    return _refusal("animal_otra_especie", detail,
                    i18n.t_or("booking.error.animal_choose_other_action", "Elegir otro animal", lang),
                    f"/service/{quote(str(servicio_id), safe='')}", 400)


def _already_neutered(animal, servicio_id, lang):
    """«Luna ya está castrada.» and «Elegir otro animal»: one short sentence, agreeing with the
    animal's sex, and nothing else. The wizard never offers a neutered animal for castration, so this
    answers a direct POST or a list gone stale in another tab; nobody needs it explained (Ivan,
    2026-11-28). The action leads back to the service, where the step offers only what fits."""
    key, text = (("booking.error.animal_neutered_f", "{nombre} ya está castrada.")
                 if animal.get("sexo") == "hembra"
                 else ("booking.error.animal_neutered", "{nombre} ya está castrado."))
    return _refusal("animal_ya_castrado", i18n.t_or(key, text, lang, nombre=animal["nombre"]),
                    i18n.t_or("booking.error.animal_choose_other_action", "Elegir otro animal", lang),
                    f"/service/{quote(str(servicio_id), safe='')}")


def resolve(b):
    """`(answer, animal)`: `answer` is None to go on, else the `(status, body)` that ends the booking."""
    servicio = bkr._service_full(b.servicio_id) or {}
    if not is_animal_service(servicio):
        return None, None
    lang = i18n.active()
    animal = db_animals.get_animal(b.solicitante_dni, b.body.get("animal_id"))
    if animal is None:
        return _refusal(
            "animal_requerido",
            i18n.t_or("booking.error.animal_required",
                      "Elegí tu animal, o agregalo en tu cuenta, para pedir este turno.", lang),
            i18n.t_or("booking.error.animal_required_action", "Agregar mi animal", lang),
            _ACCOUNT_ANIMALS, 400), None
    especie = _service_species(servicio)
    if especie and animal["especie"] != especie:
        return _wrong_species(servicio, animal, b.servicio_id, lang), None
    if is_castration(servicio) and animal["castrado"]:
        return _already_neutered(animal, b.servicio_id, lang), None
    if db_animals.open_request_of(b.solicitante_dni, animal["id"], b.servicio_id):
        return _refusal(
            "animal_con_turno",
            i18n.t_or("booking.error.animal_has_booking",
                      "{nombre} ya tiene un turno pedido para este servicio. "
                      "Para cambiarlo, cancelalo en Mis turnos y pedí uno nuevo.",
                      lang, nombre=animal["nombre"]),
            i18n.t_or("booking.error.active_limit_action", "Mis turnos", lang),
            "/account#turnos"), None
    snap = snapshot(animal, b.solicitante_dni)
    if is_castration(servicio):
        answers, missing = animal_questions.answers_for(animal, b.body.get("respuestas"))
        if answers is None:
            return _refusal(
                "pregunta_sin_responder",
                i18n.t_or("booking.error.question_unanswered",
                          "Falta responder: {pregunta}", lang, pregunta=missing),
                i18n.t_or("booking.error.question_unanswered_action", "Volver a las preguntas", lang),
                "", 400), None
        if answers:
            snap["respuestas"] = answers
    return None, snap


def after_visit(row):
    """The booking `row` (wire shape, with its `animal`) was attended: a castration visit marks the animal
    neutered. Safe on any row — it does nothing when there is no animal or the service is not castration."""
    animal = (row or {}).get("animal")
    if not isinstance(animal, dict) or not animal.get("animal_id"):
        return False
    servicio = bkr._service_full(row.get("servicio_id")) or {}
    if not (is_animal_service(servicio) and is_castration(servicio)):
        return False
    owner = animal.get("owner_dni") or row.get("dni")
    return bool(owner and db_animals.mark_neutered(owner, animal["animal_id"]))
