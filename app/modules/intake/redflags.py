"""redflags.py — escáner determinístico de banderas rojas sobre las
RESPUESTAS DEL PACIENTE de la entrevista previa (modules/intake/).

Este es el PISO de seguridad bajo la lectura de la IA (analysis.py): una
regla acá sólo puede ESCALAR el triage, nunca bajarlo — analysis.py combina
`triage = more_urgent(evaluate(...)['triage'], triage_ia)`. Mismo contrato
que el prototipo hermano <workspace>/sana (specialties/cardiologia/
redflags.mjs), portado genérico (no específico de una especialidad: acá
sólo hay texto libre del chat, no un cuestionario estructurado por
especialidad como en el prototipo).

Cada regla exige que TODOS sus "conceptos" (grupos de frases alternativas)
aparezcan en la MISMA ORACIÓN del texto del paciente — evita falsos
positivos como "tuve fiebre la semana pasada, y ayer se me durmió una
pierna de estar sentado" (fiebre y "se durmió" en oraciones distintas no
arman el cuadro de meningismo). Precisión antes que recall: un ROJO falso
erosiona la confianza del médico en el sistema más rápido que un ROJO
perdido lo hace quedar mal (hay un médico leyendo esto antes de la
consulta, no es la única red de seguridad).
"""

import re

from app.core.text_fold import fold_words as _norm

TRIAGE_ORDER = ["ROJO", "NARANJA", "AMARILLO", "VERDE"]


def more_urgent(a, b):
    """El más urgente de los dos triages (ROJO > NARANJA > AMARILLO >
    VERDE). Tolerante a None/basura: un valor que no está en TRIAGE_ORDER
    se trata como "menos urgente que cualquier valor válido" — si el otro
    también es inválido, devuelve `b` (mismo desempate que el prototipo
    hermano)."""
    ia = TRIAGE_ORDER.index(a) if a in TRIAGE_ORDER else -1
    ib = TRIAGE_ORDER.index(b) if b in TRIAGE_ORDER else -1
    if ia == -1:
        return b
    if ib == -1:
        return a
    return a if ia <= ib else b


_COMA = "zzcoma"  # a comma survives normalisation as this word


def _sentences(text):
    """Oraciones (texto original, recortado) separadas por . ! ? o salto de
    línea — cada regla evalúa DENTRO de una oración, nunca a través de dos.
    Devuelve pares (original, palabras normalizadas); split ANTES de
    normalizar, porque _norm() convierte la puntuación en espacios y
    destruiría los separadores si se aplicara primero. A comma stays as the
    word `_COMA`: it bounds what a denial reaches (`_denied`)."""
    raw = [s.strip() for s in re.split(r"[.!?\n]+", str(text or "")) if s.strip()]
    return [(s, f" {_COMA} ".join(_norm(p) for p in re.split(r"[,;:]", s)).split()) for s in raw]


def _alt_words(alt):
    """(words, whole): the words of one alternative, and whether its last
    word must be the whole word. By default the last word is a prefix
    («dolor» reads «dolores», «paraliz» reads «paralizado»); an alternative
    written with a closing `$` is the exact word («pain$» is not «painted»,
    «numb$» is not «number»). The first word always starts a word."""
    whole = alt.endswith("$")
    return tuple(_norm(alt).split()), whole


def _hits(words, alternatives):
    """Every place one of `alternatives` appears in `words`, as (start, end)
    word positions."""
    out = []
    for alt in alternatives:
        frase, whole = _alt_words(alt)
        n = len(frase)
        if not n:
            continue
        for i in range(len(words) - n + 1):
            if tuple(words[i:i + n - 1]) != frase[:-1]:
                continue
            ultima = words[i + n - 1]
            if ultima == frase[-1] or (not whole and ultima.startswith(frase[-1])):
                out.append((i, i + n))
    return out


# A denial reaches forward from its word to the end of the clause: «no tuve
# dolor de pecho, falta de aire ni desmayos» denies all three, «no tengo
# fiebre y me duele el pecho» denies only the fever. «can't», «won't» are
# not here: they say what the patient cannot do («can't breathe»).
_NIEGA = frozenset((
    "no", "ni", "sin", "niego", "niega", "nunca", "jamas", "tampoco", "ningun", "ninguna",
    "not", "never", "without", "nor", "neither", "deny", "denies",
    "dont", "didnt", "doesnt", "havent", "hasnt", "hadnt", "isnt", "arent", "wasnt", "werent",
))
_NIEGA_T = frozenset(("don", "didn", "doesn", "haven", "hasn", "hadn", "isn", "aren", "wasn", "weren"))
_CORTA = frozenset((
    "pero", "aunque", "sino", "salvo", "excepto", "y", "e", "porque",
    "but", "although", "though", "however", "except", "and", "because",
))
# «no puedo caminar», «no aguanto», «not able to»: what the patient cannot
# do, never a denial of what follows.
_NO_NIEGA = frozenset((
    "puedo", "puede", "pude", "podia", "para", "paro", "aguanto", "soporto", "logro",
    "consigo", "duermo", "dormi", "como", "able", "sleeping", "eating",
    "se", "sabe", "know", "sure", "idea",  # «no sé», «not sure»: no finding denied
))
_ALCANCE = 12  # words a denial reaches at most
# After a comma the denial goes on only through a plain list («no fever,
# cough or pain»); a comma followed by one of these opens a new statement.
_TRAS_COMA = frozenset((
    "tengo", "tuve", "me", "siento", "estoy", "es", "hace", "desde", "si", "ahora", "hoy",
    "i", "my", "it", "im", "ive", "there", "yes", "since", "now", "today",
))


def _denied(words, propias):
    """Word positions a denial covers. `propias` are the hits of the rule
    being read: a denial word INSIDE one of them is part of the finding («no
    puedo respirar», «no siento», «i don't want to live»), not a denial."""
    dentro = set()
    for a, b in propias:
        dentro.update(range(a, b))
    negadas = set()
    for i, w in enumerate(words):
        es_t = w == "t" and i and words[i - 1] in _NIEGA_T
        if not (w in _NIEGA or es_t) or i in dentro:
            continue
        if i + 1 < len(words) and words[i + 1] in _NO_NIEGA:
            continue
        j = i + 1
        while j < min(len(words), i + 1 + _ALCANCE):
            if words[j] in _CORTA and j not in dentro:
                break
            if words[j] == _COMA and (j + 1 >= len(words) or words[j + 1] in _TRAS_COMA
                                      or words[j + 1] in _CORTA):
                break
            negadas.add(j)
            j += 1
    return negadas


def _rule_fires(words, rule):
    """True when every concept of `rule` appears in the sentence at least
    once outside a denial."""
    por_concepto = [_hits(words, alts) for alts in rule["concepts"]]
    if not all(por_concepto):
        return False
    negadas = _denied(words, [h for hits in por_concepto for h in hits])
    return all(any(a not in negadas for a, _b in hits) for hits in por_concepto)


# Cada regla: concepts = lista de "conceptos" (listas de frases
# alternativas); TODOS los conceptos deben aparecer en la misma oración
# para que la regla dispare. `because` = la oración original (recortada)
# que la disparó, así el médico ve el contexto, no sólo la etiqueta.
#
# The phrases come in Spanish and in English (2026-11-27): the demo's visitor
# interview runs without a model, so this scanner is the only thing that can
# route «chest pain and cannot breathe» to the emergency answer there.
_SIN_AIRE = ["falta de aire", "me falta el aire", "me ahogo", "no puedo respirar",
             "cuesta respirar", "dificultad para respirar",
             "can't breathe", "cannot breathe", "can not breathe",
             "short of breath", "shortness of breath", "trouble breathing",
             "hard to breathe", "difficulty breathing", "out of breath"]
_DOLOR = ["dolor", "duele", "pain$", "pains$", "painful$", "hurt"]

_RULES = [
    {
        "code": "dolor_pecho_reposo",
        "label": "Dolor torácico en reposo",
        "triage": "ROJO",
        "exams": ["ecg", "lab-troponina"],
        "concepts": [
            _DOLOR,
            ["pecho", "torax", "chest"],
            ["reposo", "sin hacer nada", "estando quieto", "quieto",
             "sentado sin moverme", "acostado sin moverme",
             "at rest", "resting", "doing nothing", "sitting still"],
        ],
    },
    {
        "code": "dolor_pecho_disnea",
        "label": "Dolor torácico con dificultad para respirar",
        "triage": "ROJO",
        "exams": ["ecg", "lab-troponina"],
        "concepts": [
            _DOLOR,
            ["pecho", "torax", "chest"],
            _SIN_AIRE,
        ],
    },
    {
        "code": "dolor_pecho_opresivo",
        "label": "Dolor torácico opresivo",
        "triage": "ROJO",
        "exams": ["ecg", "lab-troponina"],
        "concepts": [
            ["opresion", "opresivo", "aprieta", "como un peso", "apretado",
             "tightness", "squeezing", "crushing", "like a weight"],
            ["pecho", "torax", "chest"],
        ],
    },
    {
        "code": "falta_aire_reposo",
        "label": "Dificultad para respirar en reposo",
        "triage": "ROJO",
        "exams": ["ecg", "rx-torax"],
        "concepts": [
            _SIN_AIRE,
            ["reposo", "sin hacer nada", "estando quieto",
             "estando sentado", "estando acostado",
             "at rest", "resting", "doing nothing", "sitting still", "lying down"],
        ],
    },
    {
        "code": "sincope",
        "label": "Desmayo o pérdida de conocimiento",
        "triage": "NARANJA",
        "exams": ["ecg", "ecocardiograma"],
        "concepts": [
            ["desmaye", "me desmaye", "desmayo", "sincope",
             "perdi el conocimiento", "perdida de conocimiento",
             "quede inconsciente",
             "fainted", "passed out", "lost consciousness", "blacked out"],
        ],
    },
    {
        "code": "sangrado_abundante",
        "label": "Sangrado abundante",
        "triage": "NARANJA",
        "exams": [],
        "concepts": [
            ["sangrado abundante", "sangro mucho", "no para de sangrar",
             "hemorragia", "perdida de sangre importante",
             "heavy bleeding", "bleeding heavily", "bleeding a lot",
             "won't stop bleeding", "will not stop bleeding", "hemorrhage"],
        ],
    },
    {
        "code": "sangre_vomito_tos",
        "label": "Sangre al vomitar o al toser",
        "triage": "NARANJA",
        "exams": [],
        "concepts": [
            ["vomito sangre", "vomite sangre", "vomitando sangre",
             "vomito con sangre", "toso sangre", "tosi sangre",
             "tosiendo sangre", "escupo sangre", "sangre al toser",
             "vomiting blood", "vomited blood", "throwing up blood",
             "coughing up blood", "coughed up blood", "blood in my vomit",
             "vomit blood", "vomited some blood", "threw up blood",
             "threw up some blood", "throw up blood", "cough up blood",
             "coughing blood", "spitting blood", "spit up blood",
             "blood when i cough"],
        ],
    },
    {
        "code": "debilidad_medio_cuerpo",
        "label": "Debilidad o adormecimiento de un lado del cuerpo",
        "triage": "ROJO",
        "exams": [],
        "concepts": [
            ["mitad del cuerpo", "un lado del cuerpo", "lado derecho del cuerpo",
             "lado izquierdo del cuerpo", "medio cuerpo",
             "one side of my body", "half of my body",
             "left side of my body", "right side of my body"],
            ["debil", "sin fuerza", "no tengo fuerza", "dormid", "adormec",
             "no siento", "no puedo mover", "paraliz",
             "weak$", "weakness", "numb$", "numbness", "can't move", "cannot move", "can't feel",
             "cannot feel", "paralyzed", "paralysed"],
        ],
    },
    {
        "code": "signos_acv",
        "label": "Posibles signos de ACV (cara, brazo o habla)",
        "triage": "ROJO",
        "exams": [],
        "concepts": [
            ["se me durmio la cara", "boca torcida", "cara caida",
             "un brazo no me responde", "no puedo mover el brazo",
             "no puedo mover un lado", "se me traba la lengua",
             "hablo raro", "arrastro las palabras",
             "no puedo hablar bien",
             "face is drooping", "face drooping", "drooping face",
             "can't move my arm", "cannot move my arm",
             "can't move one side", "cannot move one side",
             "slurred speech", "slurring my words", "can't speak properly"],
        ],
    },
    {
        "code": "ideacion_suicida",
        "label": "Ideación suicida",
        "triage": "ROJO",
        "exams": [],
        "concepts": [
            ["quiero morirme", "me quiero morir", "no quiero vivir",
             "pense en matarme", "quiero matarme", "ganas de morir",
             "no vale la pena vivir",
             "i want to die", "want to kill myself", "going to kill myself",
             "thinking of killing myself", "i don't want to live", "i do not want to live", "i dont want to live","to end my life$", "ending my life$"],
        ],
    },
    {
        "code": "fiebre_rigidez_nuca",
        "label": "Fiebre con rigidez de nuca",
        "triage": "NARANJA",
        "exams": [],
        "concepts": [
            ["fiebre", "fever"],
            ["rigidez de nuca", "no puedo doblar el cuello", "cuello duro",
             "dolor al mover el cuello",
             "stiff neck", "can't bend my neck", "cannot bend my neck"],
        ],
    },
    {
        "code": "dolor_abdominal_severo",
        "label": "Dolor abdominal severo",
        "triage": "NARANJA",
        "exams": ["eco-abdominal"],
        "concepts": [
            ["dolor de panza", "dolor abdominal", "dolor de estomago",
             "dolor en la panza", "dolor en el abdomen",
             "stomach pain", "abdominal pain", "belly pain", "stomach ache",
             "pain in my stomach", "pain in my abdomen", "pain in my belly"],
            ["fuerte", "insoportable", "terrible", "intenso",
             "no aguanto", "muy fuerte",
             "severe", "unbearable", "intense", "can't stand", "very strong"],
        ],
    },
]


def evaluate(user_texts):
    """Escanea las respuestas del paciente (lista de strings, o un único
    string) y devuelve {"triage": color-o-None, "flags": [...]}. `triage`
    es None si ninguna regla disparó (ver el módulo docstring: acá NO hay
    piso "sintomático = AMARILLO" — eso lo decide analysis.py, que sabe si
    hubo respuestas del paciente en absoluto, no este módulo)."""
    if isinstance(user_texts, str):
        user_texts = [user_texts]
    texto = " . ".join(str(t or "") for t in (user_texts or []) if str(t or "").strip())
    if not texto.strip():
        return {"triage": None, "flags": []}

    sentences = _sentences(texto)  # [(original, palabras), ...]

    flags = []
    triage = None
    for rule in _RULES:
        because = None
        for original, words in sentences:
            if _rule_fires(words, rule):
                because = original
                break
        if because is None:
            continue
        flags.append({
            "code": rule["code"],
            "label": rule["label"],
            "because": because[:200],
        })
        triage = more_urgent(triage, rule["triage"]) if triage else rule["triage"]

    return {"triage": triage, "flags": flags}


def exams_for(flags):
    """Ids de estudios sugeridos por las reglas que dispararon (unión, sin
    duplicados, en orden de aparición) — usado por el camino
    determinístico/fallback de analysis.py."""
    by_code = {r["code"]: r for r in _RULES}
    out, seen = [], set()
    for f in (flags or []):
        rule = by_code.get(f.get("code"))
        for e in (rule or {}).get("exams", []):
            if e not in seen:
                seen.add(e)
                out.append(e)
    return out
