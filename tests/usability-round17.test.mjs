// Agent usability study 2026-11-29, round 17. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
// J1 (the «Otras fechas» calendar reaches every free day) is pinned in
// tests/test_slot_day_cap.py.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";
import * as S from "../static/platform/search.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");

// J2: «me duele la rodilla … desde que me caí en el muelle» kept «caí»
// (the start of a name) and showed Guardia and Oncología, not Traumatología.
test("how a sentence says it happened never stands for what hurts", () => {
  // the Pinamar catalog's counts: «caí» opens a name (tier 1), «rodilla»
  // sits in Traumatología's words (tier 3), «duele» is the generic pain word
  const COUNTS = { duele: { n: 42, tier: 3 }, rodilla: { n: 5, tier: 3 }, cai: { n: 6, tier: 1 },
                   "duele rodilla": { n: 4, tier: 6 }, "cai duele": { n: 2, tier: 6 } };
  const contar = (w) => COUNTS[w] || { n: 0, tier: null };
  const q = S.norm("me duele la rodilla derecha al subir escaleras desde que me caí en el muelle hace un mes");
  const out = S.reducirQuery(q, contar, "es");
  assert.ok(/rodilla/.test(out), out);
  assert.ok(!/\bcai\b/.test(out), out);
  // «caída» is still a word that can name a service
  const caida = S.reducirQuery("caida del pelo", (w) => (w === "caida" ? { n: 2, tier: 3 } : { n: 0, tier: null }), "es");
  assert.equal(caida, "caida");
});

// J3: «Continuar» at the foot of the case chat opened the upload step at the
// chat's scroll offset, the title and «Seguir sin la orden» off the screen.
test("a new wizard step opens at its title", () => {
  const src = read("app/modules/turnos/service.mjs");
  const head = src.slice(src.indexOf("function stepHeader(key)"), src.indexOf("function stepHeader(key)") + 900);
  assert.match(head, /key !== pasoPintado[\s\S]*window\.scrollTo\(0, 0\)/);
  assert.match(head, /pasoPintado = key;/);
});

// J4: only «esta semana» was typed, the card said «Pediste: Cualquier
// horario · Esta semana».
test("the card says only the timing the patient gave", () => {
  // The real card (static/platform/appointment-card.mjs) says what was asked.
  const pediste = (pref) => {
    const html = card({ dates: null }).cardHtml({ id: 1, estado: "pendiente", preferencia_horario: pref }, { idx: 0 });
    const m = /<div class="req-pref">Pediste: ([^<]*)<\/div>/.exec(html);
    return m ? m[1] : "";
  };
  assert.equal(pediste("Cualquier horario · Esta semana"), "Esta semana");
  assert.equal(pediste("cualquier horario · Esta semana"), "Esta semana");
  assert.equal(pediste("Martes a la tarde"), "Martes a la tarde");
});

// J5: an optional-order service said «Este turno no pide orden» only on
// the receipt, after the request was sent.
test("an optional order is said on the confirm step too", () => {
  const src = read("app/modules/turnos/service.mjs");
  const fn = src.slice(src.indexOf("function sinOrdenNota()"), src.indexOf("function ordenSummary()"));
  assert.match(fn, /servicio\.modo === "solicitud" && !centroAnimales\(\)/);
  assert.match(fn, /service\.success\.no_order/);
  // the confirm step paints it under «Pedir el turno»: over it, it pushed the
  // button off the first screen of a 390 x 844 phone
  assert.match(src, /id="wz-msg"><\/div>' \+\s*sinOrdenNota\(\)/);
});
