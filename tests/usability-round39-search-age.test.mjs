/* usability-round39-search-age.test.mjs — usability round 39, D3: the search
   put the rows for every age above the age-bounded ones only when it knew no
   age (round 38), and when it did know one — the signed-in person's birth
   date, or an age said in the sentence — it kept the plain popularity order,
   so an adult read the children's variant of a specialty first. Now a known
   age puts the rows whose range holds it above the rows whose range leaves it
   out, each part by popularity; with no age, round 38 stays.

   Run:  node --test tests/usability-round39-search-age.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import * as S from "../static/platform/search.mjs";

const campo = (s) => ({ principal: [s.nombre], resto: [s.horario || ""], enteras: [], excluidas: [] });
const ODO_CHICOS = { id: "odo-chicos", nombre: "Odontología niños", edad: { min: null, max: 15 } };
const ODO_ADULTOS = { id: "odo-adultos", nombre: "Odontología adultos", edad: { min: 15, max: null } };
const GUARDIA_CHICOS = { id: "guardia-chicos", nombre: "Guardia de niños", horario: "Las 24 horas", edad: { min: null, max: 15 } };
const GUARDIA = { id: "guardia", nombre: "Guardia", horario: "Las 24 horas", edad: { min: null, max: null } };

const ids = (rows, q, edad) => S.buscar(rows, S.norm(q), campo, "es", edad == null ? null : { edad }).map((r) => r.id);

test("an adult reads the adults' variant of a specialty first", () => {
  const out = ids([ODO_CHICOS, ODO_ADULTOS], "odontologia", 40);
  assert.deepEqual(out, ["odo-adultos", "odo-chicos"]);
});

test("an adult reads the all-ages row before the children's one", () => {
  const out = ids([GUARDIA_CHICOS, GUARDIA], "las 24 horas", 40);
  assert.deepEqual(out, ["guardia", "guardia-chicos"]);
});

test("a child reads the children's variant first", () => {
  assert.deepEqual(ids([ODO_ADULTOS, ODO_CHICOS], "odontologia", 9), ["odo-chicos", "odo-adultos"]);
  assert.deepEqual(ids([GUARDIA, GUARDIA_CHICOS], "las 24 horas", 9), ["guardia-chicos", "guardia"]);
});

test("an age said in the sentence counts the same", () => {
  const rows = [ODO_ADULTOS, ODO_CHICOS];
  const q = "odontologia tiene 9 anos";
  const words = S.norm(q).split(" ");
  const out = S.buscar(rows, S.norm(q), (s) => ({ principal: [s.nombre], resto: [words.slice(1).join(" ")], enteras: [], excluidas: [] }), "es").map((r) => r.id);
  assert.deepEqual(out, ["odo-chicos", "odo-adultos"]);
});

test("no known age: round 38 stays", () => {
  // both rows bounded: the catalog (popularity) order
  assert.deepEqual(ids([ODO_CHICOS, ODO_ADULTOS], "odontologia"), ["odo-chicos", "odo-adultos"]);
  assert.deepEqual(ids([ODO_ADULTOS, ODO_CHICOS], "odontologia"), ["odo-adultos", "odo-chicos"]);
  // every age leads the bounded row
  assert.deepEqual(ids([GUARDIA_CHICOS, GUARDIA], "las 24 horas"), ["guardia", "guardia-chicos"]);
});

test("the home search hands the account's age to the ranking", () => {
  const src = fs.readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(src, /edad:\s*EDAD_CUENTA/);
  const nav = fs.readFileSync(new URL("../static/platform/nav.mjs", import.meta.url), "utf8");
  assert.match(nav, /stz:account-birth/);
});
