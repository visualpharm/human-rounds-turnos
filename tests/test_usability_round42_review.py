"""Review of usability round 42: the chat findings.

Finding 1: round 42 told a statement from a question by the absence of «?»,
of a slot request and of a slot noun alone. «cuando es mi cita», «mis citas»
and «el segundo» (right under the list of the patient's turnos) ask about the
patient's own turnos with no «?» and were read as statements: the code's list
was kept off, and a wrong status the model wrote with no clock (a cancelled
turno «confirmado») stayed (the round 31 J1 rule lost). A message is a
statement only when nothing in it points at the turnos: no first-person
possessive (`chat_tools._re_possessive`), no interrogative word of its
language (`chat_tools._INTERROGATIVES`), and it does not answer the previous
answer — one that ended in a question or printed the patient's turnos.

Finding 2: when the model's whole answer to a statement was the sentence
about a cancelled turno, that sentence went, the text was left empty, and the
emptiness let the rows block it had produced print again under «Cancelados y
pasados». A statement prints no block of the patient's turnos whatever text
is left; an empty answer gets the chat's neutral reply.

Finding 5: the day asked leads the model's lines (round 42, F4) only where a
sentence ends with a space after it: Japanese and Chinese end theirs with
«。» and no space, so the line read as one sentence and the model's line went
first. The one sentence splitter of the chat splits after a CJK full stop too.
"""
import unittest

import _env  # noqa: E402,F401
import test_usability_round31_chat as r31  # noqa: E402
import test_usability_round42_chat as r42  # noqa: E402
from test_usability_round31_chat import _call, _say  # noqa: E402

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_agent, chat_facts, chat_opening  # noqa: E402
from app.patient_web import site_schedule  # noqa: E402

_db = r31._db
NUTRI = r42.NUTRI


def setUpModule():
    _db.set_up()


def tearDownModule():
    _db.tear_down()


# ---- finding 1: a question about the own turnos without «?» ---------------------------

class Finding1OwnTurnosWithoutAQuestionMark(r42._Round42):
    clave = "r42-review-conv"

    def _confirmado(self, mensaje):
        """The model reads the turnos and calls the cancelled one confirmed,
        with no clock: the code's list must answer instead, the same answer
        the same question gets with its «¿?»."""
        self._cancelled_cardiologia()
        largo = site_schedule.long_date(self.miercoles.isoformat())
        dice = _say(f"Tu turno de Cardiología del {largo} está confirmado.")
        out = self._turn_free({"servicio_id": NUTRI}, mensaje, _call("my_requests"), dice)
        self.assertNotIn("confirmado", out["texto"].lower(), out["texto"])
        con_signos = self._turn_free({"servicio_id": NUTRI}, f"¿{mensaje}?", _call("my_requests"), dice)
        self.assertEqual(out["texto"], con_signos["texto"])
        return out

    def test_cuando_es_mi_cita(self):
        self._confirmado("cuando es mi cita")

    def test_mis_citas(self):
        self._confirmado("mis citas")

    def test_el_segundo_under_the_list(self):
        self._cancelled_cardiologia()
        out = self._turn_free({"servicio_id": NUTRI}, "¿Qué turnos tengo, también los cancelados?",
                              _call("my_requests", anteriores=True), _say("Estos son tus turnos."))
        self.assertIn("Cardiología", out["texto"])
        largo = site_schedule.long_date(self.miercoles.isoformat())
        out = self._turn_free({"servicio_id": NUTRI}, "el segundo", _call("my_requests", cual=2),
                              _say(f"Tu turno de Cardiología del {largo} está confirmado."))
        self.assertNotIn("confirmado", out["texto"].lower(), out["texto"])

    def test_what_makes_a_statement(self):
        for mensaje in ("cuando es mi cita", "mis citas", "donde queda el centro"):
            self.assertFalse(chat_agent._a_statement(mensaje, "es"), mensaje)
        # «el segundo» answers the list printed before it; alone it says nothing
        self.assertFalse(chat_agent._a_statement("el segundo", "es", {"content": "x", "turnos": [4, 5]}))
        self.assertFalse(chat_agent._a_statement("el segundo", "es", {"content": "¿Cuál de los dos?"}))
        self.assertTrue(chat_agent._a_statement("el segundo", "es", {"content": "Listo.", "turnos": []}))
        # round 42's F3 statement stays one
        self.assertTrue(chat_agent._a_statement(r42.C1_PESO, "es"))
        self.assertTrue(chat_agent._a_statement(r42.C1_PESO, "es", {"content": "Gracias.", "turnos": []}))


# ---- finding 2: the whole answer was the sentence about the cancelled turno -------------

class Finding2NothingLeftButTheSentence(r42._Round42):
    clave = "r42-review-f2"

    def test_c1_step10_the_answer_is_only_that_sentence(self):
        self._cancelled_cardiologia()
        largo = site_schedule.long_date(self.miercoles.isoformat())
        out = self._turn_free({"servicio_id": NUTRI}, r42.C1_PESO,
                              _say(f"Veo que tus turnos de Cardiología del {largo} a las 08:00 "
                                   "están cancelados."))
        self.assertNotIn("Cancelados y pasados", out["texto"])
        self.assertEqual(self._de_la_cuenta(out["texto"]), [], out["texto"])
        self.assertNotIn("08:00", out["texto"])
        self.assertEqual(out["texto"].strip(),
                         i18n.t_or("assistant.rephrase", "¿Podés repetirlo de otra forma?", "es"))


# ---- finding 5: Japanese and Chinese sentences -----------------------------------------

class Finding5CjkSentences(unittest.TestCase):

    def test_the_splitter_splits_after_a_cjk_full_stop(self):
        self.assertEqual(chat_facts.sentences("木曜日：栄養科の空き時間はありません。最も近い日時："),
                         ["木曜日：栄養科の空き時間はありません。", "最も近い日時："])
        self.assertEqual(chat_facts.sentences("周四：营养科没有空闲时段。最近的时段："),
                         ["周四：营养科没有空闲时段。", "最近的时段："])
        # a space after it still splits once, and no empty piece is left
        self.assertEqual(chat_facts.sentences("A。 B。"), ["A。", "B。"])
        self.assertEqual(chat_facts.sentences("A。"), ["A。"])

    def test_the_day_asked_leads_in_japanese(self):
        linea = "木曜日：栄養科の空き時間はありません。最も近い日時："
        modelo = "よろしければ、別のセンターで栄養科を探すこともできます。"
        hecho = chat_opening.over_the_cards(linea, [modelo], [], True)
        self.assertLess(hecho.index("空き時間はありません"), hecho.index("別のセンター"), hecho)
        self.assertTrue(hecho.endswith("最も近い日時："), hecho)


if __name__ == "__main__":
    unittest.main()
