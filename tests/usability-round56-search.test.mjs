/* usability-round56-search.test.mjs — usability round 56, home search.

   J2 (major): «callos», «uña encarnada», «pies», «juanete» did not find
   Podología. The words people use for a foot problem reach the same stem as
   the service's name («podolog»), through the lay-word map every
   installation shares (IRREGULARES_ES in static/platform/search.mjs) — a
   variant added beside the word, never a replacement, so «pie diabético»
   still finds its own row.

   J3 (minor): «callos» with no real match fell back to «colposcopia» — the
   did-you-mean treated a different word as a typo (distance 2 to the prefix
   «colpos»). Rule: a word of five to seven letters is corrected only at
   distance 1; longer words keep distance 2, short ones 1. A real typo is
   still corrected (pinned below); a different word gets the no-results help.

   Rows: the demo pack (fixtures/round29-home.mjs) and the live pinamar rows
   of fixtures/round53-pinamar.json.

   Run:  node --test tests/usability-round56-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { catalogo, inicio } from "./fixtures/round29-home.mjs";
import * as S from "../static/platform/search.mjs";

const PIN = JSON.parse(readFileSync(new URL("./fixtures/round53-pinamar.json", import.meta.url), "utf8"));
const pinamar = () => {
  const SERV = PIN.servicios.map((s) => ({ ...s }));
  const CENT = [...new Set(SERV.map((s) => s.centro))].map((slug) => ({ slug, name: slug.replace(/-/g, " "), animales: false }));
  return { lang: "es", SERV, LINKS: [], CENT };
};
const vocab = (SERV) => [{ rows: SERV, getCampos: (s) => ({ principal: [s.nombre], resto: [s.categoria].concat(s.palabras || []) }) }];

const PIE = ["callos", "tengo callos en los pies", "uña encarnada", "una encarnada", "pies", "juanete", "tengo un juanete", "juanetes"];

for (const q of PIE) {
  test("J2: «" + q + "» finds Podología on the demo", () => {
    const out = inicio(catalogo("es"), q);
    // «pie(s)» also opens «piel» of the Telemedicina link, and links lead the
    // table: there the first SERVICE row is Podología (see the fix report)
    const first = /\bpies?\b/.test(q) ? out.find((x) => x.startsWith("svc:")) : out[0];
    assert.equal(first, "svc:podologia-lakeview-clinic", q + " → " + out.join(" | "));
  });
}

test("J2: on the pinamar rows a foot word reaches a podology row", () => {
  for (const q of ["callos", "juanete", "uña encarnada", "pies"]) {
    const out = inicio(pinamar(), q);
    assert.ok(out.length > 0, q);
    const ids = out.slice(0, 3).join(" ");
    assert.match(ids, /pie-diabetico|podolog|traumatologia-pie/, q + " → " + out.join(" | "));
  }
});

test("J2: «pie diabético» still finds its own row first on the demo", () => {
  const out = inicio(catalogo("es"), "pie diabetico");
  assert.ok(out.length > 0);
  assert.match(out[0], /podologia|pie/, out.join(" | "));
});

test("J3: a word that is not a typo is never corrected into another service", () => {
  const SERV = catalogo("es").SERV;
  assert.equal(S.sugerirQuery(vocab(SERV), "callos"), null);
  assert.equal(S.sugerirQuery(vocab(pinamar().SERV), "callos"), null);
});

test("J3: «callos» never lists colposcopia", () => {
  for (const cat of [catalogo("es"), pinamar()]) {
    const out = inicio(cat, "callos");
    assert.ok(!out.some((x) => /colpos/.test(x)), out.join(" | "));
  }
});

test("J3: real typos are still corrected", () => {
  const SERV = catalogo("es").SERV;
  assert.equal(S.sugerirQuery(vocab(SERV), "vacunasion"), "vacunacion");
  assert.equal(S.sugerirQuery(vocab(SERV), "cardiolgia"), "cardiologia");
  assert.match(S.sugerirQuery(vocab(SERV), "pediatira") || "", /^pediatr/);
  assert.match(S.sugerirQuery(vocab(SERV), "dietta") || "", /^dieta/);
  // two slips in a longer word stay a typo
  assert.match(S.sugerirQuery(vocab(SERV), "cardilogya") || "", /^cardiolog/);
  // one slip in a short word too
  assert.match(S.sugerirQuery(vocab(SERV), "dentsta") || "", /^dentist/);
});

/* Review R1: with one slip allowed up to seven letters, a swap of two
   adjacent letters (the commonest phone typo) must count as ONE edit
   (optimal string alignment), or «clincia» / «vacnua» stop being corrected. */
test("R1: a swap of two adjacent letters is one slip", () => {
  const SERV = catalogo("es").SERV;
  assert.equal(S.sugerirQuery(vocab(SERV), "clincia"), "clinica");
  assert.match(S.sugerirQuery(vocab(SERV), "vacnua") || "", /^vacun/);
  assert.match(S.sugerirQuery(vocab(SERV), "kineiso") || "", /^kinesio/);
  assert.match(S.sugerirQuery(vocab(SERV), "ginceo") || "", /^gineco/);
  assert.match(S.sugerirQuery(vocab(SERV), "nutricoin") || "", /^nutricion/);
});

test("R1: swap typos reach their rows on the home search", () => {
  const cat = catalogo("es");
  assert.match(inicio(cat, "vacnua").join(" "), /svc:vacunacion-/);
  assert.match(inicio(cat, "kineiso").join(" "), /svc:kinesiologia-/);
  assert.match(inicio(cat, "clincia").join(" "), /Clinic/);
});

test("R1: «callos» is still not a typo of colposcopia after the swap rule", () => {
  assert.equal(S.sugerirQuery(vocab(catalogo("es").SERV), "callos"), null);
  assert.equal(S.sugerirQuery(vocab(pinamar().SERV), "callos"), null);
  for (const cat of [catalogo("es"), pinamar()]) {
    assert.ok(!inicio(cat, "callos").some((x) => /colpos|calculo/.test(x)));
  }
});
