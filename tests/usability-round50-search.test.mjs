/* usability-round50-search.test.mjs — usability round 50, J7 (demo, French).

   «J'ai besoin d'un médecin pour renouveler mes médicaments pour la tension»
   on the home search listed nursing (blood pressure) and cardiology only; the
   Spanish and English sentences behaved the same. The matcher does not drop a
   translated synonym: «médecin» alone finds general medicine (its word
   «médecin clinicien»), but no general-medicine row carried a word for
   renewing a prescription, so the whole word «tension» won the sentence.
   The gap was the pack's words — DATA. The demo pack now carries four renewal
   words on its three general-medicine rows (scripts/generate_example_town_catalog.py,
   _RECETA_LEGAS) with their shipped English (packs/example-town/l10n.en.json).

   The contract, through the real matcher (tests/fixtures/round29-home.mjs):
   - Spanish reads the pack itself: general medicine leads the renewal
     sentence, blood pressure follows. English reads the pack's shipped English
     layer: general medicine now shows, right after the nursing row whose own
     name is «blood pressure check» (the 2026-12-02 snapshot showed none). The
     blood-pressure word alone is unchanged in both.
   - French is the frozen snapshot of what the demo served on 2026-12-02 (the
     demo translates the pack's words into French at run time, nothing ships
     for it): the snapshot reproduces the defect, and the same four words in
     French put general medicine first.

   Run:  node --test tests/usability-round50-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { catalogo, inicio, PACK } from "./fixtures/round29-home.mjs";

const GP = ["svc:medicina-general-riverside-clinic", "svc:medicina-general-lakeview-clinic", "svc:medicina-general-maternity"];
const BP = ["svc:enfermeria-presion-riverside-clinic", "svc:cardiologia-sampleton-hospital"];
const FRASE = {
  es: "Necesito un médico para renovar mis medicamentos para la presión",
  en: "I need a doctor to renew my medication for blood pressure",
  fr: "J'ai besoin d'un médecin pour renouveler mes médicaments pour la tension",
};
const SOLO = { es: "presión", en: "blood pressure", fr: "tension" };
const RENOVAR = ["renovar receta", "renovar medicamentos", "receta de medicamentos", "medicación habitual"];
const RENOUVELER = ["renouveler une ordonnance", "renouveler mes médicaments", "ordonnance de médicaments", "traitement habituel"];

// the pack's shipped English layer over its rows: "servicios.<id>.palabras.<i>" → [hash, english]
const EN = JSON.parse(readFileSync(new URL("../packs/example-town/l10n.en.json", import.meta.url), "utf8"));
const enPack = () => {
  const cat = catalogo("es", (serv) => serv.forEach((s) => {
    s.palabras = s.palabras.map((w, i) => (EN[`servicios.${s.id}.palabras.${i}`] || [null, w])[1]);
    s.nombre = (EN[`servicios.${s.id}.nombre`] || [null, s.nombre])[1];
  }));
  return Object.assign(cat, { lang: "en" });
};

test("J7 the demo pack: every general-medicine row carries the four renewal words", () => {
  const gp = PACK.filter((s) => s.id.startsWith("medicina-general-"));
  assert.deepEqual(gp.map((s) => "svc:" + s.id), GP);
  for (const s of gp) for (const w of RENOVAR) assert.ok(s.palabras.includes(w), `${s.id} lacks «${w}»`);
});

test("J7 the demo pack: each renewal word has its shipped English", () => {
  for (const s of PACK.filter((r) => r.id.startsWith("medicina-general-"))) {
    s.palabras.forEach((w, i) => {
      if (RENOVAR.includes(w)) assert.ok(EN[`servicios.${s.id}.palabras.${i}`], `${s.id} word ${i} has no English`);
    });
  }
});

test("J7 es: the demo pack puts general medicine first for the renewal sentence, blood pressure follows", () => {
  assert.deepEqual([...inicio(catalogo("es"), FRASE.es)].slice(0, 5), GP.concat(BP));
});

// English: the nursing row's own name is «blood pressure check», so the sentence's two blood-pressure words tie
// with general medicine's «renew» + «medication» and the name decides; general medicine now shows, right after it
test("J7 en: the demo pack's English shows general medicine for the renewal sentence, right after the nursing check", () => {
  assert.deepEqual([...inicio(enPack(), FRASE.en)].slice(0, 5), [BP[0], ...GP, BP[1]]);
});

for (const [lang, cat] of [["es", () => catalogo("es")], ["en", enPack]]) {

  test(`J7 ${lang}: the blood-pressure word alone is unchanged by the new words`, () => {
    assert.deepEqual([...inicio(cat(), SOLO[lang])], BP);
  });
}

test("J7 en: the snapshot the demo served on 2026-12-02 showed no general medicine (the defect the words close)", () => {
  assert.deepEqual([...inicio(catalogo("en"), FRASE.en)], BP);
});

const frConPalabras =() => catalogo("fr", (serv) => serv.forEach((s) => {
  if (s.id.startsWith("medicina-general-")) s.palabras = s.palabras.concat(RENOUVELER);
}));

test("J7 fr: the snapshot the demo served finds no general medicine for the renewal sentence (the defect)", () => {
  assert.deepEqual([...inicio(catalogo("fr"), FRASE.fr)], BP);
});

test("J7 fr: with the renewal words in French general medicine leads, blood pressure follows", () => {
  assert.deepEqual([...inicio(frConPalabras(), FRASE.fr)].slice(0, 5), GP.concat(BP));
});

test("J7 fr: the blood-pressure word alone is unchanged by the new words", () => {
  assert.deepEqual([...inicio(frConPalabras(), SOLO.fr)], BP);
  assert.deepEqual([...inicio(catalogo("fr"), SOLO.fr)], BP);
});
