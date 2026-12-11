/* usability-round44-search.test.mjs — usability round 44, home search.

   G (demo, c6): «implante o DIU» found nothing and «DIU» was read as «dieta»
   (Nutrición). Two causes: the demo's Planificación familiar carried none of
   the words patients use for a method (DIU, implante, chip, pastillas,
   anticonceptivo), and the spelling corrector completed the three letters
   «diu» into a longer word of the catalogue by prefix («die-ta», one letter
   off). Rule: a word of three letters or fewer is never corrected — at that
   length an acronym (DIU, PAP, ECG, VIH) and a typo cannot be told apart.

   H (demo, c6): «… no tengo orden médica» listed «Control de salud del adulto
   mayor, Con orden» first. Rule: a sentence that says it has no order lists
   the rows that need none first; an order-only row is never the first one.

   D (pinamar, c2): equally matched walk-in rows of one service at several
   centres, no place named: the one that opens soonest comes first.

   Run:  node --test tests/usability-round44-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";
import * as L from "../static/platform/listing.mjs";
import { catalogo, inicio } from "./fixtures/round29-home.mjs";

const PF = "svc:planificacion-familiar-riverside-clinic";
const LARGA = "Quiero empezar a cuidarme con un implante o un DIU en un centro de salud. Solo puedo los miércoles y no tengo orden médica.";

test("G: «implante o DIU» finds Planificación familiar first", () => {
  const f = inicio(catalogo("es"), "implante o DIU");
  assert.equal(f[0], PF, f.join(","));
});

test("G: «DIU» alone finds Planificación familiar, never Nutrición by «dieta»", () => {
  const f = inicio(catalogo("es"), "DIU");
  assert.equal(f[0], PF, f.join(","));
  assert.ok(!f.some((x) => /nutricion/.test(x)), f.join(","));
});

test("G: the corrector never rewrites a word of three letters or fewer", () => {
  const cat = [{ rows: [{ nombre: "Dieta" }, { nombre: "Ecografía" }], getCampos: (r) => ({ principal: [r.nombre], resto: [] }) }];
  assert.equal(S.sugerirQuery(cat, "diu"), null);
  assert.equal(S.sugerirQuery(cat, "eco"), null);
  // a longer typo is still corrected
  assert.equal(S.sugerirQuery(cat, "dietta"), "dieta");
  // and with the method words stripped from the demo row, «DIU» lists no dieta
  const sin = catalogo("es", (SERV) => {
    const pf = SERV.find((s) => s.id === "planificacion-familiar-riverside-clinic");
    pf.palabras = ["planificación familiar", "anticoncepción", "métodos anticonceptivos"];
  });
  const f = inicio(sin, "DIU");
  assert.ok(!f.some((x) => /nutricion/.test(x)), f.join(","));
});

test("G: the other method words reach Planificación familiar", () => {
  for (const q of ["chip anticonceptivo", "pastillas anticonceptivas", "anticonceptivo", "implante"]) {
    const f = inicio(catalogo("es"), q);
    assert.equal(f[0], PF, q + " => " + f.join(","));
  }
});

test("H: the case sentence lists Planificación familiar first and no «Con orden» row before an order-free one", () => {
  const cat = catalogo("es");
  const f = inicio(cat, LARGA).filter((x) => x.startsWith("svc:"));
  assert.equal(f[0], PF, f.join(","));
  const modo = (x) => (cat.SERV.find((s) => "svc:" + s.id === x) || {}).modo;
  const primeraConOrden = f.findIndex((x) => modo(x) === "solicitud_con_orden");
  const ultimaSin = f.map((x) => modo(x) !== "solicitud_con_orden").lastIndexOf(true);
  assert.ok(primeraConOrden === -1 || primeraConOrden > ultimaSin, f.join(","));
});

test("H: without the method words, «no tengo orden» still never puts an order-only row first", () => {
  const cat = catalogo("es");
  const f = inicio(cat, "Quiero empezar a cuidarme en un centro de salud. Solo puedo los miércoles y no tengo orden médica.")
    .filter((x) => x.startsWith("svc:"));
  const modo = (x) => (cat.SERV.find((s) => "svc:" + s.id === x) || {}).modo;
  assert.ok(f.length, "something is listed");
  assert.notEqual(modo(f[0]), "solicitud_con_orden", f.join(","));
});

test("H: nothing moves when the sentence does not refuse an order", () => {
  const rows = [{ id: "a", modo: "solicitud_con_orden" }, { id: "b", modo: "solicitud" }];
  assert.equal(S.sinOrdenAntes(rows, "ecografía con orden"), rows);
  assert.equal(S.sinOrdenAntes(rows, "traigo la orden"), rows);
  assert.deepEqual(S.sinOrdenAntes(rows, "ecografía sin orden").map((r) => r.id), ["b", "a"]);
});

// Pinamar's two HIV walk-ins (the pack, 2026-12-05), in the order the search
// left them: Ostende (Tuesdays) above Valeria (Wednesdays)
const CENT = [{ slug: "caps-ostende", name: "CAPS Ostende" }, { slug: "caps-valeria", name: "CAPS Valeria del Mar" }];
const PALABRAS = ["test", "vih", "hiv", "its", "ets", "consejería", "hepatitis b", "prueba rápida", "salud sexual", "sida", "vdrl"];
const hiv = (id, centro, horario) => ({ id, nombre: "Testeo rápido de VIH, sífilis y hepatitis", centro, modo: "walkin",
  categoria: "consultorios", cluster: "vacunas-prevencion", edad: { min: null, max: null }, horario, palabras: PALABRAS });
const HIV = [hiv("testeo-rapido-ostende", "caps-ostende", "Martes de 10:30 a 12 h"),
  hiv("testeo-rapido-valeria", "caps-valeria", "Miércoles de 16 a 17 h")];
const PINAMAR = { lang: "es", SERV: HIV, LINKS: [], CENT };
// Monday 7 December 2026, 10:00 in Pinamar; Tuesday the 8th is a holiday
const LUNES = new Date("2026-12-07T13:00:00Z");
const apertura = (cerrados) => (r) => L.aperturaWalkin(r, LUNES, cerrados);

test("D: with no place named, the walk-in that opens sooner comes first, holidays skipped", () => {
  const f = inicio(PINAMAR, "test rápido de VIH y sífilis sin turno", null, apertura(["2026-12-08"]));
  assert.deepEqual([...f], ["svc:testeo-rapido-valeria", "svc:testeo-rapido-ostende"]);
});

test("D: without the holiday Tuesday the 8th is sooner, and Ostende stays first", () => {
  const f = inicio(PINAMAR, "test rápido de VIH y sífilis sin turno", null, apertura([]));
  assert.deepEqual([...f], ["svc:testeo-rapido-ostende", "svc:testeo-rapido-valeria"]);
});

test("D: a named place still leads", () => {
  const f = inicio(PINAMAR, "test de VIH sin turno en Ostende", null, apertura(["2026-12-08"]));
  assert.equal(f[0], "svc:testeo-rapido-ostende", f.join(","));
});
