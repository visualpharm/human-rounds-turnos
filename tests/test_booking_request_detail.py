"""test_booking_request_detail.py — ruteo nativo de /request/<id> en
patient_site_router._request_redirect (la transport legacy patient_web/site_*.py.handle()
se retiró con la topología pre-refactor, 2026-08-30).

La página de detalle propia (patient_web/site_*.py:_page_request_detail) se retiró
el 2026-08-01 (the product owner: "everything should be in the acc list") — todo lo que
mostraba (estado, cancelar, avisame si se libera antes) vive ahora en cada
tarjeta de /my-requests (my-requests.js). /request/<id> queda como un simple
302 a /my-requests para no romper bookmarks/emails viejos, sea cual sea el id.

Correr:  python3 -m unittest discover -s tests -p "test_*.py"   (desde la raíz)
"""
import asyncio
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import _env  # noqa: E402
_env.process_set(TURNOS_ENV_FILE="/dev/null")
_env.process_defaults(DATABASE_URL="")
_env.process_set(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from starlette.requests import Request  # noqa: E402

from app.patient_web import patient_site_router  # noqa: E402


def _request(path, query=b""):
    return Request({
        "type": "http", "method": "GET", "scheme": "http", "path": path,
        "raw_path": path.encode("utf-8"), "query_string": query,
        "headers": [], "client": ("127.0.0.1", 1), "server": ("testserver", 80),
    })


class TestRedirectRuteo(unittest.TestCase):
    def _redirigir(self, resto):
        return asyncio.run(patient_site_router._request_redirect(
            _request(f"/request/{resto}"), rest=resto))

    def test_get_solicitud_numerico_redirige_a_mis_solicitudes(self):
        # the id rides along, so Mis turnos opens on that card
        r = self._redirigir("123")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/my-requests?turno=123")
        # a trailing slash is the same link; a non-ASCII digit or 13 digits are not an id
        self.assertEqual(self._redirigir("123/").headers["location"], "/my-requests?turno=123")
        self.assertEqual(self._redirigir("٣").headers["location"], "/my-requests")
        self.assertEqual(self._redirigir("9" * 13).headers["location"], "/my-requests")

    def test_get_solicitud_no_numerico_tambien_redirige(self):
        r = self._redirigir("abc")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/my-requests")

    def test_get_solicitud_sin_id_tambien_redirige(self):
        r = self._redirigir("")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["location"], "/my-requests")

    def test_mis_turnos_lleva_el_turno_recien_pedido(self):
        """The receipt's «Mis turnos» (?turno=<id>) lands on that card
        (usability round 12, J36); anything that is not a number is dropped."""
        def ir(query):
            return asyncio.run(patient_site_router._my_requests_redirect(
                _request("/my-requests", query))).headers["location"]
        self.assertEqual(ir(b"turno=42"), "/account?turno=42#turnos")
        self.assertEqual(ir(b""), "/account#turnos")
        self.assertEqual(ir(b"turno=4%232"), "/account#turnos")
        self.assertEqual(ir(b"turno=" + b"9" * 13), "/account#turnos")
        # a non-ASCII digit is a digit to str.isdigit, never to the Location header
        self.assertEqual(ir(b"turno=%D9%A3"), "/account#turnos")

    def test_post_no_lo_maneja_hospital(self):
        # POST /api/requests lo maneja booking_requests.py; la ruta nativa de
        # /request/<id> se registra GET-only, así que un POST nunca entra.
        rutas = [r for r in patient_site_router.router.routes
                 if getattr(r, "path", None) == "/request/{rest:path}"]
        self.assertEqual(len(rutas), 1)
        self.assertEqual(set(rutas[0].methods), {"GET"})


if __name__ == "__main__":
    unittest.main()
