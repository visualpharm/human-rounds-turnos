"""Code review of usability round 29, the chat (findings 1-6, 8, 10).

1. An item kept as the patient's own appointment needs an OPEN row and that row's day as the page
   words it, plus its hour: «3. Jueves 18 a las 09:00» kept itself by a cancelled 09:00 on the 3rd.
2. Hours are read in clock position only: «(cada 20 minutos)», «consultorio 3», «1)» were hours.
3. One comparison of an appointment's time with now (`chat_tools.turno_ya_paso`) for the block and
   the tool; the block says today's date and time and splits upcoming from past; a past row says
   its year.
4. A number after a weekday is a day of the month only with its month or nothing hour-like after it.
5. The appointment's day and state words are the conversation's language, not the page's.
6. The booked service's link reads its name in the conversation's language.
8. «Lunes 8 hs. a 12 hs.» is one window; a note that says closed is no opening.
10. The language anchor is the first message of the segment the model reads.
"""
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import _env  # noqa: E402,F401
from app.core import i18n, tz
from app.modules.chat import chat_agent, chat_tools
from app.patient_web import site_schedule

PATIENT = {"dni": "99000002"}
NUTRITION = {"id": "nutricion-caps", "nombre": "Nutrición", "centro": "caps", "modo": "solicitud"}
SERVICE_ID = "medicina-general-caps"


def _now():
    return datetime.now(tz.tzinfo())


def _today():
    return _now().date()


def _day(ahead):
    return (_today() + timedelta(days=ahead)).isoformat()


def _long(dia, lang):
    """Weekday + day + month of `dia`, in `lang`, as the pages' long date writes it."""
    d = date.fromisoformat(dia)
    _lang, token = i18n.bind_lang(lang)
    try:
        return i18n.t_or("date.long", "{day} {n} de {month}", lang, day=site_schedule._day_name(d.weekday()),
                         n=d.day, month=i18n.t_or(f"date.month_full.{d.month}", "", lang))
    finally:
        i18n.unbind(token)


def _requests(rows, servicios=(NUTRITION,)):
    return [patch.object(chat_tools.chat_store, "list_by_dni", return_value=rows),
            patch.object(chat_tools.claim_gate, "hidden", return_value=False),
            patch("app.modules.turnos.booking_requests._public_row", side_effect=dict),
            patch("app.modules.turnos.booking_requests._service_name", return_value="Nutrición"),
            patch("app.patient_web.catalog.services", return_value=list(servicios))]


class _Patches:
    def __init__(self, patches):
        self._patches = list(patches)

    def __enter__(self):
        for p in self._patches:
            p.__enter__()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.__exit__(*exc)
        return False


def _row(estado, dia, hora, **extra):
    fila = {"id": 40, "servicio_id": "nutricion-caps", "estado": estado, "turno_dt": f"{dia}T{hora}"}
    fila.update(extra)
    return fila


# Finding 1 (an item kept as the patient's own appointment): round 30 prints the rows of my_requests
# itself and keeps no model line of them (`chat_facts.own_turnos_block`, test_usability_round30_chat).


class TestHoursInClockPositionOnly(unittest.TestCase):
    """Finding 2."""

    def test_a_duration_a_room_and_a_list_number_are_not_hours(self):
        self.assertEqual(chat_agent._clock_position_hours("- Jueves: 08:00 a 11:40 (cada 20 minutos), consultorio 3"),
                         ["08:00", "11:40"])
        self.assertEqual(chat_agent._clock_position_hours("1) Jueves: 08:00 a 11:40"), ["08:00", "11:40"])

    def test_clock_positions_are_read(self):
        read = chat_agent._clock_position_hours
        self.assertEqual(read("Lunes de 8 a 12"), ["08:00", "12:00"])
        self.assertEqual(read("Lunes 9 horas"), ["09:00"])
        self.assertEqual(read("a las 8 y a las 14 h"), ["08:00", "14:00"])
        self.assertEqual(read("de 3 a 5 años"), [])
        self.assertEqual(read("durante 20 minutos"), [])


class TestTheDayOfTheMonthNeedsItsMonth(unittest.TestCase):
    """Finding 4."""

    def test_range_words_of_every_language_keep_the_hour(self):
        for kept in ("Monday 8 to 12", "Montag 8 bis 12", "Lunes 9 horas", "Lunes 8 y 14 h", "lundi 8 à 12",
                     "segunda 8 às 12", "\u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a 8 \u0434\u043e 12"):
            self.assertEqual(chat_agent._sin_dias_del_mes(kept), kept)

    def test_a_date_loses_its_day_number(self):
        self.assertEqual(chat_agent._sin_dias_del_mes("Montag 21. Dezember, 8 bis 12"), "Montag . Dezember, 8 bis 12")
        self.assertEqual(chat_agent._sin_dias_del_mes("Monday 21, 08:00"), "Monday , 08:00")
        self.assertEqual(chat_agent._sin_dias_del_mes("lundi 21 décembre, de 8 à 12"), "lundi  décembre, de 8 à 12")

    def test_the_hours_survive(self):
        self.assertEqual(chat_agent._clock_position_hours("Monday 8 to 12"), ["08:00", "12:00"])
        self.assertEqual(chat_agent._clock_position_hours("Montag 8 bis 12"), ["08:00", "12:00"])
        self.assertEqual(chat_agent._clock_position_hours("Lunes 8 y 14 h"), ["08:00", "14:00"])


class TestOneComparisonWithNow(unittest.TestCase):
    """Finding 3."""

    def test_the_block_and_the_tool_ask_the_same_function(self):
        fila = _row("aprobada", _day(6), "09:00")
        with patch.object(chat_tools, "turno_ya_paso", return_value=True):
            self.assertFalse(chat_agent._is_open_request(fila, _now()))
            with _Patches(_requests([fila])):
                out = chat_tools._tool_mine(PATIENT, {}, None)["solicitudes"]
        self.assertNotEqual(out[0]["estado_texto"], "Confirmado")

    def test_a_time_of_today_that_passed_is_past(self):
        antes = (_now() - timedelta(hours=2)).replace(second=0, microsecond=0)
        texto = antes.strftime("%Y-%m-%dT%H:%M")
        self.assertTrue(chat_tools.turno_ya_paso(texto))
        self.assertTrue(chat_tools._turno_pasado(texto))
        self.assertFalse(chat_agent._is_open_request({"estado": "aprobada", "turno_dt": texto}, _now()))
        with _Patches(_requests([_row("aprobada", texto[:10], texto[11:16])])):
            out = chat_tools._tool_mine(PATIENT, {}, None)["solicitudes"]
        self.assertNotEqual(out[0]["estado_texto"], "Confirmado")
        later = (_now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        self.assertFalse(chat_tools.turno_ya_paso(later))

    def _block(self, rows):
        with _Patches(_requests(rows)):
            return chat_agent._appointments_now_block(PATIENT)

    def test_the_block_says_today_and_splits_upcoming_from_past(self):
        # a day of another year: it says its year (round 31, J8: only those do)
        viejo = _day(-400)
        rows = [_row("aprobada", viejo, "09:00", id=12), _row("aprobada", _day(6), "08:00", id=31)]
        block = self._block(rows)
        lines = block.split("\n")
        now_line = next(ln for ln in lines if ln.startswith("Now:"))
        self.assertIn(str(_today().year), now_line)
        up = next(i for i, ln in enumerate(lines) if ln.startswith("Upcoming"))
        past = next(i for i, ln in enumerate(lines) if ln.startswith("Past"))
        ahead = next(i for i, ln in enumerate(lines) if ln.startswith("- request #31:"))
        gone = next(i for i, ln in enumerate(lines) if ln.startswith("- request #12:"))
        self.assertLess(up, ahead)
        self.assertLess(ahead, past)
        self.assertLess(past, gone)
        self.assertIn(str(date.fromisoformat(viejo).year), lines[gone])

    def test_a_row_of_another_year_carries_its_year(self):
        # round 31, J8 changed this test: a past day of the CURRENT year is
        # written as the cards write it, without the year; another year's
        # day still says it
        viejo = _day(-400)
        cuando = chat_tools._cuando_del_turno(viejo + "T09:00")
        self.assertIn(str(date.fromisoformat(viejo).year), cuando)
        for dias in (-1, 6):
            dia = _day(dias)
            if date.fromisoformat(dia).year == _today().year:
                self.assertNotIn(str(_today().year), chat_tools._cuando_del_turno(dia + "T09:00"))


class TestTheConversationsLanguage(unittest.TestCase):
    """Finding 5: Spanish page, English conversation."""

    def setUp(self):
        self._lang, self._token = i18n.bind_lang("es")

    def tearDown(self):
        i18n.unbind(self._token)

    def test_the_tool_rows_speak_the_conversation(self):
        fila = _row("aprobada", _day(6), "08:00")
        with _Patches(_requests([fila])):
            out = chat_tools._tool_mine(PATIENT, {}, chat_tools.ToolInvocation(language="en"))["solicitudes"]
        self.assertEqual(out[0]["cuando"], chat_tools._cuando_del_turno(fila["turno_dt"], "en"))
        self.assertNotEqual(out[0]["cuando"], chat_tools._cuando_del_turno(fila["turno_dt"], "es"))
        self.assertEqual(out[0]["estado_texto"], i18n.t_or("account.mine.requests.confirmed", "", "en"))

    def test_the_english_conversation_gets_its_rows_in_english(self):
        # round 30: the code prints the rows my_requests read, in the conversation's language
        fila = _row("aprobada", _day(6), "08:00", id=31)
        when = chat_tools._cuando_del_turno(fila["turno_dt"], "en")
        answer = "You have this appointment:\n- Nutrition, %s — Confirmed\n\nThe others are cancelled." % when

        def run(usuario, _texto, _clave, _canal):
            block = chat_agent._appointments_now_block(usuario, "en")
            self.assertIn(when, block)
            mine = chat_tools._tool_mine(usuario, {}, chat_tools.ToolInvocation(language="en"))
            return {"texto": answer, "tools": [("my_requests", mine)], "fuentes": [], "idioma": "en"}
        with _Patches(_requests([fila])), patch.object(chat_agent, "_run_turn", side_effect=run), \
                patch.object(chat_tools, "_centros_nombre", return_value={"caps": "CAPS"}), \
                patch.object(chat_tools, "_base_url", return_value="https://sitio.example/"):
            reply = chat_agent.chat_full(PATIENT, "What appointments do I have?", "dni:synthetic", "web")
        self.assertIn(when, reply["texto"])
        self.assertIn(i18n.t_or("account.mine.requests.confirmed", "", "en"), reply["texto"])
        self.assertIn(i18n.t_or("assistant.own_turnos_active", "", "en"), reply["texto"])
        self.assertNotIn("cancelled", reply["texto"])


class TestTheBookedServiceInTheConversationsLanguage(unittest.TestCase):
    """Finding 6."""
    SERVICE = {"id": SERVICE_ID, "nombre": "Medicina general"}

    def _links(self, lang, local, answer):
        with patch.object(chat_tools, "_nombres_localizados", return_value={SERVICE_ID: local}):
            result = {"ok": True, "solicitud_id": 5, "estado": "aprobada", "href": "/request/5",
                      **chat_tools._servicio_reservado(self.SERVICE, SERVICE_ID, lang)}
        enlaces = chat_tools.enlaces_para("Confirmar", answer, [("request_appointment", result)], lang=lang)
        return {e["label"]: e["href"] for e in enlaces}

    def test_portuguese(self):
        links = self._links("pt", "Clínica geral", "Pronto: sua consulta de Clínica geral no CAPS ficou confirmada.")
        self.assertEqual(links.get("Clínica geral"), "/service/" + SERVICE_ID, links)

    def test_english_and_the_spanish_name_in_an_english_answer(self):
        links = self._links("en", "General medicine", "Done: your General medicine appointment is confirmed.")
        self.assertEqual(links.get("General medicine"), "/service/" + SERVICE_ID, links)
        links = self._links("en", "General medicine", "Done: your Medicina general appointment is confirmed.")
        self.assertEqual(links.get("General medicine"), "/service/" + SERVICE_ID, links)

    def test_the_confirmation_question_carries_no_unused_keys(self):
        import inspect
        src = inspect.getsource(chat_tools)
        start = src.index("'confirmation_required':True")
        self.assertNotIn("_servicio_reservado", src[start:start + 200])


# Finding 8 (windows read from the page's text): round 30 prints the page's week lines and reads no
# window from prose (`chat_facts.hours_block`).


class TestTheLanguageAnchorIsTheSegmentsFirstMessage(unittest.TestCase):
    """Finding 10."""

    def _anchor(self, hours_ago, canal="web"):
        created = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        filas = [{"contenido": {"role": "user", "content": "Bom dia"}, "canal": canal, "created": created},
                 {"contenido": {"role": "assistant", "content": "Olá"}, "canal": canal,
                  "created": created + timedelta(minutes=1)}]
        visto = {}

        def first(c, k, since=None):
            visto["since"] = since
            return "Bom dia" if since is None else ""
        with patch.object(chat_agent, "_conversation_pairs", return_value=[(canal, "k")]), \
                patch.object(chat_agent.chat_store, "chat_history_multi", return_value=filas), \
                patch.object(chat_agent.chat_store, "chat_first_user_message", side_effect=first), \
                patch.object(chat_agent.chat_store, "chat_new_session_marker_at", return_value=None), \
                patch.object(chat_agent, "_maybe_summarize_closed_session", return_value=None), \
                patch.object(chat_agent, "_session_gap_hours", return_value=24):
            historial, primero = chat_agent._history_and_anchor(PATIENT, canal, "k")
        return historial, primero, visto.get("since"), filas

    def test_after_the_pause_the_earlier_visit_does_not_set_the_language(self):
        historial, primero, since, filas = self._anchor(chat_agent.WIDGET_PAUSE_HOURS + 1)
        self.assertEqual(historial, [])
        self.assertEqual(primero, "")
        self.assertEqual(since, filas[-1]["created"])

    def test_inside_the_pause_the_first_message_anchors(self):
        historial, primero, since, _filas = self._anchor(1)
        self.assertEqual(len(historial), 2)
        self.assertEqual(primero, "Bom dia")
        self.assertIsNone(since)

    def test_whatsapp_keeps_its_session_anchor(self):
        _historial, primero, since, _filas = self._anchor(chat_agent.WIDGET_PAUSE_HOURS + 1, canal="whatsapp")
        self.assertEqual(primero, "Bom dia")
        self.assertIsNone(since)


if __name__ == "__main__":
    unittest.main()
