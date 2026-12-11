"""A service's room reads in the visitor's language: the pack writes «Consultorio 3»,
the English page says «Room 3»; a named place («Sala de curaciones») stays as written."""
import os
import sys
import unittest

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", DATABASE_URL="")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import i18n  # noqa: E402
from app.patient_web import site_centers  # noqa: E402


class TestRoomLabel(unittest.TestCase):
    def _in(self, lang, fn, value):
        _lang, token = i18n.bind_lang(lang)
        try:
            return fn(value)
        finally:
            i18n.unbind(token)

    def test_the_packs_spanish_prefix_takes_the_visitors_label(self):
        self.assertEqual(self._in("en", site_centers._room_text, "Consultorio 3"), "Room 3")
        self.assertEqual(self._in("es", site_centers._room_text, "Consultorio 3"), "Consultorio 3")
        self.assertEqual(self._in("en", site_centers._room_text, "12B"), "Room 12B")

    def test_a_named_place_stays_as_written(self):
        # a cache miss: the demo pack's English layer would be a hit, and a
        # named room is translated by name (decisions 2026-11, round 23 J5)
        from unittest.mock import patch
        from app.core import translate
        with patch.object(translate, "cached_text",
                          side_effect=lambda key, text, lang, pack_lang=None: text):
            for value in ("Sala de curaciones", "Servicio de imágenes", "Consultorio externo"):
                self.assertEqual(self._in("en", site_centers._room_text, value), value)

    def test_a_named_place_reads_its_cached_translation(self):
        """Usability round 23 J5: the pt demo printed «Servicio de imágenes».
        A named room is one sweep entry keyed by its name; a hit replaces it
        on the service page line and in the receipt/card text, a miss (above)
        keeps the pack's words."""
        from unittest.mock import patch
        from app.core import translate
        cache = {site_centers._room_key("Servicio de imágenes"): "Serviço de imagem"}

        def cached(key, text, lang, pack_lang=None):
            return cache.get(key, text) if i18n.primary_language(lang) == "pt" else text
        with patch.object(translate, "cached_text", side_effect=cached):
            self.assertEqual(self._in("pt", site_centers._room_text, "Servicio de imágenes"),
                             "Serviço de imagem")
            self.assertIn(">Serviço de imagem</div>",
                          self._in("pt", site_centers._room_line_html, "Servicio de imágenes"))
            self.assertEqual(self._in("pt", site_centers._room_text, "Consultorio 3"),
                             self._in("pt", site_centers._room_text, "3"))

    def test_the_sweep_lists_each_named_room_once(self):
        from unittest.mock import patch
        from app.patient_web import site_catalog
        rows = [{"consultorio": "Servicio de imágenes"}, {"consultorio": "Servicio de imágenes"},
                {"consultorio": "Consultorio 4"}, {"consultorio": ""}, {}]
        with patch.object(site_catalog, "canonical_rows", return_value=rows):
            self.assertEqual(site_catalog.room_entries(),
                             [(site_centers._room_key("Servicio de imágenes"), "Servicio de imágenes")])

    def test_the_service_page_line_uses_the_label_as_its_key(self):
        line = self._in("en", site_centers._room_line_html, "Consultorio 7")
        self.assertIn('<span class="ci-k">Room</span> 7', line)
        self.assertNotIn("Consultorio", line)


if __name__ == "__main__":
    unittest.main()
