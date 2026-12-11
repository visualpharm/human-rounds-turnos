"""Usability round 28, J20: «Cualquiera (N días más)» counts days over the whole booking window.

The people a grid offers carried only the times of their first days (the patient's grid cut), while the
calendar of the marked person is drawn over the whole window: the count read off those times said
«3 días más» over a calendar with a dozen greyed days somebody else attends. Each person now carries
`dias`, every day of the window they have a free time; `horas` stay the first days' times.
No Postgres needed.
"""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import _env  # noqa: F401
from app.core import tz
from app.patient_web import patient_site_router, site_availability, site_page_service

_PEOPLE = [{"id": "ana-uno", "nombre": "Ana Uno"}, {"id": "beto-dos", "nombre": "Beto Dos"}]
_START = datetime.now(tz.tzinfo()).date() + timedelta(days=3)
_DAYS = [(_START + timedelta(days=n)).isoformat() for n in range(10)]
# Ana attends every third day, Beto every day
_OWN = {"ana-uno": _DAYS[::3], "beto-dos": _DAYS}


def _own_grid(_sv, ref, exclude_token=None):
    """A person's own grid as `site_availability` cuts it: the first days for the patient, every day
    inside `whole_window()`."""
    days = site_availability._desk_or_six(_OWN.get(ref) or [])
    turnos = [{"dia": d, "hora": h} for d in days for h in ("08:00", "08:20")]
    return {"medicos": [{"medico": ref, "medico_id": ref, "turnos": turnos}]} if turnos else {}


class EachPersonCarriesTheirDaysOfTheWholeWindow(unittest.TestCase):
    def _people(self):
        grid = {"medicos": [{"medico": "Ana Uno", "medico_id": "ana-uno", "turnos": []}]}
        with patch.object(site_page_service, "service_doctors", return_value=(_PEOPLE, _PEOPLE)), \
                patch.object(site_availability, "_appointments_for_doctor", side_effect=_own_grid):
            out = patient_site_router._with_professionals({"id": "clinica"}, grid, preferred="ana-uno")
        return {p["id"]: p for p in out["profesionales"]}, out

    def test_days_cover_the_window_past_the_first_days(self):
        self.assertGreater(len(_DAYS), site_availability._SLOTS_DAYS)
        people, _out = self._people()
        self.assertEqual(people["beto-dos"]["dias"], _DAYS)
        self.assertEqual(people["ana-uno"]["dias"], _DAYS[::3])

    def test_times_stay_the_first_days(self):
        people, _out = self._people()
        first = _DAYS[:site_availability._SLOTS_DAYS]
        self.assertEqual(sorted({h[:10] for h in people["beto-dos"]["horas"]}), first)
        self.assertEqual(people["beto-dos"]["horas"][0], first[0] + "T08:00")

    def test_the_others_reach_their_real_last_day(self):
        _people, out = self._people()
        self.assertEqual(out["otros_hasta"], _DAYS[-1])

    def test_the_window_is_closed_again_after_the_read(self):
        self._people()
        self.assertFalse(site_availability._WHOLE.get())


if __name__ == "__main__":
    unittest.main()
