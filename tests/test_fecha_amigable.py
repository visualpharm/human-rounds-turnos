# test_fecha_amigable.py — formato amigable de fechas del lado servidor.
# Gemelo de tests/dates.test.mjs (dates.mjs): mismo contrato en ambos lados.
# Correr: python3 -m unittest discover -s tests
import datetime
import unittest

from app.patient_web import site_schedule


HOY = datetime.date(2026, 7, 10)  # viernes (verificado)


class TestFechaAmigable(unittest.TestCase):
    def test_hoy(self):
        self.assertEqual(site_schedule._friendly_date("2026-07-10", "14:40", HOY), "Hoy, 14:40")

    def test_manana(self):
        self.assertEqual(site_schedule._friendly_date("2026-07-11", "09:00", HOY), "Mañana, sábado 11, 09:00")

    def test_manana_cruza_mes(self):
        hoy = datetime.date(2026, 7, 31)
        self.assertEqual(site_schedule._friendly_date("2026-08-01", "08:15", hoy), "Mañana, sábado 1, 08:15")

    def test_resto(self):
        self.assertEqual(site_schedule._friendly_date("2026-07-14", "14:40", HOY),
                         "Martes 14 de julio, 14:40")

    def test_sin_hora(self):
        self.assertEqual(site_schedule._friendly_date("2026-07-14", None, HOY), "Martes 14 de julio")
        self.assertEqual(site_schedule._friendly_date("2026-07-14", "", HOY), "Martes 14 de julio")

    def test_otro_anio(self):
        self.assertEqual(site_schedule._friendly_date("2027-01-05", "10:00", HOY),
                         "Martes 5 de enero de 2027, 10:00")

    def test_timestamp_largo(self):
        self.assertEqual(site_schedule._friendly_date("2026-07-11T00:00:00", None, HOY), "Mañana, sábado 11")

    def test_semana_sin_mes(self):
        """A button's date (week=True): within the next six days the weekday
        and the number name the day, the month goes like tomorrow's does;
        today, tomorrow and a week away keep their usual shape."""
        f = site_schedule._friendly_date
        self.assertEqual(f("2026-07-14", "14:40", HOY, week=True), "Martes 14, 14:40")
        self.assertEqual(f("2026-07-16", "15:20", HOY, week=True), "Jueves 16, 15:20")
        self.assertEqual(f("2026-07-17", "15:20", HOY, week=True), "Viernes 17 de julio, 15:20")
        self.assertEqual(f("2026-07-10", "14:40", HOY, week=True), "Hoy, 14:40")
        self.assertEqual(f("2026-07-11", "09:00", HOY, week=True), "Mañana, sábado 11, 09:00")
        self.assertEqual(f("2026-07-09", "09:00", HOY, week=True), "Jueves 9 de julio, 09:00")
        # across a month end the day keeps its month: «Lunes 3» on 31 July
        # would read as a day of July (usability round 16, J4)
        self.assertEqual(f("2026-08-03", "08:15", datetime.date(2026, 7, 31), week=True), "Lunes 3 de agosto, 08:15")
        self.assertEqual(f("2026-07-31", "08:15", datetime.date(2026, 7, 29), week=True), "Viernes 31, 08:15")

    def test_boton_semana(self):
        """«Sacar el viernes 20, 15:20»: the service and doctor bands and the
        offer page say the slot through `_book_label`; in English «Book
        Friday 20, 15:20», no article."""
        import _clock
        from app.core import i18n
        from app.patient_web import site_studies
        _clock.freeze(self, "2026-07-10T13:00:00Z")   # Friday 10 July, 10:00 in Buenos Aires
        px = {"dia": "2026-07-13", "hora": "15:20", "v": "ignored"}
        self.assertEqual(site_studies._book_label(px), "Sacar el lunes 13, 15:20")
        self.assertEqual(site_studies._book_label({"dia": "2026-07-30", "hora": "09:00"}),
                         "Sacar el jueves 30 de julio, 09:00")
        self.assertEqual(site_studies._book_label({"dia": "2026-07-11", "hora": "09:00"}),
                         "Sacar mañana, sábado 11, 09:00")
        self.assertEqual(site_studies._book_label({"v": ""}), "Sacar turno")
        lang, token = i18n.bind_lang("en")
        try:
            self.assertEqual(site_studies._book_label(px), "Book Monday 13, 15:20")
        finally:
            i18n.unbind(token)

    def test_boton_de_franja_en_el_celular(self):
        """On a phone the band says the list's short date, so a far one stays
        on one line («Sacar el jue 30 jul, 09:00»); the full date stays for
        601px and up. One form when both are the same."""
        import _clock
        from app.patient_web import site_studies
        _clock.freeze(self, "2026-07-10T13:00:00Z")   # Friday 10 July, 10:00 in Buenos Aires
        far = {"dia": "2026-07-30", "hora": "09:00"}
        self.assertEqual(site_studies._book_label_short(far), "Sacar el jue 30 jul, 09:00")
        self.assertEqual(site_studies._book_label_short({"dia": "2026-07-13", "hora": "15:20"}),
                         "Sacar el lun 13, 15:20")
        self.assertEqual(site_studies._book_label_short({"dia": "2026-07-11", "hora": "09:00"}),
                         "Sacar mañana, 09:00")
        # and the bare date for a button that would wrap beside «Más horarios» (2026-11-18)
        self.assertEqual(site_studies._book_label_html(far),
                         '<span class="mp-when-l">Sacar el jueves 30 de julio, 09:00</span>'
                         '<span class="mp-when-s">Sacar el jue 30 jul, 09:00</span>'
                         '<span class="mp-when-b">Jue 30 jul, 09:00</span>')
        self.assertEqual(site_studies._book_label_html({"dia": "2026-07-10", "hora": "14:40"}),
                         '<span class="mp-when-f">Sacar hoy, 14:40</span><span class="mp-when-b">Hoy, 14:40</span>')
        self.assertEqual(site_studies._book_label_html({"v": ""}), "Sacar turno")
        # the page CSS shows one of the two: the short one up to 600px only;
        # the bare one only on a button the band's script marks
        from app.patient_web import site_shell
        css = site_shell._PAGE_CSS.replace(" ", "")
        self.assertIn(".mp-when-s{display:none;}", css)
        self.assertIn("@media(max-width:600px){.mp-when-l{display:none;}.mp-when-s{display:inline;}}", css)
        self.assertIn(".mp-when-b{display:none;}", css)
        self.assertIn(".mp-cta--bare>span:not(.mp-when-b){display:none;}", css)
        self.assertIn('"mp-cta--bare"', site_shell._BAND_FIT_JS)

    def test_boton_de_lista_y_su_fecha_sola(self):
        """A list row's time button carries the bare date (data-bare) that
        the pair fit shows where «Sacar …» would push «Más horarios» past
        the row (2026-11-18); the block is listing.mjs's own, inlined."""
        import _clock
        from app.patient_web import site_listing_render as R
        from app.patient_web import site_shell
        _clock.freeze(self, "2026-07-10T13:00:00Z")   # Friday 10 July, 10:00 in Buenos Aires
        self.assertEqual(R._fecha_sola("2026-07-30", "09:00"), "Jue 30 jul, 09:00")
        self.assertEqual(R._fecha_sola("2026-07-10", "14:40"), "Hoy, 14:40")
        pill = R.time_pill("hoy", "Hoy", "", "14:40", "/book", R._fecha_corta("2026-07-10", "14:40"),
                           R._fecha_sola("2026-07-10", "14:40"))
        self.assertIn(' data-bare="Hoy, 14:40">Sacar hoy, 14:40</a>', pill)
        self.assertNotIn("data-bare", R.time_pill("hoy", "Hoy", "", "", "/book", "Sacar", "Sacar"))
        js = site_shell._pair_fit_js()
        self.assertTrue(js.startswith("// pair-fit:start"))
        self.assertIn('"data-bare"', js)
        self.assertIn('"lst-timecell--tight"', js)

    def test_invalido(self):
        self.assertEqual(site_schedule._friendly_date("14/07/2026", "10:00", HOY), "")
        self.assertEqual(site_schedule._friendly_date("", None, HOY), "")
        self.assertEqual(site_schedule._friendly_date(None, None, HOY), "")


if __name__ == "__main__":
    unittest.main()
