/* usability-round45-review.test.mjs — review of usability round 45, home search.

   R1: the round 45 cue «me <decir> X» took the place where the patient was
   told something as the destination: «me dijeron en la guardia que vea un
   traumatólogo» gave the Guardia back. Rule: after a verb of saying, only a
   noun right after the verb (at most an article or «a/al» between) is a
   destination; a place preposition (en/de/desde) right after the verb names
   no destination.

   R2: the person who said it became a destination mid-sentence: «mi hijo
   tiene tos y me dijo la pediatra que lo vea un neumonólogo» gave
   ["pediatra", "neumonologo"]. Rule: an article, the noun, then «que» — the
   noun is who sent (origen), never where.

   R3: «cualquier/cualquiera» dropped every generic name word, service words
   too: «turno con cualquier clínico» lost «clinico», Clínica médica's only
   word. Rule: it leaves open only a following PLACE word (LUGAR_ES and the
   centre words of LUGAR_CUALQUIERA), never a service word.

   Run:  node --test tests/usability-round45-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";

const des = (q) => S.derivacionDe(S.norm(q), "es");

test("R1: the place where the patient was told is no destination", () => {
  assert.deepEqual(des("me dijeron en la guardia que vea un traumatólogo").destino, ["traumatologo"]);
  assert.deepEqual(des("me dijeron en la guardia que pida turno con traumatologia").destino, ["traumatologia"]);
  assert.deepEqual(des("me dijeron desde la guardia que vea un traumatólogo").destino, ["traumatologo"]);
  assert.equal(des("me indicaron en pediatria que vaya al dermatologo").destino.indexOf("pediatria"), -1);
});

test("R2: who said it is the origin, not a destination", () => {
  const a = des("me dijo la pediatra que lo vea un neumonólogo");
  assert.deepEqual(a.destino, ["neumonologo"]);
  const b = des("mi hijo tiene tos y me dijo la pediatra que lo vea un neumonologo");
  assert.deepEqual(b.destino, ["neumonologo"]);
  assert.ok(b.origen.indexOf("pediatra") !== -1, JSON.stringify(b));
});

test("R1/R2: the round 45 J2 sentence still points at Traumatología", () => {
  const C4 = "ayer jugando al futbol me doble el tobillo en la guardia me vendaron y me dijeron traumatologo. puedo despues de la 1";
  assert.deepEqual(des(C4).destino, ["traumatologo"]);
  assert.deepEqual(des("le indicaron kinesiologia").destino, ["kinesiologia"]);
});

test("R3: «cualquier» leaves open a place word, never a service word", () => {
  assert.deepEqual(S.lugaresNegados(S.norm("turno con cualquier clínico"), "es"), []);
  assert.deepEqual(S.lugaresNegados(S.norm("cualquier médico general me sirve"), "es"), []);
  assert.deepEqual(S.lugaresNegados(S.norm("puedo ir a cualquier centro"), "es"), ["centro"]);
  assert.deepEqual(S.lugaresNegados(S.norm("cualquier hospital"), "es"), ["hospital"]);
});
