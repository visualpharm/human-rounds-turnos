"""Code review of usability round 32: the nine findings, each pinned.

1. `_tool_request` reads the pack's notices once per call again.
2. A dropped proposal comes back only over an answer that claims a booking;
   a canned, outage or emergency turn is never replaced.
3. «No, gracias 😊» is a refusal.
4. A reply books only when it accepts THIS proposal: it starts with a yes,
   and no conditional, question or other request follows.
5. The weekday of hours printed before is cut and printed only on an hours
   question; any other sentence naming that weekday stays.
6. The proposal restated by the code is not a tool call of the turn: the
   phone block still prints beside it.
7. Earlier slot cards come back only over an answer naming their day AND
   hour (or the model's question offering them).
9. «el segundo» counts the rows the list prints, once each.

(8 is a node test: tests/usability-round32-review-load.test.mjs.)
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round32_chat as r32  # noqa: E402
from test_usability_round31_chat import TEL_CAPS, _call, _say  # noqa: E402

from app.core import tz  # noqa: E402
from app.modules.chat import chat_facts, chat_tools  # noqa: E402

_db = r31._db


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


# ---- 1: one reading of the notices per booking call -----------------------------

class F1OneReadingOfTheNotices(unittest.TestCase):

    def test_tool_request_reads_the_notices_once(self):
        from app.patient_web import site_catalog
        leidas = []

        def avisos():
            leidas.append(1)
            return []

        def servicio(_sid):
            # two questions about notices inside one call
            site_catalog.service_announcements({"id": "x"})
            site_catalog.service_announcements({"id": "x"})
            return None

        with patch.object(site_catalog, "_announcements", side_effect=avisos), \
                patch.object(site_catalog, "_service_by_id", side_effect=servicio):
            out = chat_tools._tool_request(None, {"service_id": "x"}, None)
        self.assertIn("error", out)
        self.assertEqual(len(leidas), 1)


# ---- 2: what replaces the answer after a dropped proposal -------------------------

class F2OnlyAClaimBecomesTheProposal(r32._Round32):

    def _sin_propuesta(self):
        return not chat_tools.chat_store.chat_metadata_get("web", self.clave, "booking_proposal")

    def test_gracias_lo_pienso_keeps_the_models_answer(self):
        self._proponer()
        out = self._say_turn("gracias, lo pienso", _say("Dale, avisame cuando quieras."))
        self.assertIn("avisame cuando quieras", out["texto"])
        self.assertFalse(out.get("human_confirmation"), out)
        self.assertEqual(self._reservas(), [])

    def test_a_plain_thanks_keeps_the_models_answer(self):
        self._proponer()
        out = self._say_turn("gracias", _say("De nada."))
        self.assertIn("De nada.", out["texto"])
        self.assertFalse(out.get("human_confirmation"), out)
        self.assertEqual(self._reservas(), [])

    def test_the_emergency_answer_stays_whole(self):
        self._proponer()
        linea = "Si es una urgencia, no esperes a este chat: llamá ahora al 107 o andá a la guardia."
        out = self._say_turn("me duele mucho el pecho", _say(linea))
        self.assertIn(linea, out["texto"])
        self.assertNotIn("10:20", out["texto"])
        self.assertFalse(out.get("human_confirmation"), out)
        self.assertEqual(self._reservas(), [])
        self.assertTrue(self._sin_propuesta())

    def test_the_outage_answer_stays_whole(self):
        self._proponer()
        # no model answer scripted: the call fails and the turn is the outage
        out = self._say_turn("ah bueno")
        self.assertNotIn("10:20", out["texto"])
        self.assertFalse(out.get("human_confirmation"), out)
        self.assertEqual(self._reservas(), [])


# ---- 3: a refusal with an emoji ------------------------------------------------------

class F3ARefusalWithAnEmoji(unittest.TestCase):

    def test_no_gracias_with_an_emoji_refuses(self):
        for texto in ("No, gracias 😊", "no gracias 🙏", "nein danke 🙂", "no thanks ✨"):
            with self.subTest(texto=texto):
                self.assertTrue(chat_tools.refuses(texto))

    def test_a_yes_with_an_emoji_is_no_refusal(self):
        self.assertFalse(chat_tools.refuses("sí 😊"))


# ---- 4: a yes accepts THIS proposal -----------------------------------------------------

class F4AYesAcceptsThisProposal(r32._Round32):

    def _propuesta(self, lang):
        dia = (self.hoy + timedelta(days=2)).date()
        return {"args": {"service_id": "cardiologia-hospital", "date": dia.isoformat(),
                         "time": "10:20"}, "lang": lang}

    def test_the_table(self):
        d = (self.hoy + timedelta(days=2)).day
        reserva = [
            ("es", "sí"), ("es", "dale"), ("es", "sí, dale, reservame ese"), ("es", "bueno, sí, ese"),
            ("es", "perfecto, ese me queda bien"), ("es", "dale, me sirve, reservalo"),
            ("es", "sí, por favor"), ("es", f"sí, el {d} a las 10:20"), ("es", "ok, gracias"),
            ("es", "gracias, sí"),
            ("en", "Yes please, book that one for me"), ("en", "yeah sure"), ("en", "Yes, that works"),
            ("en", "sure, book it"),
            ("de", "ja"), ("de", "Ja, bitte"), ("de", "ja gerne"), ("de", "Ja, passt"),
            ("de", "Danke, ja"), ("de", "genau, den nehme ich"),
        ]
        no_reserva = [
            ("es", "si puedo te aviso"), ("es", "ok y cuanto sale la consulta"),
            ("es", "sí, y el teléfono del hospital"), ("es", "si me acuerdo lo confirmo"),
            ("es", "sí, como llego al hospital"), ("es", "dale, cuando abre la guardia"),
            ("en", "ok and how much is it"), ("en", "yes, what do I need to bring"),
            ("en", "sure, when do I have to be there"), ("en", "ok and the phone number of the hospital"),
            ("en", "I'll let you know, ok"), ("en", "yes and where is it"),
            ("de", "ok und was kostet das"), ("de", "ja, wie komme ich hin"),
            ("de", "ja, wann muss ich da sein"), ("de", "ja und die Telefonnummer vom Hospital"),
            ("de", "ich melde mich, ok"), ("de", "ja, wo ist das"),
        ]
        for lang, texto in reserva:
            with self.subTest(books=texto):
                self.assertTrue(chat_tools._is_confirm_reply(texto, lang, self._propuesta(lang)), texto)
        for lang, texto in no_reserva:
            with self.subTest(does_not_book=texto):
                self.assertFalse(chat_tools._is_confirm_reply(texto, lang, self._propuesta(lang)), texto)

    def test_a_doubt_restates_the_proposal_and_books_nothing(self):
        self._proponer()
        out = self._say_turn("si puedo te aviso", _say("Dale, avisame."))
        self.assertEqual(self._reservas(), [])
        self.assertIn("10:20", out["texto"])
        self.assertTrue(out.get("human_confirmation"), out)
        self._say_turn("sí")  # the restated proposal books on a plain yes
        self.assertEqual(self._horas_reservadas(), ["10:20"])

    def test_a_question_without_a_question_mark_books_nothing(self):
        self._proponer()
        out = self._say_turn("ok y cuanto sale la consulta", _say("La consulta no tiene costo."))
        self.assertEqual(self._reservas(), [])
        self.assertIn("no tiene costo", out["texto"])


# ---- 5: the weekday block only on an hours question ---------------------------------

class F5TheWeekdayOnlyOnAnHoursQuestion(r31.C1OneWeekday):
    clave = "r32v-weekday"
    test_the_weekday_is_its_weekly_hours_then_the_dated_one = None  # round 31's own

    def _horarios(self):
        self._say_turn(
            "¿Qué días atiende pediatría en el CAPS Norte?",
            _call("search_services", query="Pediatría", horario=True),
            _say("Pediatría en el CAPS Norte atiende estos días:"))

    def test_a_question_that_is_not_about_hours_keeps_the_answer(self):
        self._horarios()
        out = self._say_turn("¿el lunes tengo que ir en ayunas?", _say("Sí, el lunes vení en ayunas."))
        self.assertIn("Sí, el lunes vení en ayunas.", out["texto"])
        self.assertNotIn("de 14 a 16", out["texto"])

    def test_an_hours_question_keeps_the_other_sentence_about_that_day(self):
        self._horarios()
        out = self._say_turn("el lunes a qué hora abre? tengo que ir en ayunas?",
                             _say("El lunes abre de 8 a 12. Sí, el lunes vení en ayunas."))
        self.assertIn("de 14 a 16", out["texto"])
        self.assertIn("vení en ayunas", out["texto"])
        self.assertNotIn("abre de 8 a 12", out["texto"])


# ---- 6: the restated proposal is not a tool call -------------------------------------

class F6APhoneQuestionWhileAProposalWaits(r32._Round32):

    def test_the_phone_block_and_the_proposal_restated(self):
        self._proponer()
        out = self._say_turn("¿y el teléfono del CAPS Norte?",
                             _call("search_services", query="Medicina general CAPS Norte", telefono=True),
                             _say("Te paso el teléfono."))
        self.assertIn(TEL_CAPS, out["texto"])
        self.assertIn("10:20", out["texto"])
        self.assertTrue(out.get("human_confirmation"), out)
        self.assertEqual(self._reservas(), [])


# ---- 7: earlier cards come back only by their day and hour -----------------------------

class F7CardsBackOnlyByDayAndHour(r32._Round32):

    def _tarjetas(self):
        out = self._say_turn("quiero un turno de cardiología",
                             _call("available_appointments", service_id="cardiologia-hospital"),
                             _say("Estos son los horarios:"))
        self.assertTrue(out.get("turnos"), out)
        return out["turnos"]

    def test_another_subject_at_the_same_hour_brings_no_cards(self):
        hora = self._tarjetas()[0]["hora"]
        out = self._say_turn("¿y el laboratorio?", _say(f"El laboratorio abre a las {hora}."))
        self.assertFalse(out.get("turnos"), out)

    def test_an_hour_without_its_day_brings_no_cards(self):
        hora = self._tarjetas()[0]["hora"]
        out = self._say_turn("¿desde qué hora atiende?", _say(f"El cardiólogo atiende desde las {hora}."))
        self.assertFalse(out.get("turnos"), out)

    def test_the_day_and_hour_bring_that_card_back(self):
        carta = self._tarjetas()[0]
        dia = int(carta["dia"][8:10])
        out = self._say_turn("¿sigue libre el primero?",
                             _say(f"Sí, el {dia} a las {carta['hora']} sigue libre."))
        self.assertIn((carta["dia"], carta["hora"]),
                      {(t["dia"], t["hora"]) for t in out.get("turnos") or []}, out)


# ---- 9: «el segundo» counts the rows the list prints --------------------------------------

class F9TheSecondIsTheSecondPrinted(unittest.TestCase):

    def test_a_repeated_row_counts_once(self):
        ahora = datetime.now(tz.tzinfo())
        tarde = (ahora - timedelta(days=1)).isoformat()
        antes = (ahora - timedelta(days=3)).isoformat()

        def fila(i, servicio, cuando, dt):
            return {"id": i, "servicio": servicio, "centro": "CAPS Norte", "cuando": cuando,
                    "estado": "cancelada", "estado_texto": "Cancelada", "turno_dt": dt}

        filas = [fila(1, "Medicina general", "ayer, 12:20", tarde),
                 fila(2, "Medicina general", "ayer, 12:20", tarde),
                 fila(3, "Cardiología", "hace tres días, 09:00", antes)]
        texto = chat_facts._one_turno_answer(filas, {"cual": 2}, "", "es", ahora, anteriores=True)
        self.assertIn("Cardiología", texto)
        self.assertNotIn("Medicina general", texto)


if __name__ == "__main__":
    unittest.main()
