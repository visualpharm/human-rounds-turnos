"""Revision 0058_cartel_follows_mode: a service's stored «Cartel» whose stock opening contradicts
the service's mode takes the opening of its mode, the rest (the hours) kept; a hand-written, empty,
agreeing or deleted row and a row without `modo` stay as they are, and a second run changes nothing
(the product owner's hub, 2026-11-27).

The rules are read straight from the revision file (frozen history) and compared with the living
copy in `scripts/mirror_availability.py`; the upgrade itself runs through the real boot path on a
throwaway database stamped at the revision before.
"""
import importlib.util
import json
import os
import sys
import unittest
from urllib.parse import urlsplit, urlunsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import _env  # noqa: E402
_env.process_defaults(TURNOS_FAKE_AI="1", TURNOS_SKIP_HSI="1")

from app.core import db  # noqa: E402
from app.core import db_schema  # noqa: E402

import _dbtest  # noqa: E402

_db = _dbtest.PerModuleDb("sana_turnos_test_alembic_cartel_mode")

PREVIOUS = "0057_zoonosis_roles_animales"


def _load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rev = _load("rev_0058_cartel_follows_mode", "alembic", "versions", "0058_cartel_follows_mode.py")
mirror = _load("mirror_availability_for_0058", "scripts", "mirror_availability.py")

ORDEN = "Necesitás una orden de derivación. Subí la orden acá y el hospital te confirma el turno."

# (mode, stored text, what the revision leaves) — the contradictions seen on the test installation
REPAIRED = (
    ("solicitud_con_orden",
     "Pedí tu turno acá y el hospital te lo confirma. Se atiende: miércoles de 8 a 10 h.",
     ORDEN + " Se atiende: miércoles de 8 a 10 h."),
    ("solicitud",
     "Vení con tu orden médica. Se atiende por orden de llegada: lunes a viernes de 8 a 11 h y a las 16 h.",
     "Pedí tu turno acá y el centro te lo confirma. Se atiende: lunes a viernes de 8 a 11 h y a las 16 h."),
    ("solicitud",
     "No necesitás turno. Se atiende por orden de llegada: lunes de 8 a 12 h; Viernes de 8 a 12 h.",
     "Pedí tu turno acá y el centro te lo confirma. Se atiende: lunes de 8 a 12 h; Viernes de 8 a 12 h."),
    ("solicitud", ORDEN, "Pedí tu turno acá y el hospital te lo confirma."),
    ("solicitud",
     "Necesitás una orden de derivación. Subí la orden acá y el CAPS N° 2 te confirma la fecha del turno.",
     "Pedí tu turno acá y el CAPS N° 2 te lo confirma."),
    ("walkin",
     "Pedí tu turno acá y el hospital te lo confirma. Se atiende: martes de 10 a 11 h.",
     "No necesitás turno. Se atiende por orden de llegada: martes de 10 a 11 h."),
    ("walkin_con_orden", ORDEN + " Traé el DNI.",
     "Vení con tu orden médica. Se atiende por orden de llegada. Traé el DNI."),
    ("walkin_con_orden",
     "No necesitás turno. Se atiende por orden de llegada: lunes de 8 a 12 h.",
     "Vení con tu orden médica. Se atiende por orden de llegada: lunes de 8 a 12 h."),
    ("walkin",
     "Vení con tu orden médica. Se atiende por orden de llegada: lunes a viernes de 8 a 11 h y a las 16 h.",
     "No necesitás turno. Se atiende por orden de llegada: lunes a viernes de 8 a 11 h y a las 16 h."),
    # the panel template's own wordings
    ("solicitud_con_orden", "Pedí tu turno acá y el centro te lo confirma. Se atiende martes de 10 a 11 h.",
     "Necesitás una orden de derivación. Subí la orden acá y el centro te confirma el turno."
     " Se atiende martes de 10 a 11 h."),
    ("solicitud",
     "Necesitás una orden de derivación. Subí la orden acá y te confirmamos el turno; también podés llevarla"
     " a la mesa de admisión del Hospital de Pinamar.",
     "Pedí tu turno acá y el centro te lo confirma."),
    ("solicitud", "No necesitás turno. Se atiende por llegada.", "Pedí tu turno acá y el centro te lo confirma."),
)

UNTOUCHED = (
    ("solicitud", "Turno programado."),
    ("walkin", "No necesitás turno ni orden médica. Acercate los martes a las 10:30 h; se atiende por orden"
               " de llegada. Traé tu libreta."),
    ("solicitud", "Necesitás una orden de derivación. Subí la orden acá y el servicio te llama para acordar"
                  " los días."),
    ("walkin", "Se atiende los lunes. Pedí tu turno acá y el hospital te lo confirma."),
    ("solicitud", "Pedí tu turno acá y el hospital te lo confirma. Se atiende: martes de 10 a 11 h."),
    ("solicitud_con_orden", ORDEN),
    ("walkin", "No necesitás turno. Se atiende por orden de llegada: lunes de 8 a 12 h; Viernes de 8 a 12 h."),
    ("solicitud", ""),
    ("solicitud", "   "),
    ("modo_desconocido", "No necesitás turno."),
    (None, "No necesitás turno."),
)


class CartelRules(unittest.TestCase):
    def test_each_contradiction_takes_its_mode_opening_and_keeps_the_rest(self):
        for modo, text, want in REPAIRED:
            with self.subTest(modo=modo, text=text):
                self.assertEqual(rev.cartel_for_mode(text, modo), want)
                self.assertIsNone(rev.cartel_for_mode(want, modo))   # a second run changes nothing

    def test_hand_written_agreeing_empty_and_unknown_mode_stay(self):
        for modo, text in UNTOUCHED:
            with self.subTest(modo=modo, text=text):
                self.assertIsNone(rev.cartel_for_mode(text, modo))
        self.assertIsNone(rev.cartel_for_mode(None, "solicitud"))
        self.assertIsNone(rev.cartel_for_mode(["No necesitás turno."], "solicitud"))

    def test_the_mirror_holds_the_same_rules(self):
        for modo, text, _ in REPAIRED:
            self.assertEqual(mirror.cartel_for_mode(text, modo), rev.cartel_for_mode(text, modo))
        for modo, text in UNTOUCHED:
            self.assertEqual(mirror.cartel_for_mode(text, modo), rev.cartel_for_mode(text, modo))


def setUpModule():
    global HAVE_DB, DB_SKIP_REASON, _TEST_URL, _MAINT_URL
    _db.set_up()
    HAVE_DB, DB_SKIP_REASON = _db.have_db, _db.skip_reason
    _TEST_URL, _MAINT_URL = _db.test_url, _db.maint_url


def tearDownModule():
    _db.tear_down()


def _fresh_db_url(name):
    import psycopg
    with psycopg.connect(_MAINT_URL, autocommit=True, connect_timeout=5) as c, c.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS %s WITH (FORCE)" % name)
        cur.execute("CREATE DATABASE %s" % name)
    p = urlsplit(_TEST_URL)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


def _drop_db(name):
    import psycopg
    with psycopg.connect(_MAINT_URL, autocommit=True, connect_timeout=5) as c, c.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS %s WITH (FORCE)" % name)


def _boot(url):
    """The real boot path (`db._connect()` -> upgrade to head) against `url`."""
    db_schema._ensured.clear()
    db_schema._failed.clear()
    try:
        with _env.patched_env(DATABASE_URL=url):
            db._connect().close()
    finally:
        db_schema._ensured.clear()
        db_schema._failed.clear()


class CartelRevision(unittest.TestCase):
    def setUp(self):
        if not HAVE_DB:
            self.skipTest(DB_SKIP_REASON or "sin base de datos")
        self.db_name = _dbtest.run_scoped("sana_turnos_test_alembic_cartelmode")
        self.db_url = _fresh_db_url(self.db_name)
        self.addCleanup(_drop_db, self.db_name)
        import psycopg
        from alembic import command
        with psycopg.connect(self.db_url) as conn:
            with conn.cursor() as cur:
                cur.execute(db_schema.BASELINE_SQL)
            conn.commit()
            db_schema._apply_trigrams(conn)
        command.stamp(db_schema._alembic_config(self.db_url), PREVIOUS)

    def _rows(self):
        import psycopg
        with psycopg.connect(self.db_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT id, doc, deleted, updated FROM catalog ORDER BY type, id")
            return {r[0]: (r[1], r[2], r[3]) for r in cur.fetchall()}

    def _insert(self, rows):
        import psycopg
        with psycopg.connect(self.db_url, autocommit=True) as c, c.cursor() as cur:
            for tipo, id_, doc, deleted in rows:
                cur.execute("INSERT INTO catalog (type, id, doc, deleted, updated)"
                            " VALUES (%s, %s, %s::jsonb, %s, '2026-01-01T00:00:00Z')",
                            (tipo, id_, json.dumps(doc), deleted))

    def test_contradicting_rows_are_repaired_and_everything_else_stays(self):
        rows = []
        for n, (modo, text, _) in enumerate(REPAIRED):
            rows.append(("servicios", "fix-%02d" % n, {"id": "fix-%02d" % n, "nombre": "S", "modo": modo,
                                                         "cartel": text, "horario": "Lunes"}, False))
        for n, (modo, text) in enumerate(UNTOUCHED):
            doc = {"id": "keep-%02d" % n, "cartel": text}
            if modo is not None:
                doc["modo"] = modo
            rows.append(("servicios", "keep-%02d" % n, doc, False))
        rows += [
            ("servicios", "deleted", {"id": "deleted", "modo": "solicitud", "cartel": ORDEN}, True),
            ("servicios", "no-mode", {"id": "no-mode", "cartel": ORDEN}, False),
            ("servicios", "no-cartel", {"id": "no-cartel", "modo": "solicitud"}, False),
            ("servicios", "odd-cartel", {"id": "odd-cartel", "modo": "solicitud", "cartel": 7}, False),
            ("servicios", "odd-doc", ["not", "a", "document"], False),
            ("medicos", "doctor", {"id": "doctor", "modo": "solicitud", "cartel": ORDEN}, False),
        ]
        self._insert(rows)
        before = self._rows()
        _boot(self.db_url)
        once = self._rows()
        import psycopg
        with psycopg.connect(self.db_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT version_num FROM alembic_version")
            # the head moves on with later revisions: the newest file of alembic/versions (ids are the file names)
            versions = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "alembic", "versions")
            head = sorted(f[:-3] for f in os.listdir(versions) if f.endswith(".py"))[-1]
            self.assertEqual(cur.fetchone()[0], head)
            self.assertLessEqual(rev.revision, head)
        for n, (modo, text, want) in enumerate(REPAIRED):
            doc, deleted, updated = once["fix-%02d" % n]
            self.assertEqual(doc["cartel"], want, text)
            # only the text moved: the rest of the document is the stored one
            self.assertEqual({k: v for k, v in doc.items() if k != "cartel"},
                             {k: v for k, v in before["fix-%02d" % n][0].items() if k != "cartel"})
            self.assertGreater(updated, before["fix-%02d" % n][2])
        for key, value in before.items():
            if not key.startswith("fix-"):
                self.assertEqual(once[key], value, key)
        from alembic import command
        command.stamp(db_schema._alembic_config(self.db_url), PREVIOUS)
        _boot(self.db_url)
        self.assertEqual(self._rows(), once)

    def test_an_empty_catalog_upgrades_to_nothing(self):
        _boot(self.db_url)
        self.assertEqual(self._rows(), {})


if __name__ == "__main__":
    unittest.main()
