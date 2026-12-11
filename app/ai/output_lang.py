"""output_lang.py — the language of the clinical text an installation STORES.

The interview analysis, the chart summary and their deterministic fallbacks
are written once and stored; they cannot follow each reader's interface
language. An installation writes them in Spanish, except the public demo,
which is shown in English (decision 2026-11-28): there the same pipeline
writes English.

`code()` is the one answer; `directive()` is the line a prompt appends, and
`t(key, castellano)` is the stored-text twin of `i18n.t_or` — the catalog's
wording in that language, never the reader's.
"""

_NAMES = {"en": "English"}


def code():
    from app.ops import demo_installation
    return "en" if demo_installation.enabled() else "es"


def directive():
    """Appended to a prompt whose canonical text asks for Spanish values.
    Empty on a Spanish installation: its prompts stay byte for byte."""
    name = _NAMES.get(code())
    if not name:
        return ""
    return ("\n\nOUTPUT LANGUAGE: this installation is read in " + name + ". Write every "
            "string VALUE of the JSON in clinical " + name + ", overriding any earlier "
            "instruction about Spanish. JSON keys, ids and every value the instructions "
            "give as a fixed list of codes (triage ROJO/NARANJA/AMARILLO/VERDE, "
            "priorities, states) stay exactly as specified, never translated.")


def t(key, castellano, **variables):
    from app.core import i18n
    return i18n.t_or(key, castellano, code(), **variables)
