"""test_usability_round49_review.py — code review of usability round 49.

- R1: a guide and the centre that does it are related through the PACK's own
  words (the canonical `info_links` label against the canonical centre rows),
  never through two independent translations: on an English page the CUD
  guide still lists the disability office, and the office's job still opens
  the guide.
- R2: a centre's schedule sentences are cut at real sentence ends, never at
  an abbreviation («Dra.», «Av.»), so no fragment stands in for its hours.
- R3: a walk-in sign open now names the other groups' windows as one line in
  date order too, each closed day once (twin: listing.mjs, see
  tests/usability-round49-review.test.mjs).
- N1: a guide whose centre lookup fails still renders, without the section.
- N2: the town is added unless the address names it as a whole word.
- N3: a temporary place reads «<place>, <town>, hasta el <date>» on the guide
  and on the centre page.
- N4: the day's openings read a holiday given as a date object as a holiday.
- N7: no city → a heading without the «en …».
- J6: a social-work service does not get the mental-health preparation.

Run: python3 scripts/turnos_managed_exec.py --profile backend-focused --test tests/test_usability_round49_review.py
"""
import datetime
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _env  # noqa: E402

_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import i18n, site_identity  # noqa: E402
from app.patient_web import info_pages, site_catalog, site_centers, site_page_centers  # noqa: E402
from app.patient_web import site_listing_render as R  # noqa: E402
from app.patient_web import site_preparation  # noqa: E402

SLUG = "certificado-unico-de-discapacidad"
GUIDES_ES = [{"href": "/" + SLUG, "label": "Certificado único de discapacidad (CUD)"}]
GUIDES_EN = [{"href": "/" + SLUG, "label": "Single Disability Certificate (CUD)"}]
OFFICE_ES = {"slug": "oficina-x", "name": "Coordinación de Discapacidad", "address": "Av. del Parque y España",
             "locality": "Ostende",
             "jobs": ["Iniciar o renovar tu Certificado Único de Discapacidad (CUD)", "Pedir asesoramiento"]}
OFFICE_EN = dict(OFFICE_ES, name="Disability Office",
                 jobs=["Start or renew your Unique Disability Certificate (CUD)", "Ask for advice"])


def _bind(test, lang):
    _, tok = i18n.bind_lang(lang)
    test.addCleanup(i18n.unbind, tok)


def _two_languages(guides_shown, centres_shown, guides_pack=GUIDES_ES, centres_pack=(OFFICE_ES,)):
    """Patches where the shown (translated) rows and the pack's own rows differ."""
    return (
        mock.patch.object(site_identity, "info_links",
                          side_effect=lambda localized=True: list(guides_shown if localized else guides_pack)),
        mock.patch.object(site_centers, "_centers",
                          side_effect=lambda localize=True: [dict(c) for c in (centres_shown if localize
                                                                                 else centres_pack)]),
        mock.patch.object(site_centers, "_center_pages", return_value={}),
    )


class R1GuideAndCentreMatchOnThePackWords(unittest.TestCase):
    def test_english_guide_lists_the_office(self):
        _bind(self, "en")
        a, b, c = _two_languages(GUIDES_EN, (OFFICE_EN,))
        with a, b, c:
            html = info_pages._local_centers_html(SLUG)
        self.assertIn('href="/center/oficina-x">Disability Office</a>', html)
        self.assertIn("Av. del Parque y España, Ostende", html)

    def test_english_office_job_opens_the_guide(self):
        _bind(self, "en")
        a, b, c = _two_languages(GUIDES_EN, (OFFICE_EN,))
        with a, b, c:
            links = site_catalog._center_links([], center="oficina-x")
            html = site_page_centers._center_facts_html(dict(OFFICE_EN), [], {}, "", links)
        self.assertIn(f'<a href="/{SLUG}">Start or renew your Unique Disability Certificate (CUD)</a>', html)
        self.assertNotIn('href="/' + SLUG + '">Ask for advice', html)

    def test_a_translated_label_that_happens_to_match_links_nothing_by_itself(self):
        # the pack's job does not name the guide: a translation that does is no relation
        _bind(self, "en")
        pack = dict(OFFICE_ES, jobs=["Pedir asesoramiento", "Pedir asesoramiento"])
        shown = dict(OFFICE_EN, jobs=["Single Disability Certificate (CUD)", "Ask for advice"])
        a, b, c = _two_languages(GUIDES_EN, (shown,), centres_pack=(pack,))
        with a, b, c:
            self.assertEqual(info_pages._local_centers_html(SLUG), "")
            links = site_catalog._center_links([], center="oficina-x")
            html = site_page_centers._center_facts_html(dict(shown), [], {}, "", links)
        self.assertNotIn("/" + SLUG, html)


class R2SentencesEndAtRealEnds(unittest.TestCase):
    def test_an_abbreviation_does_not_cut_the_schedule_sentence(self):
        c = {"description": "Atención de lunes a viernes de 7 a 13:30 hs. Dra. Ruiz atiende los martes de 9 a 12. "
                            "Av. Central y Calle 5."}
        self.assertEqual(site_page_centers._description_hours(c, [], "otra cosa"),
                         ["Atención de lunes a viernes de 7 a 13:30 hs.", "Dra. Ruiz atiende los martes de 9 a 12."])

    def test_no_fragment_stands_in_for_the_hours(self):
        c = {"description": "Atiende Lun. a Vie. de 7 a 13:30 hs. Dra. Ruiz los martes de 9 a 12."}
        for x in site_page_centers._description_hours(c, [], "otra cosa"):
            self.assertTrue(x[0].isupper(), x)
            self.assertNotEqual(x, "Ruiz los martes de 9 a 12.")


# Adults Monday mornings; two groups whose next windows skip the holiday Tuesday 8.
HORARIO_R3 = ("Lunes de 8 a 12 h; Martes de 8 a 11 h (embarazadas); Jueves de 8 a 11 h (embarazadas); "
              "Martes de 14 a 16 h (odontopediatría); Miércoles de 14 a 16 h (odontopediatría)")
LUNES_9 = datetime.datetime(2026, 12, 7, 9, 0)
FERIADO = frozenset({"2026-12-08"})
R3_LINE = ("Atiende ahora hasta las 12:00; Mañana, martes 8 cerrado; Mié 9 de 14 a 16 (odontopediatría); "
           "Jue 10 de 8 a 11 (embarazadas)")


class R3OpenNowReadsTheOthersAsOneLine(unittest.TestCase):
    def test_open_now_then_the_other_groups_by_date_each_closed_day_once(self):
        _bind(self, "es")
        w = R.walkin_state(HORARIO_R3, LUNES_9, FERIADO)
        self.assertTrue(w["open"], w)
        self.assertEqual(w["texto"], R3_LINE)
        self.assertEqual(w["texto"].count("cerrado"), 1, w["texto"])

    def test_the_search_row_who_says_the_same(self):
        _bind(self, "es")
        w = R.walkin_state(HORARIO_R3, LUNES_9, FERIADO)
        self.assertEqual(w["paraQuien"], R3_LINE[len("Atiende ahora hasta las 12:00"):])


class N1GuideNeverFailsForItsSection(unittest.TestCase):
    def test_a_failing_lookup_hides_the_section_only(self):
        _bind(self, "es")
        with mock.patch.object(site_identity, "info_links", return_value=list(GUIDES_ES)), \
                mock.patch.object(site_centers, "_centers", side_effect=RuntimeError("pack unreadable")):
            self.assertEqual(info_pages._local_centers_html(SLUG), "")


class N2TownAsAWholeWord(unittest.TestCase):
    def test_a_street_that_contains_the_town_still_gets_it(self):
        self.assertEqual(site_centers.address_with_town({"address": "Av. Ostendeña 12", "locality": "Ostende"}),
                         "Av. Ostendeña 12, Ostende")
        self.assertEqual(site_centers.address_with_town({"address": "Valerianas 40", "locality": "Valeria"}),
                         "Valerianas 40, Valeria")

    def test_a_named_town_is_not_repeated(self):
        self.assertEqual(site_centers.address_with_town({"address": "Esparza 3, OSTENDE", "locality": "Ostende"}),
                         "Esparza 3, OSTENDE")


TEMP = {"slug": "oficina-x", "name": "Oficina", "address": "Escuela 3, hasta el 27 de noviembre",
        "address_place": "Escuela 3", "address_until": "hasta el 27 de noviembre", "locality": "Ostende"}


class N3TemporaryPlaceWithItsTown(unittest.TestCase):
    def test_guide_reads_place_town_then_until(self):
        self.assertEqual(site_centers.address_with_town(TEMP), "Escuela 3, Ostende, hasta el 27 de noviembre")

    def test_centre_page_reads_the_town_inside_the_map_link(self):
        html = site_page_centers._center_contact_html(dict(TEMP))
        self.assertIn(">Escuela 3, Ostende</a>, hasta el 27 de noviembre", html)


class N4HolidayAsADate(unittest.TestCase):
    def test_a_date_object_holiday_reads_sunday(self):
        horario = "Martes de 8 a 11 h; Martes de 14 a 16 h"
        self.assertEqual(R._openings_of_day(horario, "2026-12-08", -1, [datetime.date(2026, 12, 8)]), [])
        self.assertEqual(len(R._openings_of_day(horario, "2026-12-08", -1, ["2026-12-08"])), 0)
        self.assertEqual(len(R._openings_of_day(horario, "2026-12-15", -1, [datetime.date(2026, 12, 8)])), 2)


class N7NoCityNoDanglingEn(unittest.TestCase):
    def test_heading_without_a_city(self):
        _bind(self, "es")
        real_get = site_identity.get
        with mock.patch.object(site_identity, "info_links", return_value=list(GUIDES_ES)), \
                mock.patch.object(site_centers, "_centers", return_value=[dict(OFFICE_ES)]), \
                mock.patch.object(site_centers, "_center_pages", return_value={}), \
                mock.patch.object(site_identity, "get",
                                  side_effect=lambda k, *a, **kw: "" if k == "city" else real_get(k, *a, **kw)):
            html = info_pages._local_centers_html(SLUG)
        self.assertIn("<h2>Dónde hacerlo</h2>", html)
        self.assertNotIn("None", html)


class J6SocialWorkIsNotMentalHealth(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "packs", "global", "estudios-preparacion.json"), encoding="utf-8") as f:
            self.estudios = json.load(f)["estudios"]

    def _match(self, name):
        with mock.patch.object(site_catalog, "_preparations", return_value=list(self.estudios)):
            e = site_preparation._prep_match(name)
        return (e or {}).get("id")

    def test_a_social_work_service_gets_no_mental_health_guide(self):
        self.assertNotEqual(self._match("Trabajo Social"), "salud-mental")

    def test_psychology_still_gets_it(self):
        self.assertEqual(self._match("Psicología"), "salud-mental")


if __name__ == "__main__":
    unittest.main()
