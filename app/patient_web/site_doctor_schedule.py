"""patient_web/site_doctor_schedule.py — The "Cuándo atiende" of a professional's page.

A professional's weekly schedule lines (one per window, with its own office and center) and the table that draws them.
Split out of `site_availability` so that module stays under the size limit; the next-appointment and agenda code stays
there and is reached through the module (`site_availability._day_exceptions`), looked up at CALL time. The modules form
layers: an import never points back up (`tests/test_patient_site_domain_modules.py`).
"""

import datetime as _datetime

from app.core import i18n

from app.patient_web import site_availability
from app.patient_web import site_base
from app.patient_web import site_catalog
from app.patient_web import site_centers
from app.patient_web import site_doctors
from app.patient_web import site_schedule


_LATER_WINDOW_DAYS = 60


def _extra_windows(fuentes, d):
    """`{(centro, servicio, desde, hasta)}` of the one-off `extra` windows open
    on `d` that no regular band of the same source also has."""
    from app.modules.turnos import doctor_windows, schedule_policy
    out = set()
    for src in fuentes:
        excs = site_availability._day_exceptions(src.get("excepciones") or [], d.isoformat())
        if any(e.get("tipo") == "cerrado" for e in excs):
            continue
        # `_bands` also reads the older flat agenda, like every reader of the weekly bands
        bandas = {(doctor_windows.hhmm(b.get("desde")), doctor_windows.hhmm(b.get("hasta")))
                  for b in schedule_policy.bands_for_day(doctor_windows._bands(src), d)}
        for e in excs:
            if e.get("tipo") != "extra":
                continue
            desde, hasta = doctor_windows.hhmm(e.get("desde")), doctor_windows.hhmm(e.get("hasta"))
            if desde and hasta and (desde, hasta) not in bandas:
                servicio = src.get("servicio") or str(e.get("servicio") or "").strip()
                out.add((src.get("centro") or "", servicio or "", desde, hasta))
    return out


def _closed_weekly_windows(fuentes, d, horizonte):
    """`[(centro, servicio, desde, hasta)]` of the weekly bands a closure hides on `d` (a holiday,
    the agenda's own closed day) that open again on the same weekday within the horizon the page
    reads: the week is described as the regular week, so a weekday closed only this week stays a
    weekly day (usability round 52, J1: a Tuesday holiday dropped «martes» from «Cuándo atiende»
    while the grid offered next Tuesday). A band that never opens again in the horizon (a long
    leave) is not promised. `horizonte` is the first day past that horizon (today +
    `_LATER_WINDOW_DAYS`, the same days the page reads; round 52 review, R4)."""
    from app.modules.turnos import doctor_windows, schedule_policy

    def cerrado(src, dia):
        excs = site_availability._day_exceptions(src.get("excepciones") or [], dia.isoformat())
        return any(e.get("tipo") == "cerrado" for e in excs)

    def tramos(src, dia):
        return {(doctor_windows.hhmm(b.get("desde")), doctor_windows.hhmm(b.get("hasta"))): b
                for b in schedule_policy.bands_for_day(src.get("franjas"), dia)}

    out = []
    for src in fuentes:
        if not cerrado(src, d):
            continue
        luego = [d + _datetime.timedelta(days=k) for k in range(7, _LATER_WINDOW_DAYS, 7)
                 if d + _datetime.timedelta(days=k) < horizonte]
        for (desde, hasta), banda in tramos(src, d).items():
            if not (desde and hasta and desde < hasta):
                continue
            if not any((desde, hasta) in tramos(src, dk) and not cerrado(src, dk) for dk in luego):
                continue
            servicio = src.get("servicio") or str(banda.get("servicio") or "").strip()
            clave = (src.get("centro") or "", servicio or "", desde, hasta)
            if clave not in out:
                out.append(clave)
    return out


def _own_services(fuentes):
    """`{centro: [service id]}` the doctor's OWN windows at each centre book, in the schedule's
    order: every band's tag, and "" (the page's fallback service) for an untagged band. An extra
    of such a centre carries no service of its own, and the booking offers it for every service
    those windows book (`doctor_windows.for_service` keeps a centre's exceptions under each of
    them), so it is said under each of those, never under one guessed service (usability round
    51, J1: the extra Monday sat under Diabetología only, Endocrinología's block never had it)."""
    out = {}
    for src in fuentes:
        if src.get("servicio"):
            continue
        ids = out.setdefault(src.get("centro") or "", [])
        for fr in src.get("franjas") or []:
            sid = str((fr or {}).get("servicio") or "").strip()
            if sid not in ids:
                ids.append(sid)
    return {c: ids or [""] for c, ids in out.items()}


def _schedule_lines(m, now=None):
    """A professional's schedule lines, each with THEIR office and THEIR
    center (the reference-deployment counterpart, 2026-07-24 meeting: "Lazcano is in contraception
    Mondays 8 to 12, but Tuesdays 8 to 12 he's in the general-medicine
    office. He doesn't do the same thing on Mondays as on Tuesdays" — "what
    kind of office it is matters more than the specialty").

    The office comes from `franjas[].servicio` when it's tagged. When it
    isn't, it falls back to the SAME service this page's button already
    books into (`_doctor_service`): that way the label never invents a new
    fact, it only names what the page already states. The hospital's final
    spreadsheet is going to tag window by window; until then this shows what
    is known.

    The windows are the ones the booking reads (`doctor_windows`, hub brief
    2026-11-08): the agenda of the services that manage the doctor, else the
    doctor's center windows, else the flat agenda — walked over the next
    seven days from `now`. The weekly lines describe the REGULAR week: a
    weekday closed only this week (a holiday, a one-day closure) keeps its
    weekday when the same band opens again later (`_closed_weekly_windows`,
    usability round 52, J1), and an `extra` window shows by its date. A
    managing service names its own office.

    Returns rows sorted by day and time, one per window (days within the
    same window contract in the text, they aren't exploded into rows)."""
    from app.modules.turnos import doctor_windows
    fuentes = doctor_windows.sources(m)[0]
    hoy = (now or site_base._now_art()).date()
    propios = _own_services(fuentes)

    def servicios_del_extra(par):
        # an untagged extra of the doctor's own windows: each service they book at its centre
        return propios.get(par[0]) or [""] if not par[1] else [par[1]]

    # An `extra` window is said by its DATE in the first week too, never as a weekday that reads
    # as every week nor merged into a weekly band with the same hours (usability round 51
    # review, R1 and R4); only the weekly windows mark a pair as seen below.
    ventanas = {}
    for offset in range(7):
        d = hoy + _datetime.timedelta(days=offset)
        extras = None
        for v in doctor_windows.windows_of_day(fuentes, d):
            par = (v["centro"] or "", v["servicio"] or "")
            if extras is None:
                extras = _extra_windows(fuentes, d)
            if par + (v["desde"], v["hasta"]) in extras:
                for sid in servicios_del_extra(par):
                    ventanas[(par[0], sid, v["desde"], v["hasta"], d.isoformat())] = [d.isoweekday() % 7]
                continue
            ventanas.setdefault(par + (v["desde"], v["hasta"]), []).append(d.isoweekday() % 7)
        # a weekday closed only this week is still one of the regular week's days (round 52, J1)
        for clave in _closed_weekly_windows(fuentes, d, hoy + _datetime.timedelta(days=_LATER_WINDOW_DAYS)):
            dias = ventanas.setdefault(clave, [])
            if d.isoweekday() % 7 not in dias:
                dias.append(d.isoweekday() % 7)
    # A source with no window this week but one later (a one-off `extra` day
    # the HSI mirror adds after a closure, hr-patient r10: the grid offered
    # «lun 21 dic 08:00» while «Cuándo atiende» showed nothing for that
    # office) names its first open day by its DATE, not a weekday that
    # reads as every week. Its regular days after the break (back from a
    # vacation) keep their weekdays: the week that starts on its first open
    # day is read, and only an `extra` window carries a date.
    # A pair whose weekly days are already in the week still gets its later
    # dated extra (usability round 51, J1: Endocrinología's Friday hid the
    # extra Monday it books), read for one week from its first one.
    vistos = {clave[:2] for clave in ventanas if len(clave) == 4}
    empieza = {}
    for offset in range(7, _LATER_WINDOW_DAYS):
        d = hoy + _datetime.timedelta(days=offset)
        extras = None
        for v in doctor_windows.windows_of_day(fuentes, d):
            par = (v["centro"] or "", v["servicio"] or "")
            if extras is None:
                extras = _extra_windows(fuentes, d)
            clave = par + (v["desde"], v["hasta"])
            es_extra = clave in extras
            if (par in vistos and not es_extra) or (d - empieza.setdefault(par, d)).days >= 7:
                continue
            if es_extra:
                for sid in servicios_del_extra(par):
                    ventanas[(par[0], sid) + clave[2:] + (d.isoformat(),)] = [d.isoweekday() % 7]
            else:
                ventanas.setdefault(clave, []).append(d.isoweekday() % 7)
    by_slug = site_centers._centers_by_slug()
    fallbacks, filas = {}, []
    for clave, dias in ventanas.items():
        slug, sid, desde, hasta = clave[:4]
        fecha = clave[4] if len(clave) > 4 else ""
        # The fallback resolves PER CENTER: _doctor_service prefers the same
        # center's service, so a doctor who sees patients at two venues
        # doesn't end up with the other one's service in both rows.
        if slug not in fallbacks:
            fallbacks[slug] = site_doctors._doctor_service(dict(m, centro=slug) if slug else m)
        s = (site_catalog._service_by_id(sid) if sid else None) or fallbacks[slug]
        # an untagged window resolves to a service a tagged one already names: one row
        igual = next((f for f in filas if (f["fecha"], f["desde"], f["hasta"], f["centro"], f["servicio_id"])
                      == (fecha, desde, hasta, slug, (s or {}).get("id") or "")), None)
        if igual is not None:
            igual["dias"] = sorted(set(igual["dias"]) | set(dias), key=lambda d: (d + 6) % 7)
            igual["dias_txt"] = igual["dias_txt"] if fecha else site_schedule._days_text(igual["dias"])
            continue
        dias = sorted(dias, key=lambda d: (d + 6) % 7)
        filas.append({
            "dias": dias,
            "dias_txt": site_schedule._friendly_date(fecha, hoy=hoy) if fecha else site_schedule._days_text(dias),
            "fecha": fecha,
            "desde": desde,
            "hasta": hasta,
            "centro": slug,
            "centro_nombre": (by_slug.get(slug) or {}).get("name") or "",
            "servicio_id": (s or {}).get("id") or "",
            "servicio_nombre": (s or {}).get("nombre") or "",
            "etiquetado": bool(sid),
            "_sid": sid,
        })
    # Same day and time: the offices keep the order the schedule lists them in.
    orden = {}
    for src in fuentes:
        for fr in src["franjas"]:
            sid = src["servicio"] or str((fr or {}).get("servicio") or "").strip()
            orden.setdefault((src["centro"] or "", sid), len(orden))
    filas.sort(key=lambda f: (f["fecha"], min((d + 6) % 7 for d in f["dias"]), f["desde"],
                              orden.get((f["centro"], f["_sid"]), len(orden))))
    for f in filas:
        del f["_sid"]
    return filas


def _schedule_table_html(m, now=None, href_for=None):
    """The professional page's "Cuándo atiende": one card per center, under
    it only the days the doctor works, one line per set of hours
    (`site_schedule._week_lines`; the product owner, 2026-11-16, replacing
    the week strip of 2026-10-06 with its «No atiende» blocks). The office
    (service) is named only when this doctor has more than one in the
    schedule: each one heads its own lines, and offices with the very same
    week share one block that names them all. '' if there is no real
    schedule to show."""
    filas = _schedule_lines(m, now)
    if not filas:
        return ""
    lang = i18n.active()
    hoy_pos = (now or site_base._now_art()).weekday()
    oficinas = {site_base._norm_name(f["servicio_nombre"]) for f in filas
                if f["servicio_nombre"]}
    mostrar_oficina = len(oficinas) > 1

    def oficina_html(primeras):
        valores = []
        for primera in primeras:
            if primera["servicio_id"]:
                # the doctor page passes `href_for`: booking with this doctor
                href = (href_for(primera["servicio_id"]) if href_for
                        else f'/service/{primera["servicio_id"]}')
                valores.append(f'<a href="{site_base._esc(href)}">'
                               f'{site_base._esc(primera["servicio_nombre"])}</a>')
            else:
                valores.append('<span class="mp-ag-na">—</span>')
        # the comma sticks to the name before it: a wrapped line never opens with a sign
        # A block of lines is labelled by the SERVICE it books (hr-patient review #23,
        # 15.11): «Consultorio Electrocardiograma» called a service a room.
        return f'<span class="mp-ag-office">{", ".join(valores)}</span>'

    centros = {}
    for fila in filas:
        centros.setdefault(fila["centro"], []).append(fila)

    grupos = []
    for centro_slug, centro_filas in centros.items():
        centro_nombre = centro_filas[0]["centro_nombre"] or centro_slug or "—"
        centro_html = (f'<a href="/center/{site_base._esc(centro_slug)}">{site_base._esc(centro_nombre)}</a>'
                       if centro_slug and centro_filas[0]["centro_nombre"]
                       else site_base._esc(centro_nombre))
        por_oficina = {}
        for fila in centro_filas:
            clave = site_base._norm_name(fila["servicio_nombre"]) if mostrar_oficina else ""
            por_oficina.setdefault(clave, []).append(fila)
        # offices with the very same week share one block that names them all
        # (a dentist booked for Odontología and the same-day Urgencias in the
        # same hours, 2026-11-08): two identical blocks read as a repeat
        por_semana = {}
        for oficina_filas in por_oficina.values():
            semana = tuple(sorted((tuple(f["dias"]), f.get("fecha") or "", f["desde"], f["hasta"])
                                  for f in oficina_filas))
            por_semana.setdefault(semana, []).append(oficina_filas)
        # The service and its hours are one block, the service on its own
        # line above them on a phone, beside them where both fit (the
        # product owner, 2026-11-16: no header row over every day).
        cuerpo = []
        for iguales in por_semana.values():
            oficina = oficina_html([o[0] for o in iguales]) if mostrar_oficina else ""
            clase = "mp-ag-svc mp-ag-svc--named" if oficina else "mp-ag-svc"
            cuerpo.append(f'<div class="{clase}">{oficina}'
                          f'{site_schedule._week_lines_html(iguales[0], hoy_pos)}</div>')
        grupos.append(
            f'<section class="mp-ag-group"><h3 class="mp-ag-center">{centro_html}</h3>'
            + "".join(cuerpo) + "</section>")

    return (
        '<section class="mp-agenda">'
        f'<h2 class="mp-agenda-h">{i18n.t_or("doctor.agenda_heading", "Cuándo atiende", lang)}</h2>'
        '<div class="mp-ag-groups">' + "".join(grupos) + "</div></section>")
