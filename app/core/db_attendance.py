"""core/db_attendance.py: the attendance history of a patient: the per-DNI summary (visits, no-shows, the
recent change log, HSI no-shows not yet linked to a request) and the history the admissions ranking reads.

Split out of `core/db_booking.py` when that module reached its size limit (tests/test_db_domain_modules.py).
Callers write `db_attendance.<name>(...)`; shared plumbing is reached as `db_booking.<name>` at call time.
"""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

from app.core import db
from app.core import db_booking
from app.core import db_values
from app.core import db_wire
from app.core import schema_model as sm


bk = sm.booking_requests
_P = db_booking._P
_in = db_booking._in
_bp = db_booking._bp
_lit = db_booking._lit
_APROBADA, _CANCELADA = db_booking._APROBADA, db_booking._CANCELADA



def _hsi_no_shows(*columns):
    """The HSI appointments of the patients in `:dnis` that were missed and have no local request linked
    yet (a linked one is counted as the request, never twice): `columns` over `a` (the appointment) and
    `p` (its patient). Returns the statement (to order) and `a`."""
    a, p, q = sm.hsi_appointments.alias("a"), sm.hsi_patients.alias("p"), bk.alias("q")
    return sa.select(*[c(a, p) for c in columns]).select_from(
        a.join(p, p.c.hsi_patient_id == a.c.hsi_patient_id)
    ).where(
        _in("dnis", p.c.dni), a.c.payload["state"].astext == "no_show",
        ~sa.exists().where(q.c.hsi_appointment_id == a.c.hsi_appointment_id)
    ), a


_NO_SHOW_COLUMNS = (lambda a, p: p.c.dni, lambda a, p: a.c.hsi_appointment_id,
                    lambda a, p: a.c.payload["scheduled_at"].astext.label("scheduled_at"))
_SUMMARY_NO_SHOWS_STMT, _a = _hsi_no_shows(*_NO_SHOW_COLUMNS)
_SUMMARY_NO_SHOWS = _P(_SUMMARY_NO_SHOWS_STMT.order_by(_a.c.payload["scheduled_at"].astext.desc()))
_RANKING_NO_SHOWS = _P(_hsi_no_shows(*_NO_SHOW_COLUMNS)[0])
_ev = sm.attendance_events


def _in_world(kind, table=bk):
    """The extra condition that keeps a read inside one world (2026-11-27): `zoo` = the requests of the
    centers bound as `:zoo` (the ones that see animals), `hospital` = every other request, None = no
    condition. A person's missed castration never counts at the hospital, nor the other way round."""
    if kind is None:
        return []
    inside = _in("zoo", table.c.center_slug)
    return [inside] if kind == "zoo" else [sa.or_(table.c.center_slug.is_(None), ~inside)]


def _summary_counts(kind):
    return _P(sa.select(
        bk.c.dni,
        sa.func.count().filter(bk.c.attendance.is_not(None)).label("visitas"),
        sa.func.count().filter(bk.c.attendance == _lit("presente")).label("presentes"),
        sa.func.count().filter(bk.c.attendance == _lit("ausente")).label("faltas"),
    ).where(_in("dnis", bk.c.dni), *_in_world(kind)).group_by(bk.c.dni))


def _summary_events(kind):
    q = bk.alias("w")
    world = [sa.exists().where(q.c.id == _ev.c.request_id, *_in_world(kind, q))] if kind else []
    return _P(sa.select(
        _ev.c.request_id.label("solicitud_id"), _ev.c.dni,
        _ev.c.attendance_from.label("de_asistencia"), _ev.c.attendance_to.label("a_asistencia"),
        _ev.c.operator.label("operador"), _ev.c.source.label("origen"), _ev.c.created,
    ).where(_in("dnis", _ev.c.dni), *world).order_by(_ev.c.created.desc(), _ev.c.id.desc()))


_WORLDS = (None, "zoo", "hospital")
_SUMMARY_COUNTS = {k: _summary_counts(k) for k in _WORLDS}
_SUMMARY_EVENTS = {k: _summary_events(k) for k in _WORLDS}


def _world(mundo):
    """(`kind`, bound parameters) of a `mundo` = None | ("zoo" | "hospital", <slugs of the animal centers>).
    No animal center = one world: the unscoped statements, exactly as before the split."""
    kind, zoo = (mundo or (None, ()))[:2]
    zoo = sorted({str(s) for s in (zoo or ()) if s})
    if kind not in ("zoo", "hospital") or not zoo:
        return None, {}
    return kind, {"zoo": zoo}


def attendance_summary_by_dnis(dnis, limite=3, mundo=None):
    """Estado vigente + bitácora reciente para las filas del operador.

    `mundo` (see `_world`) keeps the count inside Zoonosis or inside the hospital; the HSI no-shows are
    the hospital's alone (an animal center never sends to HSI).

    ``booking_requests.attendance`` cuenta los turnos vinculados y sus
    correcciones. Las ausencias HSI ya importadas también cuentan cuando
    todavía no existe una solicitud Sana vinculada; al vincularla, ``NOT
    EXISTS`` evita contarla dos veces. ``attendance_events`` conserva cada
    cambio local para auditoría.
    """
    clean = sorted({str(d or "").strip() for d in dnis if str(d or "").strip()})
    empty = lambda: {"visitas": 0, "presentes": 0, "faltas": 0, "faltas_hsi": 0,
                     "bloqueado_web": False, "historial": []}
    out = {dni: empty() for dni in clean}
    if not clean:
        return out
    kind, zoo = _world(mundo)
    with db._connect() as conn, conn.cursor() as cur:
        for row in _SUMMARY_COUNTS[kind].run(cur, dnis=clean, **zoo).fetchall():
            item = out.setdefault(row["dni"], empty())
            item["visitas"] = int(row.get("visitas") or 0)
            item["presentes"] = int(row.get("presentes") or 0)
            item["faltas"] = int(row.get("faltas") or 0)
        for row in _SUMMARY_EVENTS[kind].run(cur, dnis=clean, **zoo).fetchall():
            event = dict(row)
            if isinstance(event.get("created"), datetime):
                event["created"] = event["created"].isoformat()
            out.setdefault(row["dni"], empty())["historial"].append(event)
        for row in ([] if kind == "zoo" else _SUMMARY_NO_SHOWS.run(cur, dnis=clean).fetchall()):
            item = out.setdefault(row["dni"], empty())
            item["visitas"] += 1
            item["faltas"] += 1
            item["faltas_hsi"] += 1
            scheduled_at = row.get("scheduled_at")
            item["historial"].append({
                "solicitud_id": None, "dni": row["dni"], "de_asistencia": None,
                "a_asistencia": "ausente", "operador": "HSI", "origen": "hsi",
                "created": scheduled_at,
            })

    def _history_time(event):
        value = event.get("created")
        if isinstance(value, datetime):
            return value.timestamp()
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return 0

    for item in out.values():
        # Historial breve en la tabla: suficiente para operar sin incrustar
        # una auditoría ilimitada en cada fila del listado.
        item["historial"] = sorted(item["historial"], key=_history_time, reverse=True)[:12]
        item["bloqueado_web"] = item["faltas"] >= max(1, int(limite or 3))
    return out


def _ranking_rows(kind):
    return _P(sa.select(
        bk.c.id, bk.c.dni, bk.c.service_id, bk.c.status, bk.c.appointment_at, bk.c.attendance,
        bk.c.confirmation, bk.c.cancelled_at, bk.c.created,
    ).where(
        _in("dnis", bk.c.dni), bk.c.status.in_([_APROBADA, _CANCELADA]),
        sa.func.coalesce(bk.c.appointment_at, bk.c.created) >= _bp("desde", bk.c.created),
        *_in_world(kind),
    ).order_by(bk.c.appointment_at.nulls_last()))


_RANKING_ROWS = {k: _ranking_rows(k) for k in _WORLDS}


def booking_requests_for_ranking(dnis, ventana_dias=1095, mundo=None):
    """Historial mínimo que necesita patient_ranking.py, en UNA consulta.

    Devuelve sólo las columnas que entran en la fórmula (no el ai_json ni la
    orden: la lista de la consola son 200 pacientes). Se limita a los turnos
    OTORGADOS —aprobados o cancelados después de haberlo sido— porque una
    solicitud pendiente o rechazada nunca ocupó un lugar en la agenda; el
    módulo lo vuelve a chequear, pero filtrarlo acá es lo que mantiene la
    consulta barata.

    Las ausencias importadas de HSI que todavía no tienen solicitud Sana
    vinculada se agregan como filas sintéticas, con el mismo ``NOT EXISTS``
    que usa ``attendance_summary_by_dnis``: si no, el diálogo de visitas
    diría "3 ausencias" y el ranking calcularía sobre 0, y dos números que se
    contradicen en la misma pantalla no los cree nadie.
    """
    limpios = sorted({str(d or "").strip() for d in dnis if str(d or "").strip()})
    if not limpios:
        return []
    desde = datetime.now(timezone.utc) - timedelta(days=max(30, int(ventana_dias or 1095)))
    kind, zoo = _world(mundo)
    with db._connect() as conn, conn.cursor() as cur:
        filas = [db_wire._wire(r, "booking_requests")
                 for r in _RANKING_ROWS[kind].run(cur, dnis=limpios, desde=desde, **zoo).fetchall()]
        for row in ([] if kind == "zoo" else _RANKING_NO_SHOWS.run(cur, dnis=limpios).fetchall()):
            scheduled_at = row.get("scheduled_at")
            if not scheduled_at:
                continue
            try:
                cuando = datetime.fromisoformat(scheduled_at).astimezone(db_values._ART)
            except ValueError:
                continue
            if cuando < desde:
                continue
            filas.append({
                "id": None, "dni": row["dni"],
                # Sin servicio conocido no se puede juzgar redundancia: se le
                # da un id propio por turno para que nunca agrupe con otro.
                "servicio_id": f"hsi:{row.get('hsi_appointment_id')}",
                "estado": "aprobada", "turno_dt": cuando, "asistencia": "ausente",
                "confirmacion": None, "cancelada_en": None, "created": cuando,
            })
    return filas


def attendance_summary_dni(dni, limite=3, mundo=None):
    return attendance_summary_by_dnis([dni], limite, mundo).get(
        str(dni or "").strip(),
        {"visitas": 0, "presentes": 0, "faltas": 0, "faltas_hsi": 0,
         "bloqueado_web": False, "historial": []})
