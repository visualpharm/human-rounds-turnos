"""test_chat_booking_receipt.py — a booking made in the chat ends with the
receipt's facts, not with «confirmado por las reglas del servicio».

Usability round 25 (J3): the chat closed a booking with one sentence about the
service's rules. The wizard's receipt names who attends, the centre with its
address and room, and what state the request is in; the chat now says the same
facts and hands the page of that turno (`/request/<id>`), for a confirmed
turno and for one the desk still has to review.

Run: python3 -m unittest discover -s tests -p "test_chat_booking_receipt.py"
"""

import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import i18n  # noqa: E402
from app.modules.chat import chat_agent, chat_tools  # noqa: E402

_DAY = (date.today() + timedelta(days=9)).isoformat()
_SERVICE = {"id": "servicio-x", "nombre": "Diabetología", "modo": "solicitud",
            "centro": "centro-x", "consultorio": "4"}
_CENTER = {"slug": "centro-x", "name": "CAPS Ostende", "address": "Cádiz 1250, Ostende"}
_USER = {"dni": "99000001", "nombre": "Ana", "apellido": "Prueba"}
_ARGS = {"service_id": "servicio-x", "date": _DAY, "time": "08:00"}


def _row(estado, **extra):
    """The request as the database hands it (one row, by id)."""
    row = {"id": 4711, "dni": "99000001", "solicitante_dni": None, "servicio_id": "servicio-x",
           "centro_slug": "centro-x", "estado": estado}
    row.update(extra)
    return row


_DOCTORS = [{"id": "doc-9", "nombre": "Lucía Paz"}]


class ReciboDelChat(unittest.TestCase):
    def _book(self, estado, row, lang="es", existing=None, service=None, user=None):
        created = {"ok": True, "id": 4711, "estado": estado}
        service = service or _SERVICE
        token = i18n._ACTIVE.set(lang)
        try:
            with patch("app.patient_web.site_catalog._service_by_id", return_value=dict(service)), \
                 patch("app.patient_web.catalog.service_by_id", return_value=dict(service)), \
                 patch("app.patient_web.catalog.doctors", return_value=[dict(d) for d in _DOCTORS]), \
                 patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
                 patch("app.patient_web.catalog.center_animals", return_value=False), \
                 patch("app.patient_web.site_centers._centers_by_slug", return_value={"centro-x": dict(_CENTER)}), \
                 patch.object(chat_tools, "_centros_nombre", return_value={"centro-x": _CENTER["name"]}), \
                 patch.object(chat_tools, "_slots_de", return_value=[{"dia": _DAY, "hora": "08:00"}]), \
                 patch.object(chat_tools.chat_store, "active_booking_request_by_slot", return_value=existing), \
                 patch.object(chat_tools.chat_store, "get_booking_request", return_value=row) as leida, \
                 patch.object(chat_tools.chat_store, "list_by_dni",
                              side_effect=AssertionError("the receipt reads one row, not the list")), \
                 patch("app.modules.turnos.booking_requests._public_row",
                       side_effect=AssertionError("the receipt does not build the whole card")), \
                 patch("app.modules.turnos.booking_create.create_request", return_value=(200, created)):
                out = chat_tools._tool_request(
                    dict(user or _USER), dict(_ARGS),
                    chat_tools.ToolInvocation(channel="web", conversation_key="k",
                                              confirmed_booking=dict(_ARGS), language=lang))
            leida.assert_called_once_with(4711)
            return out
        finally:
            i18n._ACTIVE.reset(token)

    def test_a_confirmed_turno_ends_with_who_where_and_its_page(self):
        out = self._book("aprobada", _row("aprobada", medico_asignado="Lucía Paz"))
        nota = out["nota"]
        self.assertNotIn("reglas del servicio", nota)
        for fact in ("confirmado", "Diabetología", "08:00", "Lucía Paz", "CAPS Ostende",
                     "Cádiz 1250", "Consultorio 4"):
            self.assertIn(fact, nota)
        self.assertEqual(out["href"], "/request/4711")
        self.assertEqual(out["estado"], "aprobada")

    def test_a_pending_request_says_it_is_under_review_with_the_same_facts(self):
        out = self._book("pendiente", _row("pendiente", slot_medico_id="doc-9"))
        nota = out["nota"]
        self.assertNotIn("confirmado.", nota)
        self.assertIn(i18n.t_or("service.success.pending_title_turno", "", "es"), nota)
        for fact in ("Diabetología", "08:00", "Lucía Paz", "CAPS Ostende", "Cádiz 1250"):
            self.assertIn(fact, nota)
        self.assertEqual(out["href"], "/request/4711")

    def test_no_doctor_no_room_leaves_no_empty_phrase(self):
        sin_sala = {k: v for k, v in _SERVICE.items() if k != "consultorio"}
        nota = self._book("aprobada", _row("aprobada"), service=sin_sala)["nota"]
        self.assertIn("CAPS Ostende", nota)
        self.assertNotIn("None", nota)
        self.assertNotIn(" .", nota)
        self.assertNotIn(", .", nota)

    def test_a_recovered_request_reads_the_same_receipt(self):
        out = self._book("aprobada", _row("aprobada", medico_asignado="Lucía Paz"),
                         existing={"id": 4711, "estado": "aprobada"})
        self.assertTrue(out["recuperada"])
        self.assertIn("Lucía Paz", out["nota"])
        self.assertEqual(out["href"], "/request/4711")

    def test_the_receipt_is_written_in_the_conversations_language(self):
        nota = self._book("aprobada", _row("aprobada", medico_asignado="Lucía Paz"), lang="en")["nota"]
        self.assertIn(i18n.t_or("service.success.confirmed_title", "", "en"), nota)
        self.assertNotIn("Te atiende", nota)

    def test_a_row_that_cannot_be_read_still_confirms(self):
        token = i18n._ACTIVE.set("es")
        try:
            with patch("app.patient_web.site_catalog._service_by_id", return_value=dict(_SERVICE)), \
                 patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
                 patch("app.patient_web.catalog.center_animals", return_value=False), \
                 patch.object(chat_tools, "_slots_de", return_value=[{"dia": _DAY, "hora": "08:00"}]), \
                 patch.object(chat_tools.chat_store, "active_booking_request_by_slot", return_value=None), \
                 patch.object(chat_tools.chat_store, "get_booking_request", side_effect=RuntimeError("db down")), \
                 patch("app.modules.turnos.booking_create.create_request",
                       return_value=(200, {"ok": True, "id": 4711, "estado": "aprobada"})):
                out = chat_tools._tool_request(
                    dict(_USER), dict(_ARGS),
                    chat_tools.ToolInvocation(confirmed_booking=dict(_ARGS)))
        finally:
            i18n._ACTIVE.reset(token)
        self.assertTrue(out["ok"])
        self.assertIn("Diabetología", out["nota"])
        self.assertIn("08:00", out["nota"])

    def test_someone_elses_request_gives_none_of_its_facts(self):
        ajena = _row("aprobada", dni="99000777", solicitante_dni="99000778", medico_asignado="Lucía Paz")
        nota = self._book("aprobada", ajena)["nota"]
        self.assertNotIn("Lucía Paz", nota)
        self.assertNotIn("Consultorio 4", nota)
        self.assertIn("Diabetología", nota)

    def test_the_one_who_asked_for_a_dependent_reads_the_receipt(self):
        hijo = _row("aprobada", dni="99000555", solicitante_dni="99000001", medico_asignado="Lucía Paz")
        nota = self._book("aprobada", hijo)["nota"]
        self.assertIn("Lucía Paz", nota)
        self.assertIn("Consultorio 4", nota)

    def test_the_centre_is_named_in_the_conversations_language(self):
        nombres = {"es": {"centro-x": "CAPS Ostende"}, "en": {"centro-x": "Ostende Health Centre"}}
        with patch("app.patient_web.site_centers._centers_by_slug", return_value={"centro-x": dict(_CENTER)}), \
             patch.object(chat_tools, "_centros_nombre", side_effect=lambda lang=None: nombres.get(lang, {})):
            self.assertEqual(chat_tools._receipt_place(_SERVICE, {"centro_slug": "centro-x"}, "en"),
                             "Ostende Health Centre, Cádiz 1250, Ostende")
            # a language with no name of its own keeps the pack's
            self.assertEqual(chat_tools._receipt_place(_SERVICE, {"centro_slug": "centro-x"}, "ja"),
                             "CAPS Ostende, Cádiz 1250, Ostende")


class ElReciboNuncaPierdeLaConfirmacion(unittest.TestCase):
    """The request is made before its receipt is written: a receipt that
    cannot be composed leaves the short confirmation, on both paths, and the
    person who answered «Confirmar» still gets it (review of round 25)."""

    def _confirm(self, existing=None):
        proposal = {"args": dict(_ARGS), "patient_dni": "99000001",
                    "created": chat_tools.clock_time(), "lang": "es"}
        token = i18n._ACTIVE.set("es")
        try:
            with patch("app.patient_web.site_catalog._service_by_id", return_value=dict(_SERVICE)), \
                 patch("app.patient_web.site_availability._offers_appointments", return_value=True), \
                 patch("app.patient_web.catalog.center_animals", return_value=False), \
                 patch.object(chat_tools, "_slots_de", return_value=[{"dia": _DAY, "hora": "08:00"}]), \
                 patch.object(chat_tools.chat_store, "chat_metadata_get", return_value=dict(proposal)), \
                 patch.object(chat_tools.chat_store, "chat_take_booking_proposal", return_value=dict(proposal)), \
                 patch.object(chat_tools.chat_store, "active_booking_request_by_slot", return_value=existing), \
                 patch.object(chat_tools, "_booking_receipt", side_effect=RuntimeError("catalogue gone")), \
                 patch("app.modules.turnos.booking_create.create_request",
                       return_value=(200, {"ok": True, "id": 4711, "estado": "aprobada"})):
                return chat_tools.confirm_booking_reply(dict(_USER), "Confirmar", "web", "k")
        finally:
            i18n._ACTIVE.reset(token)

    def test_a_new_booking_still_answers_confirmed(self):
        out = self._confirm()
        self.assertIsNotNone(out)
        self.assertTrue(out["ok"])
        self.assertEqual(out["solicitud_id"], 4711)
        self.assertEqual(out["nota"], i18n.t_or("service.success.confirmed_title", "", "es"))
        self.assertEqual(out["href"], "/request/4711")

    def test_a_recovered_booking_still_answers_confirmed(self):
        out = self._confirm(existing={"id": 4711, "estado": "aprobada"})
        self.assertIsNotNone(out)
        self.assertTrue(out["recuperada"])
        self.assertEqual(out["nota"], i18n.t_or("service.success.confirmed_title", "", "es"))


class EnlaceAlTurno(unittest.TestCase):
    def test_the_chip_opens_that_turno(self):
        enlaces = chat_tools.enlaces_para(
            "Confirmar", "Listo, el turno ya está confirmado.",
            [("request_appointment", {"ok": True, "solicitud_id": 4711, "href": "/request/4711"})],
            lang="es")
        self.assertIn("/request/4711", [e["href"] for e in enlaces])

    def test_the_confirm_reply_is_booked_in_the_proposals_language(self):
        proposal = {"args": dict(_ARGS), "patient_dni": "99000001",
                    "created": chat_tools.clock_time(), "lang": "en"}
        with patch.object(chat_tools.chat_store, "chat_metadata_get", return_value=dict(proposal)), \
             patch.object(chat_tools.chat_store, "chat_take_booking_proposal", return_value=dict(proposal)), \
             patch.object(chat_tools, "_tool_request", return_value={"ok": True}) as book:
            chat_tools.confirm_booking_reply(dict(_USER), "confirm", "web", "k")
        self.assertEqual(book.call_args.args[2].language, "en")

    def test_whatsapp_gets_the_address_of_the_turno_as_text(self):
        turno = {"texto": "Listo, el turno ya está confirmado.", "idioma": "es",
                 "tools": [("request_appointment",
                            {"ok": True, "solicitud_id": 4711, "href": "/request/4711"})]}
        with patch.object(chat_agent, "_run_turn", return_value=turno), \
             patch.object(chat_tools, "_base_url", return_value="https://turnos.example"):
            salida = chat_agent.chat(dict(_USER), "Confirmar", "wa:1", "whatsapp")
        self.assertIn("https://turnos.example/request/4711", salida)


if __name__ == "__main__":
    unittest.main()
