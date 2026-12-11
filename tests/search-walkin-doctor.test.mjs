/* search-walkin-doctor.test.mjs — a doctor who books appointments in one
   service AND sees patients by arrival in another (hospital report from the
   live installation, 2026-12-01): searched by the walk-in service's name, the
   row is drawn with the doctor's own walk-in days and hours; searched by
   name or by the bookable specialty, with the appointment. One row either
   way. Same matcher and field closure as templates/index.html.
   Run: node --test tests/search-walkin-doctor.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const WALKIN = "Medicina general - Demanda espontánea";
const fila = (horario) => ({
  proximo: { v: "Vení hoy", kind: "walkin", sort: "1a", horario },
  turno_href: "/service/general-espontanea", slot_href: null,
});
const MEDS = [
  // appointments + walk-in: the row is the bookable one, the walk-in form rides along
  { id: "tarde", nombre: "Dolores Tarde", especialidad: "Medicina general", centro: "CAPS",
    palabras: ["Medicina general", WALKIN], slot_href: "/turno?slot=1",
    proximo: { v: "Lunes 7", kind: "turno", sort: "02026-12-0716:00" },
    sin_turno: [{ servicio: WALKIN, fila: fila("Martes de 16 a 20 h") }] },
  { id: "jueves", nombre: "Teodoro Jueves", especialidad: "Medicina general", centro: "CAPS",
    palabras: ["Medicina general", WALKIN],
    proximo: { v: "Jueves 3", kind: "turno", sort: "02026-12-0316:00" },
    sin_turno: [{ servicio: WALKIN, fila: fila("Jueves de 14 a 16 h") }] },
  // walk-in only: its own row already says its hours
  { id: "manana", nombre: "Amadeo Mañana", especialidad: "Medicina general", centro: "CAPS",
    palabras: [WALKIN],
    proximo: { v: "Vení hoy", kind: "walkin", sort: "1a", horario: "Martes y jueves de 8 a 10 h" } },
];

// templates/index.html: campoMedico
const campoMedico = (m) => ({
  principal: [m.nombre], persona: true,
  resto: [m.especialidad, m.centro].concat(m.palabras || []),
  excluidas: m.palabras_excluidas || [],
});
const buscar = (q) => S.filasSinTurno(S.buscar(MEDS, q, campoMedico, "es"), q, campoMedico, "es");
const porId = (rows) => Object.fromEntries(rows.map((r) => [r.id, r]));

test("the walk-in service's name lists all three, each with their own hours", () => {
  for (const q of ["demanda espontanea", "Demanda espontánea", "espontanea"]) {
    const r = porId(buscar(q));
    assert.deepEqual(Object.keys(r).sort(), ["jueves", "manana", "tarde"], q);
    assert.equal(r.tarde.proximo.horario, "Martes de 16 a 20 h", q);
    assert.equal(r.jueves.proximo.horario, "Jueves de 14 a 16 h", q);
    assert.equal(r.manana.proximo.horario, "Martes y jueves de 8 a 10 h", q);
    // no appointment button on a walk-in row
    assert.equal(r.tarde.proximo.kind, "walkin", q);
    assert.equal(r.tarde.slot_href, null, q);
  }
});

test("by name or by the bookable specialty the row keeps its appointment", () => {
  for (const q of ["Dolores Tarde", "tarde", "medicina general"]) {
    const r = porId(buscar(q));
    assert.equal(r.tarde.proximo.kind, "turno", q);
    assert.equal(r.tarde.slot_href, "/turno?slot=1", q);
  }
});

test("the walk-in name next to another field of the row still draws the walk-in hours", () => {
  for (const q of ["demanda espontanea caps", "tarde demanda espontanea"]) {
    const r = porId(buscar(q));
    assert.equal(r.tarde.proximo.kind, "walkin", q);
    assert.equal(r.tarde.proximo.horario, "Martes de 16 a 20 h", q);
  }
});

test("a weekday in the query: asked with the query the rows were found with", () => {
  // the home and the lists search «demanda espontanea martes» without its weekday
  const q = "demanda espontanea martes", qt = S.sinTiempo(q);
  assert.equal(qt, "demanda espontanea");
  const rows = S.filasSinTurno(S.buscar(MEDS, qt, campoMedico, "es"), [null, qt, q], campoMedico, "es");
  assert.equal(porId(rows).tarde.proximo.kind, "walkin");
});

test("one row per doctor, and the catalog's rows are never changed", () => {
  const rows = buscar("demanda espontanea");
  assert.equal(rows.length, new Set(rows.map((r) => r.id)).size);
  assert.equal(MEDS[0].proximo.kind, "turno");
  assert.equal(MEDS[0].slot_href, "/turno?slot=1");
});

test("the listing engine draws the found rows through filasSinTurno", () => {
  const src = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
  assert.match(src, /var rows = conSinTurno\(visible\(\)\);/);
  assert.match(src, /var rows2 = conSinTurno\(visible\(\)\);/);
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(home, /Search\.filasSinTurno\(mds, \[sugerido, qt, q,/);
  // the walk-in form of the row reads «open now / opens …» like any walk-in row
  assert.match(src, /\(r\.sin_turno \|\| \[\]\)\.forEach\(function \(a\) \{ if \(a && a\.fila\) filas\.push\(a\.fila\); \}\);/);
});
