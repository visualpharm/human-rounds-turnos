"""turnos/animal_questions.py — the few questions a person answers before booking a castration (Zoonosis).

Zoonosis' desk used to ask them on the phone («¿hace cuánto tuvo cría?»: a bitch is not castrated until
60 days after the birth, and some people invent the answer to get the turn). The questions are asked in
the booking step, WITHOUT hinting the answer (ranges, never «¿pasaron 60 días?»), and the answer travels
with the request: the staff reads it in the request and in the turn card and decides. Nothing is refused
by the answer itself — the patient never sees an automatic «no» (decision log 2026-11).

The set is the one the Zoonosis admin edits (text, options, for whom: species, sex); the default set below
is kept in `catalog` (type `zoo`, id `questions`) once edited. Only the castration service asks them.
"""
from app.core import db_catalog

DOC_TYPE, DOC_ID = "zoo", "questions"
MAX_QUESTIONS = 6
MAX_OPTIONS = 8
_SPECIES = ("perro", "gato", "otro")
_SEXES = ("macho", "hembra")

DEFAULT_QUESTIONS = [
    {"id": "cria", "texto": "¿Hace cuánto tuvo cría?", "requerida": True,
     "opciones": ["Nunca", "Menos de 2 meses", "De 2 a 6 meses", "Más de 6 meses", "No sé"],
     "especies": [], "sexos": ["hembra"]},
    {"id": "celo", "texto": "¿Está en celo o preñada ahora?", "requerida": True,
     "opciones": ["No", "En celo", "Preñada", "No sé"],
     "especies": [], "sexos": ["hembra"]},
    {"id": "salud", "texto": "¿Toma algún medicamento o tiene alguna enfermedad?", "requerida": True,
     "opciones": ["No", "Sí", "No sé"],
     "especies": [], "sexos": []},
]


def load():
    """The questions in force: the Zoonosis admin's set when it saved one, else the default."""
    try:
        row = db_catalog.catalog_get(DOC_TYPE, DOC_ID)
    except Exception:  # noqa: BLE001 — a down catalog degrades to the default set
        row = None
    items = ((row or {}).get("doc") or {}).get("preguntas")
    return [dict(q) for q in (items if isinstance(items, list) else DEFAULT_QUESTIONS)]


def _text(raw, limit):
    return " ".join(str(raw or "").split())[:limit]


def clean(items):
    """`(questions, None)` of an edited set, or `(None, message)` naming what to fix. Ids are kept (the
    answers of earlier requests quote their own text, so an edit never rewrites the past)."""
    if not isinstance(items, list) or len(items) > MAX_QUESTIONS:
        return None, "Hasta {n} preguntas".format(n=MAX_QUESTIONS)
    out, seen = [], set()
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            return None, "Revisá las preguntas"
        text = _text(raw.get("texto"), 140)
        def _list(v):
            return v if isinstance(v, list) else []
        options = [o for o in (_text(o, 60) for o in _list(raw.get("opciones"))) if o]
        if not text:
            return None, "Escribí el texto de cada pregunta"
        if not 2 <= len(options) <= MAX_OPTIONS:
            return None, "Cada pregunta lleva de 2 a {n} opciones".format(n=MAX_OPTIONS)
        qid = _text(raw.get("id"), 24) or "q{n}".format(n=i + 1)
        while qid in seen:
            qid += "x"
        seen.add(qid)
        out.append({"id": qid, "texto": text, "requerida": raw.get("requerida") is not False,
                    "opciones": options,
                    "especies": [s for s in _list(raw.get("especies")) if s in _SPECIES],
                    "sexos": [s for s in _list(raw.get("sexos")) if s in _SEXES]})
    return out, None


def save(items):
    questions, err = clean(items)
    if err:
        return None, err
    db_catalog.catalog_upsert(DOC_TYPE, DOC_ID, {"preguntas": questions})
    return questions, None


def applies(question, species, sex):
    """Whether `question` is asked for an animal of this species and sex (an empty list = everyone)."""
    species, sex = str(species or "").lower(), str(sex or "").lower()
    return (not question["especies"] or species in question["especies"]) \
        and (not question["sexos"] or sex in question["sexos"])


def for_animal(animal, questions=None):
    animal = animal or {}
    return [q for q in (load() if questions is None else questions)
            if applies(q, animal.get("especie"), animal.get("sexo"))]


def answers_for(animal, raw):
    """`(answers, None)` — the list the request keeps, each with its own question text and chosen option — or
    `(None, message)` when a required question has no valid option chosen. `raw` is `{question id: option}`."""
    raw = raw if isinstance(raw, dict) else {}
    out = []
    for q in for_animal(animal):
        chosen = str(raw.get(q["id"]) or "").strip()
        if not chosen:
            if q["requerida"]:
                return None, q["texto"]
            continue
        if chosen not in q["opciones"]:
            return None, q["texto"]
        out.append({"id": q["id"], "pregunta": q["texto"], "respuesta": chosen})
    return out, None
