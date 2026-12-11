"""«Los médicos pueden dar turnos»: the one site-level switch that lets a doctor
book their own patients (their next visit) from the panel.

On by default. Off hides «Crear turno» and «Dar este turno» from every
doctor and makes the server refuse their booking, so a hand-made request
fails the same way the missing button does. The desk (admin, admisionista)
is never affected. There is no per-doctor override: the structure holds no
per-doctor field for it (the product owner, 2026-11-25).
"""
from app.core import config

KEY = "TURNOS_DOCTORS_MAY_BOOK"


def enabled():
    return config.get(KEY, "1") != "0"
