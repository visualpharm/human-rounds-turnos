/* usability-round42-review.test.mjs — review of usability round 42, home search.

   Finding 3: porEdad's round 42 rule (an adults' row the words found leads
   the children's rows only the age brought) linked a row to its children's
   version by a word of the name. «Odontopediatría» shares no such word with
   «Odontología adultos» (the children's word is the whole word), so «dentista
   para mi hijo de 9 años» listed the adults' dentist first. The version is the
   link conVariantes brings it by: the children's row of the found row's
   `cluster` whose ages meet the found row's (one ends where the other
   starts, or a side gives none). A children's row of the cluster that does
   not meet it — «Fortalecimiento familiar» from 18 against rows to 14 —
   stays behind, as in round 42 F1.

   Finding 4: the -ente ↔ -encia stem cut the word to its root plus «ent» /
   «enc», so «presencia» gave «present», a prefix of «presentación». The
   counterpart is now the whole word («presencia» → «presente»), and the
   comment no longer promises «demencia»: a root of three letters stays out,
   like «urgente».

   Finding 6: «médico de X» after a referral cue asked for X only with a bare
   «de»; «médico de la familia» and «médico del corazón» asked for nothing.

   Run:  node --test tests/usability-round42-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../static/platform/search.mjs";

const name = (r) => r.nombre;

test("finding 3: the children's version of the found adults' row leads by its cluster", () => {
  const adultos = { nombre: "Odontología adultos", cluster: "odontologia", edad: { min: 15 } };
  const pedia = { nombre: "Odontopediatría", cluster: "odontologia", edad: { max: 14 } };
  for (const q of ["dentista para mi hijo de 9 años", "dentista para mi hijo"]) {
    assert.deepEqual(S.porEdad([adultos, pedia], q, name, "es", [adultos]).map(name),
      ["Odontopediatría", "Odontología adultos"], q);
  }
  // with no ages, the cluster alone links them
  const a2 = { nombre: "Odontología adultos", cluster: "odontologia" };
  const p2 = { nombre: "Odontopediatría", cluster: "odontologia" };
  assert.deepEqual(S.porEdad([a2, p2], "dentista para mi hijo", name, "es", [a2]).map(name),
    ["Odontopediatría", "Odontología adultos"]);
  // a children's row of the cluster whose ages do not meet stays behind
  const familia = { nombre: "Fortalecimiento familiar", cluster: "salud-mental", edad: { min: 18 } };
  const psico = { nombre: "Psicología Infantil", cluster: "salud-mental", edad: { max: 14 } };
  assert.deepEqual(S.porEdad([familia, psico], "problemas en la familia con mi hijo de 12 años", name, "es", [familia])
    .map(name), ["Fortalecimiento familiar", "Psicología Infantil"]);
});

test("finding 4: -ente and -encia join whole words, never a shorter root", () => {
  const prefijo = (w, de) => S.variantes(w, "es").filter((v) => de.startsWith(v) && v.length >= 6);
  // «presencia» is no prefix of «presentación»
  assert.deepEqual(prefijo("presencia", "presentacion").filter((v) => !"presencia".startsWith(v)), []);
  assert.deepEqual(prefijo("presente", "presentacion").filter((v) => !"presente".startsWith(v)), []);
  // the pairs the rule is for still join
  assert.ok(prefijo("incontinente", "incontinencia").length, S.variantes("incontinente", "es").join(","));
  assert.ok(prefijo("incontinencia", "incontinente").length, S.variantes("incontinencia", "es").join(","));
  assert.ok(prefijo("adolescente", "adolescencia").length);
  // a root of three letters stays out: «demencia», «urgente»
  assert.deepEqual(prefijo("demencia", "demente").filter((v) => !"demencia".startsWith(v)), []);
  assert.deepEqual(prefijo("urgente", "urgencia").filter((v) => !"urgente".startsWith(v)), []);
});

test("finding 6: «médico de la X» and «médico del X» ask for X", () => {
  assert.deepEqual(S.derivacionDe(S.norm("necesito un médico de la familia para mi papá"), "es").destino, ["familia"]);
  assert.deepEqual(S.derivacionDe(S.norm("necesito un médico del corazón"), "es").destino, ["corazon"]);
  assert.deepEqual(S.derivacionDe(S.norm("necesito un médico de familia para mi papá"), "es").destino, ["familia"]);
  // whose, not what
  assert.deepEqual(S.derivacionDe(S.norm("quiero turno con el médico de mi hijo"), "es").destino, []);
  assert.deepEqual(S.derivacionDe(S.norm("quiero turno con el médico de la nena"), "es").destino, []);
});
