/* usability-round50-review.test.mjs — code review of round 50, the browser
   twins of tests/test_usability_round50_review.py.

   R2. Three or more closed days in a row read as ONE range, «Mañana, lunes 7
       cerrado hasta el vie 25 dic»: a three-week leave printed fifteen
       «cerrado» parts. One or two stay named one by one.
   R5. A context column a «+N centros» control fills (`extra`, the studies'
       `lugar_mas`) is not dropped as empty.
   R6. «Elegí dónde atenderte» only when a place column is DRAWN.

   Run:  node --test tests/usability-round50-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../static/platform/listing.mjs";

const SIGN = "Lunes a viernes de 8 a 12";
const GRUPOS = "Lunes a viernes de 8 a 11:30; Martes de 13 a 16 (odontopediatría)";
const DOMINGO = new Date("2026-12-06T13:00:00Z");     // Sunday 6, 10:00 in Buenos Aires
const HOY = new Date(2026, 11, 6);

function dias(desde, hasta) {
  const out = [];
  for (let d = desde; d <= hasta; d++) out.push("2026-12-" + String(d).padStart(2, "0"));
  return out;
}

function celda(t, horario, cerrados, cerrado = null) {
  t.mock.timers.enable({ apis: ["Date"], now: DOMINGO.getTime() });
  const lect = L.walkinLectura(horario, DOMINGO, cerrados, cerrado);
  return L.walkinCelda(lect, HOY, horario, cerrados);
}

test("R2: a three-week leave is one range", (t) => {
  assert.equal(celda(t, SIGN, null, dias(7, 25)),
    "Mañana, lunes 7 cerrado hasta el vie 25 dic; Lun 28 dic de 8 a 12");
});

test("R2: site-closed days read the same", (t) => {
  assert.equal(celda(t, SIGN, dias(7, 25)),
    "Mañana, lunes 7 cerrado hasta el vie 25 dic; Lun 28 dic de 8 a 12");
});

test("R2: three days are a range, two are named", (t) => {
  assert.equal(celda(t, SIGN, dias(7, 9)), "Mañana, lunes 7 cerrado hasta el mié 9; Jue 10 de 8 a 12");
});

test("R2: two days stay one by one", (t) => {
  assert.equal(celda(t, SIGN, dias(7, 8)), "Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 8 a 12");
});

test("R2: a sign with groups says the leave once", (t) => {
  const texto = celda(t, GRUPOS, null, dias(7, 25));
  assert.equal(texto.split("cerrado").length - 1, 1, texto);
  assert.ok(texto.startsWith("Mañana, lunes 7 cerrado hasta el vie 25 dic; Lun 28 dic"), texto);
});

test("R5: a more-centres control keeps the column", () => {
  const cols = L.expandCols(["servicio", "lugar"]);
  const i = cols.findIndex((c) => c.key === "lugar");
  const rows = [{ nombre: "Ecografía", href: "/s/e", lugar: "", lugar_mas: [{ nombre: "CAPS 1" }] },
    { nombre: "Rayos", href: "/s/r", lugar: "" }];
  assert.ok(!L.colapso(cols, rows, rows).skip[i]);
});

test("R6: choose where only with a drawn place column", () => {
  const cols = L.expandCols(["servicio", "lugar", "proximo"]);
  const sol = { kind: "solicitud", sort: "2", v: "Te confirma el centro" };
  const rows = [{ nombre: "Guardia", href: "/s/g", lugar: "", proximo: { ...sol } },
    { nombre: "Laboratorio", href: "/s/l", lugar: "", proximo: { ...sol } }];
  const u = L.colapso(cols, rows, rows);
  assert.deepEqual(u.tipos, ["solicitud"]);
  assert.equal(L.eligeLugar(cols, u.skip), false);
  const con = [{ ...rows[0], lugar: "CAPS 1" }, { ...rows[1], lugar: "CAPS 2" }];
  assert.equal(L.eligeLugar(cols, L.colapso(cols, con, con).skip), true);
});
