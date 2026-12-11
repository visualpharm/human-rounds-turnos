/* usability-round48-search.test.mjs — usability round 48, home search.

   J3 (pinamar, c1): «… me queda cómodo el CAPS de Pinamar de Intermédanos y
   Calamares.» listed «Medicina general» at CAPS Pinamar 9th, behind the same
   service at Ostende, Valeria and the cultural centre. The centre is «CAPS
   Pinamar»: neither word is its own («caps» is every CAPS, «pinamar» is the
   hospital's too), and the whole name was read only as written, so «CAPS de
   Pinamar» named no centre. Rule: the whole name is read without the
   language's stopwords on both sides («de», «y», «el»), so a sentence that
   says the centre's full name with a «de» in it names it, and that centre's
   rows lead among equally matching services.

   Rows: Pinamar's whole catalog (/api/services and /api/centers,
   2026-12-05) in fixtures/round48-pinamar.json.

   Run:  node --test tests/usability-round48-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { inicio } from "./fixtures/round29-home.mjs";

const DATA = JSON.parse(readFileSync(new URL("./fixtures/round48-pinamar.json", import.meta.url), "utf8"));
const CAT = { lang: "es", SERV: DATA.servicios, LINKS: [], CENT: DATA.centros };
const C1 = "Necesito una médica clínica para adultos que me controle la presión y me renueve la receta de las pastillas, " +
  "me queda cómodo el CAPS de Pinamar de Intermédanos y Calamares.";
const OTRAS = ["svc:medicina-general-ostende", "svc:medicina-general-centro-cultural-ostende", "svc:medicina-general-valeria"];

test("J3: «el CAPS de Pinamar» names CAPS Pinamar and its GP leads the other GPs", () => {
  const filas = inicio(CAT, C1);
  const suya = filas.indexOf("svc:medicina-general-pinamar");
  assert.ok(suya !== -1, filas.join(" "));
  OTRAS.forEach((id) => {
    const otra = filas.indexOf(id);
    assert.ok(otra === -1 || suya < otra, id + " before the named centre's GP — " + filas.join(" "));
  });
});

test("J3: the same sentence with no centre keeps the GPs in their own order", () => {
  const sin = inicio(CAT, C1.replace(/, me queda.*$/, "."));
  const con = inicio(CAT, C1);
  assert.notDeepEqual(sin.slice(0, 5), con.slice(0, 5), "the named centre moves something");
  assert.ok(sin.indexOf("svc:medicina-general-pinamar") > sin.indexOf("svc:medicina-general-ostende") ||
    sin.indexOf("svc:medicina-general-ostende") === -1, sin.join(" "));
});

test("J3: «Hospital de Pinamar» said in full still names only the hospital", () => {
  const filas = inicio(CAT, "pediatra en el Hospital de Pinamar");
  assert.ok(filas.length > 0);
  const primera = DATA.servicios.find((s) => "svc:" + s.id === filas[0]);
  assert.ok(primera, filas.join(" "));
  assert.notEqual(primera.centro, "caps-pinamar", filas.join(" "));
});
