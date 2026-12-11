"""person_names.py - a doctor's name names a person, not a job (2026-11-19).

Staff typed «Tecnica/o» as a doctor's name on the municipal installation:
the public lists then offered a turno «con Tecnica/o». One rule, called by
`catalog._validate_doctor`, so the panel (create, edit, the doctor's own
onboarding) and the CSV/Excel import refuse the same names:

- at least two words with letters (first name and surname);
- no «/» (the «o/a» of a job title) and no full stop at the end;
- not a specialty of the catalog, and not made only of job and filler words
  («Técnico/a», «Administrativo», «Enfermería», «Medicina general»).

A pack's generic role entry (`rol: true`, «Enfermería») is not a person and
is never checked here. An empty name is the «falta nombre» rule's business.
"""

from app.core import text_fold

# The refusal `catalog.validate` returns; the panel maps it to the name field
# and the import to its row text — never shown raw.
NOT_A_PERSON = "nombre_no_es_persona"

# Words of a job, a place or a title. A name made ONLY of these is a role;
# one real first name or surname among them makes it a person's.
_ROLE_WORDS = frozenset((
    "tecnico", "tecnica", "tecnicos", "tecnicas", "tecnicoa", "tecnicao",
    "administrativo", "administrativa", "administrativos", "administracion",
    "enfermero", "enfermera", "enfermeros", "enfermeras", "enfermeria",
    "medico", "medica", "medicos", "medicas", "medicina", "general",
    "doctor", "doctora", "dr", "dra", "lic", "licenciado", "licenciada",
    "profesional", "profesionales", "especialista", "residente", "residentes",
    "guardia", "consultorio", "servicio", "turno", "turnos", "equipo", "personal",
    "staff", "atencion", "primaria", "externo", "externa", "interno", "interna",
    "de", "del", "en", "la", "las", "el", "los", "y", "e", "o", "a",
))


def _key(text):
    return text_fold.fold_words(text)


def problem(name, specialties=()):
    """`NOT_A_PERSON` when `name` (non-empty) does not read as a person's name, else None.
    `specialties` are the catalog's specialty names (an «Electrocardiograma» is not a person)."""
    name = str(name or "").strip()
    if not name:
        return None
    if "/" in name or name.endswith("."):
        return NOT_A_PERSON
    words = [w for w in name.split() if any(c.isalpha() for c in w)]
    if len(words) < 2:
        return NOT_A_PERSON
    key = _key(name)
    specialty_keys = {_key(s) for s in specialties if s}
    if key in specialty_keys:
        return NOT_A_PERSON
    # A specialty's words count as job words: «Técnico en Radiología».
    job_words = _ROLE_WORDS.union(*(k.split() for k in specialty_keys))
    if all(w in job_words for w in key.split()):
        return NOT_A_PERSON
    return None
