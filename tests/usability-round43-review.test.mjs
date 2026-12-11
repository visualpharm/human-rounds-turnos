/* usability-round43-review.test.mjs — the code review of usability round 43.

   1. sinTiempo dropped any one letter before a time word, read on the words
      left after the stop words: «vacuna hepatitis b el lunes» lost «b» and
      «vitamina d por la mañana» lost «d». Only the preposition «a» («à»)
      that introduces a time word goes with it, read on the sentence's own
      words (an article may stand between: «a la tarde»).
   2. The link pass (a centre's link that hid its services) set the flag the
      search log reads as a miss: «zoonosis», which finds the Zoonosis link
      and then its centre's services, was logged for staff as a search that
      found nothing. A miss is only the sentence whose
      shortened retry ran because nothing at all was found.
   3. With the account's age at exactly 15 the children's rows did not lead:
      popularidadSinEdadAtras still read `< 15` while a children's row is one
      that ends at 15.
   4. The one boundary leaked where a concrete row is chosen: a 15-year-old's
      sentence asked for the children's window of a walk-in sign, brought the
      children's rows of a cluster that end before 15 and the children's guard
      to 14. Each row is held to its own ages; the boundary orders only.
   5. serviciosDeEnlaces read every row of `lnks`, centre rows too (they carry
      `slug_centro`): only a link row («enlace») stands for its centre.
   8. The home's mirror of the link pass lacked the page's conditions: the
      pass is one shared function both call, under one condition.
   9. «Próxima atención» named the sign's own window before the earlier one of
      another group («Jue 10 …; Lun 7 … (odontopediatría)»): the windows go
      by date.

   Run:  node --test tests/usability-round43-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import * as L from "../static/platform/listing.mjs";
import { catalogo, inicio } from "./fixtures/round29-home.mjs";

const HOME = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
const MIRROR = readFileSync(new URL("./fixtures/round29-home.mjs", import.meta.url), "utf8");

// --- 1 -----------------------------------------------------------------------

test("1: a letter that names something stays before a time word", () => {
  assert.equal(S.sinTiempo(S.norm("vacuna hepatitis b el lunes"), "es"), "vacuna hepatitis b");
  // («por» is no stop word of the matcher: it stayed before round 43 too)
  assert.match(S.sinTiempo(S.norm("vitamina d por la mañana"), "es"), /^vitamina d\b/);
  assert.equal(S.sinTiempo(S.norm("vacuna de la hepatitis a el lunes"), "es"), "vacuna hepatitis a");
});

test("1: the preposition «a» that introduces a time word goes with it", () => {
  assert.equal(S.sinTiempo(S.norm("pediatra a la tarde"), "es"), "pediatra");
  assert.equal(S.sinTiempo(S.norm("dentista a la mañana"), "es"), "dentista");
  assert.equal(S.sinTiempo(S.norm("fiebre hace 3 dias"), "es"), "fiebre 3");
  // J4 holds: the sentence of the case ends on «general»
  const q = "busco un medico de la familia en Valeria del Mar para un control general, a la tarde";
  assert.equal(S.sinTiempo(S.norm(q), "es").split(" ").pop(), "general");
});

// --- 2 -----------------------------------------------------------------------

test("2: the link pass never marks the search as a miss for the log", () => {
  const m = /ULTIMOS_RES = (\w+) \? 0 :/.exec(HOME);
  assert.ok(m, "ULTIMOS_RES reads a flag");
  const flag = m[1];
  const sets = [...HOME.matchAll(new RegExp("\\b" + flag + " = true", "g"))].map((x) => x.index);
  assert.ok(sets.length, flag + " is set somewhere");
  // the link pass starts where the page calls the shared pass
  const pase = HOME.indexOf("Search.conServiciosDeEnlaces(");
  assert.ok(pase !== -1, "the page calls the shared link pass");
  for (const i of sets) assert.ok(i < pase, flag + " set inside or after the link pass");
  // and inside the first pass: the one that runs when nothing at all was found
  const primera = HOME.indexOf("var q3 = Search.reducirQuery(");
  assert.ok(sets.every((i) => i > primera), flag + " set outside the first pass");
});

test("2: the mirror logs the same way", () => {
  // «zoonosis» finds the Zoonosis link and no service: the link pass lists
  // the centre's services, and the search found what it asked for
  const f = inicio(catalogo("es"), "zoonosis");
  assert.ok(f.includes("svc:antirrabica-zoonosis"), f.join(","));
  assert.equal(f.perdida, false);
  // a sentence the catalog finds only by its shortened words stays a miss
  const corta = inicio(catalogo("es"), "mi papa es diabetico y tiene una herida en el pie que no cierra");
  assert.ok(corta.length, "found by its words");
  assert.equal(corta.perdida, true);
});

// --- 3 -----------------------------------------------------------------------

test("3: an account of 15 reads the children's psychology first", () => {
  // one name, one score: only the age orders them, then popularity (the
  // adults' row is the busier one, so popularity alone puts it first)
  const rows = [
    { id: "psicologia", nombre: "Psicología", horas: 50 },
    { id: "psicologia-infantil", nombre: "Psicología", horas: 1, edad: { min: null, max: 15 } },
  ];
  const campo = (s) => ({ principal: [s.nombre], resto: [] });
  const ids = (edad) => S.buscar(rows, "psicologo", campo, "es", { edad }).map((s) => s.id).join(",");
  assert.equal(ids(14), "psicologia-infantil,psicologia");
  assert.equal(ids(15), "psicologia-infantil,psicologia");
  // 16 is an adult's age: the children's row (to 15) leaves its range
  assert.equal(ids(16), "psicologia,psicologia-infantil");
});

// --- 4 -----------------------------------------------------------------------

test("4: a 15-year-old's sentence does not ask for the children's window of a sign", () => {
  const pide = S.notaPedida("mi hijo de 15 años necesita dentista sin turno", "es");
  assert.ok(!pide || !pide("odontopediatría"));
  // a child of 9 still does, and the note typed still does
  assert.equal(S.notaPedida("mi hijo de 9 años necesita dentista sin turno", "es")("odontopediatría"), true);
  assert.equal(S.notaPedida("odontopediatria", "es")("odontopediatría"), true);
  // the ordering keeps the one boundary: 15 is still a child's age there
  assert.equal(S.deUnChico("mi hijo de 15 años necesita dentista sin turno", "es"), true);
});

test("4: the children's rows a cluster brings hold the stated age", () => {
  const { SERV } = catalogo("es");
  const odonto = SERV.filter((s) => s.id === "odontologia-riverside-clinic");
  const ids = (q) => S.conVariantes(odonto, SERV, () => true, q, "es").map((s) => s.id);
  // Odontopediatría ends at 12: not for 15, nor 13; yes for 9
  assert.ok(!ids("mi hijo de 15 años necesita dentista").includes("odontopediatria-maternity"));
  assert.ok(!ids("mi hijo de 13 años necesita dentista").includes("odontopediatria-maternity"));
  assert.ok(ids("mi hijo de 9 años necesita dentista").includes("odontopediatria-maternity"));
  // no age said: a child's sentence still brings it
  assert.ok(ids("necesito un dentista para mi hijo").includes("odontopediatria-maternity"));
});

test("4: a children's guard to 14 does not come for an urgent 15-year-old", () => {
  // the pinamar shape: the children's guard ends at 14
  const { SERV } = catalogo("es", (rows) => {
    rows.find((s) => s.id === "guardia-pediatrica-hospital").edad = { min: null, max: 14 };
  });
  const ids = (q) => S.conVariantes([], SERV, () => true, q, "es").map((s) => s.id);
  const quince = ids("mi hijo de 15 años tiene 40 de fiebre");
  assert.ok(!quince.includes("guardia-pediatrica-hospital"), quince.join(","));
  const nueve = ids("mi hijo de 9 años tiene 40 de fiebre");
  assert.ok(nueve.includes("guardia-pediatrica-hospital"), nueve.join(","));
});

// --- 5 -----------------------------------------------------------------------

test("5: a centre row stands for nothing; a link row for its centre", () => {
  const cen = S.centroRow({ slug: "sampleton-zoonosis", name: "Zoonosis", address: "Calle 1" });
  assert.equal(S.serviciosDeEnlaces([cen]), null);
  const lnk = { nombre: "Zoonosis", href: "/zoonosis", slug_centro: "sampleton-zoonosis", enlace: true };
  const suyo = S.serviciosDeEnlaces([cen, lnk]);
  assert.equal(typeof suyo, "function");
  assert.equal(suyo({ centro: "sampleton-zoonosis" }), true);
  assert.equal(suyo({ centro: "riverside-clinic" }), false);
  // the page marks its link rows
  assert.match(HOME, /function enlaceRow\(e\) \{\s*return \{ enlace: true,/);
});

// --- 8 -----------------------------------------------------------------------

test("8: the page and its mirror run one link pass under one condition", () => {
  const cond = "(!sugerido || reducido) && Search.conServiciosDeEnlaces";
  assert.ok(HOME.includes(cond), "the page's condition");
  assert.ok(MIRROR.includes("(!sugerido || reducido) && S.conServiciosDeEnlaces"), "the mirror's condition");
  // nobody else builds the pass: the predicate is read only by the shared one
  assert.ok(!HOME.includes("serviciosDeEnlaces(r.lnks)"));
  assert.ok(!MIRROR.includes("serviciosDeEnlaces(r.lnks)"));
});

// --- 9 -----------------------------------------------------------------------

const HORARIO = "Lunes de 8 a 11:30 h (odontopediatría); Miércoles de 8 a 11:30 h (odontopediatría); " +
  "Jueves de 8 a 11:30 h; Viernes de 8 a 11:30 h";
const SABADO = new Date("2026-12-05T13:00:00Z");          // Saturday 5, 10:00 in Buenos Aires

test("9: the next windows of a sign go by date, each with its group", (t) => {
  // the day words («Mañana, lunes 7») read the clock: frozen on that Saturday,
  // the test reads the same on any day it runs
  t.mock.timers.enable({ apis: ["Date"], now: SABADO.getTime() });
  const lect = L.walkinLectura(HORARIO, SABADO, [], null, null);
  assert.deepEqual(lect.ventanas.map((o) => [o.off, o.nota || null]), [[2, "odontopediatría"], [5, null]]);
  const hoy = new Date(2026, 11, 5);
  const texto = L.walkinVentanas(lect, hoy);
  assert.ok(texto.indexOf("(odontopediatría)") < texto.indexOf("Jue"), texto);
  // The short date reads the installation's real clock: on Sunday the 6th the
  // Monday is «Mañana, lunes 7», on any other day «Lun 7».
  assert.match(texto, /^(Lun 7|Mañana, lunes 7,) de 8 a 11:30 \(odontopediatría\); Jue 10 de 8 a 11:30$/);
});

test("9: open now stays first", () => {
  const jueves = new Date("2026-12-10T12:00:00Z");         // Thursday 10, 09:00
  const lect = L.walkinLectura(HORARIO, jueves, [], null, null);
  assert.equal(lect.ventanas[0], lect.e);
  assert.equal(lect.e.abierto, true);
});
