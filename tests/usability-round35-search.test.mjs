/* usability-round35-search.test.mjs — usability round 35, F9: «castrar a mi
   gata» ranked «Castración de perro» first. The example catalog names the cat
   service with «gato» (name and `palabras`); the patient writes «gata». The
   matcher reads the other gender of a word as the same WHOLE word, from the
   catalog's own words — no word list.

   Run:  node --test tests/usability-round35-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as B from "../static/platform/search.mjs";

const PACK = JSON.parse(readFileSync(new URL("../packs/example-town/servicios.json", import.meta.url), "utf8"));
const ROWS = (PACK.servicios || PACK).filter((s) => s && s.nombre);
const campos = (r) => ({ principal: [r.nombre], resto: (r.palabras || []).concat([r.cluster || ""]) });
const nombres = (q) => B.buscar(ROWS, q, campos, "es").map((r) => r.nombre);

test("«castrar a mi gata» finds the cat's castration first", () => {
  const out = nombres("castrar a mi gata");
  assert.equal(out[0], "Castración de gato", out.join(" | "));
});

test("«castrar a mi perra» finds the dog's castration first", () => {
  const out = nombres("castrar a mi perra");
  assert.equal(out[0], "Castración de perro", out.join(" | "));
});

test("the other gender is a whole word, never the start of another one", () => {
  // «gata» reads «gato», never «gatillo»; «casa» never reaches «caso…»
  const rows = [{ nombre: "Gatillo" }, { nombre: "Castración de gato" }];
  assert.deepEqual(B.buscar(rows, "gata", (r) => ({ principal: [r.nombre] }), "es").map((r) => r.nombre),
                   ["Castración de gato"]);
});

test("English is untouched: «data» is not «dato»", () => {
  const rows = [{ nombre: "Dato" }];
  assert.equal(B.buscar(rows, "data", (r) => ({ principal: [r.nombre] }), "en").length, 0);
});
