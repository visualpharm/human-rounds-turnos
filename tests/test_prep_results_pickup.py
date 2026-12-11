"""Collecting results («Retirar resultados») never gets the fasting guide nor asks for a referral."""
import unittest

from app.patient_web import site_preparation


class TestResultsPickupHasNoGuide(unittest.TestCase):
    def test_picking_up_results_matches_no_guide(self):
        for name in ("Entrega de resultados de laboratorio", "Retirar resultados", "Retiro de resultados"):
            self.assertTrue(site_preparation.picks_up_results(name), name)
            self.assertIsNone(site_preparation._prep_match(name), name)

    def test_the_study_itself_is_not_affected(self):
        for name in ("Laboratorio", "Análisis de sangre", "Resultados de laboratorio en línea"):
            self.assertFalse(site_preparation.picks_up_results(name), name)


if __name__ == "__main__":
    unittest.main()
