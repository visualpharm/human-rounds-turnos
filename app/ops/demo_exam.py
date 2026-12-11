"""demo_exam.py - the plausible objective findings the demo's visit screen opens with.

The demo's «O» row (physical examination) used to be empty until the doctor
typed, so every visit looked unfinished. On the demo only, each patient opens
with vitals that fit their age and sex, the same ones every time (a hash of the
DNI picks them). The line is an ordinary editable text of the examination box:
the doctor can change it, and what is issued is what the box held.
Anywhere else the answer is "".
"""
from __future__ import annotations

import hashlib

from app.ops import demo_installation

_KEY = "admin.reports.consulta.demo_examen"
_CASTELLANO = "TA {ta} mmHg, FC {fc} lpm, peso {peso} kg, SatO2 {sat} %"


def _pick(h, salt, lo, hi):
    """An integer in [lo, hi], steady for the same DNI and salt."""
    x = int(hashlib.sha256(f"{h}:{salt}".encode()).hexdigest()[:8], 16)
    return lo + x % (hi - lo + 1)


def findings(dni, edad, sexo, lang):
    """The examination line for this patient, or "" off the demo."""
    if not demo_installation.enabled():
        return ""
    from app.core import i18n
    h = str(dni or "")
    if edad is not None and edad < 2:
        ta = f"{_pick(h, 's', 82, 98)}/{_pick(h, 'd', 48, 58)}"
        fc = _pick(h, 'f', 110, 150)
        peso = 4 + int(edad) * 5 + _pick(h, 'w', 0, 3)
    elif edad is not None and edad < 14:
        ta = f"{_pick(h, 's', 94, 108)}/{_pick(h, 'd', 58, 68)}"
        fc = _pick(h, 'f', 78, 100)
        peso = max(10, int(edad) * 3 + 8 + _pick(h, 'w', 0, 4))
    else:
        ta = f"{_pick(h, 's', 108, 134)}/{_pick(h, 'd', 68, 84)}"
        fc = _pick(h, 'f', 58, 84)
        base = 58 if str(sexo or "").upper() == "F" else 72
        peso = base + _pick(h, 'w', 0, 16)
    return i18n.t_or(_KEY, _CASTELLANO, lang, ta=ta, fc=fc, peso=peso, sat=_pick(h, 'o', 96, 99))
