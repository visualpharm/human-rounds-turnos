"""admin_cola_initial.py — the first paint of «Pacientes de hoy» (/admin/cola).

The server draws the SAME screen the controller (static/platform/admin-queue.mjs)
settles on: the controls row (search, the day, the column gear, «Descargar»,
the filters behind the funnel), the «Cargar turnos en HSI» line and the day's
table with the controller's columns, header and cells. When the controller
mounts it repaints the same markup, so the first row and the columns stay
where they are (2026-11-16: the list jumped 64 px at 1440 and 76 pt at 390
when the module answered). The column widths are fitted by the same table
engine before the controller arrives (static/platform/admin-queue-table.mjs).

Every string comes from the catalog key and Spanish fallback the controller
uses, and every attribute the controller's handlers read is here too
(tests/test_cola_first_paint.py, tests/e2e/admin-cola-boot-parity.spec.mjs).

Not reproduced here (the controller applies them when it mounts): a saved
text search, a saved column sort, the saved service/specialty/center filters
and «Mostrar horarios libres». The saved doctor filter is honoured: it
changes the columns.
"""

import datetime
import re
import unicodedata
import urllib.parse

from app.core import clock, i18n
from app.core import format as display_format
from app.ops import demo_installation
from app.patient_web import site_schedule

# admin-queue.mjs COLS_ALL, in order: key, catalog key, Spanish, always shown.
COLUMNS = (
    # The row's checkbox (2026-11-29): the group action replaces a button per row.
    ("sel", None, "", True),
    ("hora","admin.queue.table.hora", "Hora", True),
    ("paciente", "admin.queue.table.paciente", "Paciente", True),
    ("medico", "admin.queue.table.medico", "Médico", True),
    # A column of its own, off by default (2026-11-30): the doctor cell is the name alone.
    ("servicio", "admin.queue.table.servicio", "Servicio", False),
    ("confirmo", "admin.queue.table.confirmo", "Confirmó", False),
    ("solicitado", "admin.queue.table.solicitado", "Solicitado", False),
    ("cobertura", "admin.queue.table.cobertura", "Cobertura", False),
    ("entrevista", "admin.queue.table.entrevista", "Síntomas", False),
    ("relleno", None, "", True),
)
_OPTIONAL = tuple(c[0] for c in COLUMNS if not c[3])

# What the table draws for «entrevista» (the product owner, 2026-11-28: separate
# columns, never two lines in one cell) — admin-queue.mjs COLS_ALL, in
# order: key, catalog key, Spanish, sortable. «asistencia» (the history bars)
# is a column of its own for every role, not a choice in the gear.
INTERVIEW_COLUMNS = (
    ("triaje", "admin.queue.table.triaje", "Triaje", True),
    ("resumen", "admin.queue.table.resumen", "Resumen", False),
    ("asistencia", "admin.queue.table.asistencia", "Asistencia", True),
    # The arrival and the visit's button share this cell (2026-11-29).
    ("llegada", "admin.queue.table.llegada", "Llegada", True),
)
_INTERVIEW_KEYS = tuple(c[0] for c in INTERVIEW_COLUMNS if c[0] != "asistencia")
# The colours of the arrival (the product owner, 2026-11-29 evening; decision
# log; admin-queue.mjs llegadaDe): whoever arrived is green however long they
# wait; due within SOON_MIN reads «In N min», amber when confirmed, grey when
# not; past the hour «late» (amber) up to LATE_CONFIRMED_MIN for a confirmed
# patient and LATE_UNCONFIRMED_MIN for one who did not, then «did not arrive» (red).
SOON_MIN = 30
LATE_CONFIRMED_MIN = 20
LATE_UNCONFIRMED_MIN = 5
# Ordering by arrival: who waits longest, then late and absent, then the ones
# still to come, the soonest first (admin-queue.mjs ARRIVAL_SORT_COMING).
ARRIVAL_SORT_COMING = 10000

def summary_parts(text, keys):
    """admin-queue.mjs resumenTrozos(): the summary cut into [piece, marked]
    pieces in reading order. Marked are the analysis's key phrases
    (`interviews.summary_keys`: the key symptom or suspicion, wherever it
    stands — the product owner, 2026-11-29); one not found in the text, or
    overlapping an earlier one, marks nothing. No keys: one plain piece."""
    text = str(text or "")
    spans = []
    for k in keys if isinstance(keys, list) else []:
        k = " ".join(str(k or "").split())
        at = text.find(k) if k else -1
        if at >= 0 and not any(at < b and a < at + len(k) for a, b in spans):
            spans.append((at, at + len(k)))
    out, pos = [], 0
    for a, b in sorted(spans):
        if a > pos:
            out.append([text[pos:a], False])
        out.append([text[a:b], True])
        pos = b
    if pos < len(text):
        out.append([text[pos:], False])
    return out


# The row is one line and the summary is cut at its end with an ellipsis (the
# product owner, 2026-11-29): a key phrase that starts later than this many
# characters would fall past the cut, so the line starts at it, after «… ».
SUMMARY_LEAD_MAX = 80


def summary_line(text, keys):
    """admin-queue.mjs resumenLinea(): summary_parts() for the one-line cell —
    when the first key phrase starts past SUMMARY_LEAD_MAX characters, the
    pieces before it give way to «… » so the phrase stays in view."""
    parts = summary_parts(text, keys)
    lead = 0
    for i, (piece, marked) in enumerate(parts):
        if marked:
            if lead > SUMMARY_LEAD_MAX:
                return [["… ", False]] + parts[i:]
            break
        lead += len(piece)
    return parts

_TRIAGE = {
    "ROJO": ("admin.queue.triage.rojo", "Rojo"),
    "NARANJA": ("admin.queue.triage.naranja", "Naranja"),
    "AMARILLO": ("admin.queue.triage.amarillo", "Amarillo"),
    "VERDE": ("admin.queue.triage.verde", "Verde"),
}

# attendance-forecast.mjs BANDS / RETIRED.
_BANDS = {
    "viene-siempre": ("always_comes", "Viene siempre", 3),
    "falta-a-veces": ("sometimes_misses", "Falta a veces", 2),
    "falta-seguido": ("often_misses", "Falta seguido", 1),
}
_RETIRED = {"suele-venir": "viene-siempre"}


def _t(key, default, **variables):
    return i18n.t_or(key, default, i18n.active(), **variables)


def _person(value):
    return display_format.person_name(value) or ""


def _norm(value):
    text = unicodedata.normalize("NFD", str(value or "").lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _shown_options(pairs):
    """Filter options from (pack word, name in the panel's language) pairs:
    the value stays the pack word the controller compares, the label is the
    `*_vista` name when the server sent one; sorted by the label, as the
    controller sorts them (`opcionesConVista`)."""
    labels = {}
    for value, shown in pairs:
        if value and value not in labels:
            labels[value] = shown or value
    return [{"value": v, "label": lbl} for v, lbl in sorted(labels.items(), key=lambda p: (_norm(p[1]), p[1]))]


def group_key(g):
    """admin-queue.mjs grupoKey()."""
    return g.get("medico_id") or g.get("medico") or "_sin_medico"


def doctor_label(g):
    """admin-queue.mjs etiquetaMedicoGrupo()."""
    return _person(g.get("medico")) or _t("admin.queue.group.sin_medico", "Sin médico asignado")


def name_age(turno, phrase=False):
    """«Name, N» — the row's one link, as admin-queue.mjs nombreEdad() writes
    it: the bare number of years (the product owner, 2026-11-28: «years» says
    nothing), the months with their unit under one year; the bare name when
    the birth date is unknown. `phrase`: «Name, N años», for the link's
    accessible name, read alone."""
    lang = i18n.active()
    nombre = _person(turno.get("paciente")) or _t("admin.queue.overlay.sin_nombre", "(sin nombre)")
    years = display_format.age_years(turno.get("nacimiento"))
    anios = str(years) if years and not phrase else display_format.age_phrase(turno.get("nacimiento"), lang=lang)
    if not anios:
        return nombre
    return i18n.t_or("admin.queue.table.nombre_edad", "{nombre}, {edad}", lang, edad=anios, nombre=nombre)


def _minutes(hhmm):
    try:
        h, m = str(hhmm or "").split(":")[:2]
        return int(h) * 60 + int(m)
    except ValueError:
        return None


def _lapse(n):
    """admin-queue.mjs lapso(): «52 min», «1 h 5 min»."""
    if n < 60:
        return _t("admin.queue.arrival.min", "{n} min", n=n)
    return _t("admin.queue.arrival.h_min", "{h} h {m} min", h=n // 60, m=n % 60)


def arrival(turno, ahora, hay_llegadas):
    """admin-queue.mjs llegadaDe(), for a turno of TODAY nobody saw yet:
    «En espera N» since the patient scanned the door sign (`entrevista.llegada`,
    the one trace of an arrival the product has), «Tarde N» once the hour went
    by — only when somebody did arrive to the same doctor (`hay_llegadas`), so
    a doctor without a door sign never has anybody called late. None says
    nothing."""
    iv = turno.get("entrevista") if isinstance(turno.get("entrevista"), dict) else {}
    if turno.get("asistencia") or iv.get("consulta_confirmada"):
        return None
    now = _minutes(ahora)
    llegada = _minutes(iv.get("llegada"))
    if now is None:
        return None
    if llegada is not None:
        n = max(0, now - llegada)
        return {"tone": "wait", "waiting": True, "sort": -n,
                "text": _t("admin.queue.arrival.espera", "En espera {tiempo}", tiempo=_lapse(n))}
    hora = _minutes(turno.get("hora"))
    if hora is None:
        return None
    n = now - hora
    confirmo = turno.get("confirmacion") == "si"
    if n <= 0:
        if -n > SOON_MIN:
            return None
        return {"tone": "soon" if confirmo else "later", "sort": ARRIVAL_SORT_COMING - n,
                "text": _t("admin.queue.arrival.en", "En {tiempo}", tiempo=_lapse(max(1, -n)))}
    if not hay_llegadas:
        return None
    if n > (LATE_CONFIRMED_MIN if confirmo else LATE_UNCONFIRMED_MIN):
        return {"tone": "absent", "sort": n,
                "text": _t("admin.queue.arrival.no_llego", "No llegó")}
    return {"tone": "late", "sort": n,
            "text": _t("admin.queue.arrival.tarde", "Tarde {tiempo}", tiempo=_lapse(n))}


def _date(dia):
    try:
        return datetime.date.fromisoformat(str(dia)[:10])
    except (TypeError, ValueError):
        return None


def date_label(dia, hoy):
    """dates.mjs cortaFija(): «Dom 8 nov» — never «Hoy», the day row says it
    on its button; the year only when it is not this one."""
    d = _date(dia)
    if d is None:
        return str(dia or "")
    return site_schedule._short_shape(d, with_year=d.year != hoy.year)


def date_in_phrase(dia, hoy):
    """admin-queue.mjs fechaParaTexto(): «hoy» / «mañana» / «el martes 14 de julio»."""
    d = _date(dia)
    if d is None:
        return str(dia or "")
    if d == hoy:
        return _t("date.today_lower", "hoy")
    if d == hoy + datetime.timedelta(days=1):
        return _t("date.tomorrow_lower", "mañana")
    rel = site_schedule._friendly_date(dia, None, hoy)
    if (i18n.active() or "es")[:2] == "es":
        rel = rel[:1].lower() + rel[1:]
    return _t("date.weekday_with_article", "el {day}", day=rel)


def _requested(iso, hoy):
    """«Solicitado»: dates.mjs corta() of the request instant, in the
    installation's timezone (the controller uses the browser's clock — the
    same one for a desk in Pinamar)."""
    if not iso:
        return ""
    try:
        instant = datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)
    if instant.tzinfo is not None:
        instant = instant.astimezone(clock.now().tzinfo)
    return site_schedule._short_date(instant.date().isoformat(), instant.strftime("%H:%M"), hoy) or str(iso)


def _forecast(ranking):
    """attendance-forecast.mjs level() + patientLine(); None without history."""
    if not isinstance(ranking, dict) or ranking.get("sin_historial"):
        return None
    slug = _RETIRED.get(str(ranking.get("banda") or ""), str(ranking.get("banda") or ""))
    band = _BANDS.get(slug)
    level = {"good": 3, "warn": 2, "bad": 1}.get(ranking.get("nivel")) or (band[2] if band else 0)
    if not level:
        return None
    band_label = _t("admin.queue.patients.band." + band[0], band[1]) if band else str(ranking.get("etiqueta") or "")
    try:
        n = int(ranking.get("hechos") or 0)
    except (TypeError, ValueError):
        n = 0
    line = i18n.tn_or("admin.queue.forecast.based_on", n, "{band}, según {n} turno",
                      "{band}, según {n} turnos", i18n.active(), band=band_label)
    return {"level": level, "tone": {2: "warn", 1: "bad"}.get(level, "good"), "line": line,
            "why": "\n".join(str(m) for m in (ranking.get("motivos") or []))}


def _visible_keys(prefs):
    """admin-queue.mjs loadVisibleKeys(), read-only: the one-time «Confirmó»
    migration is the controller's to write. (keys, stored?)"""
    stored = prefs.get("day_queue.columns")
    if not isinstance(stored, list):
        return [], False
    keys = [k for k in stored if k in _OPTIONAL]
    if not prefs.get("day_queue.columns_card_moved"):
        keys = [k for k in keys if k != "confirmo"]
    return keys, True


def _triage_chip(value):
    entry = _TRIAGE.get(str(value or "").upper())
    return {"cls": str(value).lower(), "label": _t(*entry)} if entry else None


def _interview(iv):
    estado = str(iv.get("estado") or "")
    out = {
        "id": iv.get("id"),
        "curso": estado == "active",
        "chip": None if estado == "active" else _triage_chip(iv.get("triage")),
        "actualizada": bool(iv.get("actualizada")),
        "atendido": bool(iv.get("consulta_confirmada")),
        "iniciar": not iv.get("consulta_confirmada") and estado == "done",
        # The AI's summary, one line in the row (the whole text in its title
        # and in the card); an interview still in course has none to show.
        "resumen": "" if estado == "active" else " ".join(str(iv.get("resumen") or "").split()),
    }
    out["resumen_trozos"] = summary_line(out["resumen"], iv.get("resumen_claves"))
    # The hover shows the whole summary, then the AI notice (Decreto 742/2026).
    out["resumen_title"] = out["resumen"] + "\n\n" + _t(
        "ai.notice.clinical",
        "Contenido elaborado con inteligencia artificial. Revisá las fuentes antes de confirmar o usarlo en la atención.")
    tono = str(iv.get("triage") or "").lower()
    out["tono"] = tono if tono in ("rojo", "naranja", "amarillo", "verde") else "sin"
    out["vacia"] = not any((out["curso"], out["chip"], out["actualizada"]))
    return out


def _select(cls, attr, aria, todos, options, value="", selected_label=""):
    """FilterControls.select() via admin-queue.mjs filtroSelectHtml()."""
    opts = [{"value": "", "label": todos}] + options
    if value and not any(str(o["value"]) == str(value) for o in opts):
        opts.append({"value": value, "label": _t("admin.queue.filters.sin_resultados_dia",
                                                 "{label} (sin resultados ese día)",
                                                 label=selected_label or str(value))})
    return {"cls": cls, "attr": attr, "aria": aria, "value": str(value or ""), "options": opts}


STATUS_VALUES = ("", "atendidos", "ausentes", "todos", "libres")


def consult_id(t):
    """admin-queue.mjs consultaDe(): the interview whose visit the row opens."""
    iv = t.get("entrevista")
    if not isinstance(iv, dict) or not iv.get("id"):
        return ""
    if iv.get("consulta_confirmada") or str(iv.get("estado") or "") == "done":
        return str(iv["id"])
    return ""


def status_of(t):
    """admin-queue.mjs estadoDe(): seen, no-show, or still to be seen ("")."""
    if t.get("asistencia") == "ausente":
        return "ausentes"
    iv = t.get("entrevista")
    if t.get("asistencia") == "presente" or (isinstance(iv, dict) and iv.get("consulta_confirmada")):
        return "atendidos"
    return ""


def build(queue_data, rol, prefs=None, now=None):
    """The view model day_queue_initial.html prints."""
    prefs = prefs if isinstance(prefs, dict) else {}
    now = now or clock.now()
    hoy = now.date()
    hoy_iso = hoy.isoformat()
    ahora = now.strftime("%H:%M")
    medico = rol == "medico"
    dia = str(queue_data.get("dia") or hoy_iso)
    grupos = []
    for g in queue_data.get("grupos") or []:
        if isinstance(g, dict):
            grupos.append(dict(g, turnos=[t for t in (g.get("turnos") or []) if isinstance(t, dict)]))

    saved = prefs.get("day_queue.filters")
    saved = saved if isinstance(saved, dict) else {}
    filtro = "" if medico else str(saved.get("filtro") or "")
    elegido_g = next((g for g in grupos if group_key(g) == filtro), None)
    filtro_label = doctor_label(elegido_g) if elegido_g else str(saved.get("filtroMedicoEtiqueta") or "")

    visible, stored_cols = _visible_keys(prefs)
    cfg = queue_data.get("entrevista_config") or None
    sin_turno = [iv for iv in (queue_data.get("entrevistas_sin_turno") or []) if isinstance(iv, dict)]
    con_entrevista = any(t.get("entrevista") for g in grupos for t in g["turnos"]) or bool(sin_turno)
    auto = not stored_cols and (bool(cfg and cfg.get("efectivo")) or con_entrevista)

    def shown(key):
        return key in visible or (auto and key == "entrevista")

    def past(hora):
        if dia != hoy_iso:
            return dia < hoy_iso
        return str(hora or "") < ahora

    total = sum(len(g["turnos"]) for g in grupos)
    total_libres = sum(len(g.get("libres") or []) for g in grupos)
    # filtraEstado(): the doctor's own today opens on whoever is still to be
    # seen; the seen, the no-shows, everyone and the free hours are the other
    # values of the same filter (the product owner, 2026-11-29).
    por_estado = medico and dia == hoy_iso
    estado = str(saved.get("filtroEstado") or "")
    estado = estado if estado in STATUS_VALUES else ""
    filters = []
    if por_estado and total:
        opciones = [{"value": "atendidos", "label": _t("admin.queue.filters.estado_atendidos", "Atendidos")},
                    {"value": "ausentes", "label": _t("admin.queue.filters.estado_ausentes", "No vinieron")},
                    {"value": "todos", "label": _t("admin.queue.filters.estado_todos", "Todos")}]
        if total_libres or estado == "libres":
            opciones.append({"value": "libres", "label": _t("admin.queue.filters.estado_libres", "Horarios libres")})
        filters.append(_select(
            "queue-status-filter", "data-cola-estadofiltro",
            _t("admin.queue.filters.filtrar_estado", "Filtrar por estado"),
            _t("admin.queue.filters.estado_por_atender", "Por atender"), opciones, estado))
    if not medico and (len(grupos) > 1 or filtro):
        filters.append(_select(
            "queue-doctor-filter", "data-cola-medfiltro",
            _t("admin.queue.filters.filtrar_medico", "Filtrar por médico"),
            _t("admin.queue.filters.todos_medicos", "Todos los médicos"),
            # The filter row is closed behind the funnel until the controller
            # answers (it redraws every doctor): the first paint names only the
            # doctors who have someone booked (R7, the product owner 2026-10-26).
            [{"value": group_key(g), "label": doctor_label(g)} for g in grupos if g["turnos"]], filtro,
            filtro_label or _t("admin.queue.filters.medico_anterior", "Médico seleccionado anteriormente")))
    especialidades = _shown_options((g.get("especialidad"), g.get("especialidad_vista")) for g in grupos)
    if len(especialidades) > 1:
        filters.append(_select(
            "queue-specialty-filter", "data-cola-especialidadfiltro",
            _t("admin.queue.filters.filtrar_especialidad", "Filtrar por especialidad"),
            _t("admin.queue.filters.todas_especialidades", "Todas las especialidades"),
            especialidades))
    centros = queue_data.get("centros") or sorted({g.get("centro") for g in grupos if g.get("centro")}, key=_norm)
    if len(centros) > 1:
        filters.append(_select(
            "queue-center-filter", "data-cola-centrofiltro",
            _t("admin.queue.filters.filtrar_centro", "Filtrar por centro"),
            _t("admin.queue.filters.todos_centros", "Todos los centros"),
            [{"value": s, "label": s} for s in centros]))
    servicios = _shown_options((t.get("servicio"), t.get("servicio_vista")) for g in grupos for t in g["turnos"])
    if len(servicios) > 1:
        filters.append(_select(
            "queue-service-filter", "data-cola-servfiltro",
            _t("admin.queue.filters.filtrar_servicio", "Filtrar por servicio"),
            _t("admin.queue.filters.todos_servicios", "Todos los servicios"),
            servicios))
    hsi = queue_data.get("hsi_instalar") or None
    if not (isinstance(hsi, dict) and (hsi.get("tienda") or hsi.get("zip"))):
        hsi = None

    fecha = date_in_phrase(dia, hoy)
    vm = {
        "medico": medico,
        "dia": dia,
        "hoy": bool(queue_data.get("hoy")),
        "date_label": date_label(dia, hoy),
        "gear": [{"key": k, "label": _t(ck, d), "checked": shown(k)} for k, ck, d, always in COLUMNS if not always],
        "filters": filters,
        "libres": total_libres > 0 and not por_estado,
        "entrevista_cfg": cfg if medico else None,
        # The demo's stamp over the doctor's title: these patients are invented.
        "demo": medico and demo_installation.enabled(),
        "sin_turno": [dict(iv, _iv=_interview(iv)) for iv in sin_turno] if medico else [],
        "hsi": hsi,
        "empty_day": not total and not total_libres and not sin_turno,
        # A database outage says nothing yet: the controller fetches again.
        "empty_text": "" if queue_data.get("server_unavailable") else _t(
            "admin.queue.empty.sin_turnos", "No hay turnos aprobados para {fecha}.", fecha=fecha),
        "print_href": None,
        "elegido": None,
        "servicio_comun": "",
        "results_empty": None,
        "table": None,
    }
    if vm["empty_day"]:
        return vm

    # atendidosLinkHtml(): the seen patients the default keeps out of sight.
    ocultos = 0
    if por_estado and estado != "todos":
        if not estado:
            ocultos = sum(1 for g in grupos for t in g["turnos"] if status_of(t) == "atendidos")
        for g in grupos:
            g["turnos"] = [t for t in g["turnos"] if status_of(t) == estado]
    vm["seen_link"] = (i18n.tn_or("admin.queue.filters.n_atendidos", ocultos, "{n} atendido", "{n} atendidos",
                                  i18n.active()) if ocultos else "")

    # renderResultados(): «Mostrar horarios libres» is off on the first paint,
    # so a doctor with nobody booked is not in the list.
    salida = [g for g in grupos if (not filtro or group_key(g) == filtro) and g["turnos"]]
    uno = salida[0] if len(salida) == 1 else None
    if uno and uno.get("medico_id") and (medico or group_key(uno) == filtro):
        vm["print_href"] = "/admin/cola/print?" + urllib.parse.urlencode(
            {"dia": dia, "medico": uno.get("medico_id"), "auto": 1})
    if not salida:
        # Open agendas, nobody booked: the sentence, then the action itself
        # («Ver horarios libres», the same switch as the box in the filters,
        # folded behind the funnel on a phone) — never a pointer to a control
        # that may not be on screen (review 16.11).
        hay_libres = total_libres > 0 and not por_estado
        # «Nadie por atender» is for a day that had someone; a day with open
        # agendas and nobody booked says what an empty day says.
        sin_nadie = por_estado and not estado and not total and bool(vm["empty_text"])
        texto = (vm["empty_text"] if hay_libres or sin_nadie
                 else _t("admin.queue.empty.nadie_por_atender", "No queda nadie por atender.") if por_estado and not estado
                 else _t("admin.queue.empty.sin_resultados", "No se encontraron turnos."))
        vm["results_empty"] = {"text": texto, "ver_todos": bool(filtro), "ver_libres": hay_libres}
        return vm
    # servicioComun(): the service every visible row shares, said once above
    # the list instead of in each row (the product owner, 2026-11-18).
    # A row that names no service shares nothing.
    servicios_vistos = {}
    sin_servicio = False
    for g in salida:
        for t in g["turnos"]:
            s = _norm(t.get("servicio") or g.get("especialidad")).strip()
            if not s:
                sin_servicio = True
            elif s not in servicios_vistos:
                servicios_vistos[s] = (t.get("servicio_vista") or t.get("servicio")
                                       or g.get("especialidad_vista") or g.get("especialidad") or "")
    servicio_comun = (next(iter(servicios_vistos.values()))
                      if len(servicios_vistos) == 1 and not sin_servicio else "")
    # medicoElegidoHtml(): a list of one doctor names the doctor once, with
    # «Ver todos» only when the list was narrowed to it; servicioComunHtml():
    # several doctors sharing one service name the service once.
    if uno and not medico:
        vm["elegido"] = {"key": group_key(uno), "label": doctor_label(uno),
                         "volver": bool(filtro) and group_key(uno) == filtro,
                         "detalle": ", ".join(x for x in (servicio_comun or uno.get("especialidad_vista")
                                                           or uno.get("especialidad"), uno.get("centro")) if x)}
    elif not uno and servicio_comun:
        vm["servicio_comun"] = servicio_comun

    # columnaMedico(): the doctor column only while the rows name more than one doctor.
    con_medico = not medico and not filtro and len(salida) > 1
    # Under the patient's name only while the service has no column of its own.
    servicio_bajo = not con_medico and len(servicios_vistos) > 1 and not shown("servicio")
    medico_lbl = _t("admin.queue.table.medico", "Médico")
    cols = []

    def col(key, ck, default, sortable=True):
        lbl = medico_lbl if key == "medico" else (_t(ck, default) if ck else "")
        cols.append({"key": key, "label": lbl, "on": key == "hora", "sortable": sortable,
                     "title": _t("admin.queue.table.ordenar_por", "Ordenar por {label}", label=lbl)})

    for key, ck, default, always in COLUMNS:
        if key == "relleno":
            # activeCols(): the rest with «entrevista»; the history bars in a
            # column of their own only without the arrival, which carries them.
            for part in INTERVIEW_COLUMNS:
                if shown("entrevista") if part[0] != "asistencia" else not shown("entrevista"):
                    col(*part)
        if key == "entrevista" or not (always or shown(key)) or (key == "medico" and not con_medico):
            continue
        col(key, ck, default, sortable=key != "sel")

    # cmpCol(): a turno with no hour goes last, as the controller sorts it.
    filas = sorted(((t, g) for g in salida for t in g["turnos"]),
                   key=lambda r: (not r[0].get("hora"), str(r[0].get("hora") or "")))
    marcar = dia == hoy_iso and any(past(t.get("hora")) for t, _ in filas) \
        and any(not past(t.get("hora")) for t, _ in filas)
    es_hoy = dia == hoy_iso
    # hayLlegadas(t): the doctors somebody did arrive to today.
    con_llegadas = {group_key(g) for t, g in filas
                    if isinstance(t.get("entrevista"), dict) and t["entrevista"].get("llegada")}
    rows, puesta = [], False
    for t, g in filas:
        if marcar and not puesta and not past(t.get("hora")):
            # The clock alone: the line already says «now» (the product owner, 2026-11-28).
            rows.append({"now": ahora})
            puesta = True
        llegada = arrival(t, ahora, group_key(g) in con_llegadas) if es_hoy else None
        texto = name_age(t)
        # The name bold, «, 45» in the row's weight (the product owner, 2026-11-29).
        solo = _person(t.get("paciente")) or _t("admin.queue.overlay.sin_nombre", "(sin nombre)")
        texto_nombre, texto_resto = (solo, texto[len(solo):]) if texto.startswith(solo) else (texto, "")
        nombre = _person(t.get("paciente")) or _t("admin.queue.attendance.sin_nombre", "paciente sin nombre")
        rows.append({
            "id": t.get("id"),
            "hora": t.get("hora") or "",
            "sobreturno": bool(t.get("sobreturno")),
            "done": bool(t.get("asistencia")),
            "dni": re.sub(r"\D", "", str(t.get("dni") or "")),
            "overdue": not t.get("asistencia") and past(t.get("hora")),
            "texto": texto,
            "texto_nombre": texto_nombre,
            "texto_resto": texto_resto,
            "ficha_aria": _t("admin.queue.table.ver_ficha", "Ver la ficha de {nombre}",
                             nombre=name_age(t, phrase=True)),
            # consultaDe(): the visit the row and the name open.
            "consulta": consult_id(t),
            "consulta_aria": _t("admin.queue.table.abrir_consulta", "Abrir la consulta de {nombre}",
                                nombre=name_age(t, phrase=True)),
            "sel_aria": _t("admin.queue.bulk.elegir", "Elegir a {nombre}", nombre=nombre),
            "orden_aria": (_t("admin.queue.table.ver_orden_de", "Ver la orden de {nombre}", nombre=nombre)
                           if t.get("tiene_orden") else ""),
            "forecast": _forecast(t.get("ranking")),
            # barrasLlegadaHtml(): in the arrival's cell, only for whoever has not come yet.
            "arrival_bars": not t.get("asistencia") and not (llegada and llegada.get("waiting"))
                            and not (isinstance(t.get("entrevista"), dict)
                                     and t["entrevista"].get("consulta_confirmada")),
            "servicio_bajo": (t.get("servicio_vista") or t.get("servicio") or "")
                             if servicio_bajo and t.get("servicio") else "",
            "animal": t.get("animal_texto") or "",
            "hsi_off": bool(t.get("hsi_off")),
            "doctor_key": group_key(g),
            "doctor": doctor_label(g),
            "doctor_aria": _t("admin.queue.table.ver_medico", "Ver sólo los pacientes de {nombre}",
                              nombre=doctor_label(g)),
            # servicioDeFila()
            "servicio_col": (t.get("servicio_vista") or t.get("servicio")
                             or g.get("especialidad_vista") or g.get("especialidad") or ""),
            "confirmacion": t.get("confirmacion") if t.get("confirmacion") in ("si", "no") else "",
            "solicitado": _requested(t.get("solicitado_en"), hoy),
            "cobertura": t.get("cobertura") or "",
            "entrevista": _interview(t["entrevista"]) if isinstance(t.get("entrevista"), dict) else None,
            "llegada": llegada,
        })
    vm["table"] = {
        "cols": cols,
        "medico_label": medico_lbl,
        "col_keys": [c["key"] for c in cols],
        # switched on in the gear: shown even when empty (the engine's `elegida`)
        # (the columns of «entrevista» follow its tick; the bars are nobody's choice)
        "chosen": [c["key"] for c in cols if c["key"] in visible
                   or (c["key"] in _INTERVIEW_KEYS and "entrevista" in visible)],
        "caption": _t("admin.queue.table.turnos_de", "Turnos para {fecha}", fecha=fecha),
        "rows": rows,
    }
    return vm
