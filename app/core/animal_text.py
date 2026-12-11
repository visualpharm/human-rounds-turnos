"""One line for the pet of a desk booking at a «mascotas» center (Zoonosis).

The queue, the calendar, the appointment card and the printed agenda all say
the animal the same way: species, name, sex, age. The note is longer free text
and travels beside it (the card shows it whole). The sex is stored as a stable
code (`hembra` / `macho`) and spoken in the reader's language.
"""
from app.core import i18n


def _sex(code):
    code = str(code or "").strip().lower()
    if code == "hembra":
        return i18n.t_or("admin.queue.create_appt.animal_hembra", "Hembra", i18n.active())
    if code == "macho":
        return i18n.t_or("admin.queue.create_appt.animal_macho", "Macho", i18n.active())
    return str(code)


def age_text(years, months=None):
    """«3 años» / «1 año» / «menos de 1 año» for the animal's age in whole years; «8 meses» / «1 mes»
    when the age under one year is known in months."""
    if isinstance(months, int) and not isinstance(months, bool):
        if months <= 1:
            return i18n.t_or("animal.age.months_one", "{n} mes", i18n.active(), n=1)
        return i18n.t_or("animal.age.months_many", "{n} meses", i18n.active(), n=months)
    years = int(years)
    if years < 1:
        return i18n.t_or("animal.age.under_year", "menos de 1 año", i18n.active())
    if years == 1:
        return i18n.t_or("animal.age.one", "1 año", i18n.active())
    return i18n.t_or("animal.age.many", "{n} años", i18n.active(), n=years)


def weight_text(kg):
    """«11 kg» / «4,5 kg» for a known weight, "" otherwise. The veterinarian doses by it, so
    it rides on the animal's line wherever that line is shown («kg» is the SI symbol in every
    language; the digits follow the reader's)."""
    if isinstance(kg, bool) or not isinstance(kg, (int, float)) or kg <= 0:
        return ""
    return i18n.format_number(kg, 1, i18n.active()) + " kg"


def line(animal):
    """«Perro, Firulais, Mestizo, Hembra, 3 años, 11 kg», or "" when nothing is known."""
    if not isinstance(animal, dict):
        return ""
    parts = [str(animal.get("especie") or "").strip(),
             str(animal.get("nombre") or "").strip(),
             str(animal.get("raza") or "").strip(),
             _sex(animal.get("sexo")),
             str(animal.get("edad") or "").strip() or (
                 age_text(animal["edad_anios"], animal.get("edad_meses"))
                 if isinstance(animal.get("edad_anios"), int) else ""),
             weight_text(animal.get("peso_kg"))]
    return ", ".join(p for p in parts if p)
