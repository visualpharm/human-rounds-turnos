"""Usability round 39: the chat conversations of the round, replayed turn by turn.

The same harness as rounds 31-38: each conversation runs through
`chat_agent.chat_full` with a scripted model (`_call_chat`, so the PII scrub
runs as in production) on a real test database; every expected day is
computed from today, never a fixed date.

D1: the chat opened on a service page answered for the service the saved
conversation was about. The widget now sends the page it is on
(`pagina: {servicio_id, solicitud_id}`), and for that message the page's
service is the subject of the slot search whenever it differs from the
conversation's — unless the message itself names another service. A date the
message names is applied to the page service's slots.

D6: the chat's cancel answer named nothing («Para cancelar, abrí el turno y
confirmá la cancelación.»). It now says whose turno, which service, day and
hour, through the same phrase builder as the change question.
"""
import unittest
from datetime import date, timedelta
from unittest import mock

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round34_chat as r34  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import db_slots  # noqa: E402
from app.modules.chat import chat_api, chat_page  # noqa: E402

_db = r31._db

CARDIO = "cardiologia-hospital"
KINE = "kinesiologia-caps"
_TODOS = r31._TODOS
# Thursdays only (the agenda counts Sunday as 0)
_JUEVES = {"dias": [4], "desde": "08:00", "hasta": "12:00", "cada_min": 30}


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


def _un_jueves():
    """A Thursday at least eight days ahead, inside the booking horizon."""
    d = date.today() + timedelta(days=8)
    while d.weekday() != 3:
        d += timedelta(days=1)
    return d


class _Round39(r34._Round34):
    clave = "r39-conv"

    def setUp(self):
        super().setUp()
        self._solo({"id": CARDIO, "nombre": "Cardiología", "centro": "hospital",
                    "modo": "solicitud", "agenda": _TODOS},
                   {"id": KINE, "nombre": "Kinesiología", "centro": "caps-norte",
                    "modo": "solicitud", "agenda": _JUEVES})
        self.jueves = _un_jueves()

    def _turn_on(self, pagina, texto, *guion):
        self.model.guion = list(guion)
        from app.modules.chat import chat_agent
        out = chat_agent.chat_full(self.usuario, texto, self.clave, "web", pagina=pagina)
        self.assertEqual(self.model.guion, [], "the scripted model was not called to the end")
        return out

    def _cardio_first(self):
        out = self._say_turn("Necesito turno de cardiología en el hospital. ¿Qué tenés?",
                             _call("available_appointments", service_id=CARDIO),
                             _say("Estos son los horarios de Cardiología:"))
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Cardiología"})

    def _assert_cards(self, out, nombre):
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {nombre}, out["turnos"])
        self.assertEqual(r34._dias(out), {self.jueves}, sorted(r34._dias(out)))


# ---- D1: the page the chat is opened on ------------------------------------------

class D1ThePageServiceIsTheSubject(_Round39):

    def _jueves(self):
        return "¿y el jueves " + str(self.jueves.day) + "?"

    def _subject_of_the_model_call(self, llamada):
        """The model's call redirected by `chat_page.subject`: a message that
        names no day, which the code never answers itself (code review of
        round 40, 8: a day named is `_page_day_turn`'s, the model unasked)."""
        self._cardio_first()
        with mock.patch.object(chat_page, "subject", wraps=chat_page.subject) as espia:
            out = self._turn_on({"servicio_id": KINE}, "¿qué turnos hay?",
                                llamada, _say("Estos son los horarios:"))
        self.assertTrue(espia.called, "the model's search did not go through chat_page.subject")
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Kinesiología"}, out["turnos"])

    def test_the_session_service_call_gives_way_to_the_page_service(self):
        self._subject_of_the_model_call(_call("available_appointments", service_id=CARDIO))

    def test_a_call_without_a_service_is_the_page_service(self):
        self._subject_of_the_model_call(_call("available_appointments"))

    def test_the_model_is_told_the_page(self):
        # a message naming no day still goes to the model (a day named is
        # the code's answer since round 40, J1)
        self._cardio_first()
        self._turn_on({"servicio_id": KINE}, "¿qué horarios hay?",
                      _call("available_appointments", service_id=KINE),
                      _say("Estos son los horarios:"))
        self.assertIn(KINE, self.model.vistos[-2])
        self.assertIn("Kinesiología", self.model.vistos[-2])

    def test_the_same_page_as_the_session_changes_nothing(self):
        self._cardio_first()
        out = self._turn_on({"servicio_id": CARDIO}, self._jueves(),
                            _call("available_appointments", service_id=CARDIO),
                            _say("Estos son los horarios:"))
        self._assert_cards(out, "Cardiología")

    def test_a_service_named_in_the_message_wins_over_the_page(self):
        self._cardio_first()
        out = self._turn_on({"servicio_id": KINE},
                            "¿y cardiología el jueves " + str(self.jueves.day) + "?",
                            _call("available_appointments", service_id=CARDIO),
                            _say("Estos son los horarios:"))
        self._assert_cards(out, "Cardiología")

    def test_a_weekday_alone_answered_by_the_code_is_the_page_service(self):
        # «¿y el jueves?» with no number is the code's own answer (round 34):
        # over the page's service too
        self._cardio_first()
        out = self._turn_on({"servicio_id": KINE}, "¿y el jueves?")
        self.assertTrue(out.get("turnos"), out)
        self.assertEqual({t.get("nombre") for t in out["turnos"]}, {"Kinesiología"}, out["turnos"])
        self.assertEqual({d.weekday() for d in r34._dias(out)}, {3})

    def test_no_page_keeps_the_session_service(self):
        self._cardio_first()
        out = self._say_turn(self._jueves(),
                             _call("available_appointments", service_id=CARDIO),
                             _say("Estos son los horarios:"))
        self._assert_cards(out, "Cardiología")

    def test_the_request_just_made_on_the_page_is_named_to_the_model(self):
        rid = self._turno(KINE, "caps-norte", 9, "08:30")
        self._turn_on({"servicio_id": KINE, "solicitud_id": rid}, "¿a qué hora era?",
                      _say("Tu turno es a las 08:30."))
        self.assertIn("#" + str(rid), self.model.vistos[-1])

    def test_someone_elses_request_is_not_named(self):
        otro = dict(r31.PATIENT, dni="30111222", nombre="Otra")
        rid = self._turno(KINE, "caps-norte", 9, "08:30", quien=otro)
        self._turn_on({"servicio_id": KINE, "solicitud_id": rid}, "¿a qué hora era?",
                      _say("No sé."))
        self.assertNotIn("#" + str(rid), self.model.vistos[-1])


class D1TheApiReadsThePage(unittest.TestCase):
    """The body's `pagina`, read once by the API: an unknown shape is no page."""

    def test_a_valid_page(self):
        self.assertEqual(chat_page.from_body({"pagina": {"servicio_id": "kinesiologia-caps",
                                                         "solicitud_id": 12}}),
                         {"servicio_id": "kinesiologia-caps", "solicitud_id": 12})

    def test_a_bad_page_is_none(self):
        for raw in (None, "x", {"servicio_id": 3}, {"servicio_id": "a b"}, {"solicitud_id": "doce"},
                    {"servicio_id": "x" * 200}):
            with self.subTest(raw=raw):
                self.assertIsNone(chat_page.from_body({"pagina": raw}))

    def test_the_turn_hands_the_page_to_the_chat(self):
        from unittest.mock import patch
        vistos = []

        def chat_full(usuario, texto, clave, canal, **kw):
            vistos.append(kw.get("pagina"))
            return {"texto": "ok"}
        with patch("app.modules.chat.chat_agent.chat_full", side_effect=chat_full), \
                patch.object(chat_api, "_within_limits", return_value=True), \
                patch.object(chat_api, "_handoff", return_value=None):
            chat_api.compute_output(chat_api.ChatTurnInput(
                None, "r39-visitante", body={"mensaje": "hola", "pagina": {"servicio_id": KINE}}, headers={}))
        self.assertEqual(vistos, [{"servicio_id": KINE}])


# ---- D6: the cancel answer names the turno -----------------------------------------

class D6TheCancelAnswerNamesTheTurno(_Round39):

    def test_the_holders_turno(self):
        rid = self._turno(CARDIO, "hospital", 9, "09:40")
        out = self._say_turn("Quiero cancelar mi turno de cardiología",
                             _call("cancel_request", id=rid))
        texto = out["texto"]
        # the holder by name too since round 40 (J4): «el turno de Prueba de Cardiología»
        self.assertIn(" de Cardiología", texto)
        self.assertIn("09:40", texto)
        dia = (self.hoy + timedelta(days=9)).date()
        self.assertIn(str(dia.day), texto)
        self.assertIn("/request/" + str(rid), out.get("human_confirmation") or "")

    def test_a_turno_of_someone_in_their_care_says_whose(self):
        hijo = r31.CHILD
        db_slots.save_dependent(self.usuario["dni"], hijo["dni"], hijo["nombre"], hijo["apellido"],
                                hijo["nacimiento"], hijo["sexo"], "hijo")
        self.addCleanup(db_slots.delete_dependent, self.usuario["dni"], hijo["dni"])
        rid = self._turno(KINE, "caps-norte", 9, "08:30", quien=hijo, solicitante=self.usuario["dni"])
        out = self._say_turn("Cancelá el turno de mi hijo", _call("cancel_request", id=rid))
        self.assertIn("el turno de Hijo de Kinesiología", out["texto"])
        self.assertIn("08:30", out["texto"])

    def test_a_turno_not_of_the_account_names_nothing(self):
        otro = dict(r31.PATIENT, dni="30111222", nombre="Otra")
        rid = self._turno(CARDIO, "hospital", 9, "09:40", quien=otro)
        out = self._say_turn("Cancelá el turno", _call("cancel_request", id=rid))
        self.assertNotIn("Cardiología", out["texto"])
        self.assertNotIn("09:40", out["texto"])


if __name__ == "__main__":
    unittest.main()
