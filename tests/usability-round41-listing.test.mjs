/* usability-round41-listing.test.mjs — usability round 41, the home's results table.

   J6 (c4, c6, both sites): in a service row of the home's search results,
   the centre cell opened the centre's whole page; the person who wanted
   Traumatología at CAPS Ostende had to find the service again there. Rule
   (round 40 J6's, `site_listing._place_cols`): the centre of a service row
   opens that service at that centre — the row's own page. The place a
   result that is not a service names (a link's description, a centre's
   address) stays plain text, and a column naming one centre on every row
   still folds away, the place being the centre (`same`).

   One column for every table of the rows `Search.servRow` builds
   (`Search.servCols`): the home's results and the order upload's services.

   Run:  node --test tests/usability-round41-listing.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import * as L from "../static/platform/listing.mjs";

globalThis.document = globalThis.document || { documentElement: { lang: "es" } };

const CENT = { "caps-ostende": { slug: "caps-ostende", name: "CAPS Ostende" } };
const TRAUMA = { id: "traumatologia-ostende", nombre: "Traumatología", centro: "caps-ostende", modo: "solicitud" };
const centroDe = (cols) => L.expandCols(cols).find((c) => c.key === "centro");

test("J6: the centre of a service row opens that service at that centre", () => {
  const row = S.servRow(TRAUMA, CENT);
  const col = centroDe(S.servCols());
  assert.equal(row[col.href], "/service/traumatologia-ostende");
  // the centre's own page stays where the closed row points to it
  assert.equal(row.centro_href, "/center/caps-ostende");
  assert.equal(col.same, "centro_href");
});

test("J6: with an order in hand the centre opens the same wizard the name does", () => {
  const row = S.servRow(TRAUMA, CENT, { extraQuery: "order=abc" });
  assert.equal(row[centroDe(S.servCols()).href], row.href);
});

test("J6: a result that is not a service keeps its place as plain text", () => {
  const col = centroDe(S.servCols());
  const centro = S.centroRow({ slug: "caps-ostende", name: "CAPS Ostende", address: "Misiones y Av. del Parque" });
  assert.ok(!centro[col.href], JSON.stringify(centro));
});

test("J6: the home's label rides on the one column", () => {
  const col = centroDe(S.servCols({ label: "Atención" }));
  assert.equal(col.label, "Atención");
  assert.equal(col.href, centroDe(S.servCols()).href);
});

test("J6: the home and the order upload draw their services with Search.servCols", () => {
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(home, /cols: Search\.servCols\(\{ label: T\("home\.results\.context"/);
  assert.doesNotMatch(home, /preset: "centro"/);
  const subir = readFileSync(new URL("../app/modules/turnos/upload-order.mjs", import.meta.url), "utf8");
  assert.match(subir, /cols: Search\.servCols\(\)/);
});
