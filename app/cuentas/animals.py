"""cuentas/animals.py — the animals of a patient account (Zoonosis).

A person who books a Zoonosis service (castration, vaccine) says WHICH animal it is. The animals live
on the account (`patient_animals`), apart from the people: they are never dependents, never appear in
a clinical screen and never go to HSI. The booking copies the animal's data into the request
(`booking_requests.animal`), so the desk reads it there; the account keeps the list to choose from.

  GET  /api/account/animals          the account's animals
  POST /api/account/animals          adds one (no `id`) or edits the account's own (`id`)
  POST /api/account/animals/delete   takes one off the list

`_*_core(usuario, ...)` take the already-resolved account and return a `native_result.Result`.
"""
from app.core import db_animals
from app.core import i18n
from app.cuentas.native_result import Result

SPECIES = ("perro", "gato", "otro")
_SEX_CODE = {"macho": "M", "hembra": "F"}
MAX_ANIMALS = 12


def _err(key, fallback, status=400):
    return Result.json({"error": i18n.t_or(key, fallback, i18n.active())}, status=status)


def _number(raw):
    """A positive float from a form value («12,5» too), None when empty; ValueError when not a number."""
    text = str(raw if raw is not None else "").strip().replace(",", ".")
    if not text:
        return None
    value = float(text)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(text)
    return value


def _clean(body):
    """`(column_values, None)` of a valid animal body, or `(None, Result)` naming what to fix."""
    species = str(body.get("especie") or "perro").strip().lower()
    if species not in SPECIES:
        return None, _err("account.animals.error.species", "Elegí si es perro, gato u otro animal")
    name = " ".join(str(body.get("nombre") or "").split())[:40]
    if not name:
        return None, _err("account.animals.error.name", "Escribí el nombre del animal")
    breed = " ".join(str(body.get("raza") or "").split())[:60]
    sex_raw = str(body.get("sexo") or "").strip().lower()
    if sex_raw and sex_raw not in _SEX_CODE:
        return None, _err("account.animals.error.sex", "Elegí macho o hembra")
    try:
        age = _number(body.get("edad_anios"))
        months = _number(body.get("edad_meses"))
        weight = _number(body.get("peso_kg"))
        height = _number(body.get("altura_cm"))
    except ValueError:
        return None, _err("account.animals.error.number", "Revisá la edad, el peso o la altura: tienen que ser números")
    if months is None and age is not None and 0 < age < 1:
        months = age * 12  # «0,5» años typed by hand is six months, not «menos de 1 año»
    if months is not None and months >= 24:
        age, months = months / 12, None  # from two years on the age is told in years
    if months is not None:
        age = None
    if (age is not None and not 0 <= age <= 30) or (months is not None and months < 0):
        return None, _err("account.animals.error.age", "Revisá la edad: tiene que estar entre 0 y 30 años")
    birth_year, birth_month = db_animals.birth_of(
        int(age) if age is not None else None, int(round(months)) if months is not None else None)
    if weight is not None and not 0 < weight <= 150:
        return None, _err("account.animals.error.weight", "Revisá el peso: tiene que estar entre 0,1 y 150 kg")
    if height is not None and not 0 < height <= 120:
        return None, _err("account.animals.error.height", "Revisá la altura: tiene que estar entre 1 y 120 cm")
    return {
        "species": species,
        "name": name,
        "breed": breed,
        "sex": _SEX_CODE.get(sex_raw),
        "birth_year": birth_year,
        "birth_month": birth_month,
        "weight_kg": round(weight, 1) if weight is not None else None,
        "height_cm": int(round(height)) if height is not None else None,
        "neutered": body.get("castrado") is True,
    }, None


def service_label(sid):
    """The service's name in the visitor's language (the translation cache of the pack's `servicios`,
    never a model call); the pack's own name when the cache has none. The wire value `servicio` stays
    the id."""
    from app.patient_web import catalog
    name = catalog.service_name(sid)
    svc = catalog.service_by_id(sid)
    if not (svc and svc.get("nombre")):
        return name
    try:
        # The one cached name, read straight from the cache: `pack_l10n.localize` memoizes a whole kind
        # per language, and a one-row call would replace the full list's entry on every animal.
        from app.core import pack_l10n, translate
        ident = str(svc.get("id") or svc.get("slug") or svc["nombre"])
        return translate.cached_text(pack_l10n.key("servicios", ident, "nombre"), svc["nombre"],
                                     i18n.active(), pack_lang=translate.pack_language()) or name
    except Exception:  # noqa: BLE001 — the list of animals never breaks over a translation
        return name


def _booking_ahead(b):
    """A booking of the animal still ahead as its row in «Mis animales» shows it: the service by its
    name and what to bring, from the service's own guide for animals (none written — nothing)."""
    from app.patient_web import catalog
    llevar = []
    try:
        from app.modules.turnos import prep_model
        from app.patient_web import site_preparation
        svc = catalog.service_by_id(b["servicio"])
        guide = site_preparation.prep_for_service(svc) if svc else None
        llevar = prep_model.traer(guide) if guide else []
    except Exception:  # noqa: BLE001 — the list of animals never breaks over a guide
        llevar = []
    return dict(b, servicio_nombre=service_label(b["servicio"]), llevar=llevar)


def _animal_services(services):
    """The catalog services an animal can be booked for: those of a centre that sees animals, never a
    walk-in one (walk-in never offers appointments, except the same-day opening), never one under an
    active notice of its page («Vacuna antirrábica temporalmente no disponible»: the primary button
    would lead to what the page itself says to check first). Filtered once per request, before the
    animals."""
    from app.modules.turnos import animal_booking
    from app.patient_web import catalog
    from app.patient_web import site_catalog
    try:
        notices = site_catalog._announcements()
    except Exception:  # noqa: BLE001 — an unreadable notices file hides no service
        notices = []
    return [s for s in services if animal_booking.is_animal_service(s)
            and (s.get("modo") not in catalog._NO_APPOINTMENT_MODES or s.get("apertura_mismo_dia"))
            and not site_catalog.service_announcements(s, notices)]


def _bookable(animal, open_ids, services):
    """The one service «Mis animales» offers to book this animal for: of the animal services
    (`_animal_services`), one of its species (or for any) with no open booking of its own; castration
    first while it is not neutered, else the first other. None when nothing fits. The same three
    conditions the wizard's step and the server's guard apply (`animalesDelPaso`, `animal_booking`)."""
    from app.modules.turnos import animal_booking
    fits = [s for s in services
            if s.get("id") not in open_ids
            and animal_booking._service_species(s) in ("", animal.get("especie"))
            and not (animal_booking.is_castration(s) and animal.get("castrado"))]
    fits.sort(key=lambda s: not animal_booking.is_castration(s))
    if not fits:
        return None
    from app.patient_web import catalog
    return {"servicio": fits[0]["id"], "servicio_nombre": service_label(fits[0]["id"])}


def _card_rows(owner, ids):
    """`{request id: public row}` of the given requests of the account, the projection «Mis turnos»
    reads (`booking_patient.patient_rows`), read once for the whole list. Empty when it cannot be read:
    the turn is still named from its own booking."""
    try:
        from app.modules.turnos import booking_patient
        return {r["id"]: r for r in booking_patient.patient_rows(owner, only_ids=ids) if isinstance(r.get("id"), int)}
    except Exception:  # noqa: BLE001 — the list of animals never breaks over the requests' rows
        return {}


def _animals_core(usuario):
    from app.modules.turnos import animal_questions
    owner = usuario["dni"]
    animals = db_animals.list_animals(owner)
    answers = db_animals.last_answers(owner, [a["id"] for a in animals])
    open_now = db_animals.open_services(owner)
    ahead = db_animals.open_bookings(owner)
    try:
        from app.patient_web import catalog
        services = _animal_services(catalog.services()) if animals else []
    except Exception:  # noqa: BLE001 — the list of animals never breaks over the catalog
        services = []
    ids = {b["id"] for a in animals for b in ahead.get(a["id"], [])}
    cards = _card_rows(owner, ids) if ids else {}
    for a in animals:
        a["reservar"] = _bookable(a, open_now.get(a["id"], []), services)
        a["respuestas"] = answers.get(a["id"], {})
        a["servicios_abiertos"] = open_now.get(a["id"], [])
        # Each turn ahead as the appointment card draws it in «Mis turnos» (the same public row: center,
        # room, doctor, the time held), plus this list's own service name and what to bring.
        a["turnos"] = [dict(cards.get(b["id"]) or {}, **_booking_ahead(b)) for b in ahead.get(a["id"], [])]
    return Result.json({"animales": animals, "preguntas": animal_questions.load()})


def _save_animal_core(usuario, body):
    values, refusal = _clean(body)
    if refusal is not None:
        return refusal
    owner = usuario["dni"]
    animal_id = body.get("id")
    if animal_id in (None, ""):
        if len(db_animals.list_animals(owner)) >= MAX_ANIMALS:
            return _err("account.animals.error.too_many",
                        "Llegaste al máximo de animales en tu cuenta. Quitá uno que ya no uses.", 409)
        saved = db_animals.save_animal(owner, values)
    else:
        # A neutered animal stays neutered: the form of an edit cannot undo what the visit recorded.
        before = db_animals.get_animal(owner, animal_id)
        if before is None:
            return _err("account.animals.error.not_found", "No encontramos ese animal en tu cuenta", 404)
        if before["castrado"] and before["castrado_en"]:
            values["neutered"] = True
        saved = db_animals.save_animal(owner, values, animal_id)
    if saved is None:
        return _err("account.animals.error.not_found", "No encontramos ese animal en tu cuenta", 404)
    return Result.json({"ok": True, "animal": saved})


def _delete_animal_core(usuario, body):
    if db_animals.get_animal(usuario["dni"], body.get("id")) is None \
            or not db_animals.remove_animal(usuario["dni"], body.get("id")):
        return _err("account.animals.error.not_found", "No encontramos ese animal en tu cuenta", 404)
    return Result.json({"ok": True})
