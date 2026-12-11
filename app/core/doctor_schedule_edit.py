"""«Los médicos editan su agenda»: the one site-level switch that lets a doctor
change their own schedule from the panel («Mis agendas»).

On by default. A doctor with hours of their own edits days and hours; a doctor
whose hours a service sets loads their own days off and blocked hours there
(the weekly hours of a service stay with whoever edits the service). Off makes
«Mis agendas» read-only for every doctor and the server refuses their schedule
change, so a hand-made request fails the same way the missing button does.
The first hours of a doctor who has none yet (the onboarding) are never held
back, and the desk (admin, admisionista) is never affected. A doctor only ever
reaches their own record. Product owner, 2026-11-29.
"""
from app.core import config

KEY = "TURNOS_DOCTORS_EDIT_SCHEDULE"


def enabled():
    return config.get(KEY, "1") != "0"
