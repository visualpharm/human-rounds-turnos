"""Usability round 43, J1: the Zoonosis page books every bookable service.

«/zoonosis» offered booking buttons only for the castration services: the
page listed the services of its centre flagged `castracion`, so the demo's
«Vacuna antirrábica» (booked online, `modo: solicitud`) had no entry and the
person who came to vaccinate a dog found only a WhatsApp number. Rule: every
service of the page's centre that offers appointments online
(`site_availability._offers_appointments`, the one test of the listing, the
band and the wizard) gets its button, named by the service, derived from the
catalog. A walk-in one (Pinamar's vaccine, «sin turno») gets none: walk-in
never offers appointments.
"""
import re
import unittest
from unittest import mock

import _env  # noqa: E402,F401

from app.patient_web import catalog, site_centers, site_news  # noqa: E402


def _ctas(html):
    """{service id: label} of the page's booking buttons."""
    return {m.group(1): m.group(2) for m in
            re.finditer(r'<a class="stz-cta" href="/service/([^"]+)">([^<]+)</a>', html)}


class DemoZoonosisBooksEveryService(unittest.TestCase):
    """The demo pack (example-town): castration of dogs and cats and the
    rabies vaccine, all three booked online."""

    def test_every_bookable_service_of_the_centre_has_its_button(self):
        ctas = _ctas(site_news._page_zoonosis().decode())
        self.assertIn("antirrabica-zoonosis", ctas)
        self.assertEqual(ctas["antirrabica-zoonosis"], "Vacuna antirrábica")
        self.assertIn("castracion-perro-zoonosis", ctas)
        self.assertIn("castracion-gato-zoonosis", ctas)

    def test_the_page_does_not_say_only_castration_is_booked_online(self):
        html = site_news._page_zoonosis().decode()
        self.assertNotIn("El turno de castración se pide en línea", html)


# Pinamar's shape (its pack, 2026-12-05): the centre is «zoonosis», both
# castrations booked online, the vaccine walk-in («sin turno»).
_CENTRO = {"slug": "zoonosis", "name": "Zoonosis", "animales": True, "bookable": True, "hsi_off": True,
           "address": "Boulevard de Av. Intermédanos", "whatsapp": "2254 60-2222"}
_ENLACE = {"id": "zoonosis", "nombre": "Zoonosis", "href": "/zoonosis", "centro": "zoonosis",
           "pagina": {"nota": "El turno de castración se pide en línea, a nombre del dueño."}}


def _svc(sid, nombre, modo, **extra):
    return dict({"id": sid, "nombre": nombre, "centro": "zoonosis", "modo": modo, "cluster": "zoonosis",
                 "categoria": "consultorios", "edad": {"min": None, "max": None}, "palabras": []}, **extra)


_SERVICIOS = [
    _svc("castracion-perro-zoonosis", "Castración de perro", "solicitud", castracion=True, especie="perro"),
    _svc("castracion-gato-zoonosis", "Castración de gato", "solicitud", castracion=True, especie="gato"),
    _svc("antirrabica-zoonosis", "Vacuna antirrábica", "walkin"),
    # another centre's service never joins the page
    {"id": "medicina-general-valeria", "nombre": "Medicina general", "centro": "caps-valeria", "modo": "solicitud"},
]


class PinamarShapedZoonosis(unittest.TestCase):
    def _page(self, servicios):
        real = catalog._merged

        def merged(tipo, *a, **k):
            if tipo == "servicios":
                return servicios, {}
            return real(tipo, *a, **k)

        with mock.patch.object(site_centers, "_link_by_id", return_value=_ENLACE), \
                mock.patch.object(site_centers, "_centers_by_slug", return_value={"zoonosis": _CENTRO}), \
                mock.patch.object(site_centers, "_center_photo", return_value=""), \
                mock.patch.object(catalog, "_merged", side_effect=merged):
            return site_news._page_zoonosis().decode()

    def test_the_walk_in_vaccine_gets_no_booking_button(self):
        ctas = _ctas(self._page(_SERVICIOS))
        self.assertEqual(sorted(ctas), ["castracion-gato-zoonosis", "castracion-perro-zoonosis"])

    def test_a_bookable_service_without_the_castration_flag_gets_its_button(self):
        servicios = [dict(s) for s in _SERVICIOS]
        servicios[2]["modo"] = "solicitud"
        ctas = _ctas(self._page(servicios))
        self.assertEqual(ctas.get("antirrabica-zoonosis"), "Vacuna antirrábica")
        self.assertNotIn("medicina-general-valeria", ctas)


if __name__ == "__main__":
    unittest.main()
